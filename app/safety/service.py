from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from .repository import DataSafetyRepository


class DataSafetyError(RuntimeError):
    retryable = False


_SECRET_KEY = re.compile(r"(api[_-]?key|token|secret|password|authorization|credential|cookie|session)", re.I)
_SECRET_TEXT = re.compile(r"(?i)(bearer\s+[A-Za-z0-9._~+\-/=]{8,}|sk-[A-Za-z0-9_-]{8,}|api[_-]?key\s*[:=]\s*\S+)")
ACTIVITY_PREFIXES = {
    "collector": "COLLECTOR",
    "reference": "REFERENCE",
    "story": "STORY",
    "ai": "AI",
    "voice": "VOICE",
    "scene": "SCENE",
    "production": "EXPORT",
    "export": "EXPORT",
    "automation": "AUTOMATION",
    "workspace": "WORKSPACE",
    "storage": "STORAGE",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except Exception:
        return False


class DataSafetyService:
    """Cross-cutting safety façade implementing the Protected User Data policy.

    It never owns Collector/Story/Voice business logic. It protects committed
    user data, records sanitized history, verifies externally mutable files and
    wraps destructive operations with preview/confirmation/recovery metadata.
    """

    ACTION_TTL_SECONDS = 300

    def __init__(self, app) -> None:
        self.app = app
        self.db = app.database
        self.events = app.events
        self.repo = DataSafetyRepository(self.db)
        self._unsubscribe = None
        self._started = False
        self.recovery_root = Path(app.paths.user_data) / "recovery"
        self.vault_root = self.recovery_root / "vault"
        self.crash_root = self.recovery_root / "crash_reports"

    @property
    def workspaces(self): return self.app.services.get("workspace_manager")
    @property
    def library(self): return self.app.services.try_get("reference_library")
    @property
    def voice(self): return self.app.services.get("voice_studio")
    @property
    def production(self): return self.app.services.try_get("production_export")

    # LUNA Voice client không có Reference Library / Production: các thao tác đó bị từ chối rõ ràng.
    def _table_exists(self, table: str) -> bool:
        return bool(self.db.query_one("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)))

    def _require(self, service, label: str):
        if service is None:
            raise DataSafetyError(f"Bản LUNA Voice không có {label}.")
        return service

    def start(self) -> None:
        self.repo.ensure_schema()
        self.recovery_root.mkdir(parents=True, exist_ok=True)
        self.vault_root.mkdir(parents=True, exist_ok=True)
        self.crash_root.mkdir(parents=True, exist_ok=True)
        self._unsubscribe = self.events.subscribe("*", self._capture_event)
        self.repo.prune_activity(keep=3000)
        self._started = True
        if self.app.crash_state.previous_unclean_shutdown:
            self.write_crash_report(
                "UNCLEAN_SHUTDOWN_RECOVERED",
                {
                    "previous_state": getattr(self.app.crash_state, "previous_state", {}),
                    "job_recovery": self._job_recovery_summary(),
                },
            )
            self.record_activity("RECOVERY", "app.recovered_unclean", "WARN", "LUNA phát hiện lần chạy trước chưa shutdown sạch; persistent jobs được phục hồi theo checkpoint.", self._job_recovery_summary())

    def stop(self) -> None:
        if self._unsubscribe:
            try: self._unsubscribe()
            except Exception: pass
        self._unsubscribe = None
        self._started = False

    @staticmethod
    def sanitize(value: Any, *, depth: int = 0) -> Any:
        if depth > 7:
            return "[TRUNCATED]"
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for key, item in list(value.items())[:120]:
                k = str(key)
                if _SECRET_KEY.search(k):
                    out[k] = "[REDACTED]"
                else:
                    out[k] = DataSafetyService.sanitize(item, depth=depth + 1)
            return out
        if isinstance(value, (list, tuple, set)):
            return [DataSafetyService.sanitize(item, depth=depth + 1) for item in list(value)[:120]]
        if isinstance(value, bytes):
            return f"[BYTES:{len(value)}]"
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, str):
            text = _SECRET_TEXT.sub("[REDACTED]", value)
            return text[:6000] + ("…" if len(text) > 6000 else "")
        if value is None or isinstance(value, (bool, int, float)):
            return value
        return str(value)[:1000]

    def _workspace_id(self) -> str:
        try:
            return str((self.workspaces.current_workspace() or {}).get("workspace_id") or "")
        except Exception:
            return ""

    def record_activity(self, category: str, event: str, severity: str, summary: str, detail: dict[str, Any] | None = None) -> int:
        return self.repo.add_activity(
            workspace_id=self._workspace_id(), category=str(category).upper(), event=str(event), severity=str(severity).upper(),
            summary=str(summary)[:500], detail=self.sanitize(detail or {}),
        )

    def _capture_event(self, event) -> None:
        topic = str(getattr(event, "topic", "") or "")
        prefix = topic.split(".", 1)[0].lower()
        category = ACTIVITY_PREFIXES.get(prefix)
        if not category or topic.startswith("safety."):
            return
        payload = getattr(event, "payload", None)
        severity = "ERROR" if any(token in topic for token in ("failed", "error")) else ("WARN" if any(token in topic for token in ("cancel", "missing", "retry")) else "INFO")
        summary = topic.replace(".", " · ")
        try:
            self.repo.add_activity(
                workspace_id=self._workspace_id(), category=category, event=topic, severity=severity,
                summary=summary[:500], detail=self.sanitize(payload if isinstance(payload, dict) else {"value": payload}),
            )
        except Exception:
            pass

    def activity_history(self, *, category: str = "", limit: int = 100) -> list[dict[str, Any]]:
        return self.repo.history(workspace_id=self._workspace_id(), category=category, limit=limit)

    def _job_recovery_summary(self) -> dict[str, Any]:
        try:
            jobs = self.app.services.try_get("job_repository")
            records = jobs.list(limit=100) if jobs else []
            return {
                "queued": sum(1 for j in records if getattr(j.status, "value", str(j.status)) in {"QUEUED", "RETRYING"}),
                "paused": sum(1 for j in records if getattr(j.status, "value", str(j.status)) == "PAUSED"),
                "recent": [
                    {"job_id": j.job_id, "job_type": j.job_type, "status": getattr(j.status, "value", str(j.status)), "progress_current": j.progress_current, "progress_total": j.progress_total}
                    for j in records[:20]
                ],
            }
        except Exception as exc:
            return {"error": str(exc)}

    def write_crash_report(self, reason: str, detail: dict[str, Any] | None = None) -> str:
        self.crash_root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        target = self.crash_root / f"crash_{stamp}_{uuid.uuid4().hex[:8]}.json"
        payload = self.sanitize({
            "schema_version": 1,
            "reason": str(reason),
            "app_version": self.app.identity.version,
            "created_at": time.time(),
            "previous_unclean_shutdown": bool(self.app.crash_state.previous_unclean_shutdown),
            "detail": detail or {},
        })
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, target)
        return str(target)

    def protected_policy(self) -> dict[str, Any]:
        current = self.workspaces.current_workspace()
        protected: list[str] = []
        if current and current.get("path"):
            root = Path(current["path"])
            protected = [str(root / name) for name in ("References", "Projects", "Voice", "Assets", "Exports")]
        return {
            "rule": "Update/Repair/Safe Cleanup/Clean Source must never delete committed user data.",
            "protected_roots": protected,
            "protected_database_domains": ["references", "story_projects", "prompt_library", "voice", "assets", "exports"],
            "cleanable_runtime_roots": [str(self.app.paths.cache), str(self.app.paths.temp), str(self.app.paths.logs)],
        }

    def validate_cleanup_roots(self, roots: Iterable[Path]) -> dict[str, Any]:
        allowed = {Path(self.app.paths.cache).resolve(strict=False), Path(self.app.paths.temp).resolve(strict=False), Path(self.app.paths.logs).resolve(strict=False)}
        requested = [Path(p).resolve(strict=False) for p in roots]
        unsafe = [str(p) for p in requested if p not in allowed]
        if unsafe:
            raise DataSafetyError("Safe Cleanup bị chặn: có đường dẫn ngoài Cache/Temp/Logs.")
        policy = self.protected_policy()
        for p in requested:
            for protected in policy["protected_roots"]:
                pr = Path(protected).resolve(strict=False)
                if _inside(pr, p) or _inside(p, pr):
                    raise DataSafetyError("Safe Cleanup bị chặn vì chạm vùng dữ liệu người dùng được bảo vệ.")
        return {"ok": True, "roots": [str(p) for p in requested], "protected": policy["protected_roots"]}

    def prepare_action(self, action_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = dict(payload or {})
        action_type = str(action_type or "").upper().strip()
        current = self.workspaces.current_workspace() or {}
        workspace_id = str(current.get("workspace_id") or "")
        action_id = f"safe-action-{uuid.uuid4().hex}"
        token = uuid.uuid4().hex
        undoable = False
        target_type = ""
        target_id = ""
        scope: dict[str, Any]
        summary: str

        if action_type == "SAFE_CLEANUP":
            roots = [Path(self.app.paths.cache), Path(self.app.paths.temp), Path(self.app.paths.logs)]
            self.validate_cleanup_roots(roots)
            overview = self.workspaces.storage_overview()
            scope = {"roots": [str(p) for p in roots], "estimated_bytes": int(overview.get("cleanable_bytes") or 0), "protected_roots": self.protected_policy()["protected_roots"]}
            summary = "Chỉ dọn Cache, Temp và Logs có thể tái tạo; không chạm dữ liệu Workspace."
        elif action_type == "DELETE_REFERENCE":
            self._require(self.library, "Reference Library")
            target_type = "reference"; target_id = str(payload.get("reference_id") or "")
            ref = self.db.query_one("SELECT * FROM references_library WHERE workspace_id=? AND reference_id=?", (workspace_id, target_id))
            if not ref:
                raise DataSafetyError("Không tìm thấy Reference cần xóa.")
            delete_files = bool(payload.get("delete_files"))
            scope = {"reference_id": target_id, "title": ref["title"], "delete_files": delete_files, "paths": [ref["normalized_relpath"], ref["raw_relpath"], ref["metadata_relpath"]] if delete_files else []}
            summary = "Xóa Reference và đưa file managed vào Recovery Vault." if delete_files else "Xóa metadata Reference; file nguồn được giữ nguyên."
            undoable = True
        elif action_type == "DELETE_PRODUCTION_ASSET":
            target_type = "production_asset"; target_id = str(payload.get("asset_id") or "")
            asset = self._require(self.production, "Production").repo.asset(target_id)
            if not asset:
                raise DataSafetyError("Không tìm thấy Production Asset cần xóa.")
            if str(asset.get("project_id")) != str(payload.get("project_id") or asset.get("project_id")):
                raise DataSafetyError("Asset không thuộc Story Project được yêu cầu.")
            scope = {"asset_id": target_id, "name": asset.get("name"), "delete_managed_file": bool(payload.get("delete_managed_file")), "path": asset.get("path_value")}
            summary = "Bỏ Asset khỏi registry; file managed sẽ vào Recovery Vault nếu được yêu cầu xóa."
            undoable = True
        else:
            raise DataSafetyError(f"Destructive action chưa được hỗ trợ: {action_type}")

        action = self.repo.create_action({
            "action_id": action_id, "workspace_id": workspace_id, "action_type": action_type, "target_type": target_type,
            "target_id": target_id, "status": "PREPARED", "summary": summary, "scope": scope, "payload": payload,
            "confirmation_token": token, "undoable": undoable, "expires_at": time.time() + self.ACTION_TTL_SECONDS, "created_at": time.time(),
        })
        self.record_activity("SAFETY", "safety.action.prepared", "INFO", summary, {"action_id": action_id, "action_type": action_type, "scope": scope})
        return self._public_action(action)

    @staticmethod
    def _public_action(action: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in action.items() if k != "confirmation_token"}

    def confirmation_token(self, action_id: str) -> str:
        action = self.repo.action(action_id)
        if not action:
            raise DataSafetyError("Safety Action không tồn tại.")
        return action["confirmation_token"]

    def confirm_action(self, action_id: str, confirmation_token: str) -> dict[str, Any]:
        action = self.repo.action(str(action_id))
        if not action:
            raise DataSafetyError("Safety Action không tồn tại.")
        if action["status"] != "PREPARED":
            raise DataSafetyError("Safety Action không còn ở trạng thái chờ xác nhận.")
        if action.get("expires_at") and time.time() > float(action["expires_at"]):
            self.repo.update_action(action_id, status="EXPIRED")
            raise DataSafetyError("Xác nhận đã hết hạn; hãy Preview lại thao tác.")
        if not confirmation_token or confirmation_token != action["confirmation_token"]:
            raise DataSafetyError("Confirmation token không hợp lệ.")
        self.repo.update_action(action_id, status="CONFIRMED", confirmed_at=time.time())
        try:
            if action["action_type"] == "SAFE_CLEANUP":
                result = self.workspaces.safe_cleanup(_safety_confirmed=True)
                undo = {}
            elif action["action_type"] == "DELETE_REFERENCE":
                result, undo = self._delete_reference(action)
            elif action["action_type"] == "DELETE_PRODUCTION_ASSET":
                result, undo = self._delete_production_asset(action)
            else:
                raise DataSafetyError("Action type không có executor.")
            completed = self.repo.update_action(action_id, status="COMPLETED", result=result, undo=undo, completed_at=time.time())
            self.record_activity("SAFETY", "safety.action.completed", "WARN", action["summary"], {"action_id": action_id, "action_type": action["action_type"], "result": result})
            return self._public_action(completed)
        except Exception as exc:
            self.repo.update_action(action_id, status="FAILED", result={"error": str(exc)}, completed_at=time.time())
            self.record_activity("SAFETY", "safety.action.failed", "ERROR", f"Safety Action thất bại: {action['action_type']}", {"action_id": action_id, "error": str(exc)})
            raise

    def _vault_dir(self, action_id: str) -> Path:
        target = self.vault_root / action_id
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _move_to_vault(self, action_id: str, workspace_root: Path, relative_paths: Iterable[str]) -> list[dict[str, str]]:
        moved: list[dict[str, str]] = []
        vault = self._vault_dir(action_id)
        for rel in relative_paths:
            rel = str(rel or "").strip().replace("\\", "/")
            if not rel:
                continue
            src = (workspace_root / rel).resolve(strict=False)
            if not _inside(workspace_root, src):
                raise DataSafetyError("LUNA từ chối đưa file ngoài Workspace vào Recovery Vault.")
            if not src.exists():
                continue
            dst = (vault / rel).resolve(strict=False)
            if not _inside(vault, dst):
                raise DataSafetyError("Recovery Vault path không hợp lệ.")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved.append({"original_relpath": rel, "vault_relpath": dst.relative_to(self.recovery_root).as_posix()})
        return moved

    def _restore_vault_files(self, workspace_root: Path, moved: Iterable[dict[str, str]]) -> None:
        for item in moved:
            original = (workspace_root / str(item.get("original_relpath") or "")).resolve(strict=False)
            vault = (self.recovery_root / str(item.get("vault_relpath") or "")).resolve(strict=False)
            if not _inside(workspace_root, original) or not _inside(self.recovery_root, vault):
                raise DataSafetyError("Recovery path không hợp lệ.")
            if vault.is_file():
                original.parent.mkdir(parents=True, exist_ok=True)
                if original.exists():
                    raise DataSafetyError(f"Không thể Undo vì file đích đã tồn tại: {original.name}")
                shutil.move(str(vault), str(original))

    def _delete_reference(self, action: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        wid = action["workspace_id"]; rid = action["target_id"]
        row = self.db.query_one("SELECT * FROM references_library WHERE workspace_id=? AND reference_id=?", (wid, rid))
        if not row:
            raise DataSafetyError("Reference đã không còn tồn tại.")
        reference_row = dict(row)
        collections = [r["collection_id"] for r in self.db.query_all("SELECT collection_id FROM reference_collection_items WHERE reference_id=?", (rid,))]
        workspace = self.workspaces.current_workspace()
        if not workspace or workspace.get("workspace_id") != wid or not workspace.get("exists"):
            raise DataSafetyError("Workspace hiện tại không sẵn sàng.")
        root = Path(workspace["path"]).resolve()
        moved: list[dict[str, str]] = []
        if bool(action["payload"].get("delete_files")):
            rels = [reference_row.get(k) or "" for k in ("normalized_relpath", "raw_relpath", "metadata_relpath")]
            for rel in rels:
                if rel and not _inside(root / "References", root / rel):
                    raise DataSafetyError("Reference file nằm ngoài vùng References được bảo vệ.")
            moved = self._move_to_vault(action["action_id"], root, rels)
        self.library.repo.delete_metadata(wid, rid)
        self.events.publish("reference.deleted", {"reference_id": rid, "delete_files": bool(action["payload"].get("delete_files")), "recovery_action_id": action["action_id"]})
        return {"deleted": True, "reference_id": rid, "moved_to_vault": len(moved)}, {"reference_row": reference_row, "collections": collections, "moved_files": moved}

    def _delete_production_asset(self, action: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        asset = self.production.repo.asset(action["target_id"])
        if not asset:
            raise DataSafetyError("Production Asset đã không còn tồn tại.")
        workspace = self.workspaces.current_workspace()
        if not workspace or not workspace.get("exists"):
            raise DataSafetyError("Workspace hiện tại không sẵn sàng.")
        root = Path(workspace["path"]).resolve()
        moved: list[dict[str, str]] = []
        if bool(action["payload"].get("delete_managed_file")) and asset.get("storage_kind") == "workspace_relative":
            rel = str(asset.get("path_value") or "")
            candidate = (root / rel).resolve(strict=False)
            if not _inside(root / "Assets", candidate):
                raise DataSafetyError("LUNA từ chối xóa managed asset ngoài vùng Assets.")
            moved = self._move_to_vault(action["action_id"], root, [rel])
        self.production.repo.delete_asset(asset["asset_id"])
        self.events.publish("production.asset.deleted", {"asset_id": asset["asset_id"], "project_id": asset["project_id"], "recovery_action_id": action["action_id"]})
        return {"deleted": True, "asset_id": asset["asset_id"], "moved_to_vault": len(moved)}, {"asset": asset, "moved_files": moved}

    def undo_action(self, action_id: str) -> dict[str, Any]:
        action = self.repo.action(str(action_id))
        if not action or action["status"] != "COMPLETED" or not action.get("undoable"):
            raise DataSafetyError("Safety Action này không thể Undo.")
        workspace = self.workspaces.current_workspace()
        if not workspace or workspace.get("workspace_id") != action["workspace_id"] or not workspace.get("exists"):
            raise DataSafetyError("Hãy mở đúng Workspace trước khi Undo.")
        root = Path(workspace["path"]).resolve()
        undo = action.get("undo") or {}
        if action["action_type"] == "DELETE_REFERENCE":
            self._require(self.library, "Reference Library")
            self._restore_vault_files(root, undo.get("moved_files") or [])
            row = dict(undo.get("reference_row") or {})
            if not row:
                raise DataSafetyError("Không còn metadata để phục hồi Reference.")
            columns = list(row)
            values = [row[c] for c in columns]
            marks = ",".join("?" for _ in columns)
            self.db.execute(f"INSERT OR REPLACE INTO references_library({','.join(columns)}) VALUES({marks})", tuple(values))
            for cid in undo.get("collections") or []:
                self.db.execute("INSERT OR IGNORE INTO reference_collection_items(collection_id,reference_id,added_at) VALUES(?,?,?)", (cid, row["reference_id"], time.time()))
            path = root / str(row.get("normalized_relpath") or "")
            transcript = path.read_text(encoding="utf-8") if path.is_file() else ""
            self.library.repo.sync_fts(row["reference_id"], transcript)
        elif action["action_type"] == "DELETE_PRODUCTION_ASSET":
            self._require(self.production, "Production")
            self._restore_vault_files(root, undo.get("moved_files") or [])
            asset = dict(undo.get("asset") or {})
            if not asset:
                raise DataSafetyError("Không còn metadata để phục hồi Asset.")
            self.production.repo.upsert_asset(
                workspace_id=asset["workspace_id"], project_id=asset["project_id"], kind=asset["kind"], source_type=asset["source_type"],
                source_key=asset.get("source_key", ""), name=asset["name"], storage_kind=asset["storage_kind"], path_value=asset["path_value"],
                mime_type=asset.get("mime_type", ""), bytes_written=int(asset.get("bytes_written") or 0), sha256=asset.get("sha256", ""),
                provenance=asset.get("provenance") or {}, status=asset.get("status") or "READY", asset_id=asset["asset_id"],
            )
        else:
            raise DataSafetyError("Undo executor chưa được hỗ trợ.")
        updated = self.repo.update_action(action_id, status="UNDONE", undone_at=time.time())
        self.record_activity("SAFETY", "safety.action.undone", "INFO", f"Đã Undo {action['action_type']}", {"action_id": action_id})
        return self._public_action(updated)

    def _watch(self, *, key: str, wid: str, kind: str, owner: str, path: Path, expected_hash: str, detail: dict[str, Any]) -> dict[str, Any]:
        status = "MISSING"; actual = ""
        if path.is_file():
            try:
                actual = _sha256(path)
                status = "READY" if not expected_hash or actual == expected_hash else "CHANGED"
            except OSError as exc:
                status = "UNREADABLE"; detail = {**detail, "error": str(exc)}
        self.repo.upsert_watch(watch_key=key, workspace_id=wid, kind=kind, owner_id=owner, expected_path=str(path), expected_sha256=expected_hash, actual_sha256=actual, status=status, detail=detail)
        return {"watch_key": key, "kind": kind, "owner_id": owner, "path": str(path), "expected_sha256": expected_hash, "actual_sha256": actual, "status": status, "detail": detail}

    def scan_external_files(self, *, limit_per_kind: int = 5000) -> dict[str, Any]:
        current = self.workspaces.current_workspace()
        if not current or not current.get("exists"):
            raise DataSafetyError("Workspace chưa sẵn sàng hoặc đã bị di chuyển.")
        wid = str(current["workspace_id"]); root = Path(current["path"]).resolve()
        items: list[dict[str, Any]] = []
        # Transcript source files managed by the Collector/Reference Library (không có trong bản Voice).
        reference_rows = self.db.query_all("SELECT reference_id,title,normalized_relpath,content_hash FROM references_library WHERE workspace_id=? LIMIT ?", (wid, max(1, int(limit_per_kind)))) if self._table_exists("references_library") else []
        for row in reference_rows:
            path = (root / row["normalized_relpath"]).resolve(strict=False)
            items.append(self._watch(key=f"reference:{row['reference_id']}", wid=wid, kind="REFERENCE_TRANSCRIPT", owner=row["reference_id"], path=path, expected_hash=row["content_hash"], detail={"title": row["title"], "managed": True}))
        # Voice Part and Final Voice files.
        part_rows = self.db.query_all("SELECT asset_id,project_id,relative_path,sha256 FROM voice_part_assets ORDER BY created_at DESC LIMIT ?", (max(1, int(limit_per_kind)),)) if self._table_exists("voice_part_assets") else []
        for row in part_rows:
            path = (root / row["relative_path"]).resolve(strict=False)
            items.append(self._watch(key=f"voice_part:{row['asset_id']}", wid=wid, kind="VOICE_PART", owner=row["asset_id"], path=path, expected_hash=row["sha256"], detail={"project_id": row["project_id"], "managed": True}))
        final_rows = self.db.query_all("SELECT final_voice_id,project_id,relative_path,sha256 FROM voice_final_versions ORDER BY created_at DESC LIMIT ?", (max(1, int(limit_per_kind)),)) if self._table_exists("voice_final_versions") else []
        for row in final_rows:
            path = (root / row["relative_path"]).resolve(strict=False)
            items.append(self._watch(key=f"final_voice:{row['final_voice_id']}", wid=wid, kind="FINAL_VOICE", owner=row["final_voice_id"], path=path, expected_hash=row["sha256"], detail={"project_id": row["project_id"], "managed": True}))
        # User/managed Production assets (không có trong bản Voice).
        asset_rows = self.db.query_all("SELECT asset_id,project_id,storage_kind,path_value,sha256,name FROM production_assets WHERE workspace_id=? ORDER BY updated_at DESC LIMIT ?", (wid, max(1, int(limit_per_kind)))) if self._table_exists("production_assets") else []
        for row in asset_rows:
            path = ((root / row["path_value"]) if row["storage_kind"] == "workspace_relative" else Path(row["path_value"]).expanduser()).resolve(strict=False)
            items.append(self._watch(key=f"production_asset:{row['asset_id']}", wid=wid, kind="PRODUCTION_ASSET", owner=row["asset_id"], path=path, expected_hash=row["sha256"], detail={"project_id": row["project_id"], "name": row["name"], "managed": row["storage_kind"] == "workspace_relative"}))
        counts = {status: sum(1 for i in items if i["status"] == status) for status in ("READY", "MISSING", "CHANGED", "UNREADABLE")}
        issues = [i for i in items if i["status"] != "READY"]
        self.record_activity("RECOVERY", "safety.files.scanned", "WARN" if issues else "INFO", f"Đã kiểm tra {len(items)} file; {len(issues)} vấn đề cần chú ý.", {"counts": counts})
        return {"ok": True, "workspace_id": wid, "total": len(items), "counts": counts, "issues": issues[:500]}

    def relink_file(self, kind: str, owner_id: str, new_path: str, *, project_id: str = "") -> dict[str, Any]:
        current = self.workspaces.current_workspace()
        if not current or not current.get("exists"):
            raise DataSafetyError("Workspace chưa sẵn sàng.")
        root = Path(current["path"]).resolve(); wid = str(current["workspace_id"])
        source = Path(str(new_path)).expanduser().resolve()
        if not source.is_file():
            raise DataSafetyError("Không tìm thấy file Relink.")
        digest = _sha256(source)
        kind = str(kind).upper()
        if kind == "REFERENCE_TRANSCRIPT":
            self._require(self.library, "Reference Library")
            row = self.db.query_one("SELECT * FROM references_library WHERE workspace_id=? AND reference_id=?", (wid, owner_id))
            if not row: raise DataSafetyError("Reference không tồn tại.")
            expected = str(row["content_hash"] or "")
            if expected and digest != expected: raise DataSafetyError("File Relink không khớp hash transcript gốc; LUNA từ chối thay nội dung Reference bằng file khác.")
            target = (root / row["normalized_relpath"]).resolve(strict=False)
            if not _inside(root / "References", target): raise DataSafetyError("Reference target nằm ngoài vùng được bảo vệ.")
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(source, target)
            transcript = target.read_text(encoding="utf-8")
            self.library.repo.sync_fts(owner_id, transcript)
        elif kind == "VOICE_PART":
            row = self.db.query_one("SELECT * FROM voice_part_assets WHERE asset_id=?", (owner_id,))
            if not row: raise DataSafetyError("Voice Part Asset không tồn tại.")
            expected = str(row["sha256"] or "")
            if expected and digest != expected: raise DataSafetyError("File Voice Relink không khớp hash phiên bản đã lưu.")
            target = (root / row["relative_path"]).resolve(strict=False)
            if not _inside(root / "Voice", target): raise DataSafetyError("Voice target nằm ngoài vùng được bảo vệ.")
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(source, target)
        elif kind == "FINAL_VOICE":
            row = self.db.query_one("SELECT * FROM voice_final_versions WHERE final_voice_id=?", (owner_id,))
            if not row: raise DataSafetyError("Final Voice không tồn tại.")
            expected = str(row["sha256"] or "")
            if expected and digest != expected: raise DataSafetyError("Final Voice Relink không khớp hash phiên bản đã lưu.")
            target = (root / row["relative_path"]).resolve(strict=False)
            if not _inside(root / "Voice", target): raise DataSafetyError("Final Voice target nằm ngoài vùng được bảo vệ.")
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(source, target)
        elif kind == "PRODUCTION_ASSET":
            asset = self._require(self.production, "Production").repo.asset(owner_id)
            if not asset: raise DataSafetyError("Production Asset không tồn tại.")
            expected = str(asset.get("sha256") or "")
            if expected and digest != expected: raise DataSafetyError("Asset Relink không khớp hash file đã đăng ký; dùng thao tác Replace Asset nếu bạn chủ ý đổi nội dung.")
            self.production.relink_asset(project_id or asset["project_id"], owner_id, str(source), copy_into_workspace=asset.get("storage_kind") == "workspace_relative")
        else:
            raise DataSafetyError("Loại file Relink chưa được hỗ trợ.")
        self.record_activity("RECOVERY", "safety.file.relinked", "INFO", f"Đã Relink {kind} an toàn.", {"kind": kind, "owner_id": owner_id, "source": str(source)})
        return {"ok": True, "kind": kind, "owner_id": owner_id, "sha256": digest}

    def snapshot(self, *, include_scan: bool = False) -> dict[str, Any]:
        current = self.workspaces.current_workspace() or {}
        scan = None
        if include_scan and current.get("exists"):
            scan = self.scan_external_files()
        recovery_status = getattr(self.db, "recovery_status", {}) or {}
        settings_recovery = {
            "recovered": bool(getattr(self.app.settings, "recovered_from_corruption", False)),
            "source": getattr(self.app.settings, "recovery_source", "none"),
            "corrupt_backup": getattr(self.app.settings, "corrupt_backup_path", ""),
        }
        return {
            "ok": True,
            "ready": self._started,
            "policy": self.protected_policy(),
            "database": {"integrity": self.db.integrity_ok(), "recovery": self.sanitize(recovery_status)},
            "settings": settings_recovery,
            "previous_unclean_shutdown": bool(self.app.crash_state.previous_unclean_shutdown),
            "file_scan": scan,
            "history": self.activity_history(limit=40),
            "actions": [self._public_action(a) for a in self.repo.recent_actions(workspace_id=str(current.get("workspace_id") or ""), limit=30)],
        }

    def health_snapshot(self) -> dict[str, Any]:
        try:
            row = self.db.query_one("SELECT COUNT(*) AS n FROM safety_activity")
            return {"ready": self._started, "history_entries": int(row["n"] if row else 0), "previous_unclean_shutdown": bool(self.app.crash_state.previous_unclean_shutdown)}
        except Exception as exc:
            return {"ready": False, "error": str(exc)}
