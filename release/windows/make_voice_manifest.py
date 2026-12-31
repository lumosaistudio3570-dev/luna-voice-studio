"""Sinh config/voice_release_manifest.json cho bản Voice Studio đóng gói (PyInstaller).

Bản đóng gói đọc file này khi khởi động để tự kiểm tra: đúng sản phẩm, đúng phiên bản,
đủ file chương trình bắt buộc, và chính sách WebView2 (dùng bản hệ thống; Setup cài nếu thiếu).
Chạy:  python make_voice_manifest.py <thư mục dự án> <file đầu ra>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def build(root: Path) -> dict:
    manifest = json.loads((root / "config" / "release_manifest.json").read_text(encoding="utf-8"))
    version = json.loads((root / "config" / "voice_build_version.json").read_text(encoding="utf-8-sig"))["version"]
    manifest.update(product="LUNA Voice Studio", version=version)
    runtime = dict(manifest.get("runtime") or {})
    runtime["fixed_webview2"] = "evergreen_if_missing"
    runtime["network_required_for_local_startup"] = False
    manifest["runtime"] = runtime
    deps = [x for x in manifest.get("runtime_dependencies", []) if "WebView2" not in x]
    manifest["runtime_dependencies"] = deps + ["Microsoft Edge WebView2 Evergreen (Setup cài nếu thiếu)"]
    # Chỉ liệt kê file thực sự nằm trong bản đóng gói (không liệt kê .py vì đã nằm trong archive).
    keep = ("config/", "app/ui/assets/", "app/voice_luna/resources/")
    required = [p for p in manifest.get("required_program_files", []) if p.startswith(keep) and (root / p).exists()]
    required += ["config/voice_build_version.json", "config/voice_release_manifest.json", "app/voice/clone_worker.py",
                 "app/ui/assets/index.html"]
    required += [p.relative_to(root).as_posix() for p in (root / "app" / "voice_luna" / "providers").rglob("*worker.py")]
    manifest["required_program_files"] = sorted(set(required))
    return manifest


if __name__ == "__main__":
    root, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    data = build(root)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"voice_release_manifest: {data['product']} {data['version']} · {len(data['required_program_files'])} required files")
