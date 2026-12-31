from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import traceback
from dataclasses import asdict
from pathlib import Path

_MODEL_CACHE = {}
_SNAPSHOT_CACHE = {}
_EMIT_LOCK = threading.Lock()


def _progress(current: int, total: int, stage: str, message: str, **extra) -> None:
    payload = {
        "current": max(0, int(current)),
        "total": max(1, int(total)),
        "stage": str(stage or "clone"),
        "message": str(message or "Đang xử lý..."),
        "heartbeat": bool(extra.pop("heartbeat", False)),
        "elapsed_seconds": round(float(extra.pop("elapsed_seconds", 0.0) or 0.0), 1),
    }
    payload.update(extra)
    emit("LUNA_PROGRESS=", payload)


class _Heartbeat:
    """Emit liveness updates without inventing percentage progress."""
    def __init__(self, current: int, total: int, stage: str, message: str, *, every: float = 2.0, **extra) -> None:
        self.current = current
        self.total = total
        self.stage = stage
        self.message = message
        self.every = max(0.8, float(every))
        self.extra = dict(extra)
        self.started = time.monotonic()
        self.stop_event = threading.Event()
        self.thread = None

    def __enter__(self):
        _progress(self.current, self.total, self.stage, self.message, **self.extra)
        def run():
            while not self.stop_event.wait(self.every):
                _progress(
                    self.current, self.total, self.stage, self.message,
                    heartbeat=True, elapsed_seconds=time.monotonic() - self.started, **self.extra
                )
        self.thread = threading.Thread(target=run, name="luna-clone-heartbeat", daemon=True)
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=0.5)
        return False

VI_MODEL = "g-group-ai-lab/gwen-tts-0.6B"
FAST_MODEL = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
HQ_MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
MAX_VI_MODEL = "beyoru/Qwen3-TTS-12Hz-1.7B-Vi"
LANGUAGE_NAMES = {
    "vi": "Vietnamese",
    "en": "English",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "de": "German",
    "fr": "French",
    "ru": "Russian",
    "pt": "Portuguese",
    "es": "Spanish",
    "it": "Italian",
}


def _device():
    import torch
    if torch.cuda.is_available():
        # AUTO MAX: choose the CUDA device with the most currently-free VRAM.
        # This avoids hard-locking powerful multi-GPU customer machines to GPU 0.
        best = 0
        best_free = -1
        try:
            for index in range(max(1, int(torch.cuda.device_count()))):
                with torch.cuda.device(index):
                    free_bytes, _total_bytes = torch.cuda.mem_get_info(index)
                if int(free_bytes) > best_free:
                    best, best_free = index, int(free_bytes)
        except Exception:
            best = 0
        try:
            major, _minor = torch.cuda.get_device_capability(best)
            dtype = torch.bfloat16 if major >= 8 else torch.float16
        except Exception:
            dtype = torch.float16
        try:
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True
            torch.backends.cudnn.benchmark = True
            torch.set_float32_matmul_precision("high")
        except Exception:
            pass
        return f"cuda:{best}", dtype
    try:
        threads = max(1, int(os.environ.get("LUNA_CLONE_CPU_THREADS") or 0) or (os.cpu_count() or 1))
        torch.set_num_threads(threads)
        try:
            torch.set_num_interop_threads(max(1, min(threads, 8)))
        except RuntimeError:
            pass
    except Exception:
        pass
    return "cpu", torch.float32


def _model_id(language_code: str, mode: str, requested: str = "") -> str:
    if requested:
        return requested
    if mode == "max":
        return MAX_VI_MODEL if language_code == "vi" else HQ_MODEL
    if language_code == "vi":
        return VI_MODEL
    return HQ_MODEL if mode == "hq" else FAST_MODEL


