from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import RLock
from typing import Any

from app.core.repositories import KeyValueRepository


REGISTRY_KEY = "workspace.registry.v1"
RECENTS_KEY = "workspace.recent_projects.v1"
WORKSPACE_SCHEMA_VERSION = 1
WORKSPACE_DIRS = ("References", "Projects", "Voice", "Assets", "Exports")
MAX_RECENT_PROJECTS = 12
MAX_STORAGE_SCAN_ENTRIES = 250_000


class WorkspaceError(RuntimeError):
    pass


class WorkspaceMissingError(WorkspaceError):
    pass


@dataclass
class WorkspaceRecord:
    workspace_id: str
    name: str
    path: str
    created_at: float
    last_opened_at: float

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkspaceRecord":
        return cls(
            workspace_id=str(data.get("workspace_id") or ""),
            name=str(data.get("name") or "Workspace"),
            path=str(data.get("path") or ""),
            created_at=float(data.get("created_at") or time.time()),
            last_opened_at=float(data.get("last_opened_at") or 0.0),
        )

    def payload(self) -> dict[str, Any]:
        root = Path(self.path)
        return {
            **asdict(self),
            "exists": root.is_dir(),
            "status": "ready" if root.is_dir() else "missing",
        }


class WorkspaceService:
    """Persistent workspace boundary for current and future business modules.

    A workspace contains user-owned production data. Program/runtime data remains
    under AppPaths.user_data. Workspace deletion is intentionally not provided by
    this service; destructive project/reference removal belongs to later modules.
    """

    def __init__(self, app_paths, database, settings, events) -> None:
        self.app_paths = app_paths
        self.db = database
        self.settings = settings
        self.events = events
        self.repo = KeyValueRepository(database)
        self._lock = RLock()
        self._started = False
        self._security_service = None

    def start(self) -> None:
        with self._lock:
            # DB and Settings are opened by Core before runtime modules start.
            self._load_registry()
            self._started = True

    def stop(self) -> None:
        with self._lock:
            self._started = False

    @staticmethod
    def _clean_name(value: Any) -> str:
        name = " ".join(str(value or "").strip().split())
        if not name:
            raise WorkspaceError("Tên Workspace không được để trống.")
        if len(name) > 80:
            raise WorkspaceError("Tên Workspace tối đa 80 ký tự.")
        if any(ch in name for ch in "<>:\"/\\|?*"):
            raise WorkspaceError("Tên Workspace chứa ký tự không hợp lệ.")
        return name

    @staticmethod
    def _normalized_path(value: Any) -> Path:
        raw = str(value or "").strip()
        if not raw:
            raise WorkspaceError("Chưa chọn vị trí Workspace.")
        path = Path(raw).expanduser()
        try:
            return path.resolve(strict=False)
        except OSError as exc:
            raise WorkspaceError(f"Không thể đọc đường dẫn Workspace: {exc}") from exc

    def _load_registry(self) -> list[WorkspaceRecord]:
        raw = self.repo.get(REGISTRY_KEY, [])
        if not isinstance(raw, list):
            raw = []
        records: list[WorkspaceRecord] = []
        seen_ids: set[str] = set()
        seen_paths: set[str] = set()
        changed = False
        for item in raw:
            if not isinstance(item, dict):
                changed = True
                continue
            record = WorkspaceRecord.from_dict(item)
            if not record.workspace_id or not record.path:
                changed = True
                continue
            path_key = os.path.normcase(str(Path(record.path).resolve(strict=False)))
            if record.workspace_id in seen_ids or path_key in seen_paths:
                changed = True
                continue
            seen_ids.add(record.workspace_id)
            seen_paths.add(path_key)
            records.append(record)
        if changed:
            self._save_registry(records)
        return records

    def _save_registry(self, records: list[WorkspaceRecord]) -> None:
        self.repo.set(REGISTRY_KEY, [asdict(record) for record in records])

    def _manifest_path(self, root: Path) -> Path:
        return root / ".luna_workspace.json"

    def _write_manifest(self, root: Path, record: WorkspaceRecord) -> None:
        manifest = {
            "schema_version": WORKSPACE_SCHEMA_VERSION,
            "workspace_id": record.workspace_id,
            "name": record.name,
            "product": "LUNA Voice Studio",
        }
        target = self._manifest_path(root)
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, target)

    def _ensure_workspace_structure(self, root: Path, record: WorkspaceRecord) -> None:
        root.mkdir(parents=True, exist_ok=True)
        if not root.is_dir():
            raise WorkspaceError("Vị trí đã chọn không phải thư mục.")
        for dirname in WORKSPACE_DIRS:
            (root / dirname).mkdir(parents=True, exist_ok=True)
        self._write_manifest(root, record)

    def list_workspaces(self) -> list[dict[str, Any]]:
        with self._lock:
            records = self._load_registry()
            return [r.payload() for r in sorted(records, key=lambda x: x.last_opened_at, reverse=True)]

    def first_run_required(self) -> bool:
        return len(self._load_registry()) == 0

    def create_workspace(self, name: Any, path: Any = None) -> dict[str, Any]:
        with self._lock:
            clean_name = self._clean_name(name)
            root = self._normalized_path(path or self.app_paths.default_workspace)
            root = self._validate_workspace_root(root)
            path_key = os.path.normcase(str(root))
            records = self._load_registry()
            for record in records:
                if os.path.normcase(str(Path(record.path).resolve(strict=False))) == path_key:
                    raise WorkspaceError("Thư mục này đã được đăng ký thành Workspace.")
            now = time.time()
            record = WorkspaceRecord(uuid.uuid4().hex, clean_name, str(root), now, now)
            try:
                self._ensure_workspace_structure(root, record)
            except OSError as exc:
                raise WorkspaceError(f"Không thể tạo Workspace tại vị trí đã chọn: {exc}") from exc
            records.append(record)
            self._save_registry(records)
            self.settings.set("workspace.current_id", record.workspace_id, persist=False)
            self.settings.set("general.first_run_completed", True, persist=False)
            self.settings.set("workspace.last_view", "collect", persist=False)
            self.settings.save()
            self.events.publish("workspace.created", record.payload())
            self.events.publish("workspace.changed", record.payload())
            return record.payload()

    def _find(self, workspace_id: str) -> tuple[list[WorkspaceRecord], WorkspaceRecord]:
        records = self._load_registry()
        for record in records:
            if record.workspace_id == workspace_id:
                return records, record
        raise WorkspaceError("Không tìm thấy Workspace.")

    def current_workspace(self) -> dict[str, Any] | None:
        with self._lock:
            records = self._load_registry()
            if not records:
                return None
            current_id = str(self.settings.get("workspace.current_id", "") or "")
            record = next((r for r in records if r.workspace_id == current_id), None)
            if record is None:
                existing = [r for r in records if Path(r.path).is_dir()]
                record = max(existing or records, key=lambda r: r.last_opened_at)
                self.settings.set("workspace.current_id", record.workspace_id)
            return record.payload()

    def switch_workspace(self, workspace_id: Any) -> dict[str, Any]:
        with self._lock:
            records, record = self._find(str(workspace_id or ""))
            root = Path(record.path)
            if not root.is_dir():
                raise WorkspaceMissingError("Workspace không còn ở vị trí đã lưu. Hãy Relink Workspace.")
            record.last_opened_at = time.time()
            self._write_manifest(root, record)
            self._save_registry(records)
            self.settings.set("workspace.current_id", record.workspace_id)
            self.events.publish("workspace.changed", record.payload())
            return record.payload()

    def rename_workspace(self, workspace_id: Any, new_name: Any) -> dict[str, Any]:
        with self._lock:
            records, record = self._find(str(workspace_id or ""))
            record.name = self._clean_name(new_name)
            if Path(record.path).is_dir():
                self._write_manifest(Path(record.path), record)
            self._save_registry(records)
            self.events.publish("workspace.renamed", record.payload())
            return record.payload()

    def relink_workspace(self, workspace_id: Any, new_path: Any) -> dict[str, Any]:
        with self._lock:
            records, record = self._find(str(workspace_id or ""))
            root = self._validate_workspace_root(self._normalized_path(new_path))
            if not root.is_dir():
                raise WorkspaceError("Thư mục Relink không tồn tại.")
            root_key = os.path.normcase(str(root))
            for other in records:
                if other.workspace_id == record.workspace_id:
                    continue
                if os.path.normcase(str(Path(other.path).resolve(strict=False))) == root_key:
                    raise WorkspaceError("Thư mục này đang thuộc một Workspace khác.")
            manifest_path = self._manifest_path(root)
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    manifest_id = str(manifest.get("workspace_id") or "")
                    if manifest_id and manifest_id != record.workspace_id:
                        raise WorkspaceError("Thư mục đã chọn thuộc Workspace khác; LUNA không tự ghi đè định danh.")
                except json.JSONDecodeError as exc:
                    raise WorkspaceError("Manifest Workspace tại vị trí mới bị lỗi; hãy chọn đúng thư mục đã di chuyển.") from exc
            record.path = str(root)
            record.last_opened_at = time.time()
            self._ensure_workspace_structure(root, record)
            self._save_registry(records)
            self.settings.set("workspace.current_id", record.workspace_id)
            self.events.publish("workspace.relinked", record.payload())
            self.events.publish("workspace.changed", record.payload())
            return record.payload()

    def workspace_paths(self, workspace_id: str | None = None) -> dict[str, str] | None:
        with self._lock:
            if workspace_id:
                _, record = self._find(workspace_id)
                payload = record.payload()
            else:
                payload = self.current_workspace()
            if payload is None:
                return None
            root = Path(payload["path"])
            return {
                "root": str(root),
                "references": str(root / "References"),
                "projects": str(root / "Projects"),
                "voice": str(root / "Voice"),
                "assets": str(root / "Assets"),
                "exports": str(root / "Exports"),
            }

    def save_last_view(self, view: Any) -> str:
        value = str(view or "collect").strip()[:80] or "collect"
        allowed = {"translation", "voice", "voice-store"}
        if value not in allowed:
            value = "translation"
        self.settings.set("workspace.last_view", value)
        return value

    def last_view(self) -> str:
        return self.save_last_view(self.settings.get("workspace.last_view", "collect"))

    def recent_projects(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        current = self.current_workspace() if workspace_id is None else None
        wid = workspace_id or (current or {}).get("workspace_id")
        if not wid:
            return []
        raw = self.repo.get(RECENTS_KEY, {})
        if not isinstance(raw, dict):
            return []
        items = raw.get(wid, [])
        result = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            path = str(item.get("path") or "")
            result.append({**item, "exists": bool(path and Path(path).exists())})
        return result[:MAX_RECENT_PROJECTS]

    def record_recent_project(self, project_id: str, name: str, path: str, *, workspace_id: str | None = None) -> None:
        current = self.current_workspace() if workspace_id is None else None
        wid = workspace_id or (current or {}).get("workspace_id")
        if not wid:
            return
        raw = self.repo.get(RECENTS_KEY, {})
        if not isinstance(raw, dict):
            raw = {}
        items = raw.get(wid, [])
        if not isinstance(items, list):
            items = []
        project_id = str(project_id)
        items = [item for item in items if str(item.get("project_id")) != project_id]
        items.insert(0, {"project_id": project_id, "name": str(name), "path": str(path), "opened_at": time.time()})
        raw[wid] = items[:MAX_RECENT_PROJECTS]
        self.repo.set(RECENTS_KEY, raw)

    def forget_recent_project(self, project_id: str, *, workspace_id: str | None = None) -> None:
        """Remove one deleted project from the recent-project shortcut list."""
        current = self.current_workspace() if workspace_id is None else None
        wid = workspace_id or (current or {}).get("workspace_id")
        if not wid:
            return
        raw = self.repo.get(RECENTS_KEY, {})
        if not isinstance(raw, dict):
            return
        items = raw.get(wid, [])
        if not isinstance(items, list):
            return
        project_id = str(project_id or "")
        filtered = [item for item in items if str((item or {}).get("project_id") or "") != project_id]
        if len(filtered) != len(items):
            raw[wid] = filtered[:MAX_RECENT_PROJECTS]
            self.repo.set(RECENTS_KEY, raw)

    @staticmethod
    def _size_of(root: Path, *, budget: list[int]) -> tuple[int, bool]:
        if not root.exists():
            return 0, False
        if root.is_symlink():
            try:
                return root.lstat().st_size, False
            except OSError:
                return 0, False
        total = 0
        stack = [root]
        truncated = False
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
                        budget[0] -= 1
                        if budget[0] < 0:
                            return total, True
                        try:
                            if entry.is_symlink():
                                total += entry.stat(follow_symlinks=False).st_size
                            elif entry.is_dir(follow_symlinks=False):
                                stack.append(Path(entry.path))
                            elif entry.is_file(follow_symlinks=False):
                                total += entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            continue
            except OSError:
                continue
        return total, truncated

    def storage_overview(self) -> dict[str, Any]:
        budget = [MAX_STORAGE_SCAN_ENTRIES]
        current = self.current_workspace()
        categories: dict[str, dict[str, Any]] = {}
        truncated = False
        if current and current.get("exists"):
            root = Path(current["path"])
            for key, folder in (
                ("references", "References"), ("projects", "Projects"), ("voice", "Voice"),
                ("assets", "Assets"), ("exports", "Exports"),
            ):
                size, hit = self._size_of(root / folder, budget=budget)
                truncated = truncated or hit
                categories[key] = {"bytes": size, "path": str(root / folder)}
        for key, path in (("cache", self.app_paths.cache), ("temp", self.app_paths.temp), ("logs", self.app_paths.logs)):
            size, hit = self._size_of(Path(path), budget=budget)
            truncated = truncated or hit
            categories[key] = {"bytes": size, "path": str(path), "cleanable": True}
        total = sum(int(item.get("bytes", 0)) for item in categories.values())
        cleanable = sum(int(categories.get(key, {}).get("bytes", 0)) for key in ("cache", "temp", "logs"))
        return {"ok": True, "categories": categories, "total_bytes": total, "cleanable_bytes": cleanable, "truncated": truncated}

    @staticmethod
    def _safe_clear_root(root: Path) -> tuple[int, int, list[str]]:
        root.mkdir(parents=True, exist_ok=True)
        removed_bytes = 0
        removed_items = 0
        failed: list[str] = []
        try:
            children = list(root.iterdir())
        except OSError as exc:
            return 0, 0, [str(exc)]
        for child in children:
            try:
                is_junction = bool(getattr(child, "is_junction", lambda: False)())
                if child.is_symlink() or is_junction or child.is_file():
                    try:
                        removed_bytes += child.lstat().st_size
                    except OSError:
                        pass
                    if child.is_dir() and is_junction:
                        child.rmdir()
                    else:
                        child.unlink(missing_ok=True)
                elif child.is_dir():
                    for dirpath, _, filenames in os.walk(child, followlinks=False):
                        for filename in filenames:
                            try:
                                removed_bytes += (Path(dirpath) / filename).lstat().st_size
                            except OSError:
                                pass
                    shutil.rmtree(child)
                removed_items += 1
            except OSError as exc:
                failed.append(f"{child.name}: {exc}")
        return removed_bytes, removed_items, failed

    def safe_cleanup(self, *, _safety_confirmed: bool = False) -> dict[str, Any]:
        """Clean only reproducible runtime data; never touch workspace/user projects.

        UI destructive flows are wrapped by DataSafetyService preview/confirm. The
        optional flag is intentionally private so existing internal smoke tests and
        maintenance callers stay compatible while the safety layer can assert the
        exact cleanable roots before deletion.
        """
        removed_bytes = 0
        removed_items = 0
        failed: list[str] = []
        roots = (Path(self.app_paths.cache), Path(self.app_paths.temp), Path(self.app_paths.logs))
        allowed = {Path(self.app_paths.cache).resolve(), Path(self.app_paths.temp).resolve(), Path(self.app_paths.logs).resolve()}
        for root in roots:
            resolved = root.resolve(strict=False)
            if resolved not in allowed:
                raise WorkspaceError("Safe Cleanup bị chặn vì đường dẫn không nằm trong vùng runtime an toàn.")
        # If the cross-cutting safety service is active, ask it to verify that the
        # runtime roots cannot overlap the protected Workspace roots.
        try:
            safety = getattr(self, "_safety_service", None)
            if safety is not None:
                safety.validate_cleanup_roots(roots)
        except Exception as exc:
            raise WorkspaceError(str(exc)) from exc
        for root in roots:
            size, count, errors = self._safe_clear_root(root)
            removed_bytes += size
            removed_items += count
            failed.extend(errors)
        self.events.publish("storage.safe_cleanup", {"removed_bytes": removed_bytes, "removed_items": removed_items, "failed": len(failed), "safety_confirmed": bool(_safety_confirmed)})
        return {"ok": True, "removed_bytes": removed_bytes, "removed_items": removed_items, "failed": failed}

    def attach_safety_service(self, service) -> None:
        self._safety_service = service

    def attach_security_service(self, service) -> None:
        self._security_service = service

    def _validate_workspace_root(self, root: Path) -> Path:
        security = getattr(self, "_security_service", None)
        if security is not None:
            try:
                return security.validate_workspace_root(root)
            except Exception as exc:
                raise WorkspaceError(str(exc)) from exc
        # Defensive fallback used only before SecurityService is attached.
        candidate = Path(root).resolve(strict=False)
        program = Path(self.app_paths.program_root).resolve(strict=False)
        try:
            candidate.relative_to(program)
            raise WorkspaceError("Workspace không được đặt bên trong PROGRAM FILES.")
        except ValueError:
            pass
        return candidate

    def snapshot(self) -> dict[str, Any]:
        current = self.current_workspace()
        return {
            "first_run": self.first_run_required(),
            "current": current,
            "workspaces": self.list_workspaces(),
            "paths": self.workspace_paths((current or {}).get("workspace_id")) if current else None,
            "recent_projects": self.recent_projects((current or {}).get("workspace_id")) if current else [],
            "last_view": self.last_view(),
        }
