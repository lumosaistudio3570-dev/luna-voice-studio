# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
WEBVIEW2 = os.environ.get("LUNA_WEBVIEW2_FIXED_RUNTIME", "").strip()
LIGHT = os.environ.get("LUNA_LIGHTWEIGHT_BUILD") == "1"
if not LIGHT and (not WEBVIEW2 or not Path(WEBVIEW2).is_dir()):
    raise SystemExit("LUNA_WEBVIEW2_FIXED_RUNTIME must point to an unpacked Microsoft WebView2 Fixed Version Runtime directory")

# Toàn bộ package app (nạp động qua module registry), trừ các *worker chạy trong runtime riêng của từng engine.
hiddenimports = collect_submodules("app", filter=lambda name: not (name.endswith("worker") or name.endswith("_worker")))
datas = [
    (str(ROOT / "config"), "config"),
    (str(ROOT / "app" / "ui" / "assets"), "app/ui/assets"),
    (str(ROOT / "app" / "voice_luna" / "resources"), "app/voice_luna/resources"),
    (str(ROOT / "app" / "voice" / "clone_worker.py"), "app/voice"),
    (str(ROOT / "requirements-runtime.txt"), "."),

]
if not LIGHT:
    datas.append((WEBVIEW2, "runtime/webview2"))
for worker in (ROOT / "app" / "voice_luna" / "providers").rglob("*worker.py"):
    datas.append((str(worker), worker.parent.relative_to(ROOT).as_posix()))
datas.append((str(ROOT / "release" / "assets" / "luna_voice_v3.ico"), "."))
binaries = []
for package in ("webview",):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

voice_manifest = ROOT / "release" / "generated" / "voice_release_manifest.json"
if not voice_manifest.is_file():
    raise SystemExit("Thiếu release/generated/voice_release_manifest.json: chạy make_voice_manifest.py trước (build_setup.ps1 tự làm).")
datas.append((str(voice_manifest), "config"))

notices = ROOT / "release" / "generated" / "THIRD_PARTY_NOTICES.txt"
if not notices.is_file():
    raise SystemExit("Thiếu release/generated/THIRD_PARTY_NOTICES.txt: chạy make_third_party_notices.py trước (build_setup.ps1 tự làm).")
datas.append((str(notices), "."))

lock_file = ROOT / "release" / "generated" / "THIRD_PARTY_LOCK.txt"
if lock_file.is_file():
    datas.append((str(lock_file), "."))

analysis = Analysis(
    [str(ROOT / "voice_main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "unittest.mock", "whisper", "faster_whisper", "ctranslate2", "vosk"] + (["torch", "torchvision", "torchaudio", "transformers", "onnxruntime", "numpy", "scipy", "soundfile", "librosa", "tensorflow", "triton", "nvidia", "cupy", "huggingface_hub", "safetensors", "accelerate"] if LIGHT else []),
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="LUNA Voice Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "release" / "assets" / "luna_voice_v3.ico"),
    version=str(ROOT / "release" / "windows" / ("voice_version_generated.txt" if (ROOT / "release" / "windows" / "voice_version_generated.txt").is_file() else "version_info.txt")),
    uac_admin=False,
)
collection = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="LUNA Voice Studio",
)
