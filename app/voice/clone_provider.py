from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from app.voice_luna.core.process_manager import JsonLineWorker, performance_worker_env

from .audio import inspect_audio
from .clone_runtime import clone_python, clone_worker_env, engine_ready, model_downloaded, model_id_for, resolve_clone_mode
from .errors import VoiceProviderUnavailable, VoiceSynthesisError
from .models import VoiceCapabilities, VoiceDescriptor, VoiceSynthesisRequest, VoiceSynthesisResult


class _CloneProgressWorker(JsonLineWorker):
    """Clone-only streaming worker; existing Voice Core workers stay untouched."""
    def call(self, payload, timeout=1800, progress_callback=None, interrupt_check=None):
        with self.lock:
            self.start(); p = self.proc
            if not p or not p.stdin or not p.stdout:
                raise RuntimeError(self.name + " không khởi động được")
            if callable(interrupt_check):
                interrupt_check()
            try:
                p.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n"); p.stdin.flush()
            except Exception:
                self.stop(); self.start(); p = self.proc
                if not p or not p.stdin or not p.stdout:
                    raise RuntimeError(self.name + " không khởi động lại được")
                p.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n"); p.stdin.flush()
            deadline = time.time() + max(1, float(timeout or 1800))
            while time.time() < deadline:
                line = p.stdout.readline()
                if not line:
                    if p.poll() is not None:
                        raise RuntimeError(f"{self.name} đã dừng: " + "\n".join(self.stderr_lines[-10:]))
                    time.sleep(.02)
                    continue
                line = line.strip()
                try:
                    if line.startswith("LUNA_PROGRESS="):
                        data = json.loads(line[len("LUNA_PROGRESS="):])
                        if callable(progress_callback):
                            progress_callback(data if isinstance(data, dict) else {})
                        if callable(interrupt_check):
                            interrupt_check()
                        continue
                    if line.startswith("LUNA_RESULT="):
                        return json.loads(line[len("LUNA_RESULT="):])
                    if line.startswith("LUNA_ERROR="):
                        raise RuntimeError(line[len("LUNA_ERROR="):])
                except BaseException:
                    # A JobCancelled/JobInterrupted signal must also stop the private
                    # Clone worker so the model does not keep consuming CPU/GPU.
                    self.stop()
                    raise
            self.stop()
            raise TimeoutError(f"{self.name} quá thời gian xử lý")


