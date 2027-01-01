from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable


CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
PY312_EMBED_URLS = (
    "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
    "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embeddable-amd64.zip",
)
PIP_JSON_URL = "https://pypi.org/pypi/pip/json"
GET_PIP_URLS = (
    "https://bootstrap.pypa.io/get-pip.py",
    "https://bootstrap.pypa.io/pip/get-pip.py",
)
SOX_URLS = (
    "https://downloads.sourceforge.net/project/sox/sox/14.4.2/sox-14.4.2-win32.zip",
    "https://sourceforge.net/projects/sox/files/sox/14.4.2/sox-14.4.2-win32.zip/download",
)
_INSTALL_TOTAL = 1000
MIN_FREE_GB = 6.0
RECOMMENDED_FREE_GB = 10.0
RUNTIME_VERSION = "3.12.10"
TORCH_VERSION = "2.8.0"
CUDA_WHEEL_INDEXES = (
    (12.8, "https://download.pytorch.org/whl/cu128", "CUDA 12.8"),
    (12.6, "https://download.pytorch.org/whl/cu126", "CUDA 12.6"),
)


def _run(args, timeout=3600, env=None):
    return subprocess.run(
        [str(x) for x in args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        shell=False,
        env=env,
    )


def _runtimes_root() -> Path:
    from app.voice_luna.core.paths import RUNTIMES
    return Path(RUNTIMES)


def clone_runtime_root() -> Path:
    # V20.3 uses Python 3.12 because it is the environment recommended by the
    # current Qwen3-TTS package. Keep the old 3.11 folder untouched until the
    # new runtime passes self-test so an already-working installation is never
    # destroyed by an update.
    return _runtimes_root() / "clone_hq" / "python312"


def _legacy_runtime_root() -> Path:
    return _runtimes_root() / "clone_hq" / "python311"


def _runtime_exe(root: Path) -> Path:
    return root / ("python.exe" if os.name == "nt" else "bin/python")


def clone_python() -> Path:
    preferred = _runtime_exe(clone_runtime_root())
    if _python_supported_ok(preferred):
        return preferred
    legacy = _runtime_exe(_legacy_runtime_root())
    if _python_supported_ok(legacy):
        return legacy
    return preferred


def _state_file() -> Path:
    return _runtimes_root() / "clone_hq" / "install_state.json"


def _log_file() -> Path:
    return _runtimes_root() / "clone_hq" / "install.log"


def _write_state(stage: str, *, message: str = "", error: str = "", extra: dict | None = None) -> None:
    path = _state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "stage": stage,
        "message": message,
        "error": error,
        "updated_at": time.time(),
        "portable_runtime": True,
    }
    if extra:
        payload.update(extra)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def install_state() -> dict:
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _append_log(title: str, text: str) -> None:
    try:
        path = _log_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {title}\n{text[-12000:]}\n")
    except Exception:
        pass


def _python_supported_ok(exe: Path, *, expected: tuple[int, int] | None = None) -> bool:
    if not exe.is_file():
        return False
    try:
        check = "import sys;print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
        cp = _run([exe, "-c", check], 25)
        if cp.returncode != 0:
            return False
        version = (cp.stdout or "").strip().splitlines()[-1:]
        if not version:
            return False
        major, minor = [int(x) for x in version[0].split(".")[:2]]
        if expected is not None:
            return (major, minor) == expected
        return (major, minor) in {(3, 12), (3, 11)}
    except Exception:
        return False


def _python311_ok(exe: Path) -> bool:
    # Backward-compatible helper used by older tests/modules.
    return _python_supported_ok(exe, expected=(3, 11))


def _python312_ok(exe: Path) -> bool:
    return _python_supported_ok(exe, expected=(3, 12))


def _imports_ok(exe: Path, modules: str) -> bool:
    if not _python_supported_ok(exe):
        return False
    try:
        cp = _run([exe, "-c", f"import {modules};print('LUNA_IMPORT_OK')"], 120)
        return cp.returncode == 0 and "LUNA_IMPORT_OK" in (cp.stdout or "")
    except Exception:
        return False


def _sox_root() -> Path:
    return _runtimes_root() / "clone_hq" / "tools" / "sox"


def sox_executable() -> Path | None:
    root = _sox_root()
    if not root.exists():
        return None
    direct = root / "sox.exe"
    if direct.is_file():
        return direct
    try:
        return next((p for p in root.rglob("sox.exe") if p.is_file()), None)
    except Exception:
        return None


def sox_bin_dir() -> Path | None:
    exe = sox_executable()
    return exe.parent if exe else None


def clone_worker_env(base: dict | None = None) -> dict:
    env = dict(base or os.environ)
    sox_dir = sox_bin_dir()
    if sox_dir:
        env["PATH"] = str(sox_dir) + os.pathsep + str(env.get("PATH") or "")
        env["LUNA_SOX_EXE"] = str(sox_dir / "sox.exe")
    return env


def engine_ready() -> tuple[bool, str]:
    py = clone_python()
    if not _python_supported_ok(py):
        return False, "Chưa cài bộ máy Clone."
    if not _imports_ok(py, "qwen_tts,torch,soundfile,librosa,sox"):
        return False, "Clone runtime chưa có đủ thư viện AI cần thiết."
    if os.name == "nt" and not sox_executable():
        return False, "Clone runtime chưa có bộ xử lý âm thanh portable."
    return True, "Bộ máy Clone đã sẵn sàng."


