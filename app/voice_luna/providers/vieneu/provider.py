from __future__ import annotations

import json
import shutil
import urllib.request
import os
import platform
import subprocess
import sys
import uuid
import unicodedata
from pathlib import Path

from ...core.runtime_discovery import find_vieneu_runtime, test_import
from ...core.private_python import ensure_private_python312, ensure_build_toolchain
from ...core.process_manager import JsonLineWorker, performance_worker_env
from ...core.paths import CACHE, PREVIEWS, RESOURCES, RUNTIMES

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
AUTO_RUNTIME = os.name == "nt" or sys.platform == "darwin"
VIENEU_SDK_VERSION = "3.2.5"
# Phiên bản thư viện đã chạy đúng với VieNeu 3.2.5. Không để pip tự lấy bản mới nhất:
# tokenizers 1.0 (12/2026) bỏ Tokenizer.encode nên máy cài mới không dùng được giọng nào.
VIENEU_PINS = (
    "tokenizers==0.23.3", "onnxruntime==1.32.0", "numpy==2.5.5", "huggingface_hub==2.6.0",
    "librosa==1.0.1", "soundfile==0.14.0", "soxr==1.2.0", "PyYAML==6.0.4", "gradio==6.33.0", "perth==1.0.0",
)
INTEL_MAC = sys.platform == "darwin" and platform.machine().lower() == "x86_64"
# The newest versions of these no longer ship wheels for Intel Macs; this set is the last that does.
INTEL_MAC_PINS = ("onnxruntime==1.23.2", "llvmlite==0.45.1", "numba==0.62.1", "numpy==2.3.5")
if INTEL_MAC:
    VIENEU_PINS = tuple(p for p in VIENEU_PINS if not p.startswith(("onnxruntime==", "numpy=="))) + INTEL_MAC_PINS


def _short_label(value):
    """SDK trả "Trúc Ly — Nữ · Bắc · …". Mã giọng của LUNA luôn là tên ngắn "Trúc Ly";
    nếu mã đổi giữa chừng, giọng vừa tải xong không còn được nhận ra."""
    return str(value or "").split(" — ")[0].strip()

FEATURED_CATALOG = RESOURCES / "vieneu_featured_catalog.json"

# VieNeu v3 Turbo CPU/ONNX first-use payload:
#   model onnx_int8 folder ≈165 MB + MOSS Nano ONNX codec ≈90.6 MB.
# All preset voices share these bytes; there is no per-speaker model download.
VIENEU_SHARED_DOWNLOAD_BYTES = 256_000_000  # legacy estimate; never used as a measured size in UI
VIENEU_SHARED_DOWNLOAD_LABEL = "~256 MB · model dùng chung"
VIENEU_MODEL_REPO = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
VIENEU_MODEL_SUBFOLDER = "onnx_int8"
VIENEU_CODEC_REPO = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX"
VIENEU_MODEL_FILES = (
    "vieneu_prefill.onnx",
    "vieneu_decode_step.onnx",
    "vieneu_acoustic_cached.onnx",
    "vieneu_backbone_shared.data",
    "vieneu_v3_heads.npz",
    "config.json",
    "tokenizer.json",
)
VIENEU_CODEC_FILES = (
    "moss_audio_tokenizer_decode_full.onnx",
    "moss_audio_tokenizer_decode_shared.data",
    "moss_audio_tokenizer_decode_step.onnx",
    "codec_browser_onnx_meta.json",
    "moss_audio_tokenizer_encode.onnx",
    "moss_audio_tokenizer_encode.data",
)


