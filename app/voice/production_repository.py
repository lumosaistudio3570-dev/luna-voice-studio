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


class VoiceProductionRepository:
    def __init__(self, db) -> None:
        self.db = db

    def ensure_schema(self) -> None:
        with self.db.transaction() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS voice_production_runs (
                    run_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    final_version_id TEXT NOT NULL,
                    final_revision INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    total_parts INTEGER NOT NULL,
                    current_part INTEGER NOT NULL DEFAULT 0,
                    completed_parts INTEGER NOT NULL DEFAULT 0,
                    failed_part INTEGER,
                    job_id TEXT NOT NULL DEFAULT '',
                    silence_ms INTEGER NOT NULL DEFAULT 500,
                    output_format TEXT NOT NULL,
                    last_error TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES story_projects(project_id) ON DELETE CASCADE,
                    FOREIGN KEY(profile_id) REFERENCES voice_profiles(profile_id) ON DELETE RESTRICT
                );
                CREATE INDEX IF NOT EXISTS idx_voice_runs_project ON voice_production_runs(project_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_voice_runs_status ON voice_production_runs(status, updated_at DESC);

                CREATE TABLE IF NOT EXISTS voice_run_parts (
                    run_id TEXT NOT NULL,
                    part_number INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    source_revision INTEGER NOT NULL DEFAULT 0,
                    source_text TEXT NOT NULL,
                    source_digest TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    settings_override_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'QUEUED',
                    attempt INTEGER NOT NULL DEFAULT 0,
                    current_asset_id TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(run_id, part_number),
                    FOREIGN KEY(run_id) REFERENCES voice_production_runs(run_id) ON DELETE CASCADE,
                    FOREIGN KEY(profile_id) REFERENCES voice_profiles(profile_id) ON DELETE RESTRICT
                );
                CREATE INDEX IF NOT EXISTS idx_voice_run_parts_status ON voice_run_parts(run_id, status, part_number);

                CREATE TABLE IF NOT EXISTS voice_part_assets (
                    asset_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    part_number INTEGER NOT NULL,
                    revision INTEGER NOT NULL,
                    source_revision INTEGER NOT NULL DEFAULT 0,
                    profile_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    voice_id TEXT NOT NULL,
                    output_format TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    bytes_written INTEGER NOT NULL,
                    duration_seconds REAL NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL,
                    source_digest TEXT NOT NULL,
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    request_id TEXT NOT NULL DEFAULT '',
                    is_current INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    UNIQUE(run_id, part_number, revision),
                    FOREIGN KEY(run_id) REFERENCES voice_production_runs(run_id) ON DELETE CASCADE,
                    FOREIGN KEY(profile_id) REFERENCES voice_profiles(profile_id) ON DELETE RESTRICT
                );
                CREATE INDEX IF NOT EXISTS idx_voice_part_assets_current ON voice_part_assets(run_id, part_number, is_current);
                CREATE INDEX IF NOT EXISTS idx_voice_part_assets_project ON voice_part_assets(project_id, part_number, revision DESC);

                CREATE TABLE IF NOT EXISTS voice_final_versions (
                    final_voice_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    final_story_version_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    output_format TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    bytes_written INTEGER NOT NULL,
                    duration_seconds REAL NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL,
                    part_manifest_json TEXT NOT NULL DEFAULT '[]',
                    is_preferred INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    UNIQUE(project_id, revision),
                    FOREIGN KEY(project_id) REFERENCES story_projects(project_id) ON DELETE CASCADE,
                    FOREIGN KEY(run_id) REFERENCES voice_production_runs(run_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_voice_final_versions_project ON voice_final_versions(project_id, revision DESC);
                CREATE INDEX IF NOT EXISTS idx_voice_final_preferred ON voice_final_versions(project_id, is_preferred);
                """
            )

    def create_run(self, *, workspace_id: str, project_id: str, profile_id: str, final_version_id: str,
                   final_revision: int, output_format: str, silence_ms: int, parts: list[dict[str, Any]], metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        run_id = f"voice-run-{uuid.uuid4().hex}"
        now = time.time()
        with self.db.transaction() as c:
            c.execute(
                """INSERT INTO voice_production_runs(run_id,workspace_id,project_id,profile_id,final_version_id,final_revision,status,total_parts,current_part,completed_parts,failed_part,job_id,silence_ms,output_format,last_error,metadata_json,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, workspace_id, project_id, profile_id, final_version_id, int(final_revision), "QUEUED", len(parts), 0, 0, None, "", int(silence_ms), output_format, "", _dump(metadata or {}), now, now),
            )
            for part in parts:
                c.execute(
                    """INSERT INTO voice_run_parts(run_id,part_number,title,source_revision,source_text,source_digest,profile_id,settings_override_json,status,attempt,current_asset_id,last_error,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (run_id, int(part["part_number"]), str(part.get("title") or f"Part {part['part_number']}")[:240], int(part.get("source_revision") or 0), str(part.get("text") or ""), str(part.get("source_digest") or ""), profile_id, "{}", "QUEUED", 0, "", "", now),
                )
        return self.get_run(run_id) or {}

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_production_runs WHERE run_id=?", (run_id,))
        return self._run(row) if row else None

    def latest_run(self, project_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_production_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 1", (project_id,))
        return self._run(row) if row else None

    def list_runs(self, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM voice_production_runs WHERE project_id=? ORDER BY created_at DESC LIMIT ?", (project_id, max(1, min(200, int(limit)))))
        return [self._run(row) for row in rows]

    def update_run(self, run_id: str, **changes: Any) -> dict[str, Any]:
        allowed = {"status", "current_part", "completed_parts", "failed_part", "job_id", "silence_ms", "last_error", "metadata"}
        sets: list[str] = []
        params: list[Any] = []
        for key, value in changes.items():
            if key not in allowed:
                continue
            column = "metadata_json" if key == "metadata" else key
            if key == "metadata":
                value = _dump(value or {})
            elif key in {"current_part", "completed_parts", "silence_ms"}:
                value = int(value or 0)
            elif key == "failed_part":
                value = None if value in (None, "") else int(value)
            elif key == "last_error":
                value = str(value or "")[:4000]
            sets.append(f"{column}=?")
            params.append(value)
        if sets:
            sets.append("updated_at=?")
            params.extend([time.time(), run_id])
            self.db.execute(f"UPDATE voice_production_runs SET {','.join(sets)} WHERE run_id=?", tuple(params))
        result = self.get_run(run_id)
        if not result:
            raise KeyError(run_id)
        return result

    @staticmethod
    def _run(row) -> dict[str, Any]:
        return {
            "run_id": row["run_id"], "workspace_id": row["workspace_id"], "project_id": row["project_id"],
            "profile_id": row["profile_id"], "final_version_id": row["final_version_id"], "final_revision": int(row["final_revision"]),
            "status": row["status"], "total_parts": int(row["total_parts"]), "current_part": int(row["current_part"]),
            "completed_parts": int(row["completed_parts"]), "failed_part": row["failed_part"], "job_id": row["job_id"],
            "silence_ms": int(row["silence_ms"]), "output_format": row["output_format"], "last_error": row["last_error"],
            "metadata": _load(row["metadata_json"], {}), "created_at": float(row["created_at"]), "updated_at": float(row["updated_at"]),
        }

    def parts(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM voice_run_parts WHERE run_id=? ORDER BY part_number", (run_id,))
        return [self._part(row) for row in rows]

    def part(self, run_id: str, part_number: int) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_run_parts WHERE run_id=? AND part_number=?", (run_id, int(part_number)))
        return self._part(row) if row else None

    @staticmethod
    def _part(row) -> dict[str, Any]:
        return {
            "run_id": row["run_id"], "part_number": int(row["part_number"]), "title": row["title"],
            "source_revision": int(row["source_revision"]), "source_text": row["source_text"], "source_digest": row["source_digest"],
            "profile_id": row["profile_id"], "settings_override": _load(row["settings_override_json"], {}), "status": row["status"],
            "attempt": int(row["attempt"]), "current_asset_id": row["current_asset_id"], "last_error": row["last_error"], "updated_at": float(row["updated_at"]),
        }

    def update_part(self, run_id: str, part_number: int, **changes: Any) -> dict[str, Any]:
        allowed = {"status", "profile_id", "settings_override", "attempt", "current_asset_id", "last_error"}
        sets: list[str] = []
        params: list[Any] = []
        for key, value in changes.items():
            if key not in allowed:
                continue
            column = "settings_override_json" if key == "settings_override" else key
            if key == "settings_override":
                value = _dump(value or {})
            elif key == "attempt":
                value = int(value or 0)
            elif key == "last_error":
                value = str(value or "")[:4000]
            sets.append(f"{column}=?")
            params.append(value)
        if sets:
            sets.append("updated_at=?")
            params.extend([time.time(), run_id, int(part_number)])
            self.db.execute(f"UPDATE voice_run_parts SET {','.join(sets)} WHERE run_id=? AND part_number=?", tuple(params))
        result = self.part(run_id, part_number)
        if not result:
            raise KeyError((run_id, part_number))
        return result

    def next_asset_revision(self, run_id: str, part_number: int) -> int:
        row = self.db.query_one("SELECT COALESCE(MAX(revision),0)+1 AS n FROM voice_part_assets WHERE run_id=? AND part_number=?", (run_id, int(part_number)))
        return int(row["n"] if row else 1)

    def save_asset(self, *, run_id: str, project_id: str, part_number: int, source_revision: int, profile_id: str,
                   provider_id: str, voice_id: str, output_format: str, relative_path: str, bytes_written: int,
                   duration_seconds: float, sha256: str, source_digest: str, settings: dict[str, Any], request_id: str) -> dict[str, Any]:
        revision = self.next_asset_revision(run_id, part_number)
        asset_id = f"voice-asset-{uuid.uuid4().hex}"
        now = time.time()
        with self.db.transaction() as c:
            c.execute("UPDATE voice_part_assets SET is_current=0 WHERE run_id=? AND part_number=?", (run_id, int(part_number)))
            c.execute(
                """INSERT INTO voice_part_assets(asset_id,run_id,project_id,part_number,revision,source_revision,profile_id,provider_id,voice_id,output_format,relative_path,bytes_written,duration_seconds,sha256,source_digest,settings_json,request_id,is_current,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (asset_id, run_id, project_id, int(part_number), revision, int(source_revision), profile_id, provider_id, voice_id, output_format, relative_path, int(bytes_written), float(duration_seconds or 0), sha256, source_digest, _dump(settings or {}), request_id, 1, now),
            )
            c.execute("UPDATE voice_run_parts SET current_asset_id=?,status='COMPLETED',last_error='',updated_at=? WHERE run_id=? AND part_number=?", (asset_id, now, run_id, int(part_number)))
        return self.asset(asset_id) or {}

    def asset(self, asset_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_part_assets WHERE asset_id=?", (asset_id,))
        return self._asset(row) if row else None

    def current_asset(self, run_id: str, part_number: int) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_part_assets WHERE run_id=? AND part_number=? AND is_current=1 ORDER BY revision DESC LIMIT 1", (run_id, int(part_number)))
        return self._asset(row) if row else None

    def asset_versions(self, run_id: str, part_number: int) -> list[dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM voice_part_assets WHERE run_id=? AND part_number=? ORDER BY revision DESC", (run_id, int(part_number)))
        return [self._asset(row) for row in rows]

    @staticmethod
    def _asset(row) -> dict[str, Any]:
        return {
            "asset_id": row["asset_id"], "run_id": row["run_id"], "project_id": row["project_id"], "part_number": int(row["part_number"]),
            "revision": int(row["revision"]), "source_revision": int(row["source_revision"]), "profile_id": row["profile_id"],
            "provider_id": row["provider_id"], "voice_id": row["voice_id"], "output_format": row["output_format"], "relative_path": row["relative_path"],
            "bytes_written": int(row["bytes_written"]), "duration_seconds": float(row["duration_seconds"]), "sha256": row["sha256"],
            "source_digest": row["source_digest"], "settings": _load(row["settings_json"], {}), "request_id": row["request_id"],
            "current": bool(row["is_current"]), "created_at": float(row["created_at"]),
        }

    def next_final_revision(self, project_id: str) -> int:
        row = self.db.query_one("SELECT COALESCE(MAX(revision),0)+1 AS n FROM voice_final_versions WHERE project_id=?", (project_id,))
        return int(row["n"] if row else 1)

    def save_final(self, *, project_id: str, run_id: str, final_story_version_id: str, profile_id: str, output_format: str,
                   relative_path: str, bytes_written: int, duration_seconds: float, sha256: str, part_manifest: list[dict[str, Any]], preferred: bool = True) -> dict[str, Any]:
        revision = self.next_final_revision(project_id)
        final_voice_id = f"final-voice-{uuid.uuid4().hex}"
        now = time.time()
        with self.db.transaction() as c:
            if preferred:
                c.execute("UPDATE voice_final_versions SET is_preferred=0 WHERE project_id=?", (project_id,))
            c.execute(
                """INSERT INTO voice_final_versions(final_voice_id,project_id,run_id,revision,final_story_version_id,profile_id,output_format,relative_path,bytes_written,duration_seconds,sha256,part_manifest_json,is_preferred,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (final_voice_id, project_id, run_id, revision, final_story_version_id, profile_id, output_format, relative_path, int(bytes_written), float(duration_seconds or 0), sha256, _dump(part_manifest), 1 if preferred else 0, now),
            )
        return self.final(final_voice_id) or {}

    def final(self, final_voice_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_final_versions WHERE final_voice_id=?", (final_voice_id,))
        return self._final(row) if row else None

    def finals(self, project_id: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM voice_final_versions WHERE project_id=? ORDER BY revision DESC LIMIT ?", (project_id, max(1, min(300, int(limit)))))
        return [self._final(row) for row in rows]

    def preferred_final(self, project_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_final_versions WHERE project_id=? AND is_preferred=1 ORDER BY revision DESC LIMIT 1", (project_id,))
        return self._final(row) if row else None

    def set_preferred_final(self, project_id: str, final_voice_id: str) -> dict[str, Any] | None:
        with self.db.transaction() as c:
            row = c.execute("SELECT final_voice_id FROM voice_final_versions WHERE project_id=? AND final_voice_id=?", (project_id, final_voice_id)).fetchone()
            if row is None:
                return None
            c.execute("UPDATE voice_final_versions SET is_preferred=0 WHERE project_id=?", (project_id,))
            c.execute("UPDATE voice_final_versions SET is_preferred=1 WHERE final_voice_id=?", (final_voice_id,))
        return self.final(final_voice_id)

    @staticmethod
    def _final(row) -> dict[str, Any]:
        return {
            "final_voice_id": row["final_voice_id"], "project_id": row["project_id"], "run_id": row["run_id"], "revision": int(row["revision"]),
            "final_story_version_id": row["final_story_version_id"], "profile_id": row["profile_id"], "output_format": row["output_format"],
            "relative_path": row["relative_path"], "bytes_written": int(row["bytes_written"]), "duration_seconds": float(row["duration_seconds"]),
            "sha256": row["sha256"], "part_manifest": _load(row["part_manifest_json"], []), "preferred": bool(row["is_preferred"]), "created_at": float(row["created_at"]),
        }
