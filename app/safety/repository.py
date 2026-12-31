from __future__ import annotations

import json
import time
from typing import Any

from app.core.database import DatabaseEngine


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: str | None, fallback):
    try:
        return json.loads(value or "")
    except Exception:
        return fallback


class DataSafetyRepository:
    """Persistent records for safety actions, activity history and file health.

    Tables are also created by the central v2 DB migration. `ensure_schema` is
    intentionally idempotent so a recovered database can self-heal the support
    tables even when a module-specific backup was restored.
    """

    def __init__(self, db: DatabaseEngine) -> None:
        self.db = db

    def ensure_schema(self) -> None:
        with self.db.transaction() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS safety_activity (
                    activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workspace_id TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL,
                    event TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'INFO',
                    summary TEXT NOT NULL DEFAULT '',
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_safety_activity_created
                    ON safety_activity(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_safety_activity_workspace
                    ON safety_activity(workspace_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_safety_activity_category
                    ON safety_activity(category, created_at DESC);

                CREATE TABLE IF NOT EXISTS safety_actions (
                    action_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT '',
                    action_type TEXT NOT NULL,
                    target_type TEXT NOT NULL DEFAULT '',
                    target_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    scope_json TEXT NOT NULL DEFAULT '{}',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    undo_json TEXT NOT NULL DEFAULT '{}',
                    result_json TEXT NOT NULL DEFAULT '{}',
                    confirmation_token TEXT NOT NULL,
                    undoable INTEGER NOT NULL DEFAULT 0,
                    expires_at REAL,
                    created_at REAL NOT NULL,
                    confirmed_at REAL,
                    completed_at REAL,
                    undone_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_safety_actions_created
                    ON safety_actions(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_safety_actions_workspace
                    ON safety_actions(workspace_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS safety_file_watch (
                    watch_key TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    expected_path TEXT NOT NULL,
                    expected_sha256 TEXT NOT NULL DEFAULT '',
                    actual_sha256 TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    checked_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_safety_watch_workspace_status
                    ON safety_file_watch(workspace_id, status, checked_at DESC);
                """
            )

    def add_activity(
        self,
        *,
        workspace_id: str,
        category: str,
        event: str,
        severity: str = "INFO",
        summary: str = "",
        detail: dict[str, Any] | None = None,
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO safety_activity(workspace_id,category,event,severity,summary,detail_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (workspace_id, category, event, severity, summary, _dump(detail or {}), time.time()),
        )
        return int(cur.lastrowid or 0)

    def history(self, *, workspace_id: str = "", category: str = "", limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(500, int(limit or 100)))
        where: list[str] = []
        params: list[Any] = []
        if workspace_id:
            where.append("workspace_id IN ('', ?)")
            params.append(workspace_id)
        if category:
            where.append("category=?")
            params.append(category.upper())
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        params.append(limit)
        rows = self.db.query_all(
            f"SELECT * FROM safety_activity {clause} ORDER BY created_at DESC LIMIT ?",
            tuple(params),
        )
        return [
            {
                "activity_id": int(r["activity_id"]),
                "workspace_id": r["workspace_id"],
                "category": r["category"],
                "event": r["event"],
                "severity": r["severity"],
                "summary": r["summary"],
                "detail": _load(r["detail_json"], {}),
                "created_at": float(r["created_at"]),
            }
            for r in rows
        ]

    def prune_activity(self, keep: int = 3000) -> int:
        keep = max(200, min(20000, int(keep or 3000)))
        row = self.db.query_one("SELECT COUNT(*) AS n FROM safety_activity")
        count = int(row["n"] if row else 0)
        excess = max(0, count - keep)
        if not excess:
            return 0
        self.db.execute(
            "DELETE FROM safety_activity WHERE activity_id IN (SELECT activity_id FROM safety_activity ORDER BY created_at ASC LIMIT ?)",
            (excess,),
        )
        return excess

    def create_action(self, record: dict[str, Any]) -> dict[str, Any]:
        self.db.execute(
            """INSERT INTO safety_actions(action_id,workspace_id,action_type,target_type,target_id,status,summary,scope_json,payload_json,undo_json,result_json,confirmation_token,undoable,expires_at,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                record["action_id"], record.get("workspace_id", ""), record["action_type"],
                record.get("target_type", ""), record.get("target_id", ""), record.get("status", "PREPARED"),
                record.get("summary", ""), _dump(record.get("scope") or {}), _dump(record.get("payload") or {}),
                _dump(record.get("undo") or {}), _dump(record.get("result") or {}), record["confirmation_token"],
                1 if record.get("undoable") else 0, record.get("expires_at"), float(record.get("created_at") or time.time()),
            ),
        )
        return self.action(record["action_id"]) or {}

    def action(self, action_id: str) -> dict[str, Any] | None:
        r = self.db.query_one("SELECT * FROM safety_actions WHERE action_id=?", (action_id,))
        if not r:
            return None
        return {
            "action_id": r["action_id"], "workspace_id": r["workspace_id"], "action_type": r["action_type"],
            "target_type": r["target_type"], "target_id": r["target_id"], "status": r["status"],
            "summary": r["summary"], "scope": _load(r["scope_json"], {}), "payload": _load(r["payload_json"], {}),
            "undo": _load(r["undo_json"], {}), "result": _load(r["result_json"], {}),
            "confirmation_token": r["confirmation_token"], "undoable": bool(r["undoable"]),
            "expires_at": float(r["expires_at"]) if r["expires_at"] is not None else None,
            "created_at": float(r["created_at"]),
            "confirmed_at": float(r["confirmed_at"]) if r["confirmed_at"] is not None else None,
            "completed_at": float(r["completed_at"]) if r["completed_at"] is not None else None,
            "undone_at": float(r["undone_at"]) if r["undone_at"] is not None else None,
        }

    def update_action(self, action_id: str, **changes: Any) -> dict[str, Any]:
        mapping = {
            "status": "status", "summary": "summary", "scope": "scope_json", "payload": "payload_json",
            "undo": "undo_json", "result": "result_json", "undoable": "undoable", "confirmed_at": "confirmed_at",
            "completed_at": "completed_at", "undone_at": "undone_at", "expires_at": "expires_at",
        }
        sets: list[str] = []
        params: list[Any] = []
        for key, column in mapping.items():
            if key not in changes:
                continue
            value = changes[key]
            if key in {"scope", "payload", "undo", "result"}:
                value = _dump(value or {})
            elif key == "undoable":
                value = 1 if value else 0
            sets.append(f"{column}=?")
            params.append(value)
        if sets:
            params.append(action_id)
            self.db.execute(f"UPDATE safety_actions SET {','.join(sets)} WHERE action_id=?", tuple(params))
        return self.action(action_id) or {}

    def recent_actions(self, *, workspace_id: str = "", limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(200, int(limit or 50)))
        if workspace_id:
            rows = self.db.query_all(
                "SELECT action_id FROM safety_actions WHERE workspace_id IN ('',?) ORDER BY created_at DESC LIMIT ?",
                (workspace_id, limit),
            )
        else:
            rows = self.db.query_all("SELECT action_id FROM safety_actions ORDER BY created_at DESC LIMIT ?", (limit,))
        return [self.action(r["action_id"]) for r in rows if self.action(r["action_id"]) is not None]

    def upsert_watch(
        self,
        *,
        watch_key: str,
        workspace_id: str,
        kind: str,
        owner_id: str,
        expected_path: str,
        expected_sha256: str,
        actual_sha256: str,
        status: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        self.db.execute(
            """INSERT INTO safety_file_watch(watch_key,workspace_id,kind,owner_id,expected_path,expected_sha256,actual_sha256,status,detail_json,checked_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(watch_key) DO UPDATE SET expected_path=excluded.expected_path,expected_sha256=excluded.expected_sha256,
                   actual_sha256=excluded.actual_sha256,status=excluded.status,detail_json=excluded.detail_json,checked_at=excluded.checked_at""",
            (watch_key, workspace_id, kind, owner_id, expected_path, expected_sha256, actual_sha256, status, _dump(detail or {}), time.time()),
        )

    def watch_issues(self, workspace_id: str, limit: int = 250) -> list[dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT * FROM safety_file_watch WHERE workspace_id=? AND status<>'READY' ORDER BY checked_at DESC LIMIT ?",
            (workspace_id, max(1, min(1000, int(limit or 250)))),
        )
        return [
            {
                "watch_key": r["watch_key"], "workspace_id": r["workspace_id"], "kind": r["kind"], "owner_id": r["owner_id"],
                "expected_path": r["expected_path"], "expected_sha256": r["expected_sha256"], "actual_sha256": r["actual_sha256"],
                "status": r["status"], "detail": _load(r["detail_json"], {}), "checked_at": float(r["checked_at"]),
            }
            for r in rows
        ]
