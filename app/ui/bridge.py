from __future__ import annotations

import mimetypes
import os
import shutil
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable

from app.workspace import WorkspaceError, WorkspaceMissingError


_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
_VIDEO_SUFFIXES = {".mp4", ".webm", ".m4v", ".mov"}
_MAX_BACKGROUND_BYTES = 750 * 1024 * 1024


def open_path(path) -> None:
    """Open a file or folder with the system's own application."""
    if os.name == "nt":
        os.startfile(str(path))
        return
    import subprocess
    tool = "/usr/bin/open" if sys.platform == "darwin" else "xdg-open"
    if subprocess.run([tool, str(path)], timeout=20, check=False).returncode:
        raise OSError("Không mở được bằng ứng dụng hệ thống.")


class DesktopBridge:
    """Small, explicit Python API exposed to the HTML shell.

    Business modules remain behind public service boundaries. The desktop bridge
    only exposes view-safe commands and normalized payloads.
    """

    def __init__(
        self,
        application,
        *,
        window_action: Callable[[str], Any],
        choose_background: Callable[[], str | None],
        choose_workspace_folder: Callable[[], str | None] | None = None,
        choose_production_assets: Callable[[bool], list[str]] | None = None,
        choose_recovery_file: Callable[[], str | None] | None = None,
        choose_voice_text_file: Callable[[], str | None] | None = None,
        choose_voice_batch_files: Callable[[], list[str]] | None = None,
        choose_voice_sample_file: Callable[[], str | None] | None = None,
        choose_translation_save: Callable[[], str | None] | None = None,
        startup_ready: Callable[[bool], None] | None = None,
    ) -> None:
        self.app = application
        self._startup_ready_callback = startup_ready
        self._window_action = window_action
        self._choose_background = choose_background
        self._choose_workspace_folder = choose_workspace_folder or (lambda: None)
        self._choose_production_assets = choose_production_assets or (lambda allow_multiple=True: [])
        self._choose_recovery_file = choose_recovery_file or (lambda: None)
        self._choose_voice_text_file = choose_voice_text_file or (lambda: None)
        self._choose_voice_batch_files = choose_voice_batch_files or (lambda: [])
        self._choose_voice_sample_file = choose_voice_sample_file or (lambda: None)
        self._choose_translation_save = choose_translation_save or (lambda: None)

    def startup_ready(self, ready: bool) -> dict[str, Any]:
        callback = getattr(self, '_startup_ready_callback', None)
        if callback is not None:
            callback(ready is True)
        return {"ok": True}

    @staticmethod
    def _clamp(value: Any, low: float, high: float, fallback: float) -> float:
        try:
            return max(low, min(high, float(value)))
        except (TypeError, ValueError):
            return fallback

    @property
    def _workspaces(self):
        return self.app.services.get("workspace_manager")

    @property
    def _stories(self):
        return self.app.services.get("story_projects")

    @property
    def _voice(self):
        return self.app.services.get("voice_studio")

    @property
    def _safety(self):
        return self.app.services.get("data_safety")

    @property
    def _security(self):
        return self.app.services.try_get("security")

    @property
    def _performance(self):
        return self.app.services.try_get("performance")

    def _safe_error(self, exc: BaseException) -> str:
        security = self._security
        if security is not None:
            return security.safe_error(exc)
        safety = self.app.services.try_get("data_safety")
        if safety is not None:
            value = safety.sanitize(str(exc))
            return str(value)[:1200]
        return type(exc).__name__

    def _error_payload(self, exc: Exception) -> dict[str, Any]:
        return {
            "ok": False,
            "error": self._safe_error(exc),
            "error_type": "missing" if isinstance(exc, WorkspaceMissingError) else "workspace",
        }

    def _appearance_payload(self) -> dict[str, Any]:
        settings = self.app.settings
        background_path = settings.get("appearance.background_path", "") or ""
        media_type = settings.get("appearance.background_media_type", "default") or "default"
        if background_path and not Path(background_path).exists():
            background_path = ""
            media_type = "default"
        return {
            "reduced_effects": bool(settings.get("appearance.reduced_effects", False)),
            "welcome_enabled": settings.get("appearance.welcome_enabled", True) is not False,
            "background_type": settings.get("appearance.background_type", "default"),
            "background_path": background_path,
            "background_uri": Path(background_path).as_uri() if background_path else "",
            "background_media_type": media_type,
            "darkness": self._clamp(settings.get("appearance.darkness", 68), 20, 94, 68),
            "blur": self._clamp(settings.get("appearance.blur", 8), 0, 30, 8),
            "transparency": self._clamp(settings.get("appearance.transparency", 82), 40, 98, 82),
            "glow": self._clamp(settings.get("appearance.glow", 72), 0, 100, 72),
            "motion": self._clamp(settings.get("appearance.motion", 70), 0, 100, 70),
            "online_images": settings.get("appearance.online_images", True) is not False,
            "fx_level": self._fx_level(),
            "fx_auto": settings.get("appearance.fx_auto", True) is not False,
            "bg_source": str(settings.get("appearance.bg_source", "") or ("gallery" if self._gallery_items() else "online")),
            "bg_interval": int(self._clamp(settings.get("appearance.bg_interval", 30), 0, 3600, 30)),
            "gallery_in_ui": settings.get("appearance.gallery_in_ui", True) is not False,
            "ui_style": str(settings.get("appearance.ui_style", "galaxy") or "galaxy") if str(settings.get("appearance.ui_style", "galaxy")) in {"galaxy", "liquid"} else "galaxy",
            "button_style": str(settings.get("appearance.button_style", "standard") or "standard") if str(settings.get("appearance.button_style", "standard")) in {"standard", "liquid", "minimal"} else "standard",
            "gallery": self._gallery_public(),
        }

    # Bộ nền: nhiều ảnh/video của người dùng (sao chép vào USER DATA\appearance\gallery) ----------
    _GALLERY_MAX = 60
    _GALLERY_IMAGE_MAX = 40 * 1024 * 1024

    def _fx_level(self) -> str:
        level = str(self.app.settings.get("appearance.fx_level", "") or "")
        if level not in {"premium", "balanced", "off"}:
            level = "off" if self.app.settings.get("appearance.reduced_effects", False) else "premium"
        return level

    def _gallery_dir(self) -> Path:
        return self.app.paths.user_data / "appearance" / "gallery"

    def _gallery_items(self) -> list[dict[str, Any]]:
        raw = self.app.settings.get("appearance.gallery", None)
        if raw is None:
            raw = self._gallery_migrate()
        items = []
        root = self._gallery_dir().resolve()
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            path = (root / str(item.get("file") or "")).resolve()
            if path.parent == root and path.is_file():
                items.append(item)
        return items

    def _gallery_migrate(self) -> list[dict[str, Any]]:
        """Lần đầu: đưa nền cá nhân cũ (một file) vào Bộ nền."""
        items: list[dict[str, Any]] = []
        old = str(self.app.settings.get("appearance.background_path", "") or "")
        if old and Path(old).is_file() and Path(old).suffix.lower() in (_IMAGE_SUFFIXES | _VIDEO_SUFFIXES):
            try:
                items.append(self._gallery_copy(Path(old)))
            except OSError:
                items = []
        self.app.settings.set("appearance.gallery", items, persist=False)
        if items:
            self.app.settings.set("appearance.bg_source", "gallery", persist=False)
        self.app.settings.save()
        return items

    def _gallery_copy(self, source: Path) -> dict[str, Any]:
        import uuid
        suffix = source.suffix.lower()
        kind = "video" if suffix in _VIDEO_SUFFIXES else "image"
        size = source.stat().st_size
        limit = _MAX_BACKGROUND_BYTES if kind == "video" else self._GALLERY_IMAGE_MAX
        if size > limit:
            raise ValueError(f"{source.name} quá lớn")
        folder = self._gallery_dir()
        folder.mkdir(parents=True, exist_ok=True)
        item_id = uuid.uuid4().hex[:16]
        target = folder / f"{item_id}{suffix}"
        shutil.copy2(source, target)
        return {"id": item_id, "file": target.name, "type": kind, "name": source.stem[:80], "bytes": size, "added_at": time.time()}

    def _gallery_public(self) -> list[dict[str, Any]]:
        root = self._gallery_dir()
        return [{"id": i["id"], "type": i.get("type", "image"), "name": i.get("name", ""), "uri": (root / i["file"]).as_uri()} for i in self._gallery_items()]

    def _gallery_store(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        self.app.settings.set("appearance.gallery", items, persist=False)
        self.app.settings.save()
        return {"ok": True, "appearance": self._appearance_payload()}

    def gallery_add(self) -> dict[str, Any]:
        chooser = getattr(self, "_choose_gallery_files", None)
        selected = chooser() if callable(chooser) else []
        if not selected:
            return {"ok": False, "cancelled": True, "appearance": self._appearance_payload()}
        items = self._gallery_items()
        added, skipped = 0, []
        for raw in selected:
            source = Path(raw).expanduser()
            if len(items) >= self._GALLERY_MAX:
                skipped.append(f"{source.name} (đã đủ {self._GALLERY_MAX} mục)")
                continue
            if source.suffix.lower() not in (_IMAGE_SUFFIXES | _VIDEO_SUFFIXES) or not source.is_file():
                skipped.append(source.name)
                continue
            try:
                items.append(self._gallery_copy(source.resolve()))
                added += 1
            except (OSError, ValueError) as exc:
                skipped.append(f"{source.name} ({self._safe_error(exc)})")
        if added:
            self.app.settings.set("appearance.bg_source", "gallery", persist=False)
        result = self._gallery_store(items)
        return {**result, "added": added, "skipped": skipped}

    def gallery_remove(self, item_id: str) -> dict[str, Any]:
        items = self._gallery_items()
        keep = [i for i in items if i.get("id") != str(item_id or "")]
        for item in items:
            if item not in keep:
                try:
                    (self._gallery_dir() / item["file"]).unlink(missing_ok=True)
                except OSError:
                    pass
        if not keep and str(self.app.settings.get("appearance.bg_source", "")) == "gallery":
            self.app.settings.set("appearance.bg_source", "online", persist=False)
        return self._gallery_store(keep)

    def gallery_move(self, item_id: str, delta: int = -1) -> dict[str, Any]:
        items = self._gallery_items()
        index = next((k for k, i in enumerate(items) if i.get("id") == str(item_id or "")), -1)
        target = index + (1 if int(delta or 0) > 0 else -1)
        if index >= 0 and 0 <= target < len(items):
            items[index], items[target] = items[target], items[index]
        return self._gallery_store(items)

    def scene_save(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Lưu mức hiệu ứng / nguồn nền / thời gian đổi nền / dùng ảnh trong giao diện."""
        payload = payload if isinstance(payload, dict) else {}
        s = self.app.settings
        if payload.get("fx_level") in {"premium", "balanced", "off"}:
            s.set("appearance.fx_level", payload["fx_level"], persist=False)
            s.set("appearance.reduced_effects", payload["fx_level"] == "off", persist=False)
        if isinstance(payload.get("fx_auto"), bool):
            s.set("appearance.fx_auto", payload["fx_auto"], persist=False)
        if payload.get("bg_source") in {"default", "gallery", "online"}:
            s.set("appearance.bg_source", payload["bg_source"], persist=False)
        if "bg_interval" in payload:
            s.set("appearance.bg_interval", int(self._clamp(payload.get("bg_interval"), 0, 3600, 30)), persist=False)
        if payload.get("ui_style") in {"galaxy", "liquid"}:
            s.set("appearance.ui_style", payload["ui_style"], persist=False)
        if payload.get("button_style") in {"standard", "liquid", "minimal"}:
            s.set("appearance.button_style", payload["button_style"], persist=False)
        if isinstance(payload.get("gallery_in_ui"), bool):
            s.set("appearance.gallery_in_ui", payload["gallery_in_ui"], persist=False)
        s.save()
        return {"ok": True, "appearance": self._appearance_payload()}

    def get_bootstrap_state(self) -> dict[str, Any]:
        jobs = self.app.services.try_get("job_repository")
        recent_jobs = []
        if jobs is not None:
            try:
                recent_jobs = [
                    {
                        "id": record.job_id,
                        "type": record.job_type,
                        "status": record.status.value,
                        "current": record.progress_current,
                        "total": record.progress_total,
                        "message": record.progress_message,
                    }
                    for record in jobs.list(limit=8)
                ]
            except Exception:
                recent_jobs = []
        workspace = self._workspaces.snapshot()
        current = workspace.get("current") or {}
        return {
            "ok": True,
            "app": {
                "name": self.app.identity.name,
                "version": self.app.identity.version,
                "state": self.app.state.value,
                "workspace": current.get("path") or "",
                "workspace_name": current.get("name") or "Chưa tạo Workspace",
                "workspace_status": current.get("status") or "none",
                "recovered_unclean": bool(self.app.crash_state.previous_unclean_shutdown),
            },
            "appearance": self._appearance_payload(),
            "workspace": workspace,
            "modules": [
                {"id": module.module_id, "name": module.display_name, "phase": module.phase}
                for module in self.app.modules.all()
            ],
            "jobs": recent_jobs,
        }

    def get_appearance(self) -> dict[str, Any]:
        return {"ok": True, "appearance": self._appearance_payload()}

    def save_appearance(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        current = self._appearance_payload()
        values = {
            "appearance.reduced_effects": bool(payload.get("reduced_effects", current["reduced_effects"])),
            "appearance.welcome_enabled": payload.get("welcome_enabled") if isinstance(payload.get("welcome_enabled"), bool) else current["welcome_enabled"],
            "appearance.darkness": self._clamp(payload.get("darkness"), 20, 94, current["darkness"]),
            "appearance.blur": self._clamp(payload.get("blur"), 0, 30, current["blur"]),
            "appearance.transparency": self._clamp(payload.get("transparency"), 40, 98, current["transparency"]),
            "appearance.glow": self._clamp(payload.get("glow"), 0, 100, current["glow"]),
            "appearance.motion": self._clamp(payload.get("motion"), 0, 100, current["motion"]),
        }
        for key, value in values.items():
            self.app.settings.set(key, value, persist=False)
        self.app.settings.save()
        return {"ok": True, "appearance": self._appearance_payload()}

    def choose_background(self) -> dict[str, Any]:
        selected = self._choose_background()
        if not selected:
            return {"ok": False, "cancelled": True, "appearance": self._appearance_payload()}
        source = Path(selected).expanduser().resolve()
        suffix = source.suffix.lower()
        if suffix not in _IMAGE_SUFFIXES | _VIDEO_SUFFIXES:
            return {"ok": False, "error": "Định dạng nền chưa được hỗ trợ."}
        if not source.is_file():
            return {"ok": False, "error": "Không tìm thấy tệp nền đã chọn."}
        try:
            if source.stat().st_size > _MAX_BACKGROUND_BYTES:
                return {"ok": False, "error": "Tệp nền lớn hơn 750 MB; hãy chọn tệp nhẹ hơn để giao diện mượt."}
        except OSError:
            return {"ok": False, "error": "Không thể đọc thông tin tệp nền."}

        appearance_dir = self.app.paths.user_data / "appearance"
        appearance_dir.mkdir(parents=True, exist_ok=True)
        for old in appearance_dir.glob("background.*"):
            try:
                old.unlink()
            except OSError:
                pass
        target = appearance_dir / f"background{suffix}"
        try:
            shutil.copy2(source, target)
        except OSError as exc:
            return {"ok": False, "error": f"Không thể lưu nền: {self._safe_error(exc)}"}
        media_type = "video" if suffix in _VIDEO_SUFFIXES else "image"
        self.app.settings.set("appearance.background_type", "custom", persist=False)
        self.app.settings.set("appearance.background_path", str(target), persist=False)
        self.app.settings.set("appearance.background_media_type", media_type, persist=False)
        self.app.settings.save()
        return {"ok": True, "appearance": self._appearance_payload(), "mime": mimetypes.guess_type(target.name)[0] or ""}

    def clear_background(self) -> dict[str, Any]:
        path_value = self.app.settings.get("appearance.background_path", "") or ""
        if path_value:
            path = Path(path_value)
            if path.parent == self.app.paths.user_data / "appearance":
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        self.app.settings.set("appearance.background_type", "default", persist=False)
        self.app.settings.set("appearance.background_path", "", persist=False)
        self.app.settings.set("appearance.background_media_type", "default", persist=False)
        self.app.settings.save()
        return {"ok": True, "appearance": self._appearance_payload()}

    # Online imagery façade (Python tải ảnh; HTML chỉ nhận file đã kiểm tra) ---
    def _online_images(self):
        return self.app.services.get("online_images")

    def media_images(self, keys: list[str] | None = None) -> dict[str, Any]:
        try:
            if not isinstance(keys, list):
                keys = []
            return self._online_images().images([str(k) for k in keys[:80]])
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def media_credits(self) -> dict[str, Any]:
        try:
            return self._online_images().credits()
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def media_set_enabled(self, enabled: bool = True) -> dict[str, Any]:
        try:
            return {**self._online_images().set_enabled(enabled is True), "appearance": self._appearance_payload()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    # Voice project storage façade (Story Project dùng làm kho dự án Voice) ---
    def story_list(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._stories.list_projects()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_create(self, reference_ids: list[str], payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            project = self._stories.create_project(reference_ids or [], payload or {})
            return {"ok": True, "project": project, "snapshot": self._stories.list_projects()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_detail(self, project_id: str | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "project": self._stories.detail(project_id or None)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_update(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "project": self._stories.update(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_delete(self, project_id: str, confirmation: str = "") -> dict[str, Any]:
        """Delete one Story Project after an exact, explicit confirmation."""
        try:
            project_id = str(project_id or "").strip()
            if not project_id or str(confirmation or "").strip() != project_id:
                return {"ok": False, "error": "Xác nhận xóa Project không hợp lệ.", "error_type": "confirmation"}
            result = self._stories.delete_project(project_id, delete_files=True)
            return {"ok": True, "result": result, "snapshot": self._stories.list_projects()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story_delete"}

    def story_profile_list(self) -> dict[str, Any]:
        """Return user-saved Story Profiles from standard USER DATA settings."""
        try:
            raw = self.app.settings.get("story.saved_profiles", []) or []
            profiles = [dict(item) for item in raw if isinstance(item, dict)]
            profiles.sort(key=lambda item: str(item.get("name") or "").casefold())
            return {"ok": True, "profiles": profiles}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story_profile"}

    def story_profile_save(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Save/update one reusable Story Profile without touching any Story Project."""
        try:
            payload = dict(payload or {})
            name = " ".join(str(payload.get("name") or "").strip().split())[:80]
            if not name:
                return {"ok": False, "error": "Hãy đặt tên cho Story Profile.", "error_type": "story_profile"}
            profile_id = str(payload.get("profile_id") or f"story-profile-{int(time.time() * 1000)}")[:120]
            normalized = self._stories.normalize_configuration(payload.get("configuration") or {})
            keys = (
                "language", "part_count", "style", "style_presets", "custom_style",
                "creativity_level", "narration", "ending_style", "custom_instructions",
                "change_character_names", "change_character_gender", "change_character_details",
                "change_relationships", "change_setting", "auto_merge_full_story",
            )
            profile = {
                "profile_id": profile_id,
                "name": name,
                "configuration": {key: normalized.get(key) for key in keys},
                "updated_at": time.time(),
            }
            raw = self.app.settings.get("story.saved_profiles", []) or []
            profiles = [dict(item) for item in raw if isinstance(item, dict) and str(item.get("profile_id") or "") != profile_id]
            profiles.append(profile)
            # Keep settings bounded and deterministic for long-term portable installs.
            profiles = sorted(profiles, key=lambda item: float(item.get("updated_at") or 0), reverse=True)[:50]
            self.app.settings.set("story.saved_profiles", profiles, persist=False)
            self.app.settings.save()
            return {"ok": True, "profile": profile, "profiles": profiles}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story_profile"}

    def story_profile_delete(self, profile_id: str) -> dict[str, Any]:
        try:
            pid = str(profile_id or "")
            raw = self.app.settings.get("story.saved_profiles", []) or []
            profiles = [dict(item) for item in raw if isinstance(item, dict) and str(item.get("profile_id") or "") != pid]
            self.app.settings.set("story.saved_profiles", profiles, persist=False)
            self.app.settings.save()
            return {"ok": True, "profiles": profiles}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story_profile"}

    def story_save_document(self, project_id: str, section_key: str, data: Any, state: str | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "document": self._stories.save_document(project_id, section_key, data, state=state)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_create_version(self, project_id: str, label: str | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "version": self._stories.create_version(project_id, label)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_compare_versions(self, project_id: str, left_version_id: str, right_version_id: str | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "comparison": self._stories.compare_versions(project_id, left_version_id, right_version_id or None)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_rollback(self, project_id: str, version_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "project": self._stories.rollback(project_id, version_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    def story_duplicate(self, project_id: str, name: str | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "project": self._stories.duplicate(project_id, name or None), "snapshot": self._stories.list_projects()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "story"}

    # Prompt Studio façade -------------------------------------------------
    # AI Connector façade --------------------------------------------------
    # Simple AUTO Story façade ---------------------------------------
    def voice_create_project(self, name: str) -> dict[str, Any]:
        try:
            if not str(name or "").strip():
                raise ValueError("Hãy nhập tên dự án.")
            project = self._stories.create_project([], {"name": str(name).strip()}, voice_only=True)
            _wid, workspace = self._voice.quick._workspace()
            self._voice.quick.project_audio_root(workspace, project["project_id"]).mkdir(parents=True, exist_ok=True)
            return {"ok": True, "project": project}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_dashboard_providers(self) -> dict[str, Any]:
        try:
            return {"ok": True, "available": sum(bool(p.get("available")) for p in self._voice.providers_snapshot())}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_project_audio(self, project_id: str = "", page: int = 0) -> dict[str, Any]:
        from app.security.policy import is_within, safe_resolve_under
        try:
            wid, workspace = self._voice.quick._workspace()
            project_id = str(project_id or "")
            folder = self._voice.quick.project_audio_root(workspace, project_id)
            legacy = safe_resolve_under(workspace, Path("Voice") / self._voice.quick._safe_name(project_id or "standalone", "standalone"))
            page = max(0, min(int(page), 100000)); limit = 30
            query = """SELECT output_relpath AS path, created_at FROM voice_quick_runs WHERE workspace_id=? AND project_id=? AND status='COMPLETED' AND output_relpath<>''
                UNION ALL SELECT output_relpath, created_at FROM voice_multi_runs WHERE project_id=? AND status='COMPLETED' AND output_relpath<>''
                UNION ALL SELECT output_relpath, created_at FROM voice_multilingual_runs WHERE project_id=? AND status='COMPLETED' AND output_relpath<>''
                UNION ALL SELECT relative_path, created_at FROM voice_final_versions WHERE project_id=?
                ORDER BY created_at DESC, path LIMIT ? OFFSET ?"""
            rows = self.app.database.query_all(query, (wid, project_id, project_id, project_id, project_id, limit+1, page*limit))
            items=[]
            for row in rows[:limit]:
                try:
                    path=safe_resolve_under(workspace, row["path"])
                    if not (is_within(folder,path) or is_within(legacy,path)): continue
                    if path.suffix.lower() not in {".wav", ".mp3"} or not path.is_file(): continue
                    items.append({"name":path.name,"audio_uri":path.as_uri(),"bytes":path.stat().st_size,"legacy":not is_within(folder,path)})
                except (OSError, ValueError): continue
            return {"ok": True,"items":items,"page":page,"has_next":len(rows)>limit,"folder":str(folder)}
        except Exception as exc:
            return {"ok": False,"error":self._safe_error(exc)}

    def voice_final_audio(self, page: int = 0) -> dict[str, Any]:
        from app.voice import output_folder
        try:
            wid, workspace = self._voice.quick._workspace()
            return {"ok": True, **output_folder.list_outputs(self.app, wid, workspace, max(0, min(int(page), 100000)))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_choose_output_folder(self) -> dict[str, Any]:
        from app.voice import output_folder
        try:
            selected = self._choose_workspace_folder()
            if not selected:
                return {"ok": True, "cancelled": True}
            target = Path(selected).resolve()
            output_folder.check_folder(target)
            self.app.settings.set(output_folder.SETTING, str(target))
            return {"ok": True, "path": str(target)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_open_run_audio(self, kind: str, run_id: str, action: str = "folder") -> dict[str, Any]:
        try:
            getters = {"quick": self._voice.quick_status, "multi": self._voice.multi_status,
                       "multilingual": self._voice.multilingual_status}
            if kind not in getters or action not in {"folder", "file"}:
                raise ValueError("Thao tác audio không hợp lệ.")
            run = getters[kind](str(run_id))
            if run.get("status") != "COMPLETED" or not run.get("output_path") or run.get("output_missing"):
                raise ValueError("Không tìm thấy audio hoàn chỉnh của tác vụ này.")
            path = Path(run["output_path"])
            target = path.parent if action == "folder" else path
            open_path(target)
            return {"ok": True, "path": str(target)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_open_final_audio_item(self, run_id: str) -> dict[str, Any]:
        from app.voice import output_folder
        try:
            wid, _workspace = self._voice.quick._workspace()
            result = output_folder.status_fields(self.app, wid, str(run_id))
            if not result.get("audio_uri"):
                raise ValueError("Không tìm thấy file audio đã lưu.")
            target = Path(result["output_path"]).parent
            open_path(target)
            return {"ok": True, "path": str(target)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_open_output_folder(self, project_id: str = "") -> dict[str, Any]:
        from app.voice import output_folder
        try:
            _wid, workspace = self._voice.quick._workspace()
            folder = output_folder.folder(self.app, workspace)
            folder.mkdir(parents=True, exist_ok=True)
            open_path(folder)
            return {"ok": True, "path": str(folder)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_output_folder"}

    def voice_open_legacy_audio(self) -> dict[str, Any]:
        try:
            _wid, workspace = self._voice.quick._workspace()
            open_path(workspace)
            return {"ok": True, "path": str(workspace)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def story_choose_audio_output_folder(self, project_id: str) -> dict[str, Any]:
        try:
            selected = self._choose_workspace_folder()
            if not selected: return {"ok": False, "cancelled": True}
            path = str(Path(selected).expanduser().resolve(strict=False))
            project = self._stories.detail(project_id)
            config = dict(project.get("configuration") or {})
            config["audio_output_folder"] = path
            updated = self._stories.update(project_id, {"configuration": config})
            return {"ok": True, "path": path, "project": updated}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "auto_story"}

    def story_clear_audio_output_folder(self, project_id: str) -> dict[str, Any]:
        try:
            project = self._stories.detail(project_id)
            config = dict(project.get("configuration") or {})
            config["audio_output_folder"] = ""
            updated = self._stories.update(project_id, {"configuration": config})
            return {"ok": True, "path": "", "project": updated}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "auto_story"}

    def story_open_audio_output_folder(self, project_id: str) -> dict[str, Any]:
        try:
            project = self._stories.detail(project_id)
            raw = str((project.get("configuration") or {}).get("audio_output_folder") or "").strip()
            if raw:
                folder = Path(raw).expanduser().resolve(strict=False)
            else:
                current = self._workspaces.current_workspace()
                if not current: raise RuntimeError("Chưa mở Workspace.")
                folder = (Path(current["path"]) / str(project.get("project_relpath") or f"Projects/{project_id}") / "exports" / "audio").resolve(strict=False)
            folder.mkdir(parents=True, exist_ok=True)
            open_path(folder)
            return {"ok": True, "path": str(folder)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "auto_story"}

    # Batch Story Factory façade -----------------------------------------
    # Voice Studio façade --------------------------------------------------
    def voice_choose_text_file(self) -> dict[str, Any]:
        try:
            selected = self._choose_voice_text_file()
            if not selected:
                return {"ok": True, "cancelled": True}
            path = Path(selected)
            if path.suffix.lower() not in {".txt", ".srt", ".vtt", ".md"}:
                return {"ok": False, "error": "Voice Studio chỉ nhận TXT, SRT, VTT hoặc MD."}
            if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
                return {"ok": False, "error": "Tệp không tồn tại hoặc quá lớn."}
            raw = path.read_bytes()
            text = None
            for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            text = text if text is not None else raw.decode("utf-8", errors="replace")
            text = self._voice.quick.clean_caption_text(text, path.suffix)
            return {"ok": True, "cancelled": False, "name": path.name, "suffix": path.suffix.lower(), "text": text, "chars": len(text)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_text_file"}

    def voice_clone_choose_sample(self) -> dict[str, Any]:
        try:
            selected = self._choose_voice_sample_file()
            if not selected:
                return {"ok": True, "cancelled": True}
            path = Path(selected).expanduser().resolve()
            if path.suffix.lower() not in {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}:
                return {"ok": False, "error": "Hỗ trợ WAV, MP3, M4A, AAC, FLAC hoặc OGG."}
            if not path.is_file() or path.stat().st_size > 250 * 1024 * 1024:
                return {"ok": False, "error": "File mẫu không tồn tại hoặc quá lớn."}
            return {"ok": True, "cancelled": False, "path": str(path), "name": path.name, "bytes": path.stat().st_size}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_performance_presets(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.performance_presets()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_performance"}

    def voice_performance_settings(self, provider_id: str, preset_id: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.performance_settings(provider_id, preset_id, overrides or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_performance"}

    def voice_clone_engine_status(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_engine_status()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_install_engine(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_install_engine()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_engine_job_status(self, job_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_engine_job_status(job_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_create_draft(self, sample_path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "draft": self._voice.clone_create_draft(sample_path, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_update_draft(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "draft": self._voice.clone_update_draft(draft_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_test(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_start_test(draft_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_test_status(self, job_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_test_status(job_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_test_cancel(self, job_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_cancel_test(job_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_promote(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_promote(draft_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_cancel(self, draft_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_cancel(draft_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_quick_sources(self, project_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick_sources(project_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_quick"}

    def voice_quick_source_preview(self, project_id: str, relpath: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick_source_preview(project_id, relpath)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_quick"}

    def voice_quick_start(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick_start(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_quick"}

    def voice_batch_start(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            paths = self._choose_voice_batch_files()
            if not paths:
                return {"ok": True, "cancelled": True}
            return {"ok": True, **self._voice.quick.start_batch(paths,payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_batch_status(self, batch_id: str = "") -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick.batch_status(batch_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_batch_control(self, batch_id: str, action: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick.batch_control(batch_id,action)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    def voice_clone_max_status(self, language: str = "vi") -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_max_status(str(language or "vi"))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_max_download(self, model_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_max_download(str(model_id or ""))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_clone_max_delete(self, model_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.clone_max_delete(str(model_id or ""))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_clone"}

    def voice_quick_retry(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick_retry(str(run_id or ""))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_quick"}

    _warming: set = set()

    def voice_warm(self, provider_id: str = "luna_voice", voice_id: str = "") -> dict[str, Any]:
        """Làm nóng model ở luồng nền; trả về ngay để giao diện không phải chờ."""
        import threading
        key = f"{provider_id}|{voice_id}"
        if not voice_id or key in DesktopBridge._warming:
            return {"ok": True, "warming": False}
        DesktopBridge._warming.add(key)

        def run() -> None:
            try:
                self._voice.warm_voice(str(provider_id or "luna_voice"), str(voice_id))
            except Exception:
                pass
            finally:
                DesktopBridge._warming.discard(key)

        threading.Thread(target=run, name="luna-voice-warm", daemon=True).start()
        return {"ok": True, "warming": True}

    def voice_quick_status(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.quick_status(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_quick"}

    def voice_quick_latest(self, project_id: str = "") -> dict[str, Any]:
        try:
            return {"ok": True, "run": self._voice.quick_latest(project_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_quick"}

    def voice_prepare_handoff(self, project_id: str, mode: str = "full") -> dict[str, Any]:
        try:
            return {"ok": True, "handoff": self._voice.quick_prepare_handoff(project_id, mode)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_handoff"}

    def voice_handoff(self, project_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "handoff": self._voice.quick_handoff(project_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_handoff"}

    def voice_record_handoff_runs(self, project_id: str, run_ids: list[str]) -> dict[str, Any]:
        try:
            return {"ok": True, "handoff": self._voice.quick_record_handoff_runs(project_id, run_ids or [])}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_handoff"}

    def voice_snapshot(self, project_id: str | None = None) -> dict[str, Any]:
        try:
            if project_id == "":
                providers = self._voice.providers_snapshot()
                selected = str(self.app.settings.get("voice.provider", "") or "")
                if not any(p["provider_id"] == selected for p in providers):
                    selected = providers[0]["provider_id"] if providers else ""
                return {"ok": True, "providers": providers, "selected_provider": selected,
                        "projects": [], "current_project_id": "", "profiles": [], "preferred": None}
            return {"ok": True, **self._voice.snapshot(project_id or None)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_catalog(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.catalog(payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_online_sources(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_sources()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online"}

    def voice_online_search(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_search(payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online"}

    def voice_online_inspect(self, candidate_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_inspect(candidate_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online"}

    def voice_online_import_url(self, url: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_import_url(url)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online"}

    def voice_online_install(self, variant_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_install(variant_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online_install"}

    def voice_online_feed(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_feed()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online"}

    def voice_online_check_now(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_check_now()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online"}

    def voice_online_apply_update(self, voice_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_apply_update(str(voice_id or ""))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online_install"}

    def voice_online_install_status(self, job_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.online_voice_install_status(job_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_online_install"}

    def voice_set_favorite(self, provider_id: str, voice_id: str, favorite: bool | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.set_favorite(provider_id, voice_id, favorite)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_favorite"}

    def voice_core_storage(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.core_storage()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_storage"}

    def voice_collections(self) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.collections()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_favorite"}

    def voice_multi_analyze(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "analysis": self._voice.multi_analyze(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multi_manual_prepare(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "analysis": self._voice.multi_manual_prepare(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multi_speaker_memory(self, project_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.multi_speaker_memory(project_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multi_analysis_status(self, analysis_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "analysis": self._voice.multi_analysis_status(analysis_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multi_update_segments(self, analysis_id: str, updates: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "analysis": self._voice.multi_update_segments(analysis_id, updates or [])}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multi_start(self, analysis_id: str, voice_map: dict[str, Any] | None = None, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "run": self._voice.multi_start(analysis_id, voice_map or {}, settings or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multi_status(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "run": self._voice.multi_status(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multi"}

    def voice_multilingual_preview(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.multilingual_preview(payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multilingual"}

    def voice_multilingual_start(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "run": self._voice.multilingual_start(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multilingual"}

    def voice_multilingual_status(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "run": self._voice.multilingual_status(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_multilingual"}

    def voice_test_provider(self, provider_id: str) -> dict[str, Any]:
        try:
            result = self._voice.test_provider(provider_id)
            return {"ok": bool(result.get("ok")), **result}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_install(self, provider_id: str, voice_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.install_voice(provider_id, voice_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_install"}

    def voice_install_status(self, provider_id: str, job_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.install_status(provider_id, job_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_install"}

    def voice_delete(self, provider_id: str, voice_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.delete_voice(provider_id, voice_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_install"}

    def voice_sync_catalog(self, provider_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.sync_voice_catalog(provider_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_install"}

    def voice_vieneu_action(self, action: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.provider("luna_voice").vieneu_action_async(action)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_install"}

    def voice_vieneu_add_reference(self, name: str, path: str, consent: bool = False) -> dict[str, Any]:
        try:
            if consent is not True:
                raise ValueError("Cần xác nhận quyền sử dụng mẫu giọng.")
            provider = self._voice.provider("luna_voice")
            vid = provider._manager.vieneu_expansion.add_reference(name, path)
            return {"ok": True, "voice_id": vid}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_install"}

    def voice_preview(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.preview(payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_cancel_preview(self, provider_id: str, request_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.cancel_preview(provider_id, request_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_save_profile(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "profile": self._voice.save_profile(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_profiles(self, project_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.profiles(project_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_set_preferred(self, project_id: str, profile_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "profile": self._voice.set_preferred(project_id, profile_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice"}

    def voice_production_snapshot(self, project_id: str, run_id: str | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_snapshot(project_id, run_id or None)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_start(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_start(project_id, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_pause(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_pause(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_resume(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_resume(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_cancel(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_cancel(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_retry_part(self, run_id: str, part_number: int) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_retry_part(run_id, int(part_number))}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_regenerate_part(self, run_id: str, part_number: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_regenerate_part(run_id, int(part_number), payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_integrity(self, run_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, **self._voice.production_integrity(run_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    def voice_production_set_preferred_final(self, project_id: str, final_voice_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "final_voice": self._voice.production_set_preferred_final(project_id, final_voice_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "voice_production"}

    # Scene + Visual Planner façade ----------------------------------------
    # Production + Export façade ------------------------------------------
    # Master Automation façade --------------------------------------------
    # V25.5 · Maintenance / Data Manager -----------------------------------
    @staticmethod
    def _maintenance_size(path: Path) -> int:
        try:
            if path.is_symlink() or path.is_file():
                return int(path.lstat().st_size)
        except OSError:
            return 0
        if not path.is_dir():
            return 0
        total = 0
        stack = [path]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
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
        return total

    def _maintenance_program_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _maintenance_dev_candidates(self) -> list[Path]:
        """Return only development/test artifacts that are never runtime inputs."""
        root = self._maintenance_program_root()
        # A source-layout guard prevents this cleaner from guessing inside a
        # frozen/runtime extraction directory.
        if not (root / "app").is_dir():
            return []
        candidates: list[Path] = []
        for name in ("tests", ".pytest_cache", ".mypy_cache", ".ruff_cache", "htmlcov", "buildtest"):
            path = root / name
            if path.exists():
                candidates.append(path)
        for base in (root / "app", root / "tests"):
            if not base.exists():
                continue
            try:
                candidates.extend(p for p in base.rglob("__pycache__") if p.is_dir())
                candidates.extend(p for p in base.rglob("*.pyc") if p.is_file())
                candidates.extend(p for p in base.rglob("*.pyo") if p.is_file())
            except OSError:
                pass
        for pattern in ("TEST_REPORT*.txt", "*_SHA256.txt", "*.coverage"):
            candidates.extend(p for p in root.glob(pattern) if p.is_file())
        # Deduplicate and keep only strict descendants of program root.
        unique: list[Path] = []
        seen: set[str] = set()
        root_resolved = root.resolve(strict=False)
        for item in candidates:
            try:
                resolved = item.resolve(strict=False)
                resolved.relative_to(root_resolved)
            except (OSError, ValueError):
                continue
            key = os.path.normcase(str(resolved))
            if key in seen:
                continue
            seen.add(key); unique.append(item)
        # Child files inside a directory candidate do not need separate removal.
        unique.sort(key=lambda x: len(x.parts))
        compact: list[Path] = []
        for item in unique:
            try:
                resolved = item.resolve(strict=False)
                if any(resolved != parent.resolve(strict=False) and resolved.is_relative_to(parent.resolve(strict=False)) for parent in compact if parent.is_dir()):
                    continue
            except Exception:
                pass
            compact.append(item)
        return compact

    _MAINTENANCE_CATEGORY_LABELS = {
        "voice_outputs": "Voice đã tạo",
        "voice_models": "Model giọng đã tải",
        "subtitles": "Phụ đề & transcript tham khảo",
        "images": "Ảnh & hình Story",
        "txt_outputs": "TXT / kịch bản xuất",
        "preview_temp": "Preview & Audio tạm",
    }

    def _maintenance_voice_core(self) -> Path:
        raw = str(os.environ.get("LUNA_VOICE_CORE_ROOT") or "").strip()
        if raw:
            return Path(raw).expanduser().resolve(strict=False)
        local = str(os.environ.get("LOCALAPPDATA") or "").strip()
        if local:
            return (Path(local) / "LUNA" / "VoiceCore").resolve(strict=False)
        return (Path(self.app.paths.user_data) / "voice_core_shared").resolve(strict=False)

    def _maintenance_category_paths(self) -> dict[str, list[Path]]:
        current = self._workspaces.current_workspace() or {}
        ws = Path(str(current.get("path") or "")).resolve(strict=False) if current else None
        core = self._maintenance_voice_core()
        out: dict[str, list[Path]] = {k: [] for k in self._MAINTENANCE_CATEGORY_LABELS}
        if ws and ws.exists():
            out["voice_outputs"].append(ws / "Voice")
            # Project-owned outputs are explicit generated assets; source References are never swept here.
            projects = ws / "Projects"
            if projects.is_dir():
                out["voice_outputs"].extend(projects.glob("*/exports/audio"))
                out["voice_outputs"].extend(projects.glob("*/Audio"))
                out["images"].extend(projects.glob("*/assets"))
                out["txt_outputs"].extend(projects.glob("*/exports/parts"))
                out["txt_outputs"].extend(projects.glob("*/exports/story"))
                # Subtitle/caption artifacts created inside a Project.
                for path in projects.rglob("*"):
                    if path.is_file() and path.suffix.lower() in {".srt", ".vtt", ".ass", ".ssa"}:
                        out["subtitles"].append(path)
            assets = ws / "Assets"
            if assets.exists(): out["images"].append(assets)
            refs = ws / "References"
            if refs.is_dir():
                for path in refs.rglob("*"):
                    if path.is_file() and (path.suffix.lower() in {".srt", ".vtt", ".ass", ".ssa"} or "transcript" in path.name.lower() or "subtitle" in path.name.lower()):
                        out["subtitles"].append(path)
        models = core / "models"
        if models.exists(): out["voice_models"].append(models)
        for name in ("previews", "output", "cache"):
            path = core / name
            if path.exists(): out["preview_temp"].append(path)
        # De-dupe without resolving missing descendants outside known roots.
        for key, items in out.items():
            unique=[]; seen=set()
            for item in items:
                try: ident=os.path.normcase(str(item.resolve(strict=False)))
                except Exception: ident=os.path.normcase(str(item))
                if ident in seen: continue
                seen.add(ident); unique.append(item)
            out[key]=unique
        return out

    def _maintenance_category_snapshot(self) -> dict[str, Any]:
        result={}
        for key, paths in self._maintenance_category_paths().items():
            total=0; files=0
            for path in paths:
                if path.is_file():
                    try: total += path.stat().st_size; files += 1
                    except OSError: pass
                elif path.is_dir():
                    try:
                        for child in path.rglob("*"):
                            if child.is_file():
                                try: total += child.stat().st_size; files += 1
                                except OSError: pass
                    except OSError: pass
            result[key]={"key":key,"label":self._MAINTENANCE_CATEGORY_LABELS[key],"bytes":int(total),"files":int(files),"paths":[str(x) for x in paths]}
        return result

    @staticmethod
    def _maintenance_clear_path(path: Path) -> tuple[int, int, list[str]]:
        removed_bytes=0; removed_items=0; failed=[]
        try:
            if path.is_file():
                size=path.stat().st_size
                path.unlink(missing_ok=True)
                return size,1,[]
            if not path.is_dir(): return 0,0,[]
            for child in list(path.iterdir()):
                try:
                    size=DesktopBridge._maintenance_size(child)
                    if child.is_symlink() or child.is_file(): child.unlink(missing_ok=True)
                    elif child.is_dir(): shutil.rmtree(child)
                    removed_bytes += size; removed_items += 1
                except Exception as exc:
                    failed.append(f"{child.name}: {exc}")
        except Exception as exc:
            failed.append(str(exc))
        return removed_bytes,removed_items,failed

    def maintenance_snapshot(self) -> dict[str, Any]:
        try:
            storage = self._workspaces.storage_overview()
            current = self._workspaces.current_workspace() or {}
            project_payload = self._stories.list_projects() if current else {"projects": []}
            projects = []
            root = Path(current.get("path") or "") if current else Path()
            for project in project_payload.get("projects", []) or []:
                rel = str(project.get("project_relpath") or f"Projects/{project.get('project_id','')}")
                path = (root / rel).resolve(strict=False) if current else Path()
                projects.append({
                    "project_id": project.get("project_id"), "name": project.get("name") or project.get("project_id"),
                    "status": project.get("status") or "", "bytes": self._maintenance_size(path), "path": str(path) if current else "",
                })
            dev = self._maintenance_dev_candidates()
            dev_items = [{"name": p.name, "path": str(p), "bytes": self._maintenance_size(p)} for p in dev]
            runtime_bytes = int(storage.get("cleanable_bytes") or 0)
            dev_bytes = sum(int(item["bytes"]) for item in dev_items)
            categories = self._maintenance_category_snapshot()
            managed_bytes = sum(int(v.get("bytes") or 0) for v in categories.values())
            return {
                "ok": True, "core_protected": True, "workspace": current,
                "runtime_cleanable_bytes": runtime_bytes, "dev_cleanable_bytes": dev_bytes,
                "cleanable_bytes": runtime_bytes + dev_bytes, "managed_bytes": managed_bytes,
                "dev_items": dev_items, "projects": projects, "categories": categories,
                "protected": ["app code", "config", "browser extension", "runtime"],
            }
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "maintenance"}

    def maintenance_open_category(self, category: str) -> dict[str, Any]:
        key=str(category or "").strip()
        paths=self._maintenance_category_paths().get(key) or []
        target=next((p for p in paths if p.exists()), None)
        if target is None:
            # Create only safe generated roots, never source References.
            current=self._workspaces.current_workspace() or {}
            ws=Path(str(current.get("path") or "")).resolve(strict=False) if current else None
            defaults={"voice_outputs": (ws/"Voice") if ws else None,"images":(ws/"Assets") if ws else None,"voice_models":self._maintenance_voice_core()/"models","preview_temp":self._maintenance_voice_core()/"previews"}
            target=defaults.get(key)
            if target is None: return {"ok":False,"error":"Chưa có thư mục cho nhóm dữ liệu này."}
            target.mkdir(parents=True,exist_ok=True)
        folder=target if target.is_dir() else target.parent
        try:
            open_path(folder)
            return {"ok":True,"path":str(folder)}
        except Exception as exc:
            return {"ok":False,"error":self._safe_error(exc)}

    def maintenance_clean_category(self, category: str, confirmation: str = "") -> dict[str, Any]:
        key=str(category or "").strip()
        if key not in self._MAINTENANCE_CATEGORY_LABELS:
            return {"ok":False,"error":"Nhóm dữ liệu không hợp lệ.","error_type":"maintenance_category"}
        if str(confirmation or "") != f"CLEAN_CATEGORY:{key}":
            return {"ok":False,"error":"Cần xác nhận trước khi dọn nhóm dữ liệu.","error_type":"confirmation"}
        removed_bytes=0; removed_items=0; failed=[]
        for path in self._maintenance_category_paths().get(key) or []:
            b,n,errs=self._maintenance_clear_path(path); removed_bytes+=b; removed_items+=n; failed.extend(errs)
        return {"ok":not failed,"category":key,"removed_bytes":removed_bytes,"removed_items":removed_items,"failed":failed,"snapshot":self.maintenance_snapshot()}

    def maintenance_delete_all_projects(self, confirmation: str = "") -> dict[str, Any]:
        """Delete all Story Projects only after an exact destructive confirmation.

        Reference/source library files remain protected because project deletion is
        scoped to Projects plus project-owned database rows.
        """
        if str(confirmation or "").strip() != "DELETE_ALL_PROJECTS":
            return {"ok": False, "error": "Cần xác nhận xóa toàn bộ Project.", "error_type": "confirmation"}
        try:
            payload = self._stories.list_projects()
            projects = list(payload.get("projects") or [])
            deleted = []
            failed = []
            removed_bytes = 0
            for project in projects:
                project_id = str(project.get("project_id") or "").strip()
                if not project_id:
                    continue
                try:
                    result = self._stories.delete_project(project_id, delete_files=True)
                    deleted.append(project_id)
                    removed_bytes += int(result.get("removed_bytes") or 0)
                except Exception as exc:
                    failed.append({"project_id": project_id, "error": self._safe_error(exc)})
            return {
                "ok": not failed, "deleted": deleted, "failed": failed,
                "removed_bytes": removed_bytes, "remaining": self._stories.list_projects(),
                "references_protected": True,
            }
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "maintenance_projects"}

    def maintenance_clean_junk(self, confirmed: bool = False) -> dict[str, Any]:
        if not bool(confirmed):
            return {"ok": False, "error": "Cần xác nhận trước khi dọn dữ liệu.", "error_type": "confirmation"}
        try:
            runtime_result = {"removed_bytes": 0, "removed_items": 0, "failed": []}
            try:
                action = self._safety.prepare_action("SAFE_CLEANUP", {})
                completed = self._safety.confirm_action(action["action_id"], self._safety.confirmation_token(action["action_id"]))
                runtime_result = completed.get("result") or runtime_result
            except Exception as exc:
                runtime_result["failed"] = [f"runtime: {self._safe_error(exc)}"]

            removed_bytes = int(runtime_result.get("removed_bytes") or 0)
            removed_items = int(runtime_result.get("removed_items") or 0)
            failed = list(runtime_result.get("failed") or [])
            root = self._maintenance_program_root().resolve(strict=False)
            for item in self._maintenance_dev_candidates():
                try:
                    resolved = item.resolve(strict=False)
                    resolved.relative_to(root)
                    size = self._maintenance_size(item)
                    if item.is_symlink() or item.is_file():
                        item.unlink(missing_ok=True)
                    elif item.is_dir():
                        shutil.rmtree(item)
                    removed_bytes += size; removed_items += 1
                except Exception as exc:
                    failed.append(f"{item.name}: {self._safe_error(exc)}")
            return {"ok": True, "removed_bytes": removed_bytes, "removed_items": removed_items, "failed": failed, "snapshot": self.maintenance_snapshot()}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "maintenance"}

    # Workspace façade -----------------------------------------------------
    def workspace_list(self) -> dict[str, Any]:
        return {"ok": True, **self._workspaces.snapshot()}

    def workspace_choose_folder(self) -> dict[str, Any]:
        selected = self._choose_workspace_folder()
        if not selected:
            return {"ok": False, "cancelled": True}
        return {"ok": True, "path": str(Path(selected).expanduser().resolve(strict=False))}

    def workspace_create(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        try:
            created = self._workspaces.create_workspace(payload.get("name"), payload.get("path"))
            return {"ok": True, "workspace": created, "snapshot": self._workspaces.snapshot()}
        except WorkspaceError as exc:
            return self._error_payload(exc)

    def workspace_switch(self, workspace_id: str) -> dict[str, Any]:
        try:
            current = self._workspaces.switch_workspace(workspace_id)
            return {"ok": True, "workspace": current, "snapshot": self._workspaces.snapshot()}
        except WorkspaceError as exc:
            return self._error_payload(exc)

    def workspace_rename(self, workspace_id: str, new_name: str) -> dict[str, Any]:
        try:
            renamed = self._workspaces.rename_workspace(workspace_id, new_name)
            return {"ok": True, "workspace": renamed, "snapshot": self._workspaces.snapshot()}
        except WorkspaceError as exc:
            return self._error_payload(exc)

    def workspace_relink(self, workspace_id: str, new_path: str | None = None) -> dict[str, Any]:
        try:
            if new_path not in (None, ""):
                return {"ok": False, "error": "Relink Workspace chỉ chấp nhận thư mục được chọn từ hộp thoại hệ thống.", "error_type": "security"}
            target = self._choose_workspace_folder()
            if not target:
                return {"ok": False, "cancelled": True}
            relinked = self._workspaces.relink_workspace(workspace_id, target)
            return {"ok": True, "workspace": relinked, "snapshot": self._workspaces.snapshot()}
        except WorkspaceError as exc:
            return self._error_payload(exc)

    def workspace_save_last_view(self, view: str) -> dict[str, Any]:
        return {"ok": True, "view": self._workspaces.save_last_view(view)}

    def workspace_storage(self) -> dict[str, Any]:
        return self._workspaces.storage_overview()

    def workspace_safe_cleanup(self) -> dict[str, Any]:
        try:
            action = self._safety.prepare_action("SAFE_CLEANUP", {})
            result = self._safety.confirm_action(action["action_id"], self._safety.confirmation_token(action["action_id"]))
            return {"ok": True, **(result.get("result") or {}), "safety_action": result}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    # Data Safety / Recovery façade ---------------------------------------
    def safety_snapshot(self, include_scan: bool = False) -> dict[str, Any]:
        try:
            return self._safety.snapshot(include_scan=bool(include_scan))
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    def safety_scan_files(self) -> dict[str, Any]:
        try:
            return self._safety.scan_external_files()
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    def safety_prepare_action(self, action_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "action": self._safety.prepare_action(action_type, payload or {})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    def safety_confirm_action(self, action_id: str) -> dict[str, Any]:
        try:
            token = self._safety.confirmation_token(action_id)
            return {"ok": True, "action": self._safety.confirm_action(action_id, token)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    def safety_undo_action(self, action_id: str) -> dict[str, Any]:
        try:
            return {"ok": True, "action": self._safety.undo_action(action_id)}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    def safety_relink_file(self, kind: str, owner_id: str, project_id: str = "") -> dict[str, Any]:
        try:
            selected = self._choose_recovery_file()
            if not selected:
                return {"ok": False, "cancelled": True}
            result = self._safety.relink_file(kind, owner_id, selected, project_id=project_id)
            return {"ok": True, **result}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "safety"}

    def workspace_recent_projects(self) -> dict[str, Any]:
        return {"ok": True, "projects": self._workspaces.recent_projects()}

    def security_snapshot(self) -> dict[str, Any]:
        try:
            service = self._security
            return {"ok": True, **(service.health_snapshot() if service is not None else {"ready": False})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "security"}

    def performance_snapshot(self) -> dict[str, Any]:
        try:
            service = self._performance
            return {"ok": True, **(service.snapshot() if service is not None else {"ready": False})}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc), "error_type": "performance"}

    # Community / About ----------------------------------------------------
    def community_state(self) -> dict[str, Any]:
        settings = self.app.settings
        return {
            "ok": True,
            "developer": "NQP – FPT Student",
            "reminder_enabled": bool(settings.get("community.support_prompt_enabled", True)),
            "cooldown_seconds": 12 * 60 * 60,
            "links": {
                "facebook": "https://web.facebook.com/groups/1045183591490275",
                "zalo": "https://zalo.me/g/v8tyhjlrnj62ezcuzbtv",
            },
        }

    def community_set_reminder(self, enabled: bool) -> dict[str, Any]:
        self.app.settings.set("community.support_prompt_enabled", bool(enabled), persist=False)
        self.app.settings.save()
        return {"ok": True, "reminder_enabled": bool(enabled)}

    def community_should_prompt(self, kind: str, completion_key: str) -> dict[str, Any]:
        settings = self.app.settings
        enabled = bool(settings.get("community.support_prompt_enabled", True))
        if not enabled:
            return {"ok": True, "show": False, "reason": "disabled"}
        now = int(time.time())
        key = str(completion_key or "").strip()[:500]
        if not key:
            return {"ok": True, "show": False, "reason": "missing_key"}
        previous_key = str(settings.get("community.support_last_completion_key", "") or "")
        if previous_key == key:
            return {"ok": True, "show": False, "reason": "duplicate"}
        try:
            last_at = int(float(settings.get("community.support_last_prompt_at", 0) or 0))
        except (TypeError, ValueError):
            last_at = 0
        qr = Path(__file__).resolve().parent / "assets" / "community" / "luna_banh_mi_qr.jpeg"
        if not qr.is_file():
            return {"ok": True, "show": False, "reason": "no_qr"}  # source checkout: the QR is not published
        cooldown = 12 * 60 * 60
        if last_at and now - last_at < cooldown:
            return {"ok": True, "show": False, "reason": "cooldown", "retry_after": cooldown - (now - last_at)}
        settings.set("community.support_last_prompt_at", now, persist=False)
        settings.set("community.support_last_completion_key", key, persist=False)
        settings.set("community.support_last_completion_kind", str(kind or "task")[:80], persist=False)
        settings.save()
        return {"ok": True, "show": True, "kind": str(kind or "task")[:80]}

    def community_open_link(self, target: str) -> dict[str, Any]:
        links = {
            "facebook": "https://web.facebook.com/groups/1045183591490275",
            "zalo": "https://zalo.me/g/v8tyhjlrnj62ezcuzbtv",
        }
        key = str(target or "").strip().lower()
        url = links.get(key)
        if not url:
            return {"ok": False, "error": "Liên kết cộng đồng không hợp lệ."}
        try:
            opened = bool(webbrowser.open(url, new=2, autoraise=True))
            return {"ok": True, "opened": opened, "url": url}
        except Exception as exc:
            return {"ok": False, "error": self._safe_error(exc)}

    # Window controls ------------------------------------------------------
    def window_minimize(self) -> dict[str, Any]:
        self._window_action("minimize")
        return {"ok": True}

    def window_toggle_maximize(self) -> dict[str, Any]:
        state = self._window_action("toggle_maximize")
        return {"ok": True, "maximized": bool(state)}

    def window_close(self) -> dict[str, Any]:
        self._window_action("close")
        return {"ok": True}