def _device_metadata() -> dict:
    import torch
    device, dtype = _device()
    result = {"device": device, "dtype": str(dtype).replace("torch.", ""), "gpu_name": "", "vram_total_mb": 0}
    if device.startswith("cuda"):
        try:
            index = int(device.split(":", 1)[1]) if ":" in device else 0
            result["gpu_name"] = torch.cuda.get_device_name(index)
            props = torch.cuda.get_device_properties(index)
            result["vram_total_mb"] = int(props.total_memory / 1024 / 1024)
            try:
                free_bytes, _total_bytes = torch.cuda.mem_get_info(index)
                result["vram_free_mb"] = int(free_bytes / 1024 / 1024)
            except Exception:
                result["vram_free_mb"] = 0
            result["torch_cuda"] = str(torch.version.cuda or "")
        except Exception:
            pass
    return result


def _hf_cache_dir() -> str | None:
    value = os.environ.get("TRANSFORMERS_CACHE") or os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    return str(Path(value).expanduser().resolve()) if value else None


def _required_model_metadata() -> tuple[str, ...]:
    # The missing speech_tokenizer/preprocessor_config.json seen on customer PCs
    # is explicitly verified before Qwen is allowed to open the snapshot.
    return (
        "config.json",
        "preprocessor_config.json",
        "tokenizer_config.json",
        "speech_tokenizer/config.json",
        "speech_tokenizer/preprocessor_config.json",
    )


def _snapshot_complete(path: Path) -> tuple[bool, list[str]]:
    missing = [rel for rel in _required_model_metadata() if not (path / rel).is_file()]
    has_weight = (path / "model.safetensors").is_file() or (path / "model.safetensors.index.json").is_file() or any(path.glob("model-*.safetensors"))
    if not has_weight:
        missing.append("model weights")
    speech = path / "speech_tokenizer"
    has_speech_weight = (speech / "model.safetensors").is_file() or (speech / "model.safetensors.index.json").is_file() or any(speech.glob("model-*.safetensors"))
    if not has_speech_weight:
        missing.append("speech_tokenizer/model weights")
    return not missing, missing


def _prepare_model_snapshot(model_id: str, *, force_repair: bool = False) -> Path:
    if model_id in _SNAPSHOT_CACHE and not force_repair:
        cached = Path(_SNAPSHOT_CACHE[model_id])
        ok, _ = _snapshot_complete(cached)
        if ok:
            return cached
    try:
        from huggingface_hub import hf_hub_download, snapshot_download
    except Exception as exc:
        raise RuntimeError("Clone runtime thiếu huggingface_hub để kiểm tra/sửa model. Hãy bấm Sửa bộ Clone.") from exc

    cache_dir = _hf_cache_dir()
    allow = ["*.json", "*.txt", "*.model", "*.safetensors", "speech_tokenizer/*"]
    snapshot = None
    # Fast path: complete cache means no network request/download is needed.
    if not force_repair:
        try:
            snapshot = Path(snapshot_download(repo_id=model_id, cache_dir=cache_dir, allow_patterns=allow, local_files_only=True))
            ok, _ = _snapshot_complete(snapshot)
            if ok:
                _SNAPSHOT_CACHE[model_id] = str(snapshot)
                return snapshot
        except Exception:
            snapshot = None

    try:
        # This resumes the existing Hugging Face cache and fetches only files that
        # are absent. max_workers removes the old download bottleneck on fast PCs.
        workers = max(4, min(32, os.cpu_count() or 8))
        snapshot = Path(snapshot_download(repo_id=model_id, cache_dir=cache_dir, allow_patterns=allow, max_workers=workers))
        ok, missing = _snapshot_complete(snapshot)
        if not ok:
            # Metadata files are tiny. Force only missing metadata instead of
            # deleting/redownloading multi-GB model weights.
            for rel in [x for x in missing if x in _required_model_metadata()]:
                downloaded = Path(hf_hub_download(repo_id=model_id, filename=rel, cache_dir=cache_dir, force_download=True))
                # hf_hub_download returns .../snapshots/<revision>/<rel>
                parts = Path(rel).parts
                root = downloaded
                for _ in parts:
                    root = root.parent
                snapshot = root
            ok, missing = _snapshot_complete(snapshot)
        if not ok:
            raise RuntimeError("thiếu: " + ", ".join(missing))
        _SNAPSHOT_CACHE[model_id] = str(snapshot)
        return snapshot
    except Exception as exc:
        raise RuntimeError(
            "Model Clone HQ chưa đầy đủ và LUNA không thể tự sửa cache. "
            "Hãy kiểm tra Internet rồi thử lại; LUNA sẽ chỉ tải phần model bị thiếu. Chi tiết: " + str(exc)
        ) from exc


