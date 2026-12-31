from __future__ import annotations

import re
import time
import uuid
from pathlib import Path
from threading import RLock

from app.security.policy import safe_error
from typing import Any

from .errors import VoiceConfigurationError, VoiceProviderUnavailable
from .models import VoiceSynthesisRequest
from .repository import VoiceRepository
from .windows_sapi_provider import WindowsSapiProvider
from .production_service import VoiceProductionService
from .quick_service import VoiceQuickService
from .multi_voice_service import MultiVoiceService
from .multilingual_service import MultilingualVoiceService
from .clone_service import VoiceCloneService
from .performance import catalog as performance_catalog, provider_settings as performance_provider_settings
from .online_market import OnlineVoiceMarket


class VoiceStudioService:
    """Provider-neutral Voice Studio public boundary.

    P016 owns catalog/preview/profile configuration only. Persistent sequential
    Story-part generation is intentionally left to P017.
    """

    def __init__(self, app, *, providers=None) -> None:
        self.app = app
        self.db = app.database
        self.events = app.events
        self.repo = VoiceRepository(self.db)
        self._providers: dict[str, Any] = {}
        self._lock = RLock()
        self._started = False
        self.production = VoiceProductionService(app, self)
        self.quick = VoiceQuickService(app, self)
        self.multi = MultiVoiceService(app, self)
        self.multilingual = MultilingualVoiceService(app, self)
        self.clone = VoiceCloneService(app, self)
        self.online_market = OnlineVoiceMarket(app, self)
        for provider in (providers or (WindowsSapiProvider(),)):
            self.register_provider(provider)

    @property
    def stories(self):
        return self.app.services.get("story_projects")

    @property
    def workspaces(self):
        return self.app.services.get("workspace_manager")

    def register_provider(self, provider, *, replace: bool = False) -> None:
        provider_id = str(getattr(provider, "provider_id", "") or "").strip().lower()
        if not provider_id:
            raise ValueError("Voice provider cần provider_id.")
        with self._lock:
            if provider_id in self._providers and not replace:
                raise KeyError(f"Voice provider đã tồn tại: {provider_id}")
            self._providers[provider_id] = provider

    def start(self) -> None:
        self.repo.ensure_schema()
        self.quick.start()
        self.multi.start()
        self.multilingual.start()
        self.clone.start()
        self.production.start()
        self._started = True

    def stop(self) -> None:
        self.production.stop()
        self.clone.stop()
        self.multilingual.stop()
        self.multi.stop()
        self.quick.stop()
        with self._lock:
            providers = tuple(self._providers.values())
        for provider in providers:
            active = getattr(provider, "active_request_ids", None)
            if callable(active):
                for request_id in active():
                    try: provider.cancel(request_id)
                    except Exception: pass
            shutdown = getattr(provider, "shutdown", None)
            if callable(shutdown):
                try: shutdown()
                except Exception: pass
        self._started = False

    CLONE_PROVIDER = "luna_clone_hq"

    def route_provider(self, provider_id: str, voice_id: str) -> str:
        """Giọng clone nằm chung kho với giọng thường: mọi thao tác theo voice_id 'clone-…' tự đi tới engine Clone."""
        key = str(provider_id or "").strip().lower()
        if str(voice_id or "").startswith("clone-") and key in {"", "luna_voice"}:
            return self.CLONE_PROVIDER
        return key

    def provider(self, provider_id: str):
        key = str(provider_id or "").strip().lower()
        with self._lock:
            provider = self._providers.get(key)
        if provider is None:
            raise VoiceConfigurationError(f"Voice provider không tồn tại: {provider_id}")
        return provider

    def providers_snapshot(self) -> list[dict[str, Any]]:
        result = []
        with self._lock:
            providers = tuple(self._providers.values())
        for provider in providers:
            try:
                caps = provider.capabilities().as_dict()
            except Exception as exc:
                caps = {"provider_id": provider.provider_id, "display_name": provider.provider_id, "available": False, "preview": False, "synthesize": False, "cancel": False, "output_formats": [], "settings": {}, "error": safe_error(exc)}
            result.append(caps)
        return result

    def test_provider(self, provider_id: str) -> dict[str, Any]:
        try:
            return self.provider(provider_id).test_connection()
        except Exception as exc:
            return {"ok": False, "provider_id": provider_id, "error": safe_error(exc)}

    @staticmethod
    def _matches(value: str, wanted: str) -> bool:
        return not wanted or str(value or "").lower() == str(wanted).lower()

    def catalog(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        provider_id = str(payload.get("provider_id") or self.app.settings.get("voice.provider", "") or "windows_sapi").strip().lower()
        provider = self.provider(provider_id)
        caps = provider.capabilities()
        if not caps.available:
            return {"provider": caps.as_dict(), "voices": [], "filters": {"languages": [], "locales": [], "countries": [], "genders": [], "styles": []}, "total": 0}
        voices = [item.as_dict() for item in provider.list_voices(force_refresh=bool(payload.get("force_refresh")))]
        if provider_id == "luna_voice":
            # Giọng clone đã lưu hiện như thẻ giọng bình thường trong kho (Tất cả / Đã tải / Yêu thích / Gần đây).
            try:
                voices.extend(item.as_dict() for item in self.provider(self.CLONE_PROVIDER).list_voices())
            except Exception:
                pass
        for voice in voices:
            meta = dict(voice.get("metadata") or {})
            voice["installed"] = bool(meta.get("installed", True))
            voice["downloadable"] = bool(meta.get("downloadable", False))
            voice["download_bytes"] = int(meta.get("download_bytes") or 0)
            voice["download_label"] = str(meta.get("download_label") or "")
            voice["engine"] = str(meta.get("engine") or "")
            voice["source_provider"] = str(meta.get("source_provider") or provider_id)
            voice["is_clone"] = bool(meta.get("private_clone"))
            voice["license_note"] = str(meta.get("license_note") or "")
            voice["availability"] = str(meta.get("availability") or ("installed" if voice["installed"] else ("downloadable" if voice["downloadable"] else "unavailable")))
            voice["unavailable_reason"] = str(meta.get("unavailable_reason") or "")
        favorites = self.repo.favorite_keys()
        recent = self.repo.recent_map(50)
        for voice in voices:
            key = (self.route_provider(provider_id, str(voice.get("voice_id") or "")), str(voice.get("voice_id") or ""))
            voice["favorite"] = key in favorites
            voice["recent_at"] = float((recent.get(key) or {}).get("last_used_at") or 0.0)
            voice["recent_use_count"] = int((recent.get(key) or {}).get("use_count") or 0)
        all_voices = list(voices)
        query = str(payload.get("query") or "").strip().lower()
        language = str(payload.get("language") or "").strip().lower()
        locale = str(payload.get("locale") or "").strip().lower()
        country = str(payload.get("country") or "").strip().lower()
        gender = str(payload.get("gender") or "").strip().lower()
        style = str(payload.get("style") or "").strip().lower()
        availability = str(payload.get("availability", "available") or "all").strip().lower()
        collection = str(payload.get("collection") or "all").strip().lower()
        if query:
            voices = [v for v in voices if query in " ".join([v.get("name", ""), v.get("description", ""), v.get("locale", "")]).lower()]
        if language: voices = [v for v in voices if str(v.get("language") or "").lower() == language]
        if locale: voices = [v for v in voices if str(v.get("locale") or "").lower() == locale]
        if country: voices = [v for v in voices if str(v.get("country") or "").lower() == country]
        if gender: voices = [v for v in voices if str(v.get("gender") or "").lower() == gender]
        if style: voices = [v for v in voices if style in [str(x).lower() for x in v.get("styles") or []]]
        if availability == "installed": voices = [v for v in voices if v.get("installed")]
        elif availability == "downloadable": voices = [v for v in voices if (not v.get("installed")) and v.get("downloadable")]
        elif availability == "unavailable": voices = [v for v in voices if v.get("availability") == "unavailable"]
        elif availability == "available": voices = [v for v in voices if v.get("installed") or v.get("downloadable")]
        if collection == "favorites": voices = [v for v in voices if v.get("favorite")]
        elif collection == "recent": voices = [v for v in voices if float(v.get("recent_at") or 0) > 0]
        voices.sort(key=lambda v: (0 if v.get("favorite") else 1, -float(v.get("recent_at") or 0), 0 if v.get("installed") else 1, str(v.get("name") or "").casefold()))
        filters = {
            "languages": sorted({v.get("language", "") for v in all_voices if v.get("language")}),
            "locales": sorted({v.get("locale", "") for v in all_voices if v.get("locale")}),
            "countries": sorted({v.get("country", "") for v in all_voices if v.get("country")}),
            "genders": sorted({v.get("gender", "") for v in all_voices if v.get("gender")}),
            "styles": sorted({style for v in all_voices for style in (v.get("styles") or [])}),
        }
        return {"provider": caps.as_dict(), "voices": voices, "filters": filters, "total": len(voices), "catalog_total": len(all_voices), "favorites_total": sum(1 for v in all_voices if v.get("favorite")), "recent_total": sum(1 for v in all_voices if float(v.get("recent_at") or 0)>0), "collection": collection}

    def online_voice_sources(self) -> dict[str, Any]:
        return self.online_market.sources()

    def online_voice_search(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.online_market.search(payload or {})

    def online_voice_inspect(self, candidate_id: str) -> dict[str, Any]:
        return self.online_market.inspect(candidate_id)

    def online_voice_import_url(self, url: str) -> dict[str, Any]:
        return self.online_market.inspect_url(url)

    def online_voice_install(self, variant_id: str) -> dict[str, Any]:
        return self.online_market.install(variant_id)

    def online_voice_feed(self) -> dict[str, Any]:
        return self.online_market.live.feed()

    def online_voice_check_now(self) -> dict[str, Any]:
        return self.online_market.live.check_now()

    def online_voice_apply_update(self, voice_id: str) -> dict[str, Any]:
        return self.online_market.live.apply_update(voice_id)

    def online_voice_install_status(self, job_id: str) -> dict[str, Any]:
        return self.online_market.install_status(job_id)

    def set_favorite(self, provider_id: str, voice_id: str, favorite: bool | None = None) -> dict[str, Any]:
        # Validate the voice before persisting a user preference.
        provider_id = self.route_provider(provider_id, voice_id)
        self._voice(provider_id, voice_id)
        target = (not self.repo.is_favorite(provider_id, voice_id)) if favorite is None else bool(favorite)
        self.repo.set_favorite(provider_id, voice_id, target)
        return {"provider_id": provider_id, "voice_id": voice_id, "favorite": target}

    def collections(self) -> dict[str, Any]:
        return {"favorites": len(self.repo.favorite_keys()), "recent": len(self.repo.recent_map(50))}

    def _voice(self, provider_id: str, voice_id: str) -> tuple[Any, dict[str, Any]]:
        provider = self.provider(self.route_provider(provider_id, voice_id))
        caps = provider.capabilities()
        if not caps.available:
            raise VoiceProviderUnavailable(caps.error)
        for voice in provider.list_voices():
            if voice.voice_id == voice_id:
                return provider, voice.as_dict()
        raise VoiceConfigurationError("Voice không còn tồn tại trong catalog hiện tại; hãy Refresh Catalog và chọn lại.")

    @staticmethod
    def _normalize_setting(rule: dict[str, Any], value: Any):
        kind = str(rule.get("type") or "")
        if kind == "range":
            try: number = float(value)
            except (TypeError, ValueError): number = float(rule.get("default") or 0)
            low = float(rule.get("min", number)); high = float(rule.get("max", number))
            number = max(low, min(high, number))
            step = float(rule.get("step") or 1)
            if step >= 1: return int(round(number))
            return round(number, 3)
        if kind == "select":
            options = [str(x) for x in rule.get("options") or []]
            candidate = str(value or rule.get("default") or "")
            return candidate if candidate in options else (options[0] if options else candidate)
        return value

    def normalize_settings(self, capabilities, payload: dict[str, Any] | None) -> dict[str, Any]:
        source = payload or {}
        result = {}
        for key, rule in dict(capabilities.settings).items():
            result[key] = self._normalize_setting(dict(rule), source.get(key, rule.get("default")))
        return result

    def _preview_dir(self) -> Path:
        current = self.workspaces.current_workspace()
        if not current or not current.get("exists"):
            raise VoiceConfigurationError("Hãy tạo hoặc Relink Workspace trước khi preview Voice.")
        path = Path(current["path"]) / "Voice" / "_previews"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _prune_previews(self, keep: int = 20) -> None:
        folder = self._preview_dir()
        files = sorted((p for p in folder.glob("preview-*.*") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[keep:]:
            try: old.unlink()
            except OSError: pass

    def preview(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        provider_id = str(payload.get("provider_id") or "").strip().lower()
        voice_id = str(payload.get("voice_id") or "").strip()
        text = " ".join(str(payload.get("text") or "").split()).strip()
        if not provider_id or not voice_id:
            raise VoiceConfigurationError("Hãy chọn Provider và Voice trước khi Preview.")
        if not text:
            raise VoiceConfigurationError("Hãy nhập nội dung Preview.")
        if len(text) > 600:
            raise VoiceConfigurationError("Voice Preview giới hạn 600 ký tự để tránh tạo audio dài ngoài ý muốn.")
        provider_id = self.route_provider(provider_id, voice_id)
        provider, voice = self._voice(provider_id, voice_id)
        caps = provider.capabilities()
        if not caps.preview:
            raise VoiceConfigurationError("Provider này không hỗ trợ Preview.")
        output_format = str(payload.get("output_format") or (caps.output_formats[0] if caps.output_formats else "")).lower()
        if output_format not in caps.output_formats:
            raise VoiceConfigurationError("Output format không được provider hỗ trợ.")
        settings = self.normalize_settings(caps, payload.get("settings") or {})
        request_id = f"preview-{uuid.uuid4().hex}"
        output_path = self._preview_dir() / f"{request_id}.{output_format}"
        result = provider.synthesize(VoiceSynthesisRequest(request_id, voice_id, voice["name"], text, output_path, output_format, settings, 45.0))
        self._prune_previews()
        self.events.publish("voice.preview.completed", {"request_id": request_id, "provider_id": provider_id, "voice_id": voice_id})
        return {"request_id": request_id, "audio_uri": result.output_path.resolve().as_uri(), "voice": voice, "settings": settings, "result": result.as_dict()}

    def cancel_preview(self, provider_id: str, request_id: str) -> dict[str, Any]:
        cancelled = self.provider(provider_id).cancel(request_id)
        return {"request_id": request_id, "cancelled": bool(cancelled)}

    @staticmethod
    def _clean_profile_name(value: Any, fallback: str) -> str:
        name = " ".join(str(value or "").strip().split()) or fallback
        name = re.sub(r"[<>:\"/\\|?*]", " ", name)
        return " ".join(name.split())[:100] or fallback

    def save_profile(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        project = self.stories.detail(project_id)
        provider_id = str(payload.get("provider_id") or "").strip().lower()
        voice_id = str(payload.get("voice_id") or "").strip()
        provider, voice = self._voice(provider_id, voice_id)
        caps = provider.capabilities()
        output_format = str(payload.get("output_format") or (caps.output_formats[0] if caps.output_formats else "")).lower()
        if output_format not in caps.output_formats:
            raise VoiceConfigurationError("Output format không được provider hỗ trợ.")
        settings = self.normalize_settings(caps, payload.get("settings") or {})
        current = self.workspaces.current_workspace()
        assert current is not None
        fallback = f"{voice['name']} · {voice.get('locale') or 'Voice'}"
        profile = self.repo.create_profile(
            workspace_id=current["workspace_id"], project_id=project_id,
            name=self._clean_profile_name(payload.get("name"), fallback), provider_id=provider_id,
            voice=voice, settings=settings, output_format=output_format, preferred=bool(payload.get("preferred", True)),
        )
        voice_doc = {
            "preferred_profile_id": profile["profile_id"] if profile.get("preferred") else (self.repo.preferred(project_id) or {}).get("profile_id", ""),
            "provider_id": profile["provider_id"],
            "voice_id": profile["voice_id"],
            "voice_name": profile["voice_name"],
            "locale": profile["locale"],
            "settings": profile["settings"],
            "output_format": profile["output_format"],
            "profile_revision": profile["revision"],
            "configured_at": time.time(),
        }
        self.stories.save_document(project_id, "voice", voice_doc, state="CONFIGURED")
        self.app.settings.set("voice.provider", provider_id)
        self.events.publish("voice.profile.saved", {"project_id": project_id, "profile_id": profile["profile_id"], "provider_id": provider_id})
        return profile

    def profiles(self, project_id: str) -> dict[str, Any]:
        self.stories.detail(project_id)
        profiles = self.repo.list_profiles(project_id)
        return {"profiles": profiles, "preferred": next((item for item in profiles if item.get("preferred")), None)}

    def set_preferred(self, project_id: str, profile_id: str) -> dict[str, Any]:
        self.stories.detail(project_id)
        profile = self.repo.set_preferred(project_id, profile_id)
        if not profile:
            raise VoiceConfigurationError("Không tìm thấy Voice Profile trong Story Project này.")
        doc = {
            "preferred_profile_id": profile["profile_id"], "provider_id": profile["provider_id"], "voice_id": profile["voice_id"],
            "voice_name": profile["voice_name"], "locale": profile["locale"], "settings": profile["settings"],
            "output_format": profile["output_format"], "profile_revision": profile["revision"], "configured_at": time.time(),
        }
        self.stories.save_document(project_id, "voice", doc, state="CONFIGURED")
        return profile

    def snapshot(self, project_id: str | None = None) -> dict[str, Any]:
        current_workspace = self.workspaces.current_workspace()
        if current_workspace and current_workspace.get("exists"):
            project_snapshot = self.stories.list_projects()
            projects = project_snapshot.get("projects") or []
            current_id = project_id or project_snapshot.get("current_project_id") or ""
            if current_id and not any(item.get("project_id") == current_id for item in projects):
                current_id = project_snapshot.get("current_project_id") or ""
            profiles = self.profiles(current_id) if current_id else {"profiles": [], "preferred": None}
        else:
            projects = []
            current_id = ""
            profiles = {"profiles": [], "preferred": None}
        providers = self.providers_snapshot()
        selected_provider = str(self.app.settings.get("voice.provider", "") or "")
        if not selected_provider or not any(item["provider_id"] == selected_provider for item in providers):
            selected_provider = providers[0]["provider_id"] if providers else ""
        return {"providers": providers, "selected_provider": selected_provider, "projects": projects, "current_project_id": current_id, **profiles}


    # Simple Voice Studio V2 façade --------------------------------------
    def quick_sources(self, project_id: str) -> dict[str, Any]:
        return self.quick.project_sources(project_id)

    def quick_source_preview(self, project_id: str, relpath: str) -> dict[str, Any]:
        return self.quick.project_source_preview(project_id, relpath)

    def quick_start(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.quick.start_generation(project_id, payload or {})

    def quick_status(self, run_id: str) -> dict[str, Any]:
        return self.quick.status(run_id)

    def quick_retry(self, run_id: str) -> dict[str, Any]:
        return self.quick.retry(run_id)

    def warm_voice(self, provider_id: str, voice_id: str) -> None:
        """Nạp sẵn model của giọng vào worker để lần tạo đầu tiên không phải chờ nạp model."""
        provider = self.provider(provider_id)
        manager = getattr(provider, "_manager", None)
        if manager is not None and hasattr(manager, "warm_voice"):
            entry = None
            try:
                entry = provider._entry(voice_id)  # chỉ làm nóng giọng đã cài
            except Exception:
                entry = None
            if entry and (entry.get("installed") or entry.get("verifiedReady")):
                manager.warm_voice(voice_id)

    def quick_latest(self, project_id: str = "") -> dict[str, Any] | None:
        return self.quick.latest(project_id)

    def quick_prepare_handoff(self, project_id: str, mode: str = "full") -> dict[str, Any]:
        return self.quick.prepare_project_handoff(project_id, mode)

    def quick_handoff(self, project_id: str) -> dict[str, Any]:
        return self.quick.project_handoff(project_id)

    def quick_record_handoff_runs(self, project_id: str, run_ids: list[str]) -> dict[str, Any]:
        return self.quick.record_handoff_runs(project_id, run_ids)

    # Multi-Voice & Smart Speaker façade (V17) --------------------------
    def multi_analyze(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.multi.analyze(project_id, payload or {})

    def multi_analysis_status(self, analysis_id: str) -> dict[str, Any]:
        return self.multi.analysis_status(analysis_id)

    def multi_update_segments(self, analysis_id: str, updates: list[dict[str, Any]]) -> dict[str, Any]:
        return self.multi.update_segments(analysis_id, updates or [])

    def multi_start(self, analysis_id: str, voice_map: dict[str, Any], settings: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.multi.start_generation(analysis_id, voice_map or {}, settings or {})

    def multi_status(self, run_id: str) -> dict[str, Any]:
        return self.multi.run_status(run_id)

    # Multi-Voice V24 manual + memory -----------------------------------
    def multi_manual_prepare(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.multi.manual_prepare(project_id, payload or {})

    def multi_speaker_memory(self, project_id: str) -> dict[str, Any]:
        return self.multi.speaker_memory(project_id)

    # N-language line-by-line voice --------------------------------------
    def multilingual_preview(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.multilingual.preview(payload or {})

    def multilingual_start(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.multilingual.start_generation(project_id, payload or {})

    def multilingual_status(self, run_id: str) -> dict[str, Any]:
        return self.multilingual.status(run_id)

    # Voice Performance + Clone HQ façade (V20) -------------------------
    def performance_presets(self) -> dict[str, Any]:
        return {"presets": performance_catalog(), "default": "storytelling"}

    def performance_settings(self, provider_id: str, preset_id: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        caps = self.provider(provider_id).capabilities()
        if not caps.available and provider_id != "luna_clone_hq":
            raise VoiceProviderUnavailable(caps.error or "Voice provider chưa sẵn sàng.")
        settings = performance_provider_settings(preset_id, dict(caps.settings), overrides or {})
        normalized = self.normalize_settings(caps, settings)
        preset = next((item for item in performance_catalog() if item.get("id") == preset_id), None)
        return {"preset_id": preset_id or "storytelling", "preset": preset or performance_catalog()[0], "settings": normalized}

    def clone_engine_status(self) -> dict[str, Any]:
        return self.clone.engine_status()

    def clone_install_engine(self) -> dict[str, Any]:
        return self.clone.install_engine()

    def clone_engine_job_status(self, job_id: str) -> dict[str, Any]:
        return self.clone.job_status(job_id)

    def clone_max_status(self, language: str = "vi") -> dict[str, Any]:
        return self.clone.max_status(language)

    def clone_max_download(self, model_id: str) -> dict[str, Any]:
        return self.clone.max_download(model_id)

    def clone_max_delete(self, model_id: str) -> dict[str, Any]:
        return self.clone.max_delete(model_id)

    def clone_create_draft(self, sample_path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.clone.create_draft(sample_path, payload or {})

    def clone_update_draft(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.clone.update_draft(draft_id, payload or {})

    def clone_start_test(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.clone.start_test(draft_id, payload or {})

    def clone_test_status(self, job_id: str) -> dict[str, Any]:
        return self.clone.test_status(job_id)

    def clone_cancel_test(self, job_id: str) -> dict[str, Any]:
        return self.clone.cancel_test(job_id)

    def clone_promote(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.clone.promote(draft_id, payload or {})

    def clone_cancel(self, draft_id: str) -> dict[str, Any]:
        return self.clone.cancel_draft(draft_id)

    # Sequential Voice Production façade (P017) --------------------------
    def production_snapshot(self, project_id: str, run_id: str | None = None) -> dict[str, Any]:
        return self.production.snapshot(project_id, run_id=run_id)

    def production_start(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.production.start_generation(project_id, payload or {})

    def production_pause(self, run_id: str) -> dict[str, Any]:
        return self.production.pause(run_id)

    def production_resume(self, run_id: str) -> dict[str, Any]:
        return self.production.resume(run_id)

    def production_cancel(self, run_id: str) -> dict[str, Any]:
        return self.production.cancel(run_id)

    def production_retry_part(self, run_id: str, part_number: int) -> dict[str, Any]:
        return self.production.retry_part(run_id, part_number)

    def production_regenerate_part(self, run_id: str, part_number: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.production.regenerate_part(run_id, part_number, payload or {})

    def production_integrity(self, run_id: str) -> dict[str, Any]:
        return self.production.integrity(run_id)

    def production_set_preferred_final(self, project_id: str, final_voice_id: str) -> dict[str, Any]:
        return self.production.set_preferred_final(project_id, final_voice_id)

    def install_voice(self, provider_id: str, voice_id: str) -> dict[str, Any]:
        provider = self.provider(provider_id)
        action = getattr(provider, "install_voice_async", None)
        if not callable(action):
            raise VoiceConfigurationError("Provider này không hỗ trợ tải giọng theo nhu cầu.")
        return action(voice_id)

    def install_status(self, provider_id: str, job_id: str) -> dict[str, Any]:
        provider = self.provider(provider_id)
        action = getattr(provider, "install_status", None)
        if not callable(action):
            raise VoiceConfigurationError("Provider này không có trạng thái tải giọng.")
        return action(job_id)

    def delete_voice(self, provider_id: str, voice_id: str) -> dict[str, Any]:
        provider_id = self.route_provider(provider_id, voice_id)
        if str(provider_id or "").strip().lower() == "luna_clone_hq":
            result = self.clone.delete_voice(voice_id)
            try:
                self.repo.set_favorite(provider_id, voice_id, False)
            except Exception:
                pass
            return result
        provider = self.provider(provider_id)
        action = getattr(provider, "delete_voice", None)
        if not callable(action):
            raise VoiceConfigurationError("Provider này không hỗ trợ xóa giọng đã tải.")
        return action(voice_id)

    def sync_voice_catalog(self, provider_id: str) -> dict[str, Any]:
        provider = self.provider(provider_id)
        action = getattr(provider, "sync_catalog_async", None)
        if not callable(action):
            raise VoiceConfigurationError("Provider này không cần đồng bộ catalog riêng.")
        return action()

    def core_storage(self) -> dict[str, Any]:
        provider=self.provider("luna_voice")
        action=getattr(provider,"storage_snapshot",None)
        if not callable(action): return {"root":"","total_bytes":0,"models_bytes":0,"runtimes_bytes":0,"cache_bytes":0,"installed_voices":0,"catalog_voices":0,"shared_between_apps":False}
        return action()

    def health_snapshot(self) -> dict[str, Any]:
        providers = self.providers_snapshot()
        return {"ready": self._started, "providers": len(providers), "available_providers": sum(1 for item in providers if item.get("available")), "provider_ids": [item.get("provider_id") for item in providers], "production": self.production.health_snapshot()}
