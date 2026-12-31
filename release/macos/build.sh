#!/bin/bash
# Dựng LUNA Voice Studio cho macOS: ./release/macos/build.sh  →  dist/LUNA_Voice_Studio_<phiên bản>_macOS_<chip>.dmg
# Cần Python 3.10–3.12. Bản dựng ký ad-hoc, chưa có chữ ký Apple Developer.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"; PY="${PYTHON:-python3}"
VERSION=$("$PY" -c "import json;print(json.load(open('config/voice_build_version.json',encoding='utf-8-sig'))['version'])")
ARCH=$(uname -m); [ "$ARCH" = arm64 ] && CHIP=Apple-Silicon || CHIP=Intel
mkdir -p build dist
[ -d build/venv ] || "$PY" -m venv build/venv
VPY="$ROOT/build/venv/bin/python"
"$VPY" -m pip install --disable-pip-version-check -q "pywebview==6.2.1" "pyinstaller>=6.11,<7"
"$VPY" -m compileall -q app voice_main.py
"$VPY" release/windows/make_voice_manifest.py "$ROOT" release/generated/voice_release_manifest.json
"$VPY" release/windows/make_third_party_notices.py release/generated/THIRD_PARTY_NOTICES.txt
rm -rf build/luna.iconset; mkdir build/luna.iconset
for s in 16 32 128 256; do
  sips -s format png -z $s $s release/assets/luna_voice_mac.png --out "build/luna.iconset/icon_${s}x${s}.png" >/dev/null
  sips -s format png -z $((s*2)) $((s*2)) release/assets/luna_voice_mac.png --out "build/luna.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns build/luna.iconset -o build/luna.icns
"$VPY" -m PyInstaller --noconfirm --clean --log-level WARN --distpath build/dist --workpath build/work release/macos/LUNAVoiceStudio.spec
APP="build/dist/LUNA Voice Studio.app"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"
rm -rf build/dmg; mkdir build/dmg; cp -R "$APP" build/dmg/; ln -s /Applications build/dmg/Applications
cp release/macos/DOC-TRUOC-KHI-MO.txt build/dmg/
DMG="dist/LUNA_Voice_Studio_${VERSION}_macOS_${CHIP}.dmg"; rm -f "$DMG"
for i in 1 2 3; do hdiutil create -volname "LUNA Voice Studio" -srcfolder build/dmg -ov -format UDZO "$DMG" && break || sleep 5; done
( cd dist && shasum -a 256 "$(basename "$DMG")" | tee "$(basename "$DMG").sha256.txt" )
ls -la dist