class CloneHQProvider:
    provider_id = "luna_clone_hq"

    def __init__(self, app) -> None:
        self.app = app
        from app.voice_luna.core.paths import ROOT
        self.voice_core_root = Path(ROOT)
        self.root = self.voice_core_root / "clones"
        self.voices_dir = self.root / "voices"
        self.drafts_dir = self.root / "drafts"
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        self.drafts_dir.mkdir(parents=True, exist_ok=True)
        self._worker = None
        self._lock = threading.RLock()

    def capabilities(self) -> VoiceCapabilities:
        ready, message = engine_ready()
        return VoiceCapabilities(
            self.provider_id,
            "Giọng của tôi · Clone HQ",
            True,
            preview=True,
            synthesize=True,
            cancel=False,
            output_formats=("wav",),
            settings={
                "speed": {"type": "range", "min": 0.75, "max": 1.25, "step": 0.01, "default": 1.0, "label": "Tốc độ đọc"},
                "volume": {"type": "range", "min": 0.7, "max": 1.3, "step": 0.01, "default": 1.0, "label": "Độ lớn giọng"},
            },
            error="" if ready else message,
        )

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any] | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def list_voices(self, *, force_refresh: bool = False) -> list[VoiceDescriptor]:
        result = []
        for folder in sorted(self.voices_dir.iterdir()) if self.voices_dir.exists() else []:
            if not folder.is_dir():
                continue
            meta = self._load_json(folder / "voice.json")
            if not meta:
                continue
            voice_id = str(meta.get("voice_id") or folder.name)
            ref = folder / str(meta.get("reference_file") or "reference.wav")
            prompt = folder / str(meta.get("prompt_file") or "") if meta.get("prompt_file") else None
            # Old V20 voices remain valid with only a reference file; V20.1 voices
            # normally also contain a reusable prompt for faster future synthesis.
            if not ref.is_file() and not (prompt and prompt.is_file()):
                continue
            clone_mode = str(meta.get("clone_mode") or "hq")
            result.append(VoiceDescriptor(
                voice_id=voice_id,
                name=str(meta.get("name") or "Giọng clone"),
                language=str(meta.get("language") or "vi").split("-", 1)[0].lower(),
                locale=str(meta.get("locale") or meta.get("language") or "vi-VN"),
                country=str(meta.get("country") or ""),
                gender=str(meta.get("gender") or ""),
                styles=(("Clone nhanh", "Giữ chất giọng") if clone_mode == "fast" else ("Clone HQ", "Giữ tone mẫu")),
                description="Giọng của tôi · đã lưu profile · dùng lại không cần clone lại",
                provider_id=self.provider_id,
                metadata={
                    "installed": True,
                    "downloadable": False,
                    "availability": "installed",
                    "engine": "LUNA Clone HQ",
                    "source_provider": self.provider_id,
                    "created_at": float(meta.get("created_at") or 0.0),
                    "consent_version": str(meta.get("consent_version") or ""),
                    "quality_label": str(meta.get("quality_label") or ""),
                    "private_clone": True,
                    "reference_count": int(meta.get("reference_count") or 1),
                    "clone_mode": clone_mode,
                    "prompt_cached": bool(prompt and prompt.is_file()),
                    "model_id": str(meta.get("model_id") or ""),
                },
            ))
        result.sort(key=lambda x: -float(x.metadata.get("created_at") or 0.0))
        return result

    def _voice_manifest(self, voice_id: str) -> tuple[Path, dict[str, Any]]:
        safe = str(voice_id or "").strip()
        if not safe or any(ch in safe for ch in "/\\.."):
            raise VoiceSynthesisError("Voice ID clone không hợp lệ.")
        folder = (self.voices_dir / safe).resolve()
        try:
            folder.relative_to(self.voices_dir.resolve())
        except ValueError as exc:
            raise VoiceSynthesisError("Voice clone path không hợp lệ.") from exc
        meta = self._load_json(folder / "voice.json")
        if not meta:
            raise VoiceSynthesisError("Không tìm thấy dữ liệu giọng clone.")
        return folder, meta

    def _get_worker(self):
        ready, message = engine_ready()
        if not ready:
            raise VoiceProviderUnavailable(message + " Hãy mở Clone giọng và bấm Cài bộ Clone.")
        with self._lock:
            if self._worker is None:
                script = Path(self.app.paths.program_root) / "app" / "voice" / "clone_worker.py"
                if not script.is_file():
                    raise VoiceProviderUnavailable("Thiếu Clone HQ worker trong bộ cài LUNA.")
                requested_perf = str(self.app.settings.get("performance.mode", "auto") or "auto").lower()
                # Clone HQ is compute-bound. AUTO means AUTO MAX for this private
                # worker: do not cap a strong customer machine to the old 50%/8-thread
                # ceiling. ECO remains respected when the user explicitly selects it.
                perf_mode = "eco" if requested_perf == "eco" else "max"
                env = performance_worker_env(perf_mode)
                cores = max(1, os.cpu_count() or 1)
                clone_threads = max(1, cores // 2) if perf_mode == "eco" else cores
                model_cache = (self.voice_core_root / "models" / "clone_hq").resolve()
                shared_hf_cache = model_cache / "transformers"
                shared_hf_cache.mkdir(parents=True, exist_ok=True)
                env.update({
                    "HF_HOME": str(model_cache),
                    # Keep every Hugging Face code path on the SAME cache. This is
                    # important for repairing a partial speech_tokenizer snapshot.
                    "HF_HUB_CACHE": str(shared_hf_cache),
                    "HUGGINGFACE_HUB_CACHE": str(shared_hf_cache),
                    "TRANSFORMERS_CACHE": str(shared_hf_cache),
                    "HF_HUB_DISABLE_TELEMETRY": "1",
                    "TOKENIZERS_PARALLELISM": "true",
                    "LUNA_CLONE_CPU_THREADS": str(clone_threads),
                    "LUNA_CLONE_PERFORMANCE": "eco" if perf_mode == "eco" else "auto_max",
                    "OMP_NUM_THREADS": str(clone_threads),
                    "MKL_NUM_THREADS": str(clone_threads),
                    "NUMEXPR_NUM_THREADS": str(clone_threads),
                    "OMP_WAIT_POLICY": "ACTIVE" if perf_mode != "eco" else "PASSIVE",
                    "CUDA_DEVICE_ORDER": "PCI_BUS_ID",
                    "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
                })
                # V20.3 bundles SoX inside Shared Voice Core. Add it only to the
                # worker environment; never modify the user's Windows PATH.
                env = clone_worker_env(env)
                self._worker = _CloneProgressWorker(clone_python(), script, "LUNA Clone HQ", env)
            return self._worker

    def test_connection(self) -> dict:
        ready, message = engine_ready()
        voices = len(self.list_voices())
        if not ready:
            return {"ok": False, "provider_id": self.provider_id, "error": message, "voices": voices, "engine_ready": False}
        try:
            ping = self._get_worker().call({"action": "ping"}, timeout=180)
            return {"ok": True, "provider_id": self.provider_id, "voices": voices, "engine_ready": True, "device": ping.get("device", "")}
        except Exception as exc:
            return {"ok": False, "provider_id": self.provider_id, "error": str(exc), "voices": voices, "engine_ready": False}

    def synthesize_reference(
        self,
        *,
        request_id: str,
        reference_path: Path,
        reference_text: str,
        language: str,
        text: str,
        output_path: Path,
        settings: dict[str, Any] | None = None,
        timeout_seconds: float = 1800,
        clone_mode: str = "auto",
        prompt_out: Path | None = None,
        prompt_file: Path | None = None,
        model_id: str = "",
        progress_callback=None,
        interrupt_check=None,
    ) -> VoiceSynthesisResult:
        ref = Path(reference_path).resolve()
        cached_prompt = Path(prompt_file).resolve() if prompt_file else None
        if not ref.is_file() and not (cached_prompt and cached_prompt.is_file()):
            raise VoiceSynthesisError("File giọng mẫu/profile clone đã bị thiếu.")
        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        knobs = dict(settings or {})
        mode = resolve_clone_mode(clone_mode)
        selected_model = str(model_id or model_id_for(language, mode))
        if mode == "max" and not model_downloaded(selected_model):
            # Không bao giờ tự tải ngầm 4–5 GB: người dùng phải chủ động tải lại.
            raise VoiceSynthesisError("Giọng này dùng model Clone Mạnh nhất nhưng model đã bị xóa. Mở Clone giọng và bấm “Tải model Mạnh nhất”.")
        payload = {
            "action": "synthesize",
            "text": str(text or ""),
            "out": str(output_path),
            "ref_audio": str(ref) if ref.is_file() else "",
            "ref_text": str(reference_text or ""),
            "language": str(language or "vi"),
            "speed": float(knobs.get("speed") or 1.0),
            "volume": float(knobs.get("volume") or 1.0),
            "mode": mode,
            "model_id": selected_model,
            "prompt_out": str(Path(prompt_out).resolve()) if prompt_out else "",
            "prompt_file": str(cached_prompt) if cached_prompt and cached_prompt.is_file() else "",
        }
        started = time.time()
        result = self._get_worker().call(
            payload,
            timeout=max(300, int(timeout_seconds or 60)),
            progress_callback=progress_callback,
            interrupt_check=interrupt_check,
        )
        integrity = inspect_audio(output_path, "wav")
        if not integrity.get("ok"):
            raise VoiceSynthesisError(integrity.get("error") or "Clone HQ không tạo được WAV hợp lệ.")
        return VoiceSynthesisResult(
            request_id,
            output_path,
            "wav",
            output_path.stat().st_size,
            float(integrity.get("duration_seconds") or 0.0),
            provider_metadata={
                "elapsed_seconds": round(time.time() - started, 3),
                "clone_model": result.get("model", selected_model),
                "clone_mode": result.get("mode", mode),
                "prompt_saved": bool(result.get("prompt_saved")),
                "prompt_reused": bool(result.get("prompt_reused")),
                "device": result.get("device", ""),
                "gpu_name": result.get("gpu_name", ""),
                "vram_total_mb": int(result.get("vram_total_mb") or 0),
                "dtype": result.get("dtype", ""),
                "private_clone": True,
            },
        )

    def synthesize(self, request: VoiceSynthesisRequest) -> VoiceSynthesisResult:
        folder, meta = self._voice_manifest(request.voice_id)
        ref = folder / str(meta.get("reference_file") or "reference.wav")
        prompt = folder / str(meta.get("prompt_file") or "") if meta.get("prompt_file") else None
        cached = bool(prompt and prompt.is_file())
        prompt_target = prompt if cached else (folder / "voice_prompt.pt")
        result = self.synthesize_reference(
            request_id=request.request_id,
            reference_path=ref,
            reference_text=str(meta.get("reference_text") or ""),
            language=str(meta.get("language") or "vi"),
            text=request.text,
            output_path=request.output_path,
            settings=dict(request.settings or {}),
            timeout_seconds=request.timeout_seconds,
            clone_mode=str(meta.get("clone_mode") or "fast"),
            prompt_file=prompt if cached else None,
            prompt_out=None if cached else prompt_target,
            model_id=str(meta.get("model_id") or ""),
        )
        # One-time self-upgrade for V20 voices: if a reusable prompt was created,
        # remember it so all later previews/parts skip reference feature extraction.
        if not cached and prompt_target.is_file():
            try:
                meta["prompt_file"] = prompt_target.name
                meta["prompt_cached"] = True
                temp = folder / "voice.json.tmp"
                temp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                temp.replace(folder / "voice.json")
            except Exception:
                pass
        return result

    def cancel(self, request_id: str) -> bool:
        return False

    def shutdown(self) -> None:
        with self._lock:
            worker, self._worker = self._worker, None
        if worker:
            try:
                worker.stop()
            except Exception:
                pass