def _attention_implementation(device: str) -> str:
    if not device.startswith("cuda"):
        return "sdpa"
    try:
        import importlib.util
        if importlib.util.find_spec("flash_attn") is not None:
            return "flash_attention_2"
    except Exception:
        pass
    return "sdpa"


def _load_model(language_code: str, mode: str, requested_model: str = ""):
    from qwen_tts import Qwen3TTSModel
    device, dtype = _device()
    model_id = _model_id(language_code, mode, requested_model)
    if mode == "max" and device.startswith("cuda"):
        # Model 1.7B cần ~5.5 GB VRAM. GPU nhỏ hơn sẽ tràn bộ nhớ → chạy CPU cho chắc chắn tạo được giọng.
        try:
            import torch
            index = int(device.split(":", 1)[1]) if ":" in device else 0
            if torch.cuda.get_device_properties(index).total_memory / 1024 / 1024 < 5500:
                device, dtype = "cpu", torch.float32
                threads = max(1, int(os.environ.get("LUNA_CLONE_CPU_THREADS") or 0) or (os.cpu_count() or 1))
                torch.set_num_threads(threads)
        except Exception:
            pass
    key = (model_id, device, str(dtype))
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key], model_id
    snapshot = _prepare_model_snapshot(model_id)
    kwargs = {
        "device_map": device,
        "dtype": dtype,
        "attn_implementation": _attention_implementation(device),
        "low_cpu_mem_usage": True,
        "local_files_only": True,
    }
    try:
        model = Qwen3TTSModel.from_pretrained(str(snapshot), **kwargs)
    except OSError as exc:
        # One repair retry handles partially-created Hugging Face snapshots such
        # as the missing speech_tokenizer/preprocessor_config.json failure.
        if "preprocessor_config" not in str(exc) and "speech_tokenizer" not in str(exc):
            raise
        _SNAPSHOT_CACHE.pop(model_id, None)
        snapshot = _prepare_model_snapshot(model_id, force_repair=True)
        model = Qwen3TTSModel.from_pretrained(str(snapshot), **kwargs)
    _MODEL_CACHE[key] = model
    return model, model_id


def _postprocess(path: Path, *, speed: float = 1.0, volume: float = 1.0):
    speed = max(0.7, min(1.3, float(speed or 1.0)))
    volume = max(0.5, min(1.5, float(volume or 1.0)))
    if abs(speed - 1.0) < 0.002 and abs(volume - 1.0) < 0.002:
        return
    import librosa
    import numpy as np
    import soundfile as sf
    y, sr = sf.read(str(path), always_2d=False)
    if getattr(y, "ndim", 1) > 1:
        y = y.mean(axis=1)
    y = np.asarray(y, dtype=np.float32)
    if abs(speed - 1.0) >= 0.002:
        y = librosa.effects.time_stretch(y, rate=speed)
    if abs(volume - 1.0) >= 0.002:
        y = np.clip(y * volume, -0.999, 0.999)
    sf.write(str(path), y, sr)


def _load_prompt(path: Path):
    import torch
    from qwen_tts.inference.qwen3_tts_model import VoiceClonePromptItem
    try:
        payload = torch.load(str(path), map_location="cpu", weights_only=True)
    except TypeError:
        payload = torch.load(str(path), map_location="cpu")
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise RuntimeError("Voice profile clone không hợp lệ.")
    items = []
    for raw in payload["items"]:
        if not isinstance(raw, dict):
            raise RuntimeError("Voice profile clone bị lỗi.")
        ref_code = raw.get("ref_code")
        if ref_code is not None and not torch.is_tensor(ref_code):
            ref_code = torch.tensor(ref_code)
        ref_spk = raw.get("ref_spk_embedding")
        if ref_spk is None:
            raise RuntimeError("Voice profile clone thiếu speaker embedding.")
        if not torch.is_tensor(ref_spk):
            ref_spk = torch.tensor(ref_spk)
        items.append(VoiceClonePromptItem(
            ref_code=ref_code,
            ref_spk_embedding=ref_spk,
            x_vector_only_mode=bool(raw.get("x_vector_only_mode", False)),
            icl_mode=bool(raw.get("icl_mode", not bool(raw.get("x_vector_only_mode", False)))),
            ref_text=raw.get("ref_text"),
        ))
    return items


