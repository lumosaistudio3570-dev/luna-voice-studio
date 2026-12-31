from __future__ import annotations

import json
import time
import uuid
from typing import Any, Iterable

from app.core.database import DatabaseEngine


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except Exception:
        return fallback


SECTIONS = (
    "analysis",
    "character_bible",
    "setting_bible",
    "outline",
    "parts",
    "story_memory",
    "validation",
    "final_story",
    "voice",
    "scenes",
    "production",
    "export_history",
)


class StoryProjectRepository:
    def __init__(self, db: DatabaseEngine) -> None:
        self.db = db

    def ensure_schema(self) -> None:
        with self.db.transaction() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS story_projects (
                    project_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'DRAFT',
                    current_stage TEXT NOT NULL DEFAULT 'configuration',
                    configuration_json TEXT NOT NULL DEFAULT '{}',
                    project_relpath TEXT NOT NULL,
                    source_count INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    last_opened_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_story_projects_workspace_updated
                    ON story_projects(workspace_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_story_projects_workspace_opened
                    ON story_projects(workspace_id, last_opened_at DESC);

                CREATE TABLE IF NOT EXISTS story_project_sources (
                    project_id TEXT NOT NULL REFERENCES story_projects(project_id) ON DELETE CASCADE,
                    reference_id TEXT NOT NULL,
                    source_order INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    added_at REAL NOT NULL,
                    PRIMARY KEY(project_id, reference_id)
                );
                CREATE INDEX IF NOT EXISTS idx_story_sources_reference
                    ON story_project_sources(reference_id);

                CREATE TABLE IF NOT EXISTS story_documents (
                    project_id TEXT NOT NULL REFERENCES story_projects(project_id) ON DELETE CASCADE,
                    section_key TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0,
                    state TEXT NOT NULL DEFAULT 'NOT_STARTED',
                    data_json TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(project_id, section_key)
                );

                CREATE TABLE IF NOT EXISTS story_versions (
                    version_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES story_projects(project_id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL,
                    label TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT 'manual',
                    snapshot_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    UNIQUE(project_id, revision)
                );
                CREATE INDEX IF NOT EXISTS idx_story_versions_project_revision
                    ON story_versions(project_id, revision DESC);
                """
            )

    def create_project(
        self,
        *,
        workspace_id: str,
        name: str,
        configuration: dict[str, Any],
        project_relpath: str,
        sources: list[dict[str, Any]],
    ) -> str:
        project_id = f"story-{uuid.uuid4().hex}"
        now = time.time()
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO story_projects(project_id,workspace_id,name,status,current_stage,configuration_json,project_relpath,source_count,created_at,updated_at,last_opened_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (project_id, workspace_id, name, "DRAFT", "configuration", _dump(configuration), project_relpath, len(sources), now, now, now),
            )
            for index, source in enumerate(sources):
                c.execute(
                    "INSERT INTO story_project_sources(project_id,reference_id,source_order,snapshot_json,added_at) VALUES(?,?,?,?,?)",
                    (project_id, source["reference_id"], index, _dump(source), now),
                )
            for section in SECTIONS:
                c.execute(
                    "INSERT INTO story_documents(project_id,section_key,revision,state,data_json,updated_at) VALUES(?,?,?,?,?,?)",
                    (project_id, section, 0, "NOT_STARTED", "{}", now),
                )
        return project_id

    def get_project_row(self, workspace_id: str, project_id: str):
        return self.db.query_one(
            "SELECT * FROM story_projects WHERE workspace_id=? AND project_id=?",
            (workspace_id, project_id),
        )

    def project_payload(self, row) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "project_id": row["project_id"],
            "workspace_id": row["workspace_id"],
            "name": row["name"],
            "status": row["status"],
            "current_stage": row["current_stage"],
            "configuration": _load(row["configuration_json"], {}),
            "project_relpath": row["project_relpath"],
            "source_count": int(row["source_count"]),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
            "last_opened_at": float(row["last_opened_at"]),
        }

    def get_project(self, workspace_id: str, project_id: str) -> dict[str, Any] | None:
        return self.project_payload(self.get_project_row(workspace_id, project_id))

    def list_projects(self, workspace_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT * FROM story_projects WHERE workspace_id=? ORDER BY last_opened_at DESC, updated_at DESC LIMIT ?",
            (workspace_id, max(1, min(1000, int(limit)))),
        )
        return [self.project_payload(row) for row in rows]

    def sources(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT reference_id,source_order,snapshot_json,added_at FROM story_project_sources WHERE project_id=? ORDER BY source_order",
            (project_id,),
        )
        result = []
        for row in rows:
            payload = _load(row["snapshot_json"], {})
            payload.setdefault("reference_id", row["reference_id"])
            payload["source_order"] = int(row["source_order"])
            payload["added_at"] = float(row["added_at"])
            result.append(payload)
        return result

    def documents(self, project_id: str) -> dict[str, dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT * FROM story_documents WHERE project_id=? ORDER BY section_key",
            (project_id,),
        )
        return {
            row["section_key"]: {
                "section_key": row["section_key"],
                "revision": int(row["revision"]),
                "state": row["state"],
                "data": _load(row["data_json"], {}),
                "updated_at": float(row["updated_at"]),
            }
            for row in rows
        }

    def update_project(
        self,
        workspace_id: str,
        project_id: str,
        *,
        name: str | None = None,
        configuration: dict[str, Any] | None = None,
        current_stage: str | None = None,
        status: str | None = None,
        touch_opened: bool = False,
    ) -> dict[str, Any] | None:
        row = self.get_project_row(workspace_id, project_id)
        if row is None:
            return None
        now = time.time()
        values = {
            "name": row["name"] if name is None else name,
            "configuration_json": row["configuration_json"] if configuration is None else _dump(configuration),
            "current_stage": row["current_stage"] if current_stage is None else current_stage,
            "status": row["status"] if status is None else status,
            "last_opened_at": now if touch_opened else row["last_opened_at"],
        }
        self.db.execute(
            "UPDATE story_projects SET name=?,configuration_json=?,current_stage=?,status=?,updated_at=?,last_opened_at=? WHERE workspace_id=? AND project_id=?",
            (values["name"], values["configuration_json"], values["current_stage"], values["status"], now, values["last_opened_at"], workspace_id, project_id),
        )
        return self.get_project(workspace_id, project_id)

    def update_document(self, project_id: str, section_key: str, data: Any, *, state: str | None = None) -> dict[str, Any]:
        row = self.db.query_one(
            "SELECT * FROM story_documents WHERE project_id=? AND section_key=?",
            (project_id, section_key),
        )
        if row is None:
            raise KeyError(section_key)
        revision = int(row["revision"]) + 1
        next_state = state or row["state"]
        now = time.time()
        self.db.execute(
            "UPDATE story_documents SET revision=?,state=?,data_json=?,updated_at=? WHERE project_id=? AND section_key=?",
            (revision, next_state, _dump(data), now, project_id, section_key),
        )
        return {"section_key": section_key, "revision": revision, "state": next_state, "data": data, "updated_at": now}

    def reference_story_counts(self, workspace_id: str, reference_ids: Iterable[str] | None = None) -> dict[str, int]:
        params: list[Any] = [workspace_id]
        where_extra = ""
        ids = list(dict.fromkeys(str(item) for item in (reference_ids or []) if item))
        if ids:
            placeholders = ",".join("?" for _ in ids)
            where_extra = f" AND s.reference_id IN ({placeholders})"
            params.extend(ids)
        rows = self.db.query_all(
            "SELECT s.reference_id,COUNT(DISTINCT p.project_id) AS n FROM story_project_sources s "
            "JOIN story_projects p ON p.project_id=s.project_id WHERE p.workspace_id=?" + where_extra + " GROUP BY s.reference_id",
            tuple(params),
        )
        return {row["reference_id"]: int(row["n"]) for row in rows}

    def next_revision(self, project_id: str) -> int:
        row = self.db.query_one("SELECT COALESCE(MAX(revision),0)+1 AS n FROM story_versions WHERE project_id=?", (project_id,))
        return int(row["n"] if row else 1)

    def save_version(self, project_id: str, *, label: str, reason: str, snapshot: dict[str, Any]) -> dict[str, Any]:
        revision = self.next_revision(project_id)
        version_id = f"ver-{uuid.uuid4().hex}"
        now = time.time()
        self.db.execute(
            "INSERT INTO story_versions(version_id,project_id,revision,label,reason,snapshot_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (version_id, project_id, revision, label, reason, _dump(snapshot), now),
        )
        return {"version_id": version_id, "revision": revision, "label": label, "reason": reason, "created_at": now}

    def versions(self, project_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT version_id,revision,label,reason,created_at FROM story_versions WHERE project_id=? ORDER BY revision DESC LIMIT ?",
            (project_id, max(1, min(500, int(limit)))),
        )
        return [dict(row) for row in rows]

    def version_snapshot(self, project_id: str, version_id: str) -> dict[str, Any] | None:
        row = self.db.query_one(
            "SELECT * FROM story_versions WHERE project_id=? AND version_id=?",
            (project_id, version_id),
        )
        if row is None:
            return None
        return {
            "version_id": row["version_id"],
            "revision": int(row["revision"]),
            "label": row["label"],
            "reason": row["reason"],
            "snapshot": _load(row["snapshot_json"], {}),
            "created_at": float(row["created_at"]),
        }

    def restore_snapshot(self, workspace_id: str, project_id: str, snapshot: dict[str, Any]) -> None:
        project = snapshot.get("project") or {}
        documents = snapshot.get("documents") or {}
        now = time.time()
        with self.db.transaction() as c:
            c.execute(
                "UPDATE story_projects SET name=?,configuration_json=?,current_stage=?,status=?,updated_at=? WHERE workspace_id=? AND project_id=?",
                (
                    str(project.get("name") or "Story Project"),
                    _dump(project.get("configuration") or {}),
                    str(project.get("current_stage") or "configuration"),
                    str(project.get("status") or "DRAFT"),
                    now,
                    workspace_id,
                    project_id,
                ),
            )
            for section in SECTIONS:
                doc = documents.get(section) or {"data": {}, "state": "NOT_STARTED"}
                current = c.execute("SELECT revision FROM story_documents WHERE project_id=? AND section_key=?", (project_id, section)).fetchone()
                revision = int(current[0]) + 1 if current else 1
                c.execute(
                    "INSERT INTO story_documents(project_id,section_key,revision,state,data_json,updated_at) VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(project_id,section_key) DO UPDATE SET revision=excluded.revision,state=excluded.state,data_json=excluded.data_json,updated_at=excluded.updated_at",
                    (project_id, section, revision, str(doc.get("state") or "NOT_STARTED"), _dump(doc.get("data") or {}), now),
                )

    def delete_project(self, workspace_id: str, project_id: str) -> bool:
        cur = self.db.execute("DELETE FROM story_projects WHERE workspace_id=? AND project_id=?", (workspace_id, project_id))
        return bool(cur.rowcount)
