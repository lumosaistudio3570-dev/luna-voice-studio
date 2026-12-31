from __future__ import annotations

import json
import time
import uuid
from typing import Any


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: str | None, fallback: Any):
    try:
        return json.loads(value or "")
    except Exception:
        return fallback


class VoiceRepository:
    def __init__(self, db) -> None:
        self.db = db
        try:
            from app.voice_luna.core.shared_store import SharedVoicePreferences
            self.shared = SharedVoicePreferences()
        except Exception:
            self.shared = None

    def ensure_schema(self) -> None:
        with self.db.transaction() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS voice_profiles (
                profile_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                project_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                name TEXT NOT NULL,
                provider_id TEXT NOT NULL,
                voice_id TEXT NOT NULL,
                voice_name TEXT NOT NULL,
                locale TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT '',
                country TEXT NOT NULL DEFAULT '',
                settings_json TEXT NOT NULL DEFAULT '{}',
                output_format TEXT NOT NULL,
                is_preferred INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                UNIQUE(project_id, revision),
                FOREIGN KEY(project_id) REFERENCES story_projects(project_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_voice_profiles_project ON voice_profiles(project_id, revision DESC);
            CREATE INDEX IF NOT EXISTS idx_voice_profiles_preferred ON voice_profiles(project_id, is_preferred);
            CREATE TABLE IF NOT EXISTS voice_favorites (
                provider_id TEXT NOT NULL,
                voice_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY(provider_id, voice_id)
            );
            CREATE TABLE IF NOT EXISTS voice_recent (
                provider_id TEXT NOT NULL,
                voice_id TEXT NOT NULL,
                last_used_at REAL NOT NULL,
                use_count INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY(provider_id, voice_id)
            );
            CREATE INDEX IF NOT EXISTS idx_voice_recent_used ON voice_recent(last_used_at DESC);
            """)

    def next_revision(self, project_id: str) -> int:
        row = self.db.query_one("SELECT COALESCE(MAX(revision),0)+1 AS n FROM voice_profiles WHERE project_id=?", (project_id,))
        return int(row["n"] if row else 1)

    def create_profile(self, *, workspace_id: str, project_id: str, name: str, provider_id: str, voice: dict[str, Any], settings: dict[str, Any], output_format: str, preferred: bool = True) -> dict[str, Any]:
        profile_id = f"voice-profile-{uuid.uuid4().hex}"
        revision = self.next_revision(project_id)
        now = time.time()
        with self.db.transaction() as c:
            if preferred:
                c.execute("UPDATE voice_profiles SET is_preferred=0,updated_at=? WHERE project_id=?", (now, project_id))
            c.execute(
                "INSERT INTO voice_profiles(profile_id,workspace_id,project_id,revision,name,provider_id,voice_id,voice_name,locale,language,country,settings_json,output_format,is_preferred,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (profile_id, workspace_id, project_id, revision, name, provider_id, voice["voice_id"], voice["name"], voice.get("locale", ""), voice.get("language", ""), voice.get("country", ""), _dump(settings), output_format, 1 if preferred else 0, now, now),
            )
        return self.get(profile_id) or {}

    def get(self, profile_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_profiles WHERE profile_id=?", (profile_id,))
        return self._payload(row) if row else None

    def list_profiles(self, project_id: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM voice_profiles WHERE project_id=? ORDER BY revision DESC LIMIT ?", (project_id, max(1, min(500, int(limit)))))
        return [self._payload(row) for row in rows]

    def preferred(self, project_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_profiles WHERE project_id=? AND is_preferred=1 ORDER BY revision DESC LIMIT 1", (project_id,))
        return self._payload(row) if row else None

    def set_preferred(self, project_id: str, profile_id: str) -> dict[str, Any] | None:
        now = time.time()
        with self.db.transaction() as c:
            row = c.execute("SELECT profile_id FROM voice_profiles WHERE project_id=? AND profile_id=?", (project_id, profile_id)).fetchone()
            if row is None:
                return None
            c.execute("UPDATE voice_profiles SET is_preferred=0,updated_at=? WHERE project_id=?", (now, project_id))
            c.execute("UPDATE voice_profiles SET is_preferred=1,updated_at=? WHERE profile_id=?", (now, profile_id))
        return self.get(profile_id)

    def favorite_keys(self) -> set[tuple[str, str]]:
        try:
            rows = self.db.query_all("SELECT provider_id,voice_id FROM voice_favorites")
        except Exception:
            return set()
        values={(str(r["provider_id"]), str(r["voice_id"])) for r in rows}
        if self.shared is not None:
            try: values |= self.shared.favorite_keys()
            except Exception: pass
        return values

    def is_favorite(self, provider_id: str, voice_id: str) -> bool:
        try:
            row = self.db.query_one("SELECT 1 FROM voice_favorites WHERE provider_id=? AND voice_id=?", (str(provider_id), str(voice_id)))
        except Exception:
            return False
        found=bool(row)
        if not found and self.shared is not None:
            try: found=(str(provider_id),str(voice_id)) in self.shared.favorite_keys()
            except Exception: pass
        return found

    def set_favorite(self, provider_id: str, voice_id: str, favorite: bool) -> bool:
        if favorite:
            self.db.execute("INSERT OR REPLACE INTO voice_favorites(provider_id,voice_id,created_at) VALUES(?,?,?)", (str(provider_id), str(voice_id), time.time()))
        else:
            self.db.execute("DELETE FROM voice_favorites WHERE provider_id=? AND voice_id=?", (str(provider_id), str(voice_id)))
        if self.shared is not None:
            try:self.shared.set_favorite(str(provider_id),str(voice_id),bool(favorite))
            except Exception:pass
        return bool(favorite)

    def touch_recent(self, provider_id: str, voice_id: str) -> None:
        now = time.time()
        self.db.execute(
            "INSERT INTO voice_recent(provider_id,voice_id,last_used_at,use_count) VALUES(?,?,?,1) "
            "ON CONFLICT(provider_id,voice_id) DO UPDATE SET last_used_at=excluded.last_used_at,use_count=voice_recent.use_count+1",
            (str(provider_id), str(voice_id), now),
        )
        if self.shared is not None:
            try:self.shared.touch_recent(str(provider_id),str(voice_id))
            except Exception:pass

    def recent_map(self, limit: int = 20) -> dict[tuple[str, str], dict[str, Any]]:
        try:
            rows = self.db.query_all("SELECT provider_id,voice_id,last_used_at,use_count FROM voice_recent ORDER BY last_used_at DESC LIMIT ?", (max(1,min(100,int(limit))),))
        except Exception:
            return {}
        result={(str(r["provider_id"]), str(r["voice_id"])): {"last_used_at": float(r["last_used_at"]), "use_count": int(r["use_count"])} for r in rows}
        if self.shared is not None:
            try:
                for key,meta in self.shared.recent_map(limit).items():
                    old=result.get(key)
                    if old is None or float(meta.get("last_used_at") or 0)>float(old.get("last_used_at") or 0): result[key]=meta
            except Exception:pass
        return dict(sorted(result.items(),key=lambda kv:-float((kv[1] or {}).get("last_used_at") or 0))[:max(1,min(100,int(limit)))])

    @staticmethod
    def _payload(row) -> dict[str, Any]:
        return {
            "profile_id": row["profile_id"],
            "workspace_id": row["workspace_id"],
            "project_id": row["project_id"],
            "revision": int(row["revision"]),
            "name": row["name"],
            "provider_id": row["provider_id"],
            "voice_id": row["voice_id"],
            "voice_name": row["voice_name"],
            "locale": row["locale"],
            "language": row["language"],
            "country": row["country"],
            "settings": _load(row["settings_json"], {}),
            "output_format": row["output_format"],
            "preferred": bool(row["is_preferred"]),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }
