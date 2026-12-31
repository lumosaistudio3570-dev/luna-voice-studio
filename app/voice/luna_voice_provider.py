from __future__ import annotations

import os
import json
import shutil
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any

from .download_size import describe
from .quality_gate import QualityGate, inspect_wav, sample_for
from .errors import VoiceProviderUnavailable, VoiceSynthesisError
from .models import VoiceCapabilities, VoiceDescriptor, VoiceSynthesisRequest, VoiceSynthesisResult


class LunaVoiceLibraryProvider:
    """Adapter that embeds the user's LUNA Voice engine into Story Studio.

    The provider is intentionally lazy. Drawing Story Studio never installs a
    runtime or downloads a model. Runtime/model downloads happen only after the
    user explicitly presses "Tải giọng".
    """

    provider_id = "luna_voice"

    def __init__(self, app) -> None:
        self.app = app
        # One portable shared Voice Core for Story Studio + standalone Voice Studio.
        # Windows uses %LOCALAPPDATA%/LUNA/VoiceCore, macOS ~/Library/Application Support/LUNA/VoiceCore.
        if not os.environ.get("LUNA_VOICE_CORE_ROOT", "").strip():
            local=os.environ.get("LOCALAPPDATA", "").strip()
            if local:
                core=Path(local) / "LUNA" / "VoiceCore"
            else:
                core=Path(app.paths.user_data) / "voice_core_shared"
            os.environ["LUNA_VOICE_CORE_ROOT"] = str(core.resolve(strict=False))
        self._seed_catalog()
        from app.voice_luna.core.settings import Settings
        from app.voice_luna.core.process_manager import ProcessRegistry
        from app.voice_luna.providers.manager import ProviderManager
        self._settings = Settings()
        self._registry = ProcessRegistry()
        self._manager = ProviderManager(self._settings, self._registry)
        self._jobs: dict[str, dict[str, Any]] = {}
        self._jobs_lock = threading.RLock()
        self._catalog_lock = threading.RLock()
        self._install_lock = threading.Lock()
        from app.voice_luna.core.paths import CONFIG
        self._quality = QualityGate(CONFIG / "voice_quality_v1.json")

    def _seed_catalog(self) -> None:
        # Seed the shared Voice Core, not Story Studio private USER DATA.
        from app.voice_luna.core.paths import DATA
        target = Path(DATA) / "piper_catalog.json"
        source = Path(__file__).resolve().parents[1] / "voice_luna" / "resources" / "piper_catalog.json"
        if not source.is_file():
            return
        # Newer bundled catalogs may add portable languages/voices. Merge by ID
        # instead of overwriting models a user already downloaded.
        existing=[]
        if target.is_file():
            try:
                import json
                existing=json.loads(target.read_text(encoding="utf-8"))
                if not isinstance(existing,list): existing=[]
            except Exception: existing=[]
        try:
            import json
            bundled=json.loads(source.read_text(encoding="utf-8"))
        except Exception:
            bundled=[]
        by={str(x.get("id") or ""):dict(x) for x in existing if isinstance(x,dict) and x.get("id")}
        changed=not target.is_file()
        for row in bundled if isinstance(bundled,list) else []:
            if not isinstance(row,dict) or not row.get("id"): continue
            rid=str(row.get("id"))
            if rid not in by:
                by[rid]=dict(row); changed=True
            else:
                old=by[rid]
                # Refresh bundled metadata/URLs while preserving local install paths.
                # Mark the seed as changed when metadata changed; older builds used to
                # update only in memory and then skip writing the refreshed snapshot.
                before=dict(old)
                keep={k:old.get(k) for k in ("legacyModelPath","resolvedModelPath","installed") if k in old}
                old.update(row); old.update({k:v for k,v in keep.items() if v not in (None,"")})
                if old != before:
                    changed=True
        if changed or not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            payload=json.dumps(list(by.values()),ensure_ascii=False,indent=2)
            target.write_text(payload,encoding="utf-8")
            # Small compatibility mirror for older Story Studio diagnostics/tests;
            # models/runtimes still live only in the shared Voice Core.
            try:
                legacy_catalog=Path(self.app.paths.user_data)/"voice_engine"/"piper_catalog.json"
                legacy_catalog.parent.mkdir(parents=True,exist_ok=True)
                legacy_catalog.write_text(payload,encoding="utf-8")
            except Exception:pass

    def capabilities(self) -> VoiceCapabilities:
        return VoiceCapabilities(
            self.provider_id,
            "LUNA Voice Library",
            True,
            preview=True,
            synthesize=True,
            cancel=False,
            output_formats=("wav",),
            settings={
                "speed": {"type": "range", "min": 0.82, "max": 1.18, "step": 0.01, "default": 1.0, "label": "Tốc độ đọc"},
            },
            error="",
        )

    @staticmethod
    def _locale(entry: dict[str, Any]) -> str:
        raw = str(entry.get("language") or entry.get("locale") or "").replace("_", "-")
        return raw

    @staticmethod
    def _language(locale: str) -> str:
        return str(locale or "").split("-", 1)[0].lower()

    @staticmethod
    def _download_label(entry: dict[str, Any]) -> str:
        label = str(entry.get("downloadLabel") or "").strip()
        if label:
            return label
        size = int(entry.get("downloadBytes") or 0)
        if not size:
            return ""
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"~{value:.0f} {unit}" if unit != "GB" else f"~{value:.1f} {unit}"
            value /= 1024
        return ""

    def _entries(self) -> list[dict[str, Any]]:
        with self._catalog_lock:
            rows=[dict(item) for item in self._manager.voices()]
            return [r for r in rows if self._offline_allowed(r.get("id"))]

    @staticmethod
    def _offline_allowed(voice_id):
        if os.environ.get("LUNA_OFFLINE_RELEASE")!="1":return True
        return str(voice_id) in json.loads(os.environ.get("LUNA_OFFLINE_VOICE_IDS","[]"))

    @staticmethod
    def _is_downloadable_entry(row: dict[str, Any]) -> bool:
        source = str(row.get("provider") or "").lower()
        if bool(row.get("installed")):
            return True
        if source == "piper":
            files = dict(row.get("files") or {})
            if str(row.get("sourceKind") or "") in {"hf_repo_folder", "hf_repo_file", "online_url_file"}:
                # Reliability rule: third-party Store cards must be explicitly
                # verified as anonymously downloadable. Installed voices remain usable.
                return (
                    bool(row.get("downloadReady", bool(files.get("onnx"))))
                    and bool(files.get("onnx"))
                    and bool(row.get("publicDownloadVerified"))
                    and bool(row.get("publicDownloadNoToken"))
                )
            return bool(row.get("downloadReady", bool(files.get("onnx")))) and bool(files.get("onnx")) and bool(files.get("config"))
        if source == "kokoro":
            from app.voice_luna.providers.kokoro.catalog import has_zh_install_route, has_en_install_route
            if has_zh_install_route(row) or has_en_install_route(row):
                return True
            return (
                bool(row.get("downloadReady"))
                and bool(row.get("pack"))
                and bool(row.get("voice_key"))
                and bool(row.get("publicDownloadVerified"))
                and bool(row.get("publicDownloadNoToken"))
            )
        if source == "voicevox":
            # VOICEVOX owns one shared official package. Catalog entries are only
            # offered when its provider exposes a portable installer.
            return bool(row.get("downloadReady", True))
        if source == "vieneu":
            # Fixed provider-owned installer, not arbitrary external repo. Actual readiness still requires WAV PASS.
            return bool(row.get("downloadReady") and row.get("officialInstallRoute") and row.get("sourceRepo") in {"pnnbao-ump/VieNeu-TTS-v3-Turbo", "pnnbao-ump/VieNeu-TTS-v3-Nano"})
        if source == "zerotts":
            return (
                bool(row.get("downloadReady", True))
                and bool(row.get("voice_key"))
                and bool(row.get("publicDownloadVerified"))
                and bool(row.get("publicDownloadNoToken"))
            )
        if source == "supertonic":
            return (
                bool(row.get("downloadReady", True))
                and bool(row.get("voice_key"))
                and bool(row.get("publicDownloadVerified"))
                and bool(row.get("publicDownloadNoToken"))
            )
        return False

    @staticmethod
    def _styles(row: dict[str, Any]) -> tuple[str, ...]:
        raw = row.get("styles")
        if isinstance(raw, (list, tuple)):
            values = [str(x).strip() for x in raw if str(x).strip()]
        else:
            style = str(row.get("style") or row.get("category") or "").strip()
            values = [x.strip() for x in style.split("·") if x.strip()]
        # Keep order, remove duplicate chips.
        return tuple(dict.fromkeys(values))

    def list_voices(self, *, force_refresh: bool = False) -> list[VoiceDescriptor]:
        # force_refresh only re-checks installed models; it never causes a network
        # catalog sync. Downloads must remain explicit user actions.
        rows = self._entries()
        result: list[VoiceDescriptor] = []
        seen = set()
        for row in rows:
            voice_id = str(row.get("id") or "").strip()
            name = str(row.get("label") or row.get("displayName") or row.get("name") or voice_id).strip()
            if not voice_id or not name or voice_id in seen:
                continue
            seen.add(voice_id)
            # No placeholder cards. Keep the original provider catalog for migration.
            if not self._is_downloadable_entry(row):
                continue
            locale = self._locale(row)
            try: preview_sample = sample_for(locale)
            except ValueError: continue
            source_provider = str(row.get("provider") or "").lower()
            model_present = bool(row.get("installed"))
            quality = self._quality.result(row) if model_present else {}
            installed = self._quality.ready(row)
            downloadable = self._is_downloadable_entry(row)
            needs_test = model_present and not installed
            availability = "installed" if installed else ("downloadable" if downloadable else "unavailable")
            if availability != "unavailable":
                unavailable_reason = ""
            elif not installed and source_provider in {"piper","kokoro","vieneu","zerotts","supertonic"}:
                unavailable_reason = "Nguồn tải chưa được LUNA xác minh ẩn danh (không token) end-to-end; card bị chặn khỏi Kho chưa tải."
            else:
                unavailable_reason = "Giọng này chưa có gói model portable hoàn chỉnh để tải về dùng local."
            styles = self._styles(row)
            from .sweet_collection import is_candidate
            if is_candidate(row):
                styles = tuple(dict.fromkeys((*styles, "Nữ dễ thương · ứng viên nghe thử")))
            description_parts = [
                str(row.get("languageName") or "").strip(),
                str(row.get("engine") or "").strip(),
                "Đạt kiểm định kỹ thuật" if installed else ("Cần kiểm định lại" if quality.get("status") == "FAIL" else ("Đã có model · cần kiểm định" if needs_test else "Có nguồn tải · chưa kiểm định")),
            ]
            size_details = describe(row)
            result.append(VoiceDescriptor(
                voice_id=voice_id,
                name=name,
                language=self._language(locale),
                locale=locale,
                country=str(row.get("country") or ""),
                gender=str(row.get("gender") or "").lower(),
                styles=styles,
                description=" · ".join(x for x in description_parts if x),
                provider_id=self.provider_id,
                metadata={
                    "source_provider": source_provider,
                    "engine": str(row.get("engine") or source_provider),
                    "installed": installed,
                    "downloadable": downloadable,
                    "download_bytes": int(row.get("downloadBytes") or 0),
                    "download_label": size_details["size_label"],
                    **size_details,
                    "model_present": model_present,
                    "preview_sample": preview_sample,
                    "quality_state": "PASS" if installed else ("FAIL" if quality.get("status") == "FAIL" else "PENDING"),
                    "quality_result": quality,
                    "license_review_required": not bool(row.get("commercialUseVerified")),
                    "shared_pack_voices": int(row.get("sharedPackVoices") or 1),
                    "pack_label": str(row.get("packLabel") or ""),
                    "license_note": str(row.get("licenseNote") or ""),
                    "availability": availability,
                    "store_section": "installed" if installed else ("not_downloaded" if downloadable else "unavailable"),
                    "install_state": "READY" if installed else ("NOT_DOWNLOADED" if downloadable else "UNAVAILABLE"),
                    "unavailable_reason": unavailable_reason,
                    "featured": bool(row.get("featured")),
                    "featured_rank": int(row.get("featuredRank") or 999),
                    "quality_grade": str(row.get("qualityGrade") or ""),
                    "role_hint": str(row.get("roleHint") or ""),
                },
            ))
        result.sort(key=lambda item: (
            not bool(item.metadata.get("installed")),
            not bool(item.metadata.get("featured")),
            int(item.metadata.get("featured_rank") or 999),
            0 if item.language == "vi" else (1 if item.language == "en" else 2),
            item.language, item.name.casefold(),
        ))
        return result

    def test_connection(self) -> dict[str, Any]:
        voices = self.list_voices(force_refresh=True)
        installed = sum(1 for item in voices if bool(item.metadata.get("installed")))
        return {
            "ok": True,
            "provider_id": self.provider_id,
            "capabilities": self.capabilities().as_dict(),
            "voices": len(voices),
            "installed": installed,
            "downloadable": sum(1 for item in voices if bool(item.metadata.get("downloadable"))),
        }

    def _entry(self, voice_id: str) -> dict[str, Any] | None:
        for item in self._entries():
            if str(item.get("id") or "") == str(voice_id):
                return item
        return None

    @staticmethod
    def _duration(path: Path) -> float | None:
        try:
            with wave.open(str(path), "rb") as wf:
                return float(wf.getnframes()) / max(1, wf.getframerate())
        except Exception:
            return None

    def synthesize(self, request: VoiceSynthesisRequest) -> VoiceSynthesisResult:
        if request.output_format.lower() != "wav":
            raise VoiceSynthesisError("LUNA Voice Library hiện xuất WAV để bảo đảm portable và ghép audio ổn định.")
        if not self._offline_allowed(request.voice_id):raise VoiceSynthesisError("Giọng không thuộc gói offline đã kiểm định.")
        lookup = getattr(self._manager, "synthesis_entry", None)
        with self._catalog_lock:
            entry = lookup(request.voice_id) if callable(lookup) else self._entry(request.voice_id)
        if not entry:
            raise VoiceSynthesisError("Không tìm thấy giọng trong LUNA Voice Library.")
        if not bool(entry.get("installed")):
            raise VoiceSynthesisError("Giọng này chưa được tải. Hãy bấm TẢI GIỌNG trước.")
        if not self._quality.ready(entry):
            raise VoiceSynthesisError("Giọng chưa vượt qua kiểm định kỹ thuật. Hãy bấm Kiểm định giọng trong Kho giọng.")
        provider = self._manager.provider_for(request.voice_id)
        request.output_path.parent.mkdir(parents=True, exist_ok=True)
        started = time.time()
        kwargs: dict[str, Any] = {"batch_size": 1, "timeout_seconds": max(180.0, min(600.0, float(request.timeout_seconds or 600.0)))}
        if request.settings.get("_luna_fresh_audio"):
            kwargs["quality_check"] = True
        engine_id = str(getattr(provider, "id", "") or "")
        speed = max(0.82, min(1.18, float(request.settings.get("speed") or 1.0)))
        if engine_id in {"piper", "kokoro"}:
            kwargs["speed"] = speed
        if engine_id == "supertonic":
            kwargs["speed"] = speed
            kwargs["total_steps"] = 10
        if engine_id == "vieneu":
            kwargs.update({
                "style": str(request.settings.get("style") or "tu_nhien"),
                "quality": str(request.settings.get("quality") or "natural"),
            })
        # Technical output gate for every production segment, not only voice
        # installation. If cached audio is damaged, bypass the cache once.
        for attempt in range(2):
            try:
                request.output_path.unlink(missing_ok=True)
                provider.synthesize([{"text": request.text, "out": str(request.output_path)}], request.voice_id, **kwargs)
                metrics = inspect_wav(request.output_path, min_duration=.05, max_duration=None)
                break
            except Exception as exc:
                request.output_path.unlink(missing_ok=True)
                if attempt or kwargs.get("quality_check"):
                    raise VoiceSynthesisError(f"{engine_id or 'TTS'} · {request.voice_name}: {type(exc).__name__}: {exc}") from exc
                # Only restart the engine selected for this request. Revalidate
                # the same output, never substitute voice or weaken quality.
                shutdown = getattr(provider, "shutdown", None)
                if callable(shutdown):
                    try: shutdown()
                    except Exception as restart_error:
                        raise VoiceSynthesisError(f"{engine_id}: {exc}; không phục hồi được worker: {restart_error}") from restart_error
                kwargs = dict(kwargs, quality_check=True)
        return VoiceSynthesisResult(
            request.request_id,
            request.output_path,
            "wav",
            request.output_path.stat().st_size,
            duration_seconds=metrics["duration_seconds"],
            provider_metadata={
                "engine": str(entry.get("provider") or "luna_voice"),
                "elapsed_seconds": round(time.time() - started, 3),
            },
        )

    def cancel(self, request_id: str) -> bool:
        return False

    def _set_job(self, job_id: str, **values: Any) -> dict[str, Any]:
        with self._jobs_lock:
            row = self._jobs.setdefault(job_id, {"job_id": job_id, "status": "QUEUED", "progress": 0, "message": "Đang chờ"})
            row.update(values)
            row["updated_at"] = time.time()
            return dict(row)

    def install_voice_async(self, voice_id: str) -> dict[str, Any]:
        entry = self._entry(voice_id)
        if not entry:
            raise VoiceProviderUnavailable("Không tìm thấy giọng cần tải.")
        if self._quality.ready(entry):
            return {"job_id": "", "status": "COMPLETED", "progress": 100, "message": "Giọng đã đạt kiểm định kỹ thuật.", "voice_id": voice_id, "quality_result": self._quality.result(entry)}
        if os.environ.get("LUNA_OFFLINE_RELEASE")=="1":
            raise VoiceProviderUnavailable("Bộ cài offline cần được sửa bằng bộ cài đúng phiên bản, không tải runtime/model tự động.")
        if not self._is_downloadable_entry(entry) and not (entry.get("onlineProvisional") and entry.get("publicDownloadVerified") and entry.get("publicDownloadNoToken") and entry.get("modelUrl") and entry.get("configUrl")):
            raise VoiceProviderUnavailable("Giọng không có nguồn tải tương thích.")
        source = str(entry.get("provider") or "").lower()
        if source not in {"piper", "kokoro", "voicevox", "vieneu", "zerotts", "supertonic"}:
            raise VoiceProviderUnavailable("Giọng này chưa có bộ cài local tương thích với Story Studio.")
        # Exactly one active installer per voice.
        with self._jobs_lock:
            for row in self._jobs.values():
                if row.get("voice_id") == voice_id and row.get("status") in {"QUEUED", "RUNNING"}:
                    return dict(row)
            job_id = f"voice-install-{uuid.uuid4().hex}"
            self._set_job(job_id, voice_id=voice_id, status="QUEUED", progress=0, message="Chuẩn bị tải/kiểm định giọng")

        def worker():
            try:
                self._set_job(job_id, status="QUEUED", progress=0, message="Đang chờ lượt tải giọng")
                with self._install_lock:
                    self._set_job(job_id, status="RUNNING", progress=1, message="Đang chuẩn bị runtime/model")
                    provider = self._manager.provider_for(voice_id)
                    def progress(current, total, message=""):
                        try:
                            pct = int(max(1, min(99, (float(current) / max(1.0, float(total))) * 100)))
                        except Exception:
                            pct = 5
                        self._set_job(job_id, status="RUNNING", progress=pct, message=str(message or "Đang tải giọng"))
                    current = self._entry(voice_id)
                    was_failed = bool(current and self._quality.result(current).get("status") == "FAIL")
                    # Reuse existing model bytes; ensure runtime via provider installer when necessary.
                    if source == "piper" or not current or not current.get("installed") or was_failed:
                        provider.install_voice(voice_id, progress)
                    self._set_job(job_id, status="RUNNING", progress=99, message="Đang kiểm định WAV thật theo ngôn ngữ của giọng")
                    try:
                        quality = self._verify_downloaded_voice(voice_id)
                    except Exception:
                        # A model marker is not proof that its runtime still works.
                        # Repair only when the first pass skipped the installer.
                        if source == "piper" or not current or not current.get("installed") or was_failed:
                            raise
                        self._set_job(job_id, status="RUNNING", message="Kiểm định lỗi · đang sửa runtime/model đúng giọng")
                        provider.install_voice(voice_id, progress)
                        quality = self._verify_downloaded_voice(voice_id)
                    with self._catalog_lock:
                        try:self._manager.library.save(self._manager.voices())
                        except Exception:pass
                    self._set_job(job_id, status="COMPLETED", progress=100, message="Giọng đạt kiểm định kỹ thuật", quality_result=quality)
            except Exception as exc:
                self._set_job(job_id, status="FAILED", progress=0, message=f"{source}: {str(exc)[:350]} · Có thể thử lại.", error=str(exc))

        threading.Thread(target=worker, name=f"LUNA-VoiceInstall-{job_id[-6:]}", daemon=True).start()
        return self.install_status(job_id)

    def install_status(self, job_id: str) -> dict[str, Any]:
        if not job_id:
            return {"job_id": "", "status": "COMPLETED", "progress": 100, "message": "Sẵn sàng"}
        with self._jobs_lock:
            row = self._jobs.get(job_id)
            return dict(row) if row else {"job_id": job_id, "status": "UNKNOWN", "progress": 0, "message": "Không tìm thấy tác vụ."}

    def delete_voice(self, voice_id: str) -> dict[str, Any]:
        entry = self._entry(voice_id)
        if not entry:
            raise VoiceProviderUnavailable("Không tìm thấy giọng cần xóa.")
        provider = self._manager.provider_for(voice_id)
        result = provider.delete_voice(voice_id)
        self._quality.invalidate(voice_id)
        return {"voice_id": voice_id, **(result or {})}

    def sync_catalog_async(self) -> dict[str, Any]:
        # Piper snapshot ships with the app so a clean machine has a useful catalog
        # immediately. Network sync is optional and explicit.
        job_id = f"voice-sync-{uuid.uuid4().hex}"
        self._set_job(job_id, status="QUEUED", progress=0, message="Chuẩn bị đồng bộ catalog")
        def worker():
            try:
                self._set_job(job_id, status="RUNNING", progress=10, message="Đang đồng bộ giọng quốc tế")
                rows = self._manager.piper.sync_catalog()
                self._set_job(job_id, status="COMPLETED", progress=100, message=f"Đã đồng bộ {len(rows)} giọng")
            except Exception as exc:
                self._set_job(job_id, status="FAILED", progress=0, message="Đồng bộ thất bại", error=str(exc))
        threading.Thread(target=worker, name="LUNA-VoiceCatalogSync", daemon=True).start()
        return self.install_status(job_id)

    def vieneu_action_async(self, action):
        if action not in ("size", "presets", "all_sizes", "verify_all", "expand_turbo", "expand_nano", "expand_sizes"):
            raise ValueError("Thao tác VieNeu không hợp lệ.")
        job_id = "vieneu-" + uuid.uuid4().hex
        self._set_job(job_id, status="QUEUED", progress=0, message="Đang chờ VieNeu", action=action)
        def worker():
            try:
                with self._install_lock:
                    provider = self._manager.vieneu
                    if action.startswith('expand_'):
                        extension=self._manager.vieneu_expansion
                        if action=='expand_sizes':
                            modes={r['mode'] for r in extension._rows()}
                            if not modes:raise RuntimeError('Chưa có bộ giọng mở rộng. Hãy đồng bộ trước.')
                            for mode in sorted(modes):extension.refresh_size_metadata(mode)
                            message='Đã cập nhật dung lượng.'
                        else:
                            mode=action.split('_',1)[1]
                            def update(a,b,msg=''):
                                self._set_job(job_id,status='RUNNING',progress=min(95,max(5,int(100*a/max(1,b)))),message=msg)
                            rows=extension.discover_presets(mode,update)
                            message=f'Đã tìm thấy {len(rows)} giọng {mode.title()}. Chọn giọng để tải và kiểm định.'
                        self._set_job(job_id,status='COMPLETED',progress=100,message=message)
                        return
                    self._set_job(job_id, status="RUNNING", progress=5, message="Đang đọc metadata nguồn chính thức")
                    if action == "all_sizes":
                        failures = []
                        for name, check in (("VieNeu", provider.refresh_size_metadata), ("VOICEVOX", self._manager.voicevox._select_assets)):
                            try: check()
                            except Exception as exc: failures.append(name + ": " + str(exc)[:180])
                        if failures:
                            raise RuntimeError("Cập nhật dung lượng chưa đầy đủ. " + "; ".join(failures))
                        self._set_job(job_id, status="COMPLETED", progress=100, message="Đã cập nhật dung lượng gói VieNeu và VOICEVOX.")
                        return
                    try: provider.refresh_size_metadata()
                    except Exception:
                        if action == "size": raise
                    if action in ("presets", "verify_all"):
                        def progress(a,b,msg=""):
                            self._set_job(job_id,status="RUNNING",progress=min(99,max(5,int(100*a/max(1,b)))),message=msg)
                        rows=provider.discover_presets(progress)
                        if not rows: raise RuntimeError("SDK không trả về preset VieNeu.")
                        message=f"Đã đồng bộ {len(rows)} preset VieNeu thật; kiểm định từng giọng trước khi dùng."
                        if action == "verify_all":
                            passed, failed = [], []
                            for i, row in enumerate(rows):
                                vid = str(row.get("label") or "")
                                self._set_job(job_id,status="RUNNING",progress=min(99, int(100*i/max(1,len(rows)))),message=f"Kiểm định {i+1}/{len(rows)} · {vid}")
                                try:
                                    entry = self._entry(vid)
                                    if not entry: raise RuntimeError("Không tìm thấy preset trong catalog.")
                                    if not self._quality.ready(entry):
                                        provider.activate_synced_preset(vid)
                                        self._verify_downloaded_voice(vid)
                                    passed.append(vid)
                                except Exception as exc:
                                    failed.append({"voice_id":vid,"error":str(exc)[:180]})
                            message=f"VieNeu: {len(passed)}/{len(rows)} giọng đạt kiểm định kỹ thuật."
                            self._set_job(job_id,status="FAILED" if failed else "COMPLETED",progress=100,message=message,passed=passed,failed=failed,error=(message+" Chưa đạt: "+", ".join(x["voice_id"] for x in failed)) if failed else "")
                            return
                    else: message="Đã cập nhật dung lượng model VieNeu."
                    self._set_job(job_id,status="COMPLETED",progress=100,message=message)
            except Exception as exc:
                self._set_job(job_id,status="FAILED",progress=0,message="VieNeu chưa hoàn tất",error=str(exc))
        threading.Thread(target=worker,daemon=True,name="LUNA-VieNeu-009").start()
        return self.install_status(job_id)

    def storage_snapshot(self) -> dict[str, Any]:
        from app.voice_luna.core.paths import ROOT, MODELS, RUNTIMES, CACHE
        def size_dir(path: Path) -> int:
            total=0
            try:
                for fp in path.rglob('*'):
                    if fp.is_file():
                        try: total += fp.stat().st_size
                        except OSError: pass
            except OSError: pass
            return total
        voices=self.list_voices(force_refresh=True)
        return {
            "root": str(ROOT),
            "models_bytes": size_dir(MODELS),
            "runtimes_bytes": size_dir(RUNTIMES),
            "cache_bytes": size_dir(CACHE),
            "total_bytes": size_dir(ROOT),
            "installed_voices": sum(1 for v in voices if bool(v.metadata.get('installed'))),
            "downloadable_voices": sum(1 for v in voices if bool(v.metadata.get('downloadable'))),
            "catalog_voices": len(voices),
            "shared_between_apps": True,
        }

    def _verify_downloaded_voice(self, voice_id: str) -> dict[str, Any]:
        """Gate each individual speaker, not just the shared model pack."""
        from app.voice_luna.core.paths import PREVIEWS
        entry=self._entry(voice_id)
        if not entry or not bool(entry.get('installed')):
            raise RuntimeError('Model tải xong nhưng chưa được engine nhận diện.')
        provider=self._manager.provider_for(voice_id)
        target=PREVIEWS / ('verify-'+uuid.uuid4().hex+'.wav')
        try:
            sample=sample_for(entry.get('language') or entry.get('locale'))
            provider.synthesize([{'text':sample,'out':str(target)}],voice_id,batch_size=1, quality_check=True)
            metrics=inspect_wav(target)
            extra = None
            if entry.get('sweetCandidate'):
                target.unlink(missing_ok=True)
                provider.synthesize([{'text':'Oh, that sounds wonderful! Shall we go together? I am so happy to see you today.', 'out':str(target)}],voice_id,batch_size=1,quality_check=True)
                extra=inspect_wav(target)
            # The model must not have been replaced while verifying it.
            from .quality_gate import fingerprint
            latest=self._entry(voice_id)
            if not latest or not latest.get('installed') or fingerprint(latest)!=fingerprint(entry):
                raise RuntimeError('Model thay đổi trong khi kiểm định; hãy kiểm định lại.')
            details={'metrics':metrics,'language':entry.get('language'),'scope':'technical_wav_only'}
            if extra is not None:details['dialogue_metrics']=extra
            return self._quality.record(entry,'PASS',**details)
        except Exception as exc:
            self._quality.record(entry,'FAIL',error=str(exc)[:500],scope='technical_wav_only')
            raise RuntimeError('Giọng chưa đạt kiểm định kỹ thuật: '+str(exc)) from exc
        finally:
            target.unlink(missing_ok=True)

    def shutdown(self) -> None:
        try:self._manager.shutdown()
        finally:
            try:self._registry.stop_all()
            except Exception:pass
