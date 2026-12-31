# -*- mode: python ; coding: utf-8 -*-
# Bản macOS: python -m PyInstaller release/macos/LUNAVoiceStudio.spec (build.sh tự gọi).
import json
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
VERSION = json.loads((ROOT / "config" / "voice_build_version.json").read_text(encoding="utf-8-sig"))["version"]
hiddenimports = collect_submodules("app", filter=lambda name: not (name.endswith("worker") or name.endswith("_worker")))
datas = [
    (str(ROOT / "config"), "config"),
    (str(ROOT / "app" / "ui" / "assets"), "app/ui/assets"),
    (str(ROOT / "app" / "voice_luna" / "resources"), "app/voice_luna/resources"),
    (str(ROOT / "app" / "voice" / "clone_worker.py"), "app/voice"),
    (str(ROOT / "requirements-runtime.txt"), "."),
    (str(ROOT / "release" / "generated" / "voice_release_manifest.json"), "config"),
    (str(ROOT / "release" / "generated" / "THIRD_PARTY_NOTICES.txt"), "."),
    (str(ROOT / "LICENSE"), "."),
]
for worker in (ROOT / "app" / "voice_luna" / "providers").rglob("*worker.py"):
    datas.append((str(worker), worker.parent.relative_to(ROOT).as_posix()))
webview_datas, binaries, webview_hidden = collect_all("webview")
datas += webview_datas
hiddenimports += webview_hidden

analysis = Analysis(
    [str(ROOT / "voice_main.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "torch", "torchaudio", "transformers", "onnxruntime", "numpy", "scipy", "soundfile", "librosa", "huggingface_hub"],
)
exe = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name="LUNA Voice Studio", console=False, upx=False)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, upx=False, name="LUNA Voice Studio")
app = BUNDLE(
    bundle, name="LUNA Voice Studio.app", icon=str(ROOT / "build" / "luna.icns"),
    bundle_identifier="app.luna.voicestudio", version=VERSION,
    info_plist={"NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0", "CFBundleDisplayName": "LUNA Voice Studio",
                "LSApplicationCategoryType": "public.app-category.productivity"},
)
