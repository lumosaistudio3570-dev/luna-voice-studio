from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
import uuid
import wave
from pathlib import Path
from typing import Any

from .audio import inspect_audio
from .clone_runtime import (
    clone_acceleration_status, clone_device_profile, engine_ready, ensure_clone_engine, install_state, model_id_for, resolve_clone_mode,
    MAX_MODEL_BYTES, delete_max_model, download_max_model, max_model_status, model_downloaded,
)
from .errors import VoiceConfigurationError


class VoiceCloneService:
    ENGINE_JOB = "voice_clone_engine_install"
    MAX_JOB = "voice_clone_max_download"
    TEST_JOB = "voice_clone_test"
    CONSENT_VERSION = "2026-08-22-v1"
    MAX_SAMPLE_BYTES = 250 * 1024 * 1024
    ALLOWED = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}

    def __init__(self, app, studio) -> None:
        self.app = app
        self.studio = studio
        from app.voice_luna.core.paths import ROOT
        self.root = Path(ROOT) / "clones"
        self.drafts = self.root / "drafts"
        self.voices = self.root / "voices"
        self.logs = self.root / "consent"
        self.drafts.mkdir(parents=True, exist_ok=True)
        self.voices.mkdir(parents=True, exist_ok=True)
        self.logs.mkdir(parents=True, exist_ok=True)

    def start(self) -> None:
        self.app.jobs.register_handler(self.ENGINE_JOB, self._engine_job, resource_category="voice")
        self.app.jobs.register_handler(self.TEST_JOB, self._test_job, resource_category="voice")
        # Tải model ở hàng "network" để không chặn việc tạo giọng đang chạy.
        try:
            self.app.jobs.register_handler(self.MAX_JOB, self._max_job, resource_category="network")
        except Exception:
            self.app.jobs.register_handler(self.MAX_JOB, self._max_job, resource_category="voice")
        self._prune_old_drafts()

    def stop(self) -> None:
        pass

    @staticmethod
    def consent_text() -> str:
        return (
            "Tôi xác nhận tôi có quyền sử dụng giọng nói này và chịu trách nhiệm về việc sử dụng giọng được tạo. "
            "Tôi sẽ không sử dụng tính năng để mạo danh, lừa đảo, xâm phạm quyền của người khác hoặc thực hiện hành vi trái pháp luật."
        )

    @staticmethod
    def _friendly_install_error(value: Any) -> str:
        text = str(value or "").strip()
        # Keep the UI non-technical. Detailed traceback/output remains in install.log.
        text = re.sub(r"^(RuntimeError|VoiceConfigurationError|Exception):\s*", "", text)
        return text[:1200]

    def _latest_engine_job(self):
        repo = getattr(self.app.jobs, "repository", None)
        listing = getattr(repo, "list", None)
        if not callable(listing):
            return None
        try:
            rows = listing(limit=200)
        except Exception:
            return None
        for job in rows:
            if getattr(job, "job_type", "") == self.ENGINE_JOB:
                return job
        return None

    def _active_engine_job(self):
        job = self._latest_engine_job()
        if job is None:
            return None
        status = job.status.value if hasattr(job.status, "value") else str(job.status)
        return job if status in {"QUEUED", "RUNNING", "RETRYING", "PAUSED"} else None

    def engine_status(self) -> dict[str, Any]:
        ready, message = engine_ready()
        active = self._active_engine_job()
        latest = self._latest_engine_job()
        latest_status = (latest.status.value if latest and hasattr(latest.status, "value") else str(getattr(latest, "status", ""))) if latest else ""
        latest_error = self._friendly_install_error(getattr(latest, "last_error", "")) if latest and latest_status == "FAILED" else ""
        device = clone_device_profile()
        return {
            "ready": ready,
            "message": message,
            "consent_version": self.CONSENT_VERSION,
            "consent_text": self.consent_text(),
            "root": str(self.root),
            "device": device,
            "recommended_mode": device.get("recommended_mode", "fast"),
            "active_job_id": str(getattr(active, "job_id", "") or ""),
            "latest_install_error": latest_error,
            "resume_supported": True,
            "portable_runtime": True,
            "install_state": install_state(),
        }

    def install_engine(self) -> dict[str, Any]:
        ready, _ = engine_ready()
        if ready:
            acceleration = clone_acceleration_status()
            # A V20.3/V20.4 CPU runtime is considered repairable when an NVIDIA
            # GPU exists. Let the install/repair job upgrade it instead of silently
            # returning "ready" and keeping Clone locked to CPU.
            if not acceleration.get("nvidia") or acceleration.get("gpu_enabled"):
                return {"job_id": "", **self.engine_status()}
        active = self._active_engine_job()
        if active is not None:
            return {"job_id": active.job_id, **self.engine_status()}
        job_id = self.app.jobs.enqueue(self.ENGINE_JOB, {}, priority=40, max_attempts=1, timeout_seconds=None)
        return {"job_id": job_id, **self.engine_status()}

    def _engine_job(self, ctx, payload):
        def progress(current, total, message):
            ctx.set_progress(current, total, message)
        return ensure_clone_engine(progress)

    def job_status(self, job_id: str) -> dict[str, Any]:
        if not job_id:
            return {"job_id": "", "status": "COMPLETED" if engine_ready()[0] else "IDLE", "progress": 100 if engine_ready()[0] else 0, **self.engine_status()}
        job = self.app.jobs.repository.get(str(job_id))
        if not job:
            raise VoiceConfigurationError("Không tìm thấy tiến trình Clone HQ.")
        total = max(0, int(job.progress_total or 0))
        current = max(0, int(job.progress_current or 0))
        pct = int(round(current * 100 / total)) if total else 0
        result = dict(job.result or {}) if isinstance(job.result, dict) else {}
        return {
            "job_id": job.job_id,
            "status": job.status.value if hasattr(job.status, "value") else str(job.status),
            "progress": max(0, min(100, pct)),
            "message": str(job.progress_message or ""),
            "error": self._friendly_install_error(getattr(job, "last_error", "")),
            "result": result,
            **self.engine_status(),
        }

    # ---- Clone Mạnh nhất: tải/xóa model theo lựa chọn của người dùng ----
    def _active_max_job(self):
        repo = getattr(self.app.jobs, "repository", None)
        try:
            rows = repo.list(limit=200)
        except Exception:
            return None
        for job in rows:
            if getattr(job, "job_type", "") == self.MAX_JOB:
                status = job.status.value if hasattr(job.status, "value") else str(job.status)
                return job if status in {"QUEUED", "RUNNING", "RETRYING", "PAUSED"} else None
        return None

    def max_status(self, language: str = "vi") -> dict[str, Any]:
        data = max_model_status(language)
        active = self._active_max_job()
        data["active_job_id"] = str(getattr(active, "job_id", "") or "")
        data["engine_ready"] = engine_ready()[0]
        return data

    def max_download(self, model_id: str) -> dict[str, Any]:
        if model_id not in MAX_MODEL_BYTES:
            raise VoiceConfigurationError("Model không hợp lệ.")
        if not engine_ready()[0]:
            raise VoiceConfigurationError("Hãy cài bộ Clone trước, sau đó tải model Mạnh nhất.")
        status = max_model_status()
        if not status["hardware"]["allowed"]:
            raise VoiceConfigurationError(status["hardware"]["note"])
        if model_downloaded(model_id):
            return {"job_id": "", **self.max_status()}
        active = self._active_max_job()
        if active is not None:
            return {"job_id": active.job_id, **self.max_status()}
        job_id = self.app.jobs.enqueue(self.MAX_JOB, {"model_id": model_id}, priority=35, max_attempts=1, timeout_seconds=None)
        return {"job_id": job_id, **self.max_status()}

    def _max_job(self, ctx, payload):
        def interrupted():
            try:
                ctx.raise_if_interrupted()
                return False
            except Exception:
                return True
        return download_max_model(str(payload.get("model_id") or ""), lambda c, tot, m: ctx.set_progress(c, tot, m), interrupted)

    def max_delete(self, model_id: str) -> dict[str, Any]:
        if self._active_max_job() is not None:
            raise VoiceConfigurationError("Đang tải model, hãy đợi tải xong hoặc hủy trước khi xóa.")
        provider = self.studio.provider("luna_clone_hq") if hasattr(self.studio, "provider") else None
        try:
            if provider is not None and hasattr(provider, "shutdown"):
                provider.shutdown()  # giải phóng model đang nạp trước khi xóa file
        except Exception:
            pass
        delete_max_model(model_id)
        return self.max_status()

    @staticmethod
    def _safe_name(value: Any, fallback="Giọng của tôi") -> str:
        text = " ".join(str(value or "").strip().split())
        text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
        return " ".join(text.split()).strip(" .")[:80] or fallback

    @staticmethod
    def _hash(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        return h.hexdigest()

    def _convert_to_wav(self, source: Path, dest: Path) -> tuple[Path, str]:
        if source.suffix.lower() == ".wav":
            shutil.copy2(source, dest)
            return dest, ""
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            # Keep original so the HQ runtime can attempt to decode it. The UI
            # receives a clear quality note instead of pretending conversion happened.
            original = dest.with_suffix(source.suffix.lower())
            shutil.copy2(source, original)
            return original, "Máy chưa có FFmpeg; LUNA giữ nguyên file mẫu. WAV PCM sẽ cho kiểm tra chất lượng chi tiết hơn."
        cp = subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source), "-ac", "1", "-ar", "24000", str(dest)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=180,
        )
        if cp.returncode != 0 or not dest.is_file():
            raise VoiceConfigurationError("Không chuẩn hóa được file giọng mẫu: " + (cp.stderr or "")[-900:])
        return dest, ""

    @staticmethod
    def _wav_quality(path: Path) -> dict[str, Any]:
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels(); width = wav.getsampwidth(); rate = wav.getframerate(); frames = wav.getnframes()
            duration = frames / float(rate or 1)
            read = wav.readframes(min(frames, rate * 90))
        score = 100.0
        notes = []
        if duration < 3:
            score -= 45; notes.append("Mẫu hơi ngắn; nên dùng ít nhất vài giây giọng nói rõ.")
        elif duration < 6:
            score -= 15; notes.append("Có thể dùng, nhưng mẫu dài hơn thường ổn định hơn.")
        elif duration > 90:
            score -= 8; notes.append("Mẫu khá dài; LUNA sẽ ưu tiên phần tham chiếu khi clone.")
        if rate < 16000:
            score -= 20; notes.append("Tần số lấy mẫu thấp; nên dùng audio rõ hơn.")
        if channels > 2:
            score -= 8
        clipping = 0.0
        rms = 0.0
        if width == 2 and read:
            import array
            vals = array.array("h")
            vals.frombytes(read)
            if vals:
                peak = 32767.0
                clipping = sum(1 for x in vals if abs(x) >= 0.985 * peak) / len(vals)
                rms = math.sqrt(sum(float(x) * float(x) for x in vals) / len(vals)) / peak
                if clipping > 0.01:
                    score -= 20; notes.append("Audio có dấu hiệu vỡ tiếng/clipping.")
                if rms < 0.015:
                    score -= 18; notes.append("Giọng mẫu hơi nhỏ; nên chọn file rõ tiếng hơn.")
        score = max(0, min(100, score))
        label = "Tốt" if score >= 80 else ("Khá" if score >= 60 else "Cần cải thiện")
        return {"score": round(score), "label": label, "duration_seconds": round(duration, 2), "sample_rate": rate, "channels": channels, "clipping_ratio": round(clipping, 4), "rms": round(rms, 4), "notes": notes}

    def create_draft(self, sample_path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        source = Path(str(sample_path or "")).expanduser().resolve()
        if not source.is_file():
            raise VoiceConfigurationError("Không tìm thấy file âm thanh mẫu.")
        if source.suffix.lower() not in self.ALLOWED:
            raise VoiceConfigurationError("Hỗ trợ WAV, MP3, M4A, AAC, FLAC hoặc OGG.")
        if source.stat().st_size > self.MAX_SAMPLE_BYTES:
            raise VoiceConfigurationError("File mẫu quá lớn. Hãy dùng một đoạn giọng nói ngắn, rõ ràng.")
        draft_id = "clone-draft-" + uuid.uuid4().hex
        folder = self.drafts / draft_id
        folder.mkdir(parents=True, exist_ok=False)
        ref, note = self._convert_to_wav(source, folder / "reference.wav")
        quality = {"score": 65, "label": "Khá", "duration_seconds": 0.0, "sample_rate": 0, "channels": 0, "notes": []}
        if ref.suffix.lower() == ".wav":
            try:
                quality = self._wav_quality(ref)
            except Exception as exc:
                quality["notes"] = ["Không đọc được đầy đủ thông số WAV: " + str(exc)]
        if note:
            quality.setdefault("notes", []).append(note)
        manifest = {
            "draft_id": draft_id,
            "name": self._safe_name(payload.get("name"), source.stem),
            "language": str(payload.get("language") or "vi").strip().lower() or "vi",
            "clone_mode": str(payload.get("clone_mode") or "auto").strip().lower(),
            "resolved_mode": "",
            "model_id": "",
            "prompt_file": "",
            "reference_file": ref.name,
            "reference_original_name": source.name,
            "reference_sha256": self._hash(ref),
            "reference_text": str(payload.get("reference_text") or "").strip()[:4000],
            "quality": quality,
            "consent": False,
            "consent_version": self.CONSENT_VERSION,
            "test_passed": False,
            "test_audio": "",
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        self._write_manifest(folder / "draft.json", manifest)
        return self._public_draft(manifest, folder)

    @staticmethod
    def _write_manifest(path: Path, data: dict[str, Any]) -> None:
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    def _load_draft(self, draft_id: str) -> tuple[Path, dict[str, Any]]:
        folder = (self.drafts / str(draft_id or "")).resolve()
        try:
            folder.relative_to(self.drafts.resolve())
        except ValueError as exc:
            raise VoiceConfigurationError("Clone draft path không hợp lệ.") from exc
        path = folder / "draft.json"
        if not path.is_file():
            raise VoiceConfigurationError("Bản clone thử không còn tồn tại.")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise VoiceConfigurationError("Dữ liệu clone thử bị lỗi.") from exc
        return folder, data

    def _public_draft(self, data: dict[str, Any], folder: Path) -> dict[str, Any]:
        ref = folder / str(data.get("reference_file") or "reference.wav")
        test = folder / str(data.get("test_audio") or "") if data.get("test_audio") else None
        return {
            "draft_id": data.get("draft_id", ""),
            "name": data.get("name", ""),
            "language": data.get("language", "vi"),
            "quality": dict(data.get("quality") or {}),
            "consent": bool(data.get("consent")),
            "consent_version": data.get("consent_version", self.CONSENT_VERSION),
            "consent_text": self.consent_text(),
            "test_passed": bool(data.get("test_passed")),
            "sample_audio_uri": ref.as_uri() if ref.is_file() else "",
            "test_audio_uri": test.as_uri() if test and test.is_file() else "",
            "original_name": data.get("reference_original_name", ""),
            "reference_text": data.get("reference_text", ""),
            "clone_mode": data.get("clone_mode", "auto"),
            "resolved_mode": data.get("resolved_mode", ""),
            "model_id": data.get("model_id", ""),
            "prompt_cached": bool(data.get("prompt_file") and (folder / str(data.get("prompt_file"))).is_file()),
        }

    @staticmethod
    def _invalidate_clone_test(folder: Path, data: dict[str, Any]) -> None:
        """Discard derived clone-test artifacts after inputs that affect identity/model change."""
        data["test_passed"] = False
        data["test_audio"] = ""
        data["prompt_file"] = ""
        data["resolved_mode"] = ""
        data["model_id"] = ""
        for name in ("clone_test.wav", "voice_prompt.pt"):
            try:
                (folder / name).unlink(missing_ok=True)
            except OSError:
                pass

    def update_draft(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        folder, data = self._load_draft(draft_id)
        if "name" in payload:
            data["name"] = self._safe_name(payload.get("name"), data.get("name") or "Giọng của tôi")
        if "language" in payload:
            language = str(payload.get("language") or "vi").strip().lower() or "vi"
            if language != data.get("language"):
                self._invalidate_clone_test(folder, data)
            data["language"] = language
        if "reference_text" in payload:
            reference_text = str(payload.get("reference_text") or "").strip()[:4000]
            if reference_text != data.get("reference_text"):
                self._invalidate_clone_test(folder, data)
            data["reference_text"] = reference_text
        if "clone_mode" in payload:
            requested = str(payload.get("clone_mode") or "auto").strip().lower()
            if requested not in {"auto", "fast", "hq", "max"}:
                requested = "auto"
            if requested != data.get("clone_mode"):
                self._invalidate_clone_test(folder, data)
            data["clone_mode"] = requested
        if "consent" in payload:
            accepted = bool(payload.get("consent"))
            data["consent"] = accepted
            data["consent_at"] = time.time() if accepted else 0.0
            data["consent_version"] = self.CONSENT_VERSION
            if accepted:
                self._log_consent(data)
        data["updated_at"] = time.time()
        self._write_manifest(folder / "draft.json", data)
        return self._public_draft(data, folder)

    def _log_consent(self, data: dict[str, Any]) -> None:
        entry = {
            "draft_id": data.get("draft_id", ""),
            "reference_sha256": data.get("reference_sha256", ""),
            "accepted_at": float(data.get("consent_at") or time.time()),
            "consent_version": self.CONSENT_VERSION,
            "text": self.consent_text(),
        }
        path = self.logs / (str(data.get("draft_id") or uuid.uuid4().hex) + ".json")
        self._write_manifest(path, entry)

    def start_test(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        folder, data = self._load_draft(draft_id)
        if not bool(payload.get("consent")):
            raise VoiceConfigurationError("Hãy tích xác nhận quyền sử dụng giọng nói trước khi Clone.")
        data["consent"] = True
        data["consent_at"] = time.time()
        data["consent_version"] = self.CONSENT_VERSION
        data["name"] = self._safe_name(payload.get("name"), data.get("name") or "Giọng của tôi")
        data["language"] = str(payload.get("language") or data.get("language") or "vi").strip().lower()
        data["reference_text"] = str(payload.get("reference_text") or data.get("reference_text") or "").strip()[:4000]
        requested_mode = str(payload.get("clone_mode") or data.get("clone_mode") or "auto").strip().lower()
        if requested_mode not in {"auto", "fast", "hq", "max"}:
            requested_mode = "auto"
        resolved_mode = resolve_clone_mode(requested_mode)
        data["clone_mode"] = requested_mode
        data["resolved_mode"] = resolved_mode
        data["model_id"] = model_id_for(data["language"], resolved_mode)
        if resolved_mode == "max" and not model_downloaded(data["model_id"]):
            raise VoiceConfigurationError("Chưa tải model Clone Mạnh nhất. Hãy bấm “Tải model Mạnh nhất” trước (chỉ cần tải một lần).")
        data["test_passed"] = False
        data["test_audio"] = ""
        data["prompt_file"] = ""
        data["updated_at"] = time.time()
        self._write_manifest(folder / "draft.json", data)
        self._log_consent(data)
        text = " ".join(str(payload.get("text") or "").split()).strip()
        if not text:
            raise VoiceConfigurationError("Hãy dán một đoạn văn để nghe thử giọng clone.")
        if len(text) > 1200:
            raise VoiceConfigurationError("Đoạn test tối đa 1.200 ký tự để thử nhanh trước khi lưu giọng.")
        ready, message = engine_ready()
        if not ready:
            raise VoiceConfigurationError(message + " Hãy bấm Cài bộ Clone trước.")
        job_id = self.app.jobs.enqueue(
            self.TEST_JOB,
            {
                "draft_id": draft_id,
                "text": text,
                "speed": float(payload.get("speed") or 1.0),
                "volume": float(payload.get("volume") or 1.0),
                "clone_mode": resolved_mode,
                "model_id": data["model_id"],
            },
            priority=45,
            max_attempts=1,
            timeout_seconds=None,
        )
        return {"job_id": job_id, "draft": self._public_draft(data, folder)}

    def _test_job(self, ctx, payload):
        draft_id = str(payload.get("draft_id") or "")
        folder, data = self._load_draft(draft_id)
        if not data.get("consent"):
            raise VoiceConfigurationError("Thiếu xác nhận quyền sử dụng giọng nói.")
        mode = resolve_clone_mode(str(payload.get("clone_mode") or data.get("resolved_mode") or data.get("clone_mode") or "auto"))
        model_id = str(payload.get("model_id") or data.get("model_id") or model_id_for(str(data.get("language") or "vi"), mode))
        mode_label = "Clone nhanh" if mode == "fast" else ("Mạnh nhất · 1.7B" if mode == "max" else "Chất lượng cao")
        ctx.set_progress(3, 100, f"Chuẩn bị tác vụ Clone · {mode_label}")
        ctx.raise_if_interrupted()

        # V20.5 repairs the private runtime and unlocks CUDA before the model is
        # opened. This makes an existing V20.3/V20.4 CPU-only install upgrade
        # automatically on the first clone attempt after applying this patch.
        def runtime_progress(current, total, message):
            total = max(1, int(total or 1)); current = max(0, int(current or 0))
            pct = 4 + int(round(max(0.0, min(1.0, current / total)) * 16))
            ctx.set_progress(pct, 100, str(message or "Đang chuẩn bị Clone Engine"))

        runtime_result = ensure_clone_engine(runtime_progress)
        ctx.raise_if_interrupted()
        ref = folder / str(data.get("reference_file") or "reference.wav")
        if not ref.is_file():
            raise VoiceConfigurationError("File giọng mẫu đã bị thiếu.")
        out = folder / "clone_test.wav"
        prompt_out = folder / "voice_prompt.pt"
        try:
            prompt_out.unlink(missing_ok=True)
        except OSError:
            pass
        provider = self.studio.provider("luna_clone_hq")
        if bool(runtime_result.get("runtime_changed")):
            # A worker started before the CUDA upgrade would keep the old torch
            # DLLs/device. Restart only this private Clone worker.
            shutdown = getattr(provider, "shutdown", None)
            if callable(shutdown):
                shutdown()
        action = getattr(provider, "synthesize_reference", None)
        if not callable(action):
            raise VoiceConfigurationError("Clone HQ provider chưa hỗ trợ tạo bản thử riêng tư.")

        def provider_progress(event):
            event = event if isinstance(event, dict) else {}
            current = max(0, int(event.get("current") or 0))
            total = max(1, int(event.get("total") or 1))
            # 24..88% is reserved for real engine phases. 4..20% is runtime/GPU
            # preparation. Heartbeats repeat the same percentage, proving liveness
            # without inventing fake progress.
            pct = 24 + int(round(max(0.0, min(1.0, current / total)) * 64))
            message = str(event.get("message") or event.get("stage") or "Engine Clone đang hoạt động")
            device = str(event.get("device") or "").lower()
            gpu_name = str(event.get("gpu_name") or "").strip()
            if device:
                message += " · " + (("GPU" + (f" {gpu_name}" if gpu_name else "")) if device.startswith("cuda") else "CPU")
            if bool(event.get("heartbeat")):
                elapsed = float(event.get("elapsed_seconds") or 0.0)
                message += f" · đang hoạt động ✓{f' · {elapsed:.0f}s' if elapsed >= 1 else ''}"
            ctx.set_progress(pct, 100, message)

        ctx.set_progress(22, 100, "Runtime đã sẵn sàng · chuẩn bị mở model")
        kwargs = dict(
            request_id="clone-test-" + uuid.uuid4().hex,
            reference_path=ref,
            reference_text=str(data.get("reference_text") or ""),
            language=str(data.get("language") or "vi"),
            text=str(payload.get("text") or ""),
            output_path=out,
            settings={"speed": float(payload.get("speed") or 1.0), "volume": float(payload.get("volume") or 1.0)},
            timeout_seconds=1800,
            clone_mode=mode,
            prompt_out=prompt_out,
            model_id=model_id,
            progress_callback=provider_progress,
            interrupt_check=ctx.raise_if_interrupted,
        )
        try:
            result = action(**kwargs)
        except TypeError as exc:
            # Backward-compatible path for providers used by tests or older local modules.
            if "unexpected keyword" not in str(exc):
                raise
            for key in ("progress_callback", "interrupt_check", "clone_mode", "prompt_out", "model_id"):
                kwargs.pop(key, None)
            ctx.set_progress(40, 100, "Engine cũ đang tạo giọng thử · chưa hỗ trợ progress chi tiết")
            result = action(**kwargs)
        ctx.raise_if_interrupted()
        ctx.set_progress(90, 100, "Đã sinh audio · đang kiểm tra WAV")
        integrity = inspect_audio(out, "wav")
        if not integrity.get("ok"):
            raise VoiceConfigurationError(integrity.get("error") or "Bản clone thử không hợp lệ.")
        ctx.set_progress(96, 100, "WAV hợp lệ · đang lưu Voice Profile để dùng lại")
        metadata = dict(getattr(result, "provider_metadata", {}) or {})
        data["test_passed"] = True
        data["test_audio"] = out.name
        data["last_test_text"] = str(payload.get("text") or "")[:1200]
        data["last_test_at"] = time.time()
        data["resolved_mode"] = str(metadata.get("clone_mode") or mode)
        data["model_id"] = str(metadata.get("clone_model") or model_id)
        data["prompt_file"] = prompt_out.name if prompt_out.is_file() else ""
        data["updated_at"] = time.time()
        self._write_manifest(folder / "draft.json", data)
        ctx.set_progress(100, 100, "Hoàn tất · bản clone thử và Voice Profile đã sẵn sàng")
        return {
            "draft_id": draft_id,
            "audio_uri": out.as_uri(),
            "duration_seconds": float(integrity.get("duration_seconds") or 0.0),
            "bytes": int(getattr(result, "bytes_written", 0) or 0),
            "clone_mode": data["resolved_mode"],
            "model_id": data["model_id"],
            "prompt_cached": bool(data["prompt_file"]),
            "device": str(metadata.get("device") or ""),
            "gpu_name": str(metadata.get("gpu_name") or ""),
            "vram_total_mb": int(metadata.get("vram_total_mb") or 0),
            "dtype": str(metadata.get("dtype") or ""),
        }

    def test_status(self, job_id: str) -> dict[str, Any]:
        job = self.app.jobs.repository.get(str(job_id or ""))
        if not job:
            raise VoiceConfigurationError("Không tìm thấy phiên Clone thử.")
        total = max(0, int(job.progress_total or 0)); current = max(0, int(job.progress_current or 0))
        pct = int(round(current * 100 / total)) if total else 0
        result = dict(job.result or {}) if isinstance(job.result, dict) else {}
        draft = None
        draft_id = str((job.payload or {}).get("draft_id") or "") if isinstance(job.payload, dict) else ""
        if draft_id:
            try:
                folder, data = self._load_draft(draft_id); draft = self._public_draft(data, folder)
            except Exception:
                draft = None
        status = job.status.value if hasattr(job.status, "value") else str(job.status)
        now = time.time()
        created = float(getattr(job, "created_at", 0.0) or 0.0)
        updated = float(getattr(job, "updated_at", 0.0) or 0.0)
        elapsed = max(0.0, now - created) if created else 0.0
        heartbeat_age = max(0.0, now - updated) if updated else 9999.0
        message = str(job.progress_message or "")
        result_device = str(result.get("device") or "").lower()
        result_gpu = str(result.get("gpu_name") or "").strip()
        if result_device.startswith("cuda"):
            device_label = "GPU" + (f" · {result_gpu}" if result_gpu else "") + " · AUTO MAX"
        elif result_device == "cpu":
            device_label = "CPU · AUTO MAX"
        elif "· GPU" in message:
            device_label = "GPU · AUTO MAX"
        elif "· CPU" in message:
            device_label = "CPU · AUTO MAX"
        else:
            device_label = "Tự động · AUTO MAX"
        return {
            "job_id": job.job_id,
            "status": status,
            "progress": max(0, min(100, pct)),
            "message": message,
            "stage": message.split(" · ", 1)[0] if message else "Đang chuẩn bị",
            "error": self._friendly_install_error(getattr(job, "last_error", "")),
            "result": result,
            "draft": draft,
            "elapsed_seconds": round(elapsed, 1),
            "heartbeat_age_seconds": round(heartbeat_age, 1),
            "alive": status in {"QUEUED", "RUNNING", "RETRYING"} and heartbeat_age < 8.0,
            "device_label": device_label,
            "can_cancel": status not in {"COMPLETED", "FAILED", "CANCELLED"},
        }

    def cancel_test(self, job_id: str) -> dict[str, Any]:
        job = self.app.jobs.repository.get(str(job_id or ""))
        if not job:
            raise VoiceConfigurationError("Không tìm thấy tiến trình Clone cần hủy.")
        if str(getattr(job, "job_type", "")) != self.TEST_JOB:
            raise VoiceConfigurationError("Tiến trình này không phải tác vụ Clone giọng.")
        status = job.status.value if hasattr(job.status, "value") else str(job.status)
        if status not in {"COMPLETED", "FAILED", "CANCELLED"}:
            self.app.jobs.cancel(job.job_id)
        return {"job_id": job.job_id, "cancel_requested": True, "status": status}

    def promote(self, draft_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        folder, data = self._load_draft(draft_id)
        if not data.get("consent"):
            raise VoiceConfigurationError("Thiếu xác nhận quyền sử dụng giọng nói.")
        if not data.get("test_passed"):
            raise VoiceConfigurationError("Hãy tạo và nghe thử giọng clone trước khi thêm vào thư viện.")
        ref = folder / str(data.get("reference_file") or "reference.wav")
        if not ref.is_file():
            raise VoiceConfigurationError("File giọng mẫu đã bị thiếu.")
        voice_id = "clone-" + uuid.uuid4().hex
        target = self.voices / voice_id
        target.mkdir(parents=True, exist_ok=False)
        ref_name = "reference" + ref.suffix.lower()
        shutil.copy2(ref, target / ref_name)
        prompt_name = "voice_prompt.pt"
        prompt_src = folder / str(data.get("prompt_file") or "") if data.get("prompt_file") else None
        if prompt_src and prompt_src.is_file():
            shutil.copy2(prompt_src, target / prompt_name)
        else:
            prompt_name = ""
        manifest = {
            "voice_id": voice_id,
            "name": self._safe_name(payload.get("name"), data.get("name") or "Giọng của tôi"),
            "language": str(payload.get("language") or data.get("language") or "vi").strip().lower(),
            "locale": str(payload.get("locale") or ("vi-VN" if str(data.get("language") or "vi").startswith("vi") else data.get("language") or "en")),
            "reference_file": ref_name,
            "reference_text": str(data.get("reference_text") or ""),
            "reference_sha256": data.get("reference_sha256", ""),
            "reference_original_name": data.get("reference_original_name", ""),
            "reference_count": 1,
            "prompt_file": prompt_name,
            "prompt_cached": bool(prompt_name),
            "clone_mode": str(data.get("resolved_mode") or resolve_clone_mode(data.get("clone_mode") or "auto")),
            "model_id": str(data.get("model_id") or model_id_for(str(data.get("language") or "vi"), str(data.get("resolved_mode") or "fast"))),
            "quality_label": str((data.get("quality") or {}).get("label") or ""),
            "consent_version": self.CONSENT_VERSION,
            "consent_at": float(data.get("consent_at") or time.time()),
            "created_at": time.time(),
            "engine": "LUNA Clone HQ / Qwen3-TTS · reusable voice profile",
            "private_local_only": True,
            "consent_draft_id": str(data.get("draft_id") or ""),
        }
        self._write_manifest(target / "voice.json", manifest)
        # Keep consent log, remove only temporary clone data.
        shutil.rmtree(folder, ignore_errors=True)
        self.app.events.publish("voice.clone.promoted", {"voice_id": voice_id, "name": manifest["name"]})
        return {"voice_id": voice_id, "name": manifest["name"], "provider_id": "luna_clone_hq", "library": "Giọng của tôi"}

    def delete_voice(self, voice_id: str) -> dict[str, Any]:
        folder = (self.voices / str(voice_id or "")).resolve()
        try:
            folder.relative_to(self.voices.resolve())
        except ValueError as exc:
            raise VoiceConfigurationError("Voice clone path không hợp lệ.") from exc
        if not (folder / "voice.json").is_file():
            raise VoiceConfigurationError("Không tìm thấy giọng clone cần xóa.")
        try:
            manifest = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        shutil.rmtree(folder)
        consent_id = str(manifest.get("consent_draft_id") or "")
        if consent_id:
            try:
                (self.logs / (consent_id + ".json")).unlink(missing_ok=True)
            except OSError:
                pass
        return {"voice_id": voice_id, "deleted": True, "freed_bytes": size}

    def cancel_draft(self, draft_id: str) -> dict[str, Any]:
        folder, _data = self._load_draft(draft_id)
        shutil.rmtree(folder, ignore_errors=True)
        try:
            (self.logs / (str(draft_id) + ".json")).unlink(missing_ok=True)
        except OSError:
            pass
        return {"draft_id": draft_id, "deleted": True}

    def _prune_old_drafts(self, days: int = 3) -> None:
        cutoff = time.time() - max(1, days) * 86400
        for folder in self.drafts.iterdir() if self.drafts.exists() else []:
            if not folder.is_dir():
                continue
            try:
                if folder.stat().st_mtime < cutoff:
                    shutil.rmtree(folder, ignore_errors=True)
            except OSError:
                pass
