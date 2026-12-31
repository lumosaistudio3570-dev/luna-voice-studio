from __future__ import annotations

import json
import os
import re
import shutil
import time
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any

from app.security.policy import SecurityBoundaryError, safe_resolve_under

from .repository import SECTIONS, StoryProjectRepository


class StoryProjectError(RuntimeError):
    pass


DEFAULT_CONFIGURATION: dict[str, Any] = {
    "part_count": 21,
    "total_words": 6300,
    "total_minutes": 42.0,
    "words_per_minute": 150,
    "language": "American English",
    "style": "Cinematic",
    "tone": "Emotional",
    "cinematic_intensity": 70,
    "emotion": 70,
    "tension": 65,
    "normal_part_words": 300,
    "climax_part_words": 500,
    "ending_part_words": 350,
    "custom_instructions": "",
}

STAGES = (
    "sources", "configuration", "analysis", "character_bible", "setting_bible", "outline", "parts",
    "story_memory", "validation", "final_story", "voice", "scenes", "production", "export_history",
)


class StoryProjectService:
    """Public boundary for Story Project state only.

    This task intentionally does not implement Prompt Studio or AI writing. It creates
    the durable project domain those later modules will consume through this service.
    Reference files are never modified by this service.
    """

    def __init__(self, app) -> None:
        self.app = app
        self.db = app.database
        self.events = app.events
        self.repo = StoryProjectRepository(self.db)
        self._lock = RLock()

    @property
    def workspaces(self):
        return self.app.services.get("workspace_manager")

    @property
    def library(self):
        # LUNA Voice client không có Reference Library; dự án chỉ là dự án Voice.
        return self.app.services.try_get("reference_library")

    def _has_reference_table(self) -> bool:
        return bool(self.db.query_one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='references_library'"))

    def start(self) -> None:
        self.repo.ensure_schema()
        current = self.workspaces.current_workspace()
        if current and current.get("exists"):
            self.reconcile_reference_story_counts(current["workspace_id"])

    def stop(self) -> None:
        return None

    def _current(self) -> dict[str, Any]:
        current = self.workspaces.current_workspace()
        if not current:
            raise StoryProjectError("Hãy tạo Workspace trước khi tạo Story Project.")
        if not current.get("exists"):
            raise StoryProjectError("Workspace hiện tại đang MISSING; hãy Relink trước.")
        return current

    @staticmethod
    def _clean_name(value: Any, fallback: str = "Story Project") -> str:
        name = " ".join(str(value or "").strip().split()) or fallback
        name = re.sub(r"[<>:\"/\\|?*]", " ", name)
        name = " ".join(name.split()).strip(" .")[:120]
        return name or fallback

    @staticmethod
    def _inside(root: Path, candidate: Path) -> bool:
        try:
            candidate.resolve().relative_to(root.resolve())
            return True
        except Exception:
            return False

    @staticmethod
    def _bounded_number(value: Any, low: float, high: float, fallback: float, integer: bool = False):
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = fallback
        number = max(low, min(high, number))
        return int(round(number)) if integer else round(number, 2)

    def normalize_configuration(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        source = {**DEFAULT_CONFIGURATION, **(payload or {})}
        config = {
            "part_count": self._bounded_number(source.get("part_count"), 1, 200, DEFAULT_CONFIGURATION["part_count"], True),
            "total_words": self._bounded_number(source.get("total_words"), 100, 500000, DEFAULT_CONFIGURATION["total_words"], True),
            "total_minutes": self._bounded_number(source.get("total_minutes"), 1, 5000, DEFAULT_CONFIGURATION["total_minutes"]),
            "words_per_minute": self._bounded_number(source.get("words_per_minute"), 60, 300, DEFAULT_CONFIGURATION["words_per_minute"], True),
            "language": str(source.get("language") or DEFAULT_CONFIGURATION["language"]).strip()[:80],
            "style": str(source.get("style") or DEFAULT_CONFIGURATION["style"]).strip()[:80],
            "tone": str(source.get("tone") or DEFAULT_CONFIGURATION["tone"]).strip()[:80],
            "cinematic_intensity": self._bounded_number(source.get("cinematic_intensity"), 0, 100, 70, True),
            "emotion": self._bounded_number(source.get("emotion"), 0, 100, 70, True),
            "tension": self._bounded_number(source.get("tension"), 0, 100, 65, True),
            "normal_part_words": self._bounded_number(source.get("normal_part_words"), 50, 10000, 300, True),
            "climax_part_words": self._bounded_number(source.get("climax_part_words"), 50, 20000, 500, True),
            "ending_part_words": self._bounded_number(source.get("ending_part_words"), 50, 20000, 350, True),
            "custom_instructions": str(source.get("custom_instructions") or "")[:50000],
        }
        return config

    def _reference_snapshots(self, reference_ids: list[str]) -> list[dict[str, Any]]:
        ids = list(dict.fromkeys(str(item) for item in reference_ids if item))
        if ids and self.library is None:
            raise StoryProjectError("Bản LUNA Voice không hỗ trợ tạo dự án từ Reference.")
        if not ids:
            raise StoryProjectError("Hãy chọn ít nhất một Reference để tạo Story.")
        if len(ids) > 50:
            raise StoryProjectError("Một Story Project hỗ trợ tối đa 50 Reference nguồn.")
        snapshots: list[dict[str, Any]] = []
        for reference_id in ids:
            try:
                reference = self.library.detail(reference_id, offset=0, limit=1000)
            except Exception as exc:
                raise StoryProjectError(f"Không thể dùng Reference {reference_id}: {exc}") from exc
            snapshots.append({
                "reference_id": reference["reference_id"],
                "video_id": reference.get("video_id", ""),
                "canonical_url": reference.get("canonical_url", ""),
                "source_url": reference.get("source_url", ""),
                "source_type": reference.get("source_type", "video"),
                "title": reference.get("title", "Untitled Reference"),
                "channel": reference.get("channel", ""),
                "thumbnail": reference.get("thumbnail", ""),
                "duration": reference.get("duration"),
                "language": reference.get("language", ""),
                "word_count": int(reference.get("word_count") or 0),
                "content_hash": reference.get("content_hash", ""),
                "normalized_relpath": reference.get("normalized_relpath", ""),
                "collected_at": reference.get("collected_at"),
                "read_only": True,
            })
        return snapshots

    def _project_root(self, current: dict[str, Any], project_id: str) -> Path:
        projects_root = Path(current["path"]) / "Projects"
        try:
            return safe_resolve_under(projects_root, str(project_id))
        except SecurityBoundaryError as exc:
            raise StoryProjectError("Story Project ID tạo đường dẫn không an toàn.") from exc

    def _manifest_payload(self, project: dict[str, Any], sources: list[dict[str, Any]], documents: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "product": "LUNA Story Studio",
            "project_id": project["project_id"],
            "workspace_id": project["workspace_id"],
            "name": project["name"],
            "status": project["status"],
            "current_stage": project["current_stage"],
            "configuration": project["configuration"],
            "source_references": [
                {k: v for k, v in source.items() if k not in {"transcript"}}
                for source in sources
            ],
            "section_states": {key: value.get("state", "NOT_STARTED") for key, value in documents.items()},
            "updated_at": project["updated_at"],
        }

    def _write_manifest(self, project: dict[str, Any], sources: list[dict[str, Any]], documents: dict[str, Any]) -> None:
        current = self._current()
        root = self._project_root(current, project["project_id"])
        root.mkdir(parents=True, exist_ok=True)
        for folder in ("parts", "versions", "voice", "scenes", "assets", "exports"):
            (root / folder).mkdir(parents=True, exist_ok=True)
        target = root / "project.json"
        temp = root / ".project.json.tmp"
        temp.write_text(json.dumps(self._manifest_payload(project, sources, documents), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, target)

    def _snapshot_for_version(self, project_id: str) -> dict[str, Any]:
        current = self._current()
        project = self.repo.get_project(current["workspace_id"], project_id)
        if not project:
            raise StoryProjectError("Không tìm thấy Story Project.")
        return {"project": deepcopy(project), "sources": self.repo.sources(project_id), "documents": self.repo.documents(project_id)}

    def _decorate(self, project: dict[str, Any], *, include_versions: bool = True) -> dict[str, Any]:
        sources = self.repo.sources(project["project_id"])
        documents = self.repo.documents(project["project_id"])
        payload = {**project, "sources": sources, "documents": documents}
        payload["versions"] = self.repo.versions(project["project_id"]) if include_versions else []
        completed = sum(1 for section in documents.values() if section.get("state") in {"COMPLETED", "APPROVED", "READY"})
        payload["progress"] = {"completed_sections": completed, "total_sections": len(SECTIONS), "percent": round((completed / len(SECTIONS)) * 100) if SECTIONS else 0}
        return payload

    def create_project(self, reference_ids: list[str], payload: dict[str, Any] | None = None, *, voice_only: bool = False) -> dict[str, Any]:
        with self._lock:
            current = self._current()
            payload = payload or {}
            sources = [] if voice_only and not reference_ids else self._reference_snapshots(reference_ids)
            fallback = "Dự án audio" if voice_only else (sources[0].get("title") if len(sources) == 1 else f"Story từ {len(sources)} References")
            name = self._clean_name(payload.get("name"), fallback=fallback or "Story Project")
            config = self.normalize_configuration(payload.get("configuration") or payload)
            project_id = f"story-pending-{int(time.time())}"
            # The repository owns the real project id; relpath is corrected immediately after create.
            project_id = self.repo.create_project(
                workspace_id=current["workspace_id"], name=name, configuration=config,
                project_relpath="Projects/__pending__", sources=sources,
            )
            relpath = f"Projects/{project_id}"
            self.db.execute("UPDATE story_projects SET project_relpath=? WHERE project_id=?", (relpath, project_id))
            project = self.repo.get_project(current["workspace_id"], project_id)
            assert project is not None
            self.repo.save_version(project_id, label="Khởi tạo Story Project", reason="created", snapshot=self._snapshot_for_version(project_id))
            project = self.repo.update_project(current["workspace_id"], project_id, touch_opened=True) or project
            decorated = self._decorate(project)
            self._write_manifest(project, decorated["sources"], decorated["documents"])
            self.workspaces.record_recent_project(project_id, name, str(self._project_root(current, project_id)), workspace_id=current["workspace_id"])
            self.app.settings.set("story.current_project_id", project_id)
            self.reconcile_reference_story_counts(current["workspace_id"], [source["reference_id"] for source in sources])
            self.events.publish("story.project.created", {"workspace_id": current["workspace_id"], "project_id": project_id, "reference_ids": [s["reference_id"] for s in sources]})
            return decorated

    def list_projects(self) -> dict[str, Any]:
        current = self._current()
        projects = self.repo.list_projects(current["workspace_id"])
        current_id = str(self.app.settings.get("story.current_project_id", "") or "")
        if not any(project["project_id"] == current_id for project in projects):
            current_id = projects[0]["project_id"] if projects else ""
            if current_id:
                self.app.settings.set("story.current_project_id", current_id)
        return {"workspace_id": current["workspace_id"], "projects": projects, "current_project_id": current_id}

    def detail(self, project_id: str | None = None) -> dict[str, Any]:
        current = self._current()
        if not project_id:
            project_id = str(self.app.settings.get("story.current_project_id", "") or "")
        project = self.repo.get_project(current["workspace_id"], str(project_id or ""))
        if not project:
            raise StoryProjectError("Không tìm thấy Story Project.")
        project = self.repo.update_project(current["workspace_id"], project["project_id"], touch_opened=True) or project
        self.app.settings.set("story.current_project_id", project["project_id"])
        self.workspaces.record_recent_project(project["project_id"], project["name"], str(self._project_root(current, project["project_id"])), workspace_id=current["workspace_id"])
        return self._decorate(project)

    def update(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = self._current()
            project = self.repo.get_project(current["workspace_id"], project_id)
            if not project:
                raise StoryProjectError("Không tìm thấy Story Project.")
            name = self._clean_name(payload.get("name"), fallback=project["name"]) if "name" in payload else None
            configuration = self.normalize_configuration(payload.get("configuration")) if "configuration" in payload else None
            stage = str(payload.get("current_stage") or project["current_stage"]) if "current_stage" in payload else None
            if stage is not None and stage not in STAGES:
                raise StoryProjectError("Story stage không hợp lệ.")
            status = str(payload.get("status") or project["status"])[:40] if "status" in payload else None
            updated = self.repo.update_project(current["workspace_id"], project_id, name=name, configuration=configuration, current_stage=stage, status=status, touch_opened=True)
            if not updated:
                raise StoryProjectError("Không cập nhật được Story Project.")
            decorated = self._decorate(updated)
            self._write_manifest(updated, decorated["sources"], decorated["documents"])
            self.workspaces.record_recent_project(project_id, updated["name"], str(self._project_root(current, project_id)), workspace_id=current["workspace_id"])
            self.events.publish("story.project.updated", {"project_id": project_id, "workspace_id": current["workspace_id"]})
            return decorated

    def save_document(self, project_id: str, section_key: str, data: Any, *, state: str | None = None) -> dict[str, Any]:
        if section_key not in SECTIONS:
            raise StoryProjectError("Story section không hợp lệ.")
        current = self._current()
        project = self.repo.get_project(current["workspace_id"], project_id)
        if not project:
            raise StoryProjectError("Không tìm thấy Story Project.")
        doc = self.repo.update_document(project_id, section_key, data, state=state)
        updated = self.repo.update_project(current["workspace_id"], project_id, current_stage=section_key) or project
        decorated = self._decorate(updated)
        self._write_manifest(updated, decorated["sources"], decorated["documents"])
        return doc

    def create_version(self, project_id: str, label: str | None = None, *, reason: str = "manual") -> dict[str, Any]:
        current = self._current()
        project = self.repo.get_project(current["workspace_id"], project_id)
        if not project:
            raise StoryProjectError("Không tìm thấy Story Project.")
        revision = self.repo.next_revision(project_id)
        clean_label = self._clean_name(label, fallback=f"Version {revision}")
        version = self.repo.save_version(project_id, label=clean_label, reason=reason, snapshot=self._snapshot_for_version(project_id))
        version_dir = self._project_root(current, project_id) / "versions"
        version_dir.mkdir(parents=True, exist_ok=True)
        snapshot = self.repo.version_snapshot(project_id, version["version_id"])
        if snapshot:
            (version_dir / f"v{version['revision']:04d}.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        return version

    def compare_versions(self, project_id: str, left_version_id: str, right_version_id: str | None = None) -> dict[str, Any]:
        current_snapshot = self._snapshot_for_version(project_id)
        left = self.repo.version_snapshot(project_id, left_version_id)
        if not left:
            raise StoryProjectError("Không tìm thấy version cần so sánh.")
        right = self.repo.version_snapshot(project_id, right_version_id) if right_version_id else {"version_id": "current", "label": "Hiện tại", "snapshot": current_snapshot}
        if not right:
            raise StoryProjectError("Không tìm thấy version thứ hai.")
        a = left["snapshot"]
        b = right["snapshot"]
        config_a = (a.get("project") or {}).get("configuration") or {}
        config_b = (b.get("project") or {}).get("configuration") or {}
        config_changes = {key: {"left": config_a.get(key), "right": config_b.get(key)} for key in sorted(set(config_a) | set(config_b)) if config_a.get(key) != config_b.get(key)}
        docs_a = a.get("documents") or {}; docs_b = b.get("documents") or {}
        section_changes = []
        for key in SECTIONS:
            da = docs_a.get(key) or {}; db = docs_b.get(key) or {}
            if da.get("state") != db.get("state") or da.get("data") != db.get("data"):
                section_changes.append({"section": key, "left_state": da.get("state", "NOT_STARTED"), "right_state": db.get("state", "NOT_STARTED")})
        return {
            "left": {k: left.get(k) for k in ("version_id", "revision", "label", "created_at")},
            "right": {k: right.get(k) for k in ("version_id", "revision", "label", "created_at")},
            "name_changed": (a.get("project") or {}).get("name") != (b.get("project") or {}).get("name"),
            "configuration_changes": config_changes,
            "section_changes": section_changes,
        }

    def rollback(self, project_id: str, version_id: str) -> dict[str, Any]:
        with self._lock:
            current = self._current()
            project = self.repo.get_project(current["workspace_id"], project_id)
            if not project:
                raise StoryProjectError("Không tìm thấy Story Project.")
            target = self.repo.version_snapshot(project_id, version_id)
            if not target:
                raise StoryProjectError("Không tìm thấy Story Version.")
            self.create_version(project_id, f"Trước rollback → {target['label']}", reason="pre_rollback")
            self.repo.restore_snapshot(current["workspace_id"], project_id, target["snapshot"])
            restored = self.repo.get_project(current["workspace_id"], project_id)
            assert restored is not None
            decorated = self._decorate(restored)
            self._write_manifest(restored, decorated["sources"], decorated["documents"])
            self.events.publish("story.project.rolled_back", {"project_id": project_id, "version_id": version_id})
            return decorated

    def duplicate(self, project_id: str, name: str | None = None) -> dict[str, Any]:
        current = self._current()
        original = self.detail(project_id)
        duplicate = self.create_project(
            [source["reference_id"] for source in original["sources"]],
            {"name": name or f"{original['name']} · Copy", "configuration": deepcopy(original["configuration"])},
        )
        new_id = duplicate["project_id"]
        for section, document in original["documents"].items():
            if document.get("data") or document.get("state") != "NOT_STARTED":
                self.repo.update_document(new_id, section, deepcopy(document.get("data") or {}), state=document.get("state") or "NOT_STARTED")
        duplicate = self.detail(new_id)
        self.create_version(new_id, "Bản sao từ Project nguồn", reason="duplicate")
        self._write_manifest(duplicate, duplicate["sources"], duplicate["documents"])
        return duplicate

    def delete_project(self, project_id: str, *, delete_files: bool = True) -> dict[str, Any]:
        """Delete one Story Project and its project-scoped runtime records.

        Reference source files are never deleted here. Project files are first moved
        to a same-volume quarantine name so a database failure can restore them.
        """
        with self._lock:
            current = self._current()
            project_id = str(project_id or "").strip()
            project = self.repo.get_project(current["workspace_id"], project_id)
            if not project:
                raise StoryProjectError("Không tìm thấy Story Project cần xóa.")
            sources = self.repo.sources(project_id)
            source_ids = [str(item.get("reference_id") or "") for item in sources if item.get("reference_id")]
            root = self._project_root(current, project_id)
            projects_root = (Path(current["path"]) / "Projects").resolve(strict=False)
            resolved_root = root.resolve(strict=False)
            try:
                resolved_root.relative_to(projects_root)
            except ValueError as exc:
                raise StoryProjectError("LUNA chặn xóa vì Project nằm ngoài vùng Projects.") from exc

            quarantine: Path | None = None
            if delete_files and resolved_root.exists():
                quarantine = projects_root / f".luna_delete_{project_id}_{int(time.time())}"
                if quarantine.exists():
                    raise StoryProjectError("Không thể tạo vùng xóa tạm cho Project.")
                os.replace(resolved_root, quarantine)

            try:
                rows = self.db.query_all("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
                table_names = [str(row["name"]) for row in rows if re.fullmatch(r"[A-Za-z0-9_]+", str(row["name"]))]
                with self.db.transaction() as c:
                    # Remove every auxiliary run/part table that explicitly belongs
                    # to this project before deleting the Story parent record.
                    for table in table_names:
                        if table == "story_projects":
                            continue
                        cols = [str(row[1]) for row in c.execute(f'PRAGMA table_info("{table}")').fetchall()]
                        if "project_id" in cols:
                            c.execute(f'DELETE FROM "{table}" WHERE project_id=?', (project_id,))
                    c.execute("DELETE FROM story_projects WHERE workspace_id=? AND project_id=?", (current["workspace_id"], project_id))
            except Exception:
                if quarantine is not None and quarantine.exists() and not resolved_root.exists():
                    try:
                        os.replace(quarantine, resolved_root)
                    except OSError:
                        pass
                raise

            removed_bytes = 0
            if quarantine is not None and quarantine.exists():
                for dirpath, _, filenames in os.walk(quarantine, followlinks=False):
                    for filename in filenames:
                        try:
                            removed_bytes += (Path(dirpath) / filename).stat().st_size
                        except OSError:
                            pass
                shutil.rmtree(quarantine, ignore_errors=False)

            try:
                self.workspaces.forget_recent_project(project_id, workspace_id=current["workspace_id"])
            except Exception:
                pass
            remaining = self.repo.list_projects(current["workspace_id"])
            current_id = str(self.app.settings.get("story.current_project_id", "") or "")
            if current_id == project_id:
                self.app.settings.set("story.current_project_id", remaining[0]["project_id"] if remaining else "")
            self.reconcile_reference_story_counts(current["workspace_id"], source_ids)
            self.events.publish("story.project.deleted", {
                "workspace_id": current["workspace_id"], "project_id": project_id,
                "delete_files": bool(delete_files), "removed_bytes": removed_bytes,
            })
            return {
                "deleted": True, "project_id": project_id, "name": project.get("name") or project_id,
                "removed_bytes": removed_bytes, "remaining_projects": len(remaining),
            }

    def reconcile_reference_story_counts(self, workspace_id: str | None = None, reference_ids: list[str] | None = None) -> dict[str, int]:
        if not self._has_reference_table():
            return {}
        current = self._current()
        wid = workspace_id or current["workspace_id"]
        counts = self.repo.reference_story_counts(wid, reference_ids)
        ids = list(dict.fromkeys(reference_ids or counts.keys()))
        if not ids and reference_ids is None:
            rows = self.db.query_all("SELECT reference_id FROM references_library WHERE workspace_id=?", (wid,))
            ids = [row["reference_id"] for row in rows]
        now = time.time()
        with self.db.transaction() as c:
            for reference_id in ids:
                count = int(counts.get(reference_id, 0))
                c.execute(
                    "UPDATE references_library SET story_count=?,story_status=?,updated_at=? WHERE workspace_id=? AND reference_id=?",
                    (count, "HAS_STORY" if count else "NOT_STARTED", now, wid, reference_id),
                )
        return counts

    def health_snapshot(self) -> dict[str, Any]:
        try:
            current = self.workspaces.current_workspace()
            if not current:
                return {"ready": True, "workspace": False, "projects": 0}
            projects = self.repo.list_projects(current["workspace_id"], limit=1000)
            return {"ready": True, "workspace": bool(current.get("exists")), "projects": len(projects), "sections": len(SECTIONS)}
        except Exception as exc:
            return {"ready": False, "error": str(exc)}