class VieNeuProvider:
    id = "vieneu"
    name = "VieNeu v3 Turbo 48 kHz"

    def __init__(self, settings, registry):
        self.settings = settings
        self.registry = registry
        self.worker = None
        self.runtime = ""
        self.last_scan = None
        self._runtime_verified = False

    def _seed_rows(self):
        try:
            data = json.loads(FEATURED_CATALOG.read_text(encoding="utf-8"))
            return [dict(x) for x in data if isinstance(x, dict) and x.get("id")]
        except Exception:
            return []

    def _featured_ids(self):
        return [str(x.get("id")) for x in self._seed_rows() if x.get("id")]


    @staticmethod
    def _norm_voice_name(value):
        value = str(value or "").strip().casefold()
        return "".join(
            c for c in unicodedata.normalize("NFKD", value)
            if not unicodedata.combining(c)
        )

    @staticmethod
    def _preset_metadata(row):
        out = {}
        for key in ("gender", "region", "character"):
            value = str(row.get(key) or "").strip()
            if value and len(value) < 80:
                out[key] = value
        return out

    def _cached_live_voices(self):
        value = self.settings.get("vieneu_live_presets_325", [])
        if not isinstance(value, list):
            return []
        out = []
        seen = set()
        for row in value:
            if not isinstance(row, dict):
                continue
            label = _short_label(row.get("label"))
            upstream_id = str(row.get("upstreamId") or row.get("id") or label).strip()
            if not label:
                continue
            key = self._norm_voice_name(label)
            if not key or key in seen:
                continue
            seen.add(key)
            out.append({"label": label, "upstreamId": upstream_id, **self._preset_metadata(row)})
        return out

    def _set_live_voices(self, rows):
        cleaned = []
        seen = set()
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            label = _short_label(row.get("label") or row.get("id"))
            upstream_id = str(row.get("id") or row.get("upstreamId") or label).strip()
            if not label:
                continue
            key = self._norm_voice_name(label)
            if not key or key in seen:
                continue
            seen.add(key)
            cleaned.append({"label": label, "upstreamId": upstream_id, **self._preset_metadata(row)})
        self.settings.set("vieneu_live_presets_325", cleaned)
        return cleaned

    def _sync_live_voices(self, force=False):
        if not force:
            cached = self._cached_live_voices()
            if cached:
                return cached
        raw = self._live_voices()
        if not raw:
            raise RuntimeError("VieNeu không trả về preset; giữ catalog đã đồng bộ trước đó.")
        cleaned = self._set_live_voices(raw)
        if not cleaned:
            raise RuntimeError("VieNeu 3.2.5 không trả về preset giọng nào.")
        return cleaned

    def _effective_seed_rows(self):
        seeds = self._seed_rows()
        cached = self._cached_live_voices()

        # Once the real SDK has been queried, it becomes the source of truth.
        # Static candidates that do not exist upstream disappear from Voice Store.
        if not cached:
            return seeds

        by_name = {}
        for seed in seeds:
            for value in (seed.get("label"), seed.get("id")):
                key = self._norm_voice_name(value)
                if key:
                    by_name[key] = seed

        result = []
        for i, live in enumerate(cached, 1):
            label = str(live.get("label") or "").strip()
            if not label:
                continue
            seed = dict(by_name.get(self._norm_voice_name(live.get("upstreamId")), by_name.get(self._norm_voice_name(label), {})))
            seed.update(self._preset_metadata(live))
            seed.update({
                # Friendly label is the stable LUNA voice id. The worker can
                # resolve either label or upstream id, while this avoids old
                # long descriptive ids leaking into the UI.
                "id": label,
                "label": label,
                "provider": "vieneu",
                "language": "vi-VN",
                "languageName": "Tiếng Việt",
                "country": "Việt Nam",
                "engine": "VieNeu v3 Turbo 48 kHz",
                "quality": seed.get("quality") or "48 kHz · ONNX CPU int8 / GPU · preset SDK thật",
                "qualityGrade": seed.get("qualityGrade") or "HQ",
                "featured": True,
                "featuredRank": i,
                "upstreamId": str(live.get("upstreamId") or label),
                "upstreamVerified": True,
                "catalogNote": "Preset lấy trực tiếp từ VieNeu SDK 3.2.5.",
            })
            if seed.get("character") or seed.get("region"):
                seed["roleHint"] = " · ".join(x for x in (seed.get("character"), "Miền " + seed["region"] if seed.get("region") else "") if x)
            result.append(seed)
        return result

    def _activated(self):
        value = self.settings.get("vieneu_activated_voices", [])
        if isinstance(value, str):
            value = [x.strip() for x in value.split("|") if x.strip()]
        return {_short_label(x) for x in (value or []) if _short_label(x)}

    def _set_activated(self, values):
        wanted = {_short_label(v) for v in values if _short_label(v)}
        allowed = set(self._featured_ids())
        allowed.update(str(x.get("label") or "").strip() for x in self._cached_live_voices())
        allowed.discard("")
        keep = [x for x in allowed if x in wanted]
        self.settings.set("vieneu_activated_voices", sorted(keep))

    def _runtime_from_settings(self):
        value = str(self.runtime or self.settings.get("vieneu_runtime", "") or "").strip()
        if not value:
            return ""
        p = Path(value)
        if not p.is_file():
            self._runtime_verified = False
            return ""
        if self._runtime_verified and self.runtime == str(p):
            return self.runtime
        ok, _ = test_import(p, "vieneu", timeout=20)
        if not ok:
            self._runtime_verified = False
            return ""
        self.runtime = str(p)
        self._runtime_verified = True
        return self.runtime

    def discover(self, force=False):
        if not force and self._runtime_from_settings():
            return {"ready": True, "python": self.runtime, "checked": []}
        r = find_vieneu_runtime(self.settings.get("vieneu_runtime", ""))
        self.last_scan = r
        if r.get("ready"):
            self.runtime = r["python"]
            self.settings.set("vieneu_runtime", self.runtime)
        return r

    def select_runtime(self, path):
        p = Path(path)
        if p.is_dir():
            for c in (p / "python.exe", p / "bin" / "python3.12", p / "bin" / "python3", p / "Scripts" / "python.exe", p / "venv" / "Scripts" / "python.exe", p / ".venv" / "Scripts" / "python.exe"):
                if c.exists():
                    p = c
                    break
        ok, msg = test_import(p, "vieneu")
        if not ok:
            raise RuntimeError("Runtime này không import được vieneu. " + msg)
        self.shutdown()
        self.runtime = str(p)
        self._runtime_verified = True
        self.settings.set("vieneu_runtime", self.runtime)
        return {"ready": True, "python": self.runtime}

    @staticmethod
    def _pip(py: Path, args, timeout=3600):
        cp = subprocess.run(
            [str(py), "-m", "pip", *[str(x) for x in args]],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            shell=False,
        )
        if cp.returncode != 0:
            raise RuntimeError((cp.stdout or "")[-6000:])
        return cp.stdout or ""

    @staticmethod
    def _sdk_version(py: Path):
        try:
            cp = subprocess.run(
                [str(py), "-c", "import importlib.metadata as m; print(m.version('vieneu'))"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
                shell=False,
            )
            if cp.returncode == 0:
                return (cp.stdout or "").strip().splitlines()[-1].strip()
        except Exception:
            pass
        return ""

    @staticmethod
    def _is_luna_owned_runtime(py: Path):
        try:
            Path(py).resolve(strict=False).relative_to(RUNTIMES.resolve(strict=False))
            return True
        except Exception:
            return False

    @staticmethod
    def _tokenizers_ok(py: Path):
        """Máy đã cài trúng tokenizers 1.x phải được sửa, dù SDK VieNeu đúng phiên bản."""
        try:
            cp = subprocess.run(
                [str(py), "-c", "from tokenizers import Tokenizer; print('OK' if hasattr(Tokenizer, 'encode') else 'CU')"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                timeout=90, creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0, shell=False,
            )
            return "OK" in (cp.stdout or "")
        except Exception:
            return False

    def _ensure_sdk_version(self, py: Path, progress=None):
        current = self._sdk_version(py)
        if current == VIENEU_SDK_VERSION and self._tokenizers_ok(py):
            return current

        if progress:
            if current:
                progress(4, 10, f"Sửa VieNeu {current} → {VIENEU_SDK_VERSION}")
            else:
                progress(4, 10, f"Cài VieNeu SDK {VIENEU_SDK_VERSION}")

        # The screenshot from the user's Windows machine showed:
        # BackendUnavailable: Cannot import 'setuptools.build_meta'.
        # Repair LUNA's private runtime before pip touches VieNeu.
        if self._is_luna_owned_runtime(py):
            ensure_build_toolchain(
                py,
                (lambda c, t, m: progress(min(5, 3 + int(c > 3)), 10, m)) if progress else None
            )

        wheel_first = [
            "install",
            "--disable-pip-version-check",
            "--no-warn-script-location",
            "--upgrade",
            "--prefer-binary",
            "--only-binary=:all:",
            "--no-cache-dir",
            "--retries", "4",
            "--timeout", "60",
            f"vieneu=={VIENEU_SDK_VERSION}", *VIENEU_PINS,
        ]
        normal_fallback = [
            "install",
            "--disable-pip-version-check",
            "--no-warn-script-location",
            "--upgrade",
            "--prefer-binary",
            "--no-cache-dir",
            "--retries", "4",
            "--timeout", "60",
            f"vieneu=={VIENEU_SDK_VERSION}", *VIENEU_PINS,
        ]

        attempts = [
            wheel_first,
            wheel_first + ["--index-url", "https://pypi.org/simple"],
            normal_fallback,
            normal_fallback + ["--index-url", "https://pypi.org/simple"],
        ]
        errors = []
        installed_ok = False
        for args in attempts:
            try:
                self._pip(py, args, timeout=5400)
                installed_ok = True
                break
            except Exception as exc:
                errors.append(str(exc))

        if not installed_ok:
            short = " | ".join(x[-1500:] for x in errors[-3:])
            if "setuptools.build_meta" in short:
                raise RuntimeError(
                    "Runtime VieNeu vẫn thiếu build backend sau khi tự sửa. "
                    "LUNA sẽ cần dựng lại runtime ở lần Thử lại. " + short
                )
            raise RuntimeError(
                f"Không cài được VieNeu SDK {VIENEU_SDK_VERSION}. " + short
            )

        # Validate the lightweight CPU/ONNX dependency path, not just the top-level
        # package import. This catches half-installed environments immediately.
        code = (
            "import vieneu, sea_g2p, onnxruntime, numpy, soundfile, soxr, "
            "tokenizers, huggingface_hub; print('LUNA_VIENEU_DEPS_READY=1')"
        )
        cp = subprocess.run(
            [str(py), "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            shell=False,
        )
        if cp.returncode != 0 or "LUNA_VIENEU_DEPS_READY=1" not in (cp.stdout or ""):
            raise RuntimeError(
                "VieNeu đã cài nhưng bộ CPU/ONNX chưa đầy đủ. " + (cp.stdout or "")[-3500:]
            )

        if not self._tokenizers_ok(py):
            raise RuntimeError("Thư viện tokenizers không tương thích với VieNeu. Hãy bấm Thử lại.")

        installed = self._sdk_version(py)
        if installed != VIENEU_SDK_VERSION:
            raise RuntimeError(
                f"VieNeu SDK sai phiên bản: cần {VIENEU_SDK_VERSION}, đang có {installed or 'không xác định'}."
            )
        return installed

    def _shared_pack_ready(self):
        try:
            return bool(self.settings.get("vieneu_shared_pack_ready", False))
        except Exception:
            return False

    def _shared_pack_downloaded(self):
        try:
            return bool(
                self.settings.get("vieneu_shared_pack_downloaded", False)
                or self.settings.get("vieneu_shared_pack_ready", False)
            )
        except Exception:
            return False

    def _asset_names(self):
        return {VIENEU_MODEL_REPO: [VIENEU_MODEL_SUBFOLDER + "/" + f for f in VIENEU_MODEL_FILES],
                VIENEU_CODEC_REPO: list(VIENEU_CODEC_FILES)}

    def refresh_size_metadata(self):
        """Explicit background request; only official fixed repositories, no token."""
        result = {}
        for repo, names in self._asset_names().items():
            req = urllib.request.Request("https://huggingface.co/api/models/" + repo + "?blobs=true", headers={"User-Agent":"LUNA-Voice-Studio/009"})
            with urllib.request.urlopen(req, timeout=15) as response:
                payload = json.loads(response.read(4_000_000))
            sizes = {x.get("rfilename"): x.get("size") for x in payload.get("siblings", [])}
            if any(not isinstance(sizes.get(name), int) or sizes[name] <= 0 for name in names):
                raise RuntimeError("Nguồn chưa trả đủ dung lượng model VieNeu: " + repo)
            result[repo] = {name: sizes[name] for name in names}
        self.settings.set("vieneu_asset_sizes_009", result)
        return self._model_sizes()

    def _model_sizes(self):
        rows = self.settings.get("vieneu_asset_sizes_009", {}) or {}
        total = remaining = 0
        for repo, names in self._asset_names().items():
            cache = CACHE / "vieneu" / "huggingface" / "hub" / ("models--" + repo.replace("/", "--"))
            try:
                revision = (cache / "refs" / "main").read_text(encoding="utf-8").strip()
                if not revision or not all(c in "0123456789abcdef" for c in revision.lower()): revision = ""
            except OSError: revision = ""
            for name in names:
                expected = (rows.get(repo) or {}).get(name)
                if not isinstance(expected, int) or expected <= 0: return None, None
                total += expected
                try:
                    local = cache / "snapshots" / revision / name
                    present = bool(revision and local.is_file() and local.stat().st_size == expected)
                except OSError: present = False
                if not present: remaining += expected
        return total, remaining

    def discover_presets(self, progress=None):
        # No preset is marked ready here. Each still requires the independent WAV gate.
        py = self.ensure_runtime(progress)
        self._prefetch_shared_assets(py, progress)
        rows = self._sync_live_voices(force=True)
        return rows

    def _prefetch_shared_assets(self, py: Path, progress=None):
        """Download the exact CPU/ONNX artifacts required by VieNeu 3.2.5.

        Doing this before starting the persistent worker makes the Download button
        deterministic: failures are reported as download failures instead of looking
        like a mysterious worker/runtime crash.
        """
        total, remaining = self._model_sizes()
        if remaining == 0 and total is not None:
            return {"cached": True, "downloadBytes": 0}
        if remaining is not None and shutil.disk_usage(CACHE).free < remaining:
            raise RuntimeError("Không đủ dung lượng ổ đĩa để tải model VieNeu.")

        if progress:
            progress(6, 10, "Tải model VieNeu dùng chung · tái sử dụng cache")

        code = r"""
import os, sys, time
from huggingface_hub import hf_hub_download

model_repo = os.environ["LUNA_VIENEU_MODEL_REPO"]
codec_repo = os.environ["LUNA_VIENEU_CODEC_REPO"]
model_subfolder = os.environ["LUNA_VIENEU_MODEL_SUBFOLDER"]
model_files = os.environ["LUNA_VIENEU_MODEL_FILES"].split("|")
codec_files = os.environ["LUNA_VIENEU_CODEC_FILES"].split("|")

def get(repo, filename, subfolder=None):
    last = None
    for attempt in range(3):
        try:
            return hf_hub_download(
                repo_id=repo,
                filename=filename,
                subfolder=subfolder or None,
                repo_type="model",
            )
        except Exception as exc:
            last = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    raise last

for fn in model_files:
    get(model_repo, fn, model_subfolder)
for fn in codec_files:
    get(codec_repo, fn, None)
print("LUNA_VIENEU_ASSETS_READY=1")
"""
        env = os.environ.copy()
        env.update(self._worker_env())
        # HTTP fallback is more compatible on clean Windows machines than relying
        # on optional hf_xet acceleration.
        env.setdefault("HF_HUB_DISABLE_XET", "1")
        env.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "120")
        env.setdefault("HF_HUB_ETAG_TIMEOUT", "30")
        env.update({
            "LUNA_VIENEU_MODEL_REPO": VIENEU_MODEL_REPO,
            "LUNA_VIENEU_CODEC_REPO": VIENEU_CODEC_REPO,
            "LUNA_VIENEU_MODEL_SUBFOLDER": VIENEU_MODEL_SUBFOLDER,
            "LUNA_VIENEU_MODEL_FILES": "|".join(VIENEU_MODEL_FILES),
            "LUNA_VIENEU_CODEC_FILES": "|".join(VIENEU_CODEC_FILES),
        })
        cp = subprocess.run(
            [str(py), "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=7200,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            shell=False,
            env=env,
        )
        if cp.returncode != 0 or "LUNA_VIENEU_ASSETS_READY=1" not in (cp.stdout or ""):
            raise RuntimeError(
                "Không tải đủ model VieNeu. "
                + (cp.stdout or "Không có log tải model.")[-4500:]
            )
        self.settings.set("vieneu_shared_pack_downloaded", True)
        return {"cached": False, "downloadBytes": remaining}

    def ensure_runtime(self, progress=None):
        # Reuse a known-good runtime first. On an explicit Download voice action,
        # ensure the runtime has the pinned SDK that owns the pinned preset roster.
        py = None
        if self._runtime_from_settings():
            py = Path(self.runtime)
        else:
            r = self.discover(force=True)
            if r.get("ready"):
                py = Path(r["python"])

        if py is None:
            if not AUTO_RUNTIME:
                raise RuntimeError("Tự cài VieNeu hiện hỗ trợ Windows x64 và macOS. Trên hệ khác hãy chọn một runtime có package vieneu.")
            if progress:
                progress(1, 10, "Chuẩn bị runtime VieNeu cho máy sạch")
            nested = (lambda c, t, m: progress(min(4, 1 + int(c)), 10, m)) if progress else None
            py = ensure_private_python312("vieneu", nested)

        if self._is_luna_owned_runtime(py):
            # Always re-enter the private-runtime health check. If the existing
            # python312 is the broken V28.3 runtime, it is repaired in place or
            # automatically rebuilt; the user does not need to delete folders.
            nested = (lambda c, t, m: progress(min(4, 1 + int(c)), 10, m)) if progress else None
            py = ensure_private_python312("vieneu", nested)

        current = self._sdk_version(py)
        if current != VIENEU_SDK_VERSION and not self._is_luna_owned_runtime(py):
            # Never mutate a user's global/third-party Python environment. On Windows
            # switch to LUNA's private runtime when the discovered SDK is outdated.
            if not AUTO_RUNTIME:
                raise RuntimeError(
                    f"VieNeu {VIENEU_SDK_VERSION} là phiên bản runtime LUNA hiện hỗ trợ. "
                    "Hãy chọn một runtime tương thích hoặc cài đúng phiên bản này."
                )
            if progress:
                progress(4, 10, "Tạo runtime VieNeu riêng của LUNA để không sửa Python hệ thống")
            nested = (lambda c, t, m: progress(min(4, 1 + int(c)), 10, m)) if progress else None
            py = ensure_private_python312("vieneu", nested)

        self._ensure_sdk_version(py, progress)
        self.shutdown()
        self.runtime = str(py)
        self._runtime_verified = True
        self.settings.set("vieneu_runtime", self.runtime)
        if progress:
            progress(6, 10, "VieNeu 3.2.5 READY · CPU ONNX · 48 kHz")
        return py

    def _worker_env(self):
        env = performance_worker_env(self.settings.get("performance_mode", "auto"))
        hf = CACHE / "vieneu" / "huggingface"
        hf.mkdir(parents=True, exist_ok=True)
        env.update({
            "HF_HOME": str(hf),
            "HUGGINGFACE_HUB_CACHE": str(hf / "hub"),
            "XDG_CACHE_HOME": str(CACHE / "vieneu"),
            "TOKENIZERS_PARALLELISM": "false",
            "HF_HUB_DISABLE_XET": "1",
            **({"HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_IMPLICIT_TOKEN":"1"} if os.environ.get("LUNA_OFFLINE_RELEASE")=="1" else {}),
            "HF_HUB_DOWNLOAD_TIMEOUT": "120",
            "HF_HUB_ETAG_TIMEOUT": "30",
        })
        return env

    def _get_worker(self):
        if not self.runtime:
            if not self._runtime_from_settings():
                r = self.discover()
                if not r.get("ready"):
                    raise RuntimeError("Chưa có VieNeu Runtime. Hãy bấm TẢI GIỌNG để LUNA tự cài.")
        if not self.worker:
            self.worker = self.registry.add(JsonLineWorker(
                self.runtime,
                Path(__file__).with_name("worker.py"),
                "VieNeu v3 Turbo",
                self._worker_env(),
            ))
        return self.worker

    def _live_voices(self):
        raw = self._get_worker().call({"list_only": True, "quality": "natural"}, timeout=300).get("voices", [])
        return [dict(v) for v in raw if isinstance(v, dict) and v.get("id")]

    def list_voices(self):
        activated = self._activated()
        runtime_ready = bool(self._runtime_from_settings())
        total, remaining = self._model_sizes()

        seeds = self._effective_seed_rows()
        result = []
        for seed in seeds:
            vid = str(seed.get("id") or "").strip()
            if not vid:
                continue
            row = dict(seed)
            installed = bool(runtime_ready and vid in activated and (remaining is None or remaining == 0))
            download_bytes = remaining
            download_label = "Chưa xác định dung lượng tải thêm" if remaining is None else f"{remaining/1_000_000:.1f} MB thêm · model dùng chung"
            row.update({
                "provider": "vieneu",
                "language": "vi-VN",
                "languageName": "Tiếng Việt",
                "country": "Việt Nam",
                "installed": installed,
                "downloadReady": True,
                "downloadBytes": download_bytes,
                "modelTotalBytes": total,
                "modelRemainingBytes": remaining,
                "officialInstallRoute": True,
                "runtimeVersion": VIENEU_SDK_VERSION,
                "sourceRepo": VIENEU_MODEL_REPO,
                "downloadLabel": download_label,
                "sharedPackVoices": len(seeds),
                "packLabel": f"VieNeu v3 Turbo {VIENEU_SDK_VERSION} · preset SDK thật · model dùng chung · 48 kHz",
            })
            region = str(seed.get("region") or "").strip()
            row["styles"] = [
                x for x in (
                    "VieNeu v3 Turbo",
                    "48 kHz",
                    ("PRESET SDK THẬT" if self._cached_live_voices() else "DANH MỤC SDK"),
                    ("Miền " + region if region else ""),
                    str(seed.get("character") or ""),
                    ("MODEL DÙNG CHUNG"),
                ) if x
            ]
            result.append(row)
        return result

    def _assert_featured_voice(self, voice_id):
        voice_id = str(voice_id or "").strip()
        allowed = set(self._featured_ids())
        allowed.update(str(x.get("label") or "").strip() for x in self._cached_live_voices())
        allowed.discard("")
        if voice_id not in allowed:
            raise RuntimeError(
                "Giọng VieNeu này không còn trong kho đã xác minh: " + voice_id
            )
        return voice_id

    def _assert_upstream_voice(self, voice_id):
        voice_id = str(voice_id or "").strip()
        live = self._sync_live_voices(force=True)
        q = self._norm_voice_name(voice_id)
        for v in live:
            label = str(v.get("label") or "").strip()
            upstream = str(v.get("upstreamId") or label).strip()
            if q in (self._norm_voice_name(label), self._norm_voice_name(upstream)):
                return label

        # Cache has already been refreshed. On the next Store refresh this stale
        # card disappears automatically instead of repeatedly failing.
        raise RuntimeError(
            f"Preset VieNeu “{voice_id}” không tồn tại trong VieNeu {VIENEU_SDK_VERSION} "
            "trên máy này và đã được gỡ khỏi Kho VieNeu. Hãy chọn một preset đang hiển thị."
        )

    def install_voice(self, voice_id, progress=None):
        voice_id = self._assert_featured_voice(voice_id)
        py = self.ensure_runtime(progress)
        self._prefetch_shared_assets(py, progress)
        if progress:
            progress(7, 10, "Nạp VieNeu ONNX đã tải · 48 kHz")
        # Vieneu() downloads/initializes the shared official model on first use.
        # Later voices reuse those bytes; each card is still independently verified.
        voice_id = self._assert_upstream_voice(voice_id)
        if progress:
            progress(8, 10, "Đang nạp preset VieNeu thật từ SDK")
        self.warm_voice(voice_id, quality="natural")
        if progress:
            progress(9, 10, "Kiểm tra giọng bằng WAV thật")
        PREVIEWS.mkdir(parents=True, exist_ok=True)
        target = PREVIEWS / ("install-vieneu-" + uuid.uuid4().hex + ".wav")
        try:
            self.synthesize([
                {"text": "Xin chào. Đây là bản kiểm tra giọng VieNeu chất lượng cao của LUNA.", "out": str(target)}
            ], voice_id, quality="natural", batch_size=1)
            if not target.is_file() or target.stat().st_size <= 256:
                raise RuntimeError("VieNeu không tạo được WAV kiểm tra hợp lệ.")
        finally:
            try:
                target.unlink(missing_ok=True)
            except Exception:
                pass
        activated = self._activated()
        activated.add(voice_id)
        self._set_activated(activated)
        self.settings.set("vieneu_shared_pack_ready", True)
        if progress:
            progress(10, 10, "Giọng VieNeu đã sẵn sàng")
        return {"ready": True, "voiceId": voice_id, "sharedPack": True, "sharedPackVoices": len(self._effective_seed_rows()), "sdkVersion": VIENEU_SDK_VERSION, "sampleRate": 48000, "sharedModelBytes": self._model_sizes()[0]}

    def activate_synced_preset(self, voice_id):
        """Only call after discover_presets() in the serialized installer. The outer WAV gate is mandatory."""
        known = {str(row.get("label")) for row in self._cached_live_voices()}
        if voice_id not in known:
            raise RuntimeError("Preset không có trong danh mục SDK vừa đồng bộ.")
        self.warm_voice(voice_id, quality="natural")
        self._set_activated(self._activated() | {voice_id})
        self.settings.set("vieneu_shared_pack_ready", True)

    def delete_voice(self, voice_id):
        # VieNeu v3 Turbo presets share one model. Removing one Store card therefore
        # deactivates only that card; shared bytes stay for the other activated voices.
        voice_id = self._assert_featured_voice(voice_id)
        activated = self._activated()
        existed = voice_id in activated
        activated.discard(voice_id)
        self._set_activated(activated)
        return {
            "removedBytes": 0,
            "deactivated": existed,
            "sharedVoices": len(activated),
            "message": "Đã gỡ giọng khỏi Kho đã tải. Model VieNeu dùng chung được giữ lại cho các giọng khác.",
        }

    def warm_voice(self, voice, style="tu_nhien", quality="natural"):
        return self._get_worker().call({"warm_only": True, "voice": voice, "style": style, "quality": quality}, timeout=1800)

    def synthesize(self, items, voice, style="tu_nhien", quality="natural", batch_size=16, **kwargs):
        return self._get_worker().call({
            "items": items,
            "voice": voice,
            "style": style,
            "quality": quality,
            "batch_size": int(batch_size),
            "cache_dir": str(CACHE / "vieneu" / "audio"),
            "quality_check": bool(kwargs.get("quality_check")),
        }, timeout=float(kwargs.get("timeout_seconds") or 7200))

    def shutdown(self):
        if self.worker:
            self.worker.stop()
            self.worker = None