def _save_prompt(path: Path, prompt_items) -> None:
    import torch
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    payload = {"format": "luna-qwen-voice-prompt-v1", "items": [asdict(item) for item in prompt_items]}
    torch.save(payload, str(temp))
    temp.replace(path)


def _language_arg(language_code: str, model_id: str) -> str:
    # Bản 1.7B tiếng Việt không có mã ngôn ngữ "Vietnamese": tác giả yêu cầu dùng "Auto".
    if model_id == MAX_VI_MODEL:
        return "Auto"
    return LANGUAGE_NAMES[language_code]


def _generation_kwargs(language_code: str, mode: str) -> dict:
    if mode == "max":
        if language_code == "vi":
            return {"do_sample": True, "temperature": 0.8, "top_k": 50, "top_p": 1.0,
                    "repetition_penalty": 1.05, "max_new_tokens": 4096}
        mode = "hq"
    # Keep the currently tuned Vietnamese settings, while HQ gets a little more
    # sampling freedom. Other languages use the stable public Qwen arguments.
    if language_code == "vi":
        if mode == "hq":
            return {
                "temperature": 0.35,
                "top_k": 30,
                "top_p": 0.92,
                "max_new_tokens": 4096,
                "repetition_penalty": 1.8,
                "subtalker_do_sample": True,
                "subtalker_temperature": 0.15,
                "subtalker_top_k": 25,
                "subtalker_top_p": 1.0,
            }
        return {
            "temperature": 0.25,
            "top_k": 20,
            "top_p": 0.9,
            "max_new_tokens": 4096,
            "repetition_penalty": 2.0,
            "subtalker_do_sample": True,
            "subtalker_temperature": 0.1,
            "subtalker_top_k": 20,
            "subtalker_top_p": 1.0,
        }
    return {
        "do_sample": True,
        "top_k": 50 if mode == "hq" else 30,
        "top_p": 1.0 if mode == "hq" else 0.95,
        "temperature": 0.9 if mode == "hq" else 0.75,
        "repetition_penalty": 1.05,
        "max_new_tokens": 4096,
    }