def _nvidia_details() -> dict:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"nvidia": False, "name": "", "vram_total_mb": 0, "driver": "", "cuda": ""}
    try:
        cp = _run([exe, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"], 12)
        if cp.returncode != 0 or not (cp.stdout or "").strip():
            raise RuntimeError(cp.stdout)
        first = (cp.stdout or "").strip().splitlines()[0]
        parts = [x.strip() for x in first.split(",")]
        cuda = ""
        cp2 = _run([exe], 12)
        match = re.search(r"CUDA Version:\s*([0-9.]+)", cp2.stdout or "")
        if match:
            cuda = match.group(1)
        return {
            "nvidia": True,
            "name": parts[0] if parts else "NVIDIA",
            "vram_total_mb": int(float(parts[1])) if len(parts) > 1 else 0,
            "driver": parts[2] if len(parts) > 2 else "",
            "cuda": cuda,
        }
    except Exception:
        return {"nvidia": False, "name": "", "vram_total_mb": 0, "driver": "", "cuda": ""}


def _parse_version_number(value: str) -> float:
    try:
        parts = str(value or "").strip().split(".")
        return float(f"{int(parts[0])}.{int(parts[1]) if len(parts) > 1 else 0}")
    except Exception:
        return 0.0


def _torch_runtime_details(exe: Path | None = None) -> dict:
    exe = Path(exe or clone_python())
    if not _python_supported_ok(exe):
        return {"torch": False, "cuda_available": False, "device": "cpu", "gpu_name": "", "vram_total_mb": 0, "torch_version": "", "torch_cuda": ""}
    code = (
        "import json,torch;"
        "ok=bool(torch.cuda.is_available());"
        "name=(torch.cuda.get_device_name(0) if ok else '');"
        "vram=(int(torch.cuda.get_device_properties(0).total_memory/1024/1024) if ok else 0);"
        "print(json.dumps({'torch':True,'cuda_available':ok,'device':'cuda:0' if ok else 'cpu','gpu_name':name,'vram_total_mb':vram,'torch_version':str(torch.__version__),'torch_cuda':str(torch.version.cuda or '')}))"
    )
    try:
        cp = _run([exe, "-c", code], 90, env=clone_worker_env(os.environ))
        if cp.returncode != 0:
            raise RuntimeError(cp.stdout or "torch probe failed")
        line = (cp.stdout or "").strip().splitlines()[-1]
        data = json.loads(line)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        return {"torch": False, "cuda_available": False, "device": "cpu", "gpu_name": "", "vram_total_mb": 0, "torch_version": "", "torch_cuda": "", "error": str(exc)[:500]}


def clone_acceleration_status() -> dict:
    nvidia = _nvidia_details()
    runtime = _torch_runtime_details()
    return {
        "nvidia": bool(nvidia.get("nvidia")),
        "hardware": nvidia,
        "runtime": runtime,
        "gpu_enabled": bool(runtime.get("cuda_available")),
        "device": str(runtime.get("device") or "cpu"),
        "gpu_name": str(runtime.get("gpu_name") or nvidia.get("name") or ""),
        "vram_total_mb": int(runtime.get("vram_total_mb") or nvidia.get("vram_total_mb") or 0),
    }


def _cuda_index_candidates(nvidia: dict) -> list[tuple[str, str]]:
    driver_cuda = _parse_version_number(str(nvidia.get("cuda") or ""))
    result: list[tuple[str, str]] = []
    for minimum, url, label in CUDA_WHEEL_INDEXES:
        if driver_cuda >= minimum:
            result.append((url, label))
    # A newer NVIDIA driver is backward compatible with CUDA 12.x wheels. If
    # nvidia-smi omitted its CUDA banner, try the conservative 12.6 wheel last.
    if bool(nvidia.get("nvidia")) and not result and not driver_cuda:
        result.append((CUDA_WHEEL_INDEXES[-1][1], CUDA_WHEEL_INDEXES[-1][2]))
    return result


def _ensure_gpu_acceleration(exe: Path, progress=None) -> dict:
    """Upgrade the private Clone runtime to CUDA when the machine supports it.

    This never makes Clone unusable: if CUDA installation/self-test fails, LUNA
    restores/keeps the CPU path and records the reason instead of crashing.
    """
    nvidia = _nvidia_details()
    current = _torch_runtime_details(exe)
    if current.get("cuda_available"):
        return {"gpu_enabled": True, "runtime_changed": False, "device": current, "hardware": nvidia, "error": ""}
    if not nvidia.get("nvidia"):
        return {"gpu_enabled": False, "runtime_changed": False, "device": current, "hardware": nvidia, "error": "Không phát hiện NVIDIA GPU."}

    candidates = _cuda_index_candidates(nvidia)
    if not candidates:
        return {
            "gpu_enabled": False, "runtime_changed": False, "device": current, "hardware": nvidia,
            "error": "Driver NVIDIA hiện tại chưa đủ mới cho CUDA runtime của Clone HQ. Hãy cập nhật driver NVIDIA để mở tăng tốc GPU.",
        }

    errors = []
    for index_url, label in candidates:
        _progress(progress, 620, f"Đang mở khóa tăng tốc GPU · {label}")
        cp = _pip_install(
            exe,
            [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}"],
            index_url=index_url,
            timeout=7200,
            force_reinstall=True,
        )
        if cp.returncode != 0:
            errors.append(f"{label}: pip failed")
            continue
        probe = _torch_runtime_details(exe)
        if probe.get("cuda_available"):
            _append_log("GPU ACCELERATION", f"Enabled {label} on {probe.get('gpu_name','GPU')} · torch={probe.get('torch_version','')} · torch_cuda={probe.get('torch_cuda','')}")
            return {"gpu_enabled": True, "runtime_changed": True, "device": probe, "hardware": nvidia, "error": "", "cuda_label": label}
        errors.append(f"{label}: torch.cuda.is_available()=False")

    # Do not leave a half-upgraded runtime behind. Reinstall the universal CPU
    # wheels only when torch import itself became broken.
    final_probe = _torch_runtime_details(exe)
    if not final_probe.get("torch"):
        _progress(progress, 655, "GPU chưa tương thích · đang khôi phục chế độ CPU")
        restore = _pip_install(
            exe,
            [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}"],
            index_url="https://download.pytorch.org/whl/cpu",
            timeout=7200,
            force_reinstall=True,
        )
        if restore.returncode == 0:
            final_probe = _torch_runtime_details(exe)
    detail = "; ".join(errors) or "CUDA self-test failed"
    _append_log("GPU ACCELERATION FALLBACK", detail)
    return {
        "gpu_enabled": False, "runtime_changed": False, "device": final_probe, "hardware": nvidia,
        "error": "GPU được phát hiện nhưng CUDA runtime chưa hoạt động; LUNA tạm dùng CPU. " + detail,
    }


def clone_device_profile() -> dict:
    try:
        from app.voice_luna.modules.adaptive_turbo.device_profiler import profile
        raw = profile("auto")
        gpu = dict(raw.get("gpu") or {})
        ram = int(raw.get("ram_total_mb") or 0)
        cores = int(raw.get("cores") or (os.cpu_count() or 1))
        vram = int(gpu.get("vram_total_mb") or 0)
        nvidia = bool(gpu.get("nvidia"))
        if nvidia and vram >= 6000 and (not ram or ram >= 12000):
            recommended, label = "hq", "Chất lượng cao"
            reason = "GPU/RAM phù hợp để ưu tiên độ giống và sắc thái."
        elif (nvidia and vram >= 3000) or (ram >= 12000 and cores >= 6):
            recommended, label = "fast", "Clone nhanh"
            reason = "Cấu hình phù hợp chế độ nhanh; vẫn giữ chất giọng nhưng nhẹ máy hơn."
        else:
            recommended, label = "fast", "Clone nhanh · nhẹ máy"
            reason = "LUNA ưu tiên chế độ nhẹ để tránh treo máy; có thể thử HQ nếu bạn muốn."
        state = install_state()
        if str(state.get("baseline") or "").lower() == "cpu" and not nvidia:
            recommended, label = "fast", "Clone nhanh · tương thích"
            reason = "Thiết bị đang dùng CPU; LUNA ưu tiên Clone nhanh để máy chạy ổn định."
        return {
            "recommended_mode": recommended,
            "recommended_label": label,
            "reason": reason,
            "cpu_cores": cores,
            "ram_total_mb": ram,
            "ram_free_mb": int(raw.get("ram_free_mb") or 0),
            "gpu": gpu,
        }
    except Exception:
        gpu = _nvidia_details()
        return {
            "recommended_mode": "hq" if gpu.get("nvidia") and int(gpu.get("vram_total_mb") or 0) >= 6000 else "fast",
            "recommended_label": "Chất lượng cao" if gpu.get("nvidia") and int(gpu.get("vram_total_mb") or 0) >= 6000 else "Clone nhanh",
            "reason": "LUNA tự chọn theo phần cứng hiện có.",
            "cpu_cores": os.cpu_count() or 1,
            "ram_total_mb": 0,
            "ram_free_mb": 0,
            "gpu": gpu,
        }


def resolve_clone_mode(requested: str | None) -> str:
    value = str(requested or "auto").strip().lower()
    if value in {"fast", "hq", "max"}:
        return value
    # "Tự động" không bao giờ chọn MAX: model Mạnh nhất chỉ dùng khi người dùng tự tải và tự chọn.
    return str(clone_device_profile().get("recommended_mode") or "fast")


# ---- Clone MẠNH NHẤT (tải riêng, chỉ khi người dùng muốn) ----
MAX_MODEL_VI = "beyoru/Qwen3-TTS-12Hz-1.7B-Vi"        # Qwen3-TTS 1.7B tinh chỉnh tiếng Việt · Apache-2.0
MAX_MODEL_GLOBAL = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"     # Qwen3-TTS 1.7B gốc · Apache-2.0 · 10 ngôn ngữ
MAX_MODEL_BYTES = {MAX_MODEL_VI: 4_695_000_000, MAX_MODEL_GLOBAL: 4_540_000_000}
MAX_ALLOW_PATTERNS = ["*.json", "*.txt", "*.model", "*.safetensors", "speech_tokenizer/*"]


def max_model_for(language: str) -> str:
    return MAX_MODEL_VI if str(language or "vi").strip().lower().split("-", 1)[0] == "vi" else MAX_MODEL_GLOBAL


def model_id_for(language: str, mode: str) -> str:
    language = str(language or "vi").strip().lower().split("-", 1)[0]
    mode = resolve_clone_mode(mode)
    if mode == "max":
        return max_model_for(language)
    if language == "vi":
        return "g-group-ai-lab/gwen-tts-0.6B"
    return "Qwen/Qwen3-TTS-12Hz-1.7B-Base" if mode == "hq" else "Qwen/Qwen3-TTS-12Hz-0.6B-Base"


def clone_model_cache() -> Path:
    from app.voice_luna.core.paths import ROOT
    return (Path(ROOT) / "models" / "clone_hq" / "transformers").resolve()


def _repo_cache_dir(model_id: str) -> Path:
    return clone_model_cache() / ("models--" + model_id.replace("/", "--"))


def model_downloaded(model_id: str) -> bool:
    snaps = _repo_cache_dir(model_id) / "snapshots"
    try:
        for snap in snaps.iterdir():
            main = snap / "model.safetensors"
            speech = snap / "speech_tokenizer" / "model.safetensors"
            if (snap / "config.json").is_file() and (snap / "speech_tokenizer" / "config.json").is_file() \
                    and main.is_file() and speech.is_file() and main.stat().st_size > 1_000_000_000:
                return True
    except Exception:
        pass
    return False


def model_bytes_on_disk(model_id: str) -> int:
    total = 0
    try:
        for p in (_repo_cache_dir(model_id) / "blobs").iterdir():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    except Exception:
        pass
    return total


def max_hardware_check() -> dict:
    """Máy có đủ mạnh cho Clone Mạnh nhất (Qwen3-TTS 1.7B)?"""
    profile = clone_device_profile()
    gpu = dict(profile.get("gpu") or {})
    vram = int(gpu.get("vram_total_mb") or 0)
    ram = int(profile.get("ram_total_mb") or 0)
    cores = int(profile.get("cpu_cores") or 1)
    try:
        free_gb = shutil.disk_usage(str(clone_model_cache().anchor or clone_model_cache())).free / 1024 ** 3
    except Exception:
        free_gb = 99.0
    if gpu.get("nvidia") and vram >= 7500:
        level, label, note = "great", "Rất phù hợp", f"GPU {gpu.get('name') or 'NVIDIA'} · {round(vram / 1024)} GB VRAM chạy mượt model 1.7B."
    elif gpu.get("nvidia") and vram >= 5500:
        level, label, note = "ok", "Chạy được", f"GPU {round(vram / 1024)} GB VRAM: chạy được, đoạn dài sẽ chậm hơn một chút."
    elif ram >= 15000 and cores >= 8:
        gpu_txt = f"GPU {round(vram / 1024)} GB VRAM chưa đủ cho model 1.7B" if gpu.get("nvidia") and vram else "Máy không có GPU NVIDIA"
        level, label, note = "slow", "Chạy được nhưng chậm", f"{gpu_txt} nên sẽ chạy bằng CPU ({cores} luồng, {round(ram / 1024)} GB RAM): chất lượng như nhau nhưng chậm hơn nhiều, hợp với đoạn ngắn."
    else:
        level, label, note = "weak", "Máy chưa đủ mạnh", "Cần GPU NVIDIA từ 6 GB VRAM, hoặc CPU 8 nhân và RAM 16 GB. Hãy dùng Clone nhanh hoặc Chất lượng cao."
    return {"level": level, "label": label, "note": note, "allowed": level != "weak",
            "free_gb": round(free_gb, 1), "disk_ok": free_gb >= 6.0,
            "vram_total_mb": vram, "ram_total_mb": ram, "cpu_cores": cores, "gpu_name": str(gpu.get("name") or "")}


def max_model_status(language: str = "vi") -> dict:
    hw = max_hardware_check()
    models = []
    for mid, lang_label in ((MAX_MODEL_VI, "Tiếng Việt"), (MAX_MODEL_GLOBAL, "10 ngôn ngữ khác")):
        models.append({"model_id": mid, "label": lang_label, "downloaded": model_downloaded(mid),
                       "size_gb": round(MAX_MODEL_BYTES[mid] / 1e9, 1), "on_disk_gb": round(model_bytes_on_disk(mid) / 1e9, 2)})
    want = max_model_for(language)
    return {"hardware": hw, "models": models, "model_id": want, "downloaded": model_downloaded(want)}


def download_max_model(model_id: str, progress: Callable | None = None, interrupted: Callable | None = None) -> dict:
    """Tải model Mạnh nhất bằng runtime Clone riêng (tiếp tục được nếu bị ngắt)."""
    if model_id not in MAX_MODEL_BYTES:
        raise RuntimeError("Model không nằm trong danh sách được hỗ trợ.")
    ready, message = engine_ready()
    if not ready:
        raise RuntimeError(message + " Hãy cài bộ Clone trước.")
    hw = max_hardware_check()
    if not hw["disk_ok"]:
        raise RuntimeError(f"Ổ đĩa chỉ còn {hw['free_gb']} GB trống; cần khoảng 6 GB để tải model Mạnh nhất.")
    cache = clone_model_cache(); cache.mkdir(parents=True, exist_ok=True)
    env = clone_worker_env(dict(os.environ))
    env.update({"HF_HOME": str(cache.parent), "HF_HUB_CACHE": str(cache), "HUGGINGFACE_HUB_CACHE": str(cache),
                "TRANSFORMERS_CACHE": str(cache), "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1"})
    workers = max(4, min(16, os.cpu_count() or 8))
    code = ("import sys,json;from huggingface_hub import snapshot_download;"
            f"p=snapshot_download(repo_id={model_id!r},cache_dir={str(cache)!r},allow_patterns={MAX_ALLOW_PATTERNS!r},max_workers={workers});"
            "print('LUNA_SNAPSHOT='+p)")
    expected = MAX_MODEL_BYTES[model_id]
    proc = subprocess.Popen([str(clone_python()), "-I", "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", env=env,
                            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    import threading
    out_lines: list[str] = []
    reader = threading.Thread(target=lambda: out_lines.extend(proc.stdout), daemon=True); reader.start()
    last = -1
    try:
        while proc.poll() is None:
            if interrupted and interrupted():
                proc.kill(); raise InterruptedError("Đã dừng tải model.")
            done = 0
            try:
                for p in (_repo_cache_dir(model_id) / "blobs").iterdir():
                    try: done += p.stat().st_size
                    except OSError: pass
            except Exception:
                pass
            pct = max(0, min(99, int(done * 100 / expected)))
            if progress and pct != last:
                last = pct
                progress(pct, 100, f"Đang tải model Mạnh nhất · {done / 1e9:.2f}/{expected / 1e9:.1f} GB")
            time.sleep(1.0)
    finally:
        if proc.poll() is None:
            proc.kill()
    reader.join(timeout=2)
    output = "".join(out_lines)
    _append_log("MAX MODEL DOWNLOAD " + model_id, output)
    if proc.returncode != 0 or not model_downloaded(model_id):
        tail = output.strip().splitlines()[-1:] or [""]
        raise RuntimeError("Tải model chưa xong (có thể do mạng). Bấm Tải lại để tiếp tục từ phần đã tải. " + tail[0][:300])
    if progress:
        progress(100, 100, "Model Mạnh nhất đã sẵn sàng")
    return {"model_id": model_id, "downloaded": True}


def delete_max_model(model_id: str) -> dict:
    if model_id not in MAX_MODEL_BYTES:
        raise RuntimeError("Model không nằm trong danh sách được hỗ trợ.")
    if model_id == MAX_MODEL_GLOBAL:
        # Model này cũng là model "Chất lượng cao" cho ngôn ngữ khác tiếng Việt → vẫn xóa được, sẽ tự tải lại khi cần.
        pass
    shutil.rmtree(_repo_cache_dir(model_id), ignore_errors=True)
    return {"model_id": model_id, "downloaded": model_downloaded(model_id)}


def _progress(cb, current: int, message: str) -> None:
    _write_state("INSTALLING", message=message, extra={"progress": max(0, min(100, round(int(current) * 100 / _INSTALL_TOTAL)))})
    if cb:
        cb(max(0, min(_INSTALL_TOTAL, int(current))), _INSTALL_TOTAL, message)


def _download_resumable(url: str, dest: Path, progress=None, *, start=0, span=100, label="Đang tải", min_bytes=1) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    existing = part.stat().st_size if part.is_file() else 0
    headers = {"User-Agent": "LUNA-Voice-Clone/1.2"}
    if existing > 0:
        headers["Range"] = f"bytes={existing}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=180) as src:
        status = getattr(src, "status", None) or src.getcode()
        content_range = src.headers.get("Content-Range", "")
        content_length = int(src.headers.get("Content-Length") or 0)
        resumed = existing > 0 and (status == 206 or content_range.lower().startswith("bytes"))
        if existing and not resumed:
            existing = 0
        mode = "ab" if resumed else "wb"
        total = existing + content_length if content_length else 0
        done = existing
        with part.open(mode) as dst:
            while True:
                block = src.read(1024 * 1024)
                if not block:
                    break
                dst.write(block)
                done += len(block)
                frac = (done / total) if total else 0.2
                current = start + int(max(0.0, min(1.0, frac)) * span)
                amount = f"{done/1024/1024:.1f}/{total/1024/1024:.1f} MB" if total else f"{done/1024/1024:.1f} MB"
                _progress(progress, current, f"{label} · {amount}")
    if not part.is_file() or part.stat().st_size < min_bytes:
        raise RuntimeError(f"File tải về không đầy đủ: {dest.name}")
    part.replace(dest)


def _safe_extract_zip(archive: Path, root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    target = root.resolve()
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            out = (root / info.filename).resolve()
            try:
                out.relative_to(target)
            except ValueError as exc:
                raise RuntimeError("Runtime ZIP không hợp lệ.") from exc
        zf.extractall(root)


def _zip_contains(archive: Path, filename: str) -> bool:
    try:
        with zipfile.ZipFile(archive, "r") as zf:
            wanted = filename.lower()
            return any(Path(name).name.lower() == wanted for name in zf.namelist())
    except Exception:
        return False


def _configure_embedded_python(root: Path) -> None:
    site_packages = root / "Lib" / "site-packages"
    site_packages.mkdir(parents=True, exist_ok=True)
    pth_files = list(root.glob("python*._pth"))
    if not pth_files:
        raise RuntimeError("Portable Python thiếu file cấu hình _pth.")
    pth = pth_files[0]
    lines = []
    for raw in pth.read_text(encoding="utf-8", errors="ignore").splitlines():
        text = raw.strip()
        if text.lower() == "#import site":
            text = "import site"
        if text:
            lines.append(text)
    for extra in (".", "Lib", "Lib/site-packages", "import site"):
        if extra not in lines:
            lines.append(extra)
    pth.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _portable_python_install(progress=None) -> Path:
    root = clone_runtime_root()
    exe = _runtime_exe(root)
    if _python312_ok(exe):
        return exe
    if os.name != "nt":
        raise RuntimeError("Clone HQ hiện chỉ chạy trên Windows 10/11 x64. Trên máy này bạn vẫn dùng được toàn bộ Kho giọng.")
    machine = (platform.machine() or os.environ.get("PROCESSOR_ARCHITECTURE", "")).lower()
    if machine not in {"amd64", "x86_64", "x64"}:
        raise RuntimeError("Thiết bị này không phải Windows x64. Bộ Clone hiện hỗ trợ Windows 10/11 Intel/AMD 64-bit.")

    installers = _runtimes_root() / "installers"
    installers.mkdir(parents=True, exist_ok=True)
    archive = installers / "python-3.12.10-portable-amd64.zip"
    if not archive.is_file() or archive.stat().st_size < 8_000_000 or not _zip_contains(archive, "python.exe"):
        last = None
        for url in PY312_EMBED_URLS:
            try:
                archive.unlink(missing_ok=True)
                _download_resumable(url, archive, progress, start=20, span=150, label="Đang tải runtime portable", min_bytes=8_000_000)
                if not _zip_contains(archive, "python.exe"):
                    raise RuntimeError("Runtime ZIP tải về không hợp lệ.")
                last = None
                break
            except Exception as exc:
                last = exc
        if last:
            raise RuntimeError("Không tải được runtime portable từ Python.org. Kiểm tra mạng/tường lửa rồi bấm Thử lại. " + str(last)) from last

    _progress(progress, 185, "Đang giải nén runtime portable · không cần quyền Admin")
    staging = root.with_name(root.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        _safe_extract_zip(archive, staging)
        _configure_embedded_python(staging)
        staged_exe = staging / "python.exe"
        if not _python312_ok(staged_exe):
            raise RuntimeError("Portable Python 3.12 tự kiểm tra không thành công.")
        old = root.with_name(root.name + ".old")
        shutil.rmtree(old, ignore_errors=True)
        if root.exists():
            root.replace(old)
        staging.replace(root)
        shutil.rmtree(old, ignore_errors=True)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if not _python312_ok(exe):
        raise RuntimeError("Không khởi động được runtime portable sau khi giải nén.")
    return exe


def _pip_wheel_url() -> tuple[str, str, str]:
    req = urllib.request.Request(PIP_JSON_URL, headers={"User-Agent": "LUNA-Voice-Clone/1.3"})
    with urllib.request.urlopen(req, timeout=60) as src:
        data = json.loads(src.read().decode("utf-8"))
    for item in data.get("urls") or []:
        name = str(item.get("filename") or "")
        if item.get("packagetype") == "bdist_wheel" and name.endswith("-py3-none-any.whl"):
            digest = str(((item.get("digests") or {}).get("sha256")) or "")
            return str(item.get("url") or ""), name, digest
    raise RuntimeError("PyPI không trả về pip wheel phù hợp.")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _site_packages(exe: Path) -> Path:
    target = exe.parent / "Lib" / "site-packages"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _remove_broken_pip(target: Path) -> None:
    for candidate in list(target.glob("pip")) + list(target.glob("pip-*.dist-info")):
        try:
            if candidate.is_dir():
                shutil.rmtree(candidate, ignore_errors=True)
            else:
                candidate.unlink(missing_ok=True)
        except OSError:
            pass


def _bootstrap_pip(exe: Path, progress=None) -> None:
    cp = _run([exe, "-m", "pip", "--version"], 60)
    if cp.returncode == 0:
        return
    installers = _runtimes_root() / "installers"
    installers.mkdir(parents=True, exist_ok=True)
    target = _site_packages(exe)
    _progress(progress, 225, "Đang chuẩn bị bộ cài thư viện nội bộ")

    # Primary path: a wheel is already a ZIP. Extracting the official pip wheel
    # directly is much more reliable in the embeddable distribution than asking
    # pip to install itself (the failure seen in V20.2).
    wheel_error = None
    try:
        url, name, expected_hash = _pip_wheel_url()
        wheel = installers / name
        if not wheel.is_file() or wheel.stat().st_size < 500_000:
            _download_resumable(url, wheel, progress, start=230, span=35, label="Đang tải bộ cài thư viện nội bộ", min_bytes=500_000)
        if expected_hash and _sha256(wheel).lower() != expected_hash.lower():
            wheel.unlink(missing_ok=True)
            raise RuntimeError("Checksum pip wheel không khớp.")
        with zipfile.ZipFile(wheel, "r") as zf:
            names = set(zf.namelist())
            if "pip/__main__.py" not in names:
                raise RuntimeError("pip wheel tải về không hợp lệ.")
        _remove_broken_pip(target)
        _safe_extract_zip(wheel, target)
        cp = _run([exe, "-m", "pip", "--version"], 60)
        _append_log("BOOTSTRAP PIP WHEEL", cp.stdout or "")
        if cp.returncode == 0:
            return
        wheel_error = RuntimeError(cp.stdout or "pip wheel extraction failed")
    except Exception as exc:
        wheel_error = exc
        _append_log("BOOTSTRAP PIP WHEEL FAILED", f"{type(exc).__name__}: {exc}")

    # Fallback: official get-pip.py, still executed only by LUNA's private
    # portable Python. It never installs Python or modifies PATH/Registry.
    _progress(progress, 270, "Đang thử cách cài tương thích")
    get_pip = installers / "get-pip.py"
    last = None
    for url in GET_PIP_URLS:
        try:
            if not get_pip.is_file() or get_pip.stat().st_size < 500_000:
                _download_resumable(url, get_pip, progress, start=272, span=22, label="Đang tải bộ cài tương thích", min_bytes=500_000)
            cp = _run([exe, str(get_pip), "--disable-pip-version-check", "--no-warn-script-location"], 1200)
            _append_log("BOOTSTRAP GET-PIP", cp.stdout or "")
            if cp.returncode == 0 and _run([exe, "-m", "pip", "--version"], 60).returncode == 0:
                return
            last = RuntimeError(cp.stdout or "get-pip failed")
        except Exception as exc:
            last = exc
            try:
                get_pip.unlink(missing_ok=True)
            except OSError:
                pass
    detail = last or wheel_error
    raise RuntimeError("Không chuẩn bị được bộ cài thư viện nội bộ. LUNA đã thử cả hai cách cài. Chi tiết nằm trong install.log. " + str(detail or ""))


def _pip_install(exe: Path, packages: list[str], *, index_url: str | None = None, timeout: int = 3600, no_deps: bool = False, force_reinstall: bool = False):
    cache = _runtimes_root() / "cache" / "pip"
    cache.mkdir(parents=True, exist_ok=True)
    args = [
        exe, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "--no-input",
        "--retries", "8", "--timeout", "90", "--prefer-binary", "--upgrade-strategy", "only-if-needed",
        "--cache-dir", cache,
    ]
    if index_url:
        args += ["--index-url", index_url]
    if no_deps:
        args += ["--no-deps"]
    if force_reinstall:
        args += ["--upgrade", "--force-reinstall"]
    args += packages
    env = clone_worker_env(os.environ)
    cp = _run(args, timeout, env=env)
    _append_log("PIP " + " ".join(packages), cp.stdout or "")
    return cp


def _install_sox(progress=None) -> Path:
    existing = sox_executable()
    if existing:
        return existing
    if os.name != "nt":
        raise RuntimeError("SoX portable hiện chỉ được đóng gói cho Windows.")
    installers = _runtimes_root() / "installers"
    installers.mkdir(parents=True, exist_ok=True)
    archive = installers / "sox-14.4.2-win32.zip"
    last = None
    if not archive.is_file() or archive.stat().st_size < 2_000_000 or not _zip_contains(archive, "sox.exe"):
        for url in SOX_URLS:
            try:
                archive.unlink(missing_ok=True)
                _download_resumable(url, archive, progress, start=300, span=28, label="Đang tải bộ xử lý âm thanh portable", min_bytes=2_000_000)
                if not _zip_contains(archive, "sox.exe"):
                    raise RuntimeError("Gói SoX tải về không hợp lệ hoặc bị trang web chặn.")
                last = None
                break
            except Exception as exc:
                last = exc
        if last:
            raise RuntimeError("Không tải được bộ xử lý âm thanh portable (SoX). Kiểm tra mạng rồi bấm Sửa / cài lại. " + str(last)) from last
    root = _sox_root()
    staging = root.with_name(root.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        _safe_extract_zip(archive, staging)
        found = next((p for p in staging.rglob("sox.exe") if p.is_file()), None)
        if not found:
            raise RuntimeError("Gói SoX portable tải về không có sox.exe.")
        old = root.with_name(root.name + ".old")
        shutil.rmtree(old, ignore_errors=True)
        if root.exists():
            root.replace(old)
        staging.replace(root)
        shutil.rmtree(old, ignore_errors=True)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    found = sox_executable()
    if not found:
        raise RuntimeError("Không khởi động được bộ xử lý âm thanh portable.")
    return found


def _preflight() -> dict:
    root = _runtimes_root()
    root.mkdir(parents=True, exist_ok=True)
    probe = root / ".write-test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except Exception as exc:
        raise RuntimeError("LUNA không có quyền ghi vào Voice Core. Hãy chọn thư mục người dùng có quyền ghi. " + str(exc)) from exc
    usage = shutil.disk_usage(root)
    free_gb = usage.free / (1024 ** 3)
    if free_gb < MIN_FREE_GB:
        raise RuntimeError(f"Ổ đĩa chỉ còn {free_gb:.1f} GB. Bộ Clone cần tối thiểu khoảng {MIN_FREE_GB:.0f} GB trống để cài và tải model.")
    return {"free_gb": round(free_gb, 1), "recommended_free_gb": RECOMMENDED_FREE_GB}


def ensure_clone_engine(progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Install/repair Clone HQ and use the fastest safe device available.

    V20.5 keeps CPU as a guaranteed fallback, but no longer locks NVIDIA
    machines to CPU. A compatible NVIDIA GPU is upgraded to CUDA automatically;
    the runtime is self-tested before it is marked ready.
    """
    if os.name != "nt":
        raise RuntimeError("Clone HQ hiện chỉ chạy trên Windows 10/11 x64. Trên máy này bạn vẫn dùng được toàn bộ Kho giọng.")

    ready, _ = engine_ready()
    if ready:
        exe = clone_python()
        accel = _ensure_gpu_acceleration(exe, progress)
        baseline = "gpu" if accel.get("gpu_enabled") else "cpu"
        _write_state("READY", message="Bộ Clone đã sẵn sàng", extra={
            "progress": 100,
            "runtime_version": RUNTIME_VERSION,
            "baseline": baseline,
            "gpu_runtime": bool(accel.get("gpu_enabled")),
            "gpu_error": str(accel.get("error") or ""),
            "device": accel.get("device") or {},
        })
        _progress(progress, _INSTALL_TOTAL, "Bộ Clone đã sẵn sàng · " + ("GPU" if baseline == "gpu" else "CPU"))
        return {
            "ready": True,
            "python": str(exe),
            "device": clone_device_profile(),
            "acceleration": accel,
            "gpu_runtime": bool(accel.get("gpu_enabled")),
            "baseline": baseline,
            "already_installed": True,
            "runtime_changed": bool(accel.get("runtime_changed")),
            "portable": True,
        }

    preflight = _preflight()
    _write_state("INSTALLING", message="Đang kiểm tra thiết bị", extra={"preflight": preflight, "runtime_version": RUNTIME_VERSION})
    _progress(progress, 5, f"Kiểm tra thiết bị · còn {preflight['free_gb']:.1f} GB trống")

    try:
        exe = _portable_python_install(progress)
        _bootstrap_pip(exe, progress)
        from app.voice_luna.core.private_python import ensure_vc_runtime
        ensure_vc_runtime(exe)

        _progress(progress, 310, "Đang hoàn thiện bộ cài nội bộ")
        cp = _pip_install(exe, ["setuptools>=75", "wheel>=0.45"], timeout=1200)
        if cp.returncode != 0:
            raise RuntimeError("Không chuẩn bị được công cụ cài thư viện. Chi tiết nằm trong install.log.")

        sox = _install_sox(progress)

        # Prefer CUDA immediately when NVIDIA + driver are compatible. If that
        # path fails, install CPU wheels so every customer machine can still use Clone.
        runtime_changed = False
        if not _imports_ok(exe, "torch,torchaudio"):
            nvidia = _nvidia_details()
            installed_torch = False
            if nvidia.get("nvidia"):
                for index_url, label in _cuda_index_candidates(nvidia):
                    _progress(progress, 360, f"Đang cài bộ xử lý AI tăng tốc GPU · {label}")
                    cp = _pip_install(
                        exe,
                        [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}"],
                        index_url=index_url,
                        timeout=7200,
                    )
                    if cp.returncode == 0 and _torch_runtime_details(exe).get("cuda_available"):
                        installed_torch = True
                        runtime_changed = True
                        break
            if not installed_torch:
                _progress(progress, 470, "Đang cài bộ xử lý AI tương thích CPU")
                cp = _pip_install(
                    exe,
                    [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}"],
                    index_url="https://download.pytorch.org/whl/cpu",
                    timeout=7200,
                )
                if cp.returncode != 0:
                    _progress(progress, 570, "Kho CPU bị chặn · đang thử nguồn dự phòng")
                    cp = _pip_install(exe, [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}"], timeout=7200)
                if cp.returncode != 0:
                    raise RuntimeError("Không cài được bộ xử lý AI. Kiểm tra mạng/tường lửa; chi tiết nằm trong install.log.")
                runtime_changed = True

        if not _imports_ok(exe, "qwen_tts,soundfile,librosa,sox"):
            _progress(progress, 700, "Đang cài LUNA Clone Engine")
            cp = _pip_install(exe, ["qwen-tts==0.1.1"], timeout=7200)
            if cp.returncode != 0:
                _progress(progress, 785, "Đang thử bộ Clone tối giản tương thích")
                deps = [
                    "transformers==4.57.3", "accelerate==1.12.0", "sentencepiece",
                    "librosa", "soundfile", "sox", "onnxruntime", "einops", "huggingface_hub",
                ]
                cp1 = _pip_install(exe, deps, timeout=5400)
                cp2 = _pip_install(exe, ["qwen-tts==0.1.1"], timeout=1800, no_deps=True) if cp1.returncode == 0 else cp1
                if cp1.returncode != 0 or cp2.returncode != 0:
                    raise RuntimeError("Không cài được LUNA Clone Engine. LUNA đã thử cả bản đầy đủ và bản tối giản; chi tiết nằm trong install.log.")
            runtime_changed = True

        # Existing CPU installs are upgraded here as well. GPU failure is a
        # non-fatal optimization failure; Clone continues on CPU.
        accel = _ensure_gpu_acceleration(exe, progress)
        runtime_changed = runtime_changed or bool(accel.get("runtime_changed"))

        _progress(progress, 910, "Đang kiểm tra các thành phần")
        check = _run([exe, "-m", "pip", "check"], 300, env=clone_worker_env(os.environ))
        _append_log("PIP CHECK", check.stdout or "")

        ready, message = engine_ready()
        if not ready:
            raise RuntimeError(message)
        env = clone_worker_env(os.environ)
        cp = _run([
            exe, "-c",
            "import json,shutil,qwen_tts,torch,soundfile,librosa,sox;"
            "assert shutil.which('sox');"
            "print(json.dumps({'torch':torch.__version__,'cuda':bool(torch.cuda.is_available()),'device':torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'}));"
            "print('LUNA_CLONE_SELFTEST_OK')",
        ], 240, env=env)
        _append_log("SELF TEST", cp.stdout or "")
        if cp.returncode != 0 or "LUNA_CLONE_SELFTEST_OK" not in (cp.stdout or ""):
            raise RuntimeError("Runtime đã cài nhưng self-test thất bại. Hãy bấm Sửa / cài lại; chi tiết nằm trong install.log.")

        legacy = _legacy_runtime_root()
        if legacy.exists() and legacy.resolve() != clone_runtime_root().resolve():
            shutil.rmtree(legacy, ignore_errors=True)

        final_accel = clone_acceleration_status()
        baseline = "gpu" if final_accel.get("gpu_enabled") else "cpu"
        device = clone_device_profile()
        _write_state("READY", message="Bộ Clone đã sẵn sàng", extra={
            "progress": 100,
            "runtime_version": RUNTIME_VERSION,
            "baseline": baseline,
            "gpu_runtime": bool(final_accel.get("gpu_enabled")),
            "gpu_error": str(accel.get("error") or ""),
            "preflight": preflight,
            "sox": str(sox),
            "device": final_accel,
        })
        _progress(progress, 1000, "Bộ Clone đã sẵn sàng · " + ("GPU" if baseline == "gpu" else "CPU"))
        return {
            "ready": True,
            "python": str(exe),
            "device": device,
            "acceleration": final_accel,
            "gpu_runtime": bool(final_accel.get("gpu_enabled")),
            "baseline": baseline,
            "already_installed": False,
            "runtime_changed": runtime_changed,
            "resume_supported": True,
            "portable": True,
            "no_admin": True,
            "preflight": preflight,
            "install_log": str(_log_file()),
            "runtime_version": RUNTIME_VERSION,
            "sox": str(sox),
        }
    except Exception as exc:
        _write_state("FAILED", error=f"{type(exc).__name__}: {exc}", message=str(exc), extra={"runtime_version": RUNTIME_VERSION})
        _append_log("FAILED", f"{type(exc).__name__}: {exc}")
        raise