def synthesize(payload):
    import soundfile as sf
    total_steps = 8
    language_code = str(payload.get("language") or "vi").strip().lower().split("-", 1)[0]
    if language_code not in LANGUAGE_NAMES:
        language_code = "en"
    mode = str(payload.get("mode") or "fast").strip().lower()
    if mode not in {"fast", "hq", "max"}:
        mode = "fast"
    text = str(payload.get("text") or "").strip()
    ref_audio = str(payload.get("ref_audio") or "").strip()
    ref_text = str(payload.get("ref_text") or "").strip()
    prompt_file = Path(str(payload.get("prompt_file") or "")).expanduser() if payload.get("prompt_file") else None
    prompt_out = Path(str(payload.get("prompt_out") or "")).expanduser() if payload.get("prompt_out") else None
    out = Path(str(payload.get("out") or "")).expanduser().resolve()
    if not text:
        raise RuntimeError("Chưa có nội dung để tạo giọng.")
    out.parent.mkdir(parents=True, exist_ok=True)

    device_info = _device_metadata()
    device_name = str(device_info.get("device") or "cpu")
    _progress(1, total_steps, "preflight", "Đã kiểm tra dữ liệu đầu vào", device=device_name, mode=mode, **{k:v for k,v in device_info.items() if k != "device"})
    with _Heartbeat(2, total_steps, "model", "Đang kiểm tra/sửa và mở model Clone HQ", device=device_name, mode=mode):
        model, model_id = _load_model(language_code, mode, str(payload.get("model_id") or ""))
    _progress(3, total_steps, "model_ready", "Model Clone HQ đã sẵn sàng", device=device_name, model=model_id, mode=mode)

    prompt_items = None
    prompt_reused = False
    if prompt_file and prompt_file.is_file():
        with _Heartbeat(4, total_steps, "voice_profile", "Đang nạp Voice Profile đã lưu", device=device_name, mode=mode):
            prompt_items = _load_prompt(prompt_file)
        prompt_reused = True
    else:
        if not ref_audio or not Path(ref_audio).is_file():
            raise RuntimeError("Không tìm thấy file giọng mẫu đã lưu.")
        # FAST deliberately uses speaker embedding only. HQ uses ICL when the
        # reference transcript is supplied; otherwise it safely falls back to
        # x-vector mode because Qwen requires ref_text for ICL.
        xvector_only = mode == "fast" or not bool(ref_text)
        try:
            with _Heartbeat(4, total_steps, "voice_profile", "Đang phân tích đặc trưng giọng mẫu", device=device_name, mode=mode):
                import torch
                with torch.inference_mode():
                    prompt_items = model.create_voice_clone_prompt(
                        ref_audio=ref_audio,
                        ref_text=(None if xvector_only else ref_text),
                        x_vector_only_mode=xvector_only,
                    )
                if prompt_out:
                    _save_prompt(prompt_out.resolve(), prompt_items)
        except Exception:
            # Some compatible community models may not expose prompt creation.
            # Fall back to direct cloning instead of failing a working engine.
            prompt_items = None
    _progress(5, total_steps, "voice_profile_ready", "Đặc trưng giọng đã sẵn sàng", device=device_name, prompt_reused=prompt_reused, mode=mode)

    kwargs = _generation_kwargs(language_code, mode)
    with _Heartbeat(6, total_steps, "synthesis", "Đang sinh audio bằng giọng clone", device=device_name, mode=mode, gpu_name=device_info.get("gpu_name", ""), vram_total_mb=device_info.get("vram_total_mb", 0)):
        import torch
        with torch.inference_mode():
            if prompt_items is not None:
                wavs, sr = model.generate_voice_clone(
                    text=text,
                    language=_language_arg(language_code, model_id),
                    voice_clone_prompt=prompt_items,
                    **kwargs,
                )
            else:
                xvector_only = mode == "fast" or not bool(ref_text)
                wavs, sr = model.generate_voice_clone(
                    text=text,
                    language=_language_arg(language_code, model_id),
                    ref_audio=ref_audio,
                    ref_text=(None if xvector_only else ref_text),
                    x_vector_only_mode=xvector_only,
                    **kwargs,
                )

    _progress(7, total_steps, "postprocess", "Đang ghi và hậu xử lý audio", device=device_name, mode=mode)
    sf.write(str(out), wavs[0], sr)
    _postprocess(out, speed=float(payload.get("speed") or 1.0), volume=float(payload.get("volume") or 1.0))
    _progress(8, total_steps, "engine_done", "Engine đã tạo xong audio", device=device_name, mode=mode)
    return {
        "ok": True,
        "out": str(out),
        "sample_rate": int(sr),
        "model": model_id,
        "mode": mode,
        "prompt_saved": bool(prompt_out and prompt_out.is_file()),
        "prompt_reused": prompt_reused,
        "device": device_name,
        "gpu_name": str(device_info.get("gpu_name") or ""),
        "vram_total_mb": int(device_info.get("vram_total_mb") or 0),
        "dtype": str(device_info.get("dtype") or ""),
    }


def handle(payload):
    action = str(payload.get("action") or "synthesize")
    if action == "ping":
        import qwen_tts, torch, soundfile, librosa  # noqa
        return {"ok": True, **_device_metadata()}
    if action == "synthesize":
        return synthesize(payload)
    raise RuntimeError("Clone worker action không hợp lệ.")


def emit(prefix, payload):
    with _EMIT_LOCK:
        print(prefix + json.dumps(payload, ensure_ascii=False), flush=True)


def server():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
            emit("LUNA_RESULT=", handle(payload))
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            print(traceback.format_exc(limit=5), file=sys.stderr, flush=True)
            print("LUNA_ERROR=" + msg.replace("\n", " ")[:3000], flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", action="store_true")
    args = parser.parse_args()
    if args.server:
        server()


if __name__ == "__main__":
    main()
