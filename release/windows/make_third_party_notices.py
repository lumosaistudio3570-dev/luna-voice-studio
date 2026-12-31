"""Ghi giấy phép của các thành phần bên thứ ba nằm trong bản đóng gói.

Chạy bằng Python của môi trường build:  python make_third_party_notices.py <file đầu ra>
Chỉ gồm thành phần có trong Setup; engine và model giọng được tải riêng theo lựa chọn của người dùng.
"""
from __future__ import annotations

import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

BUNDLED = ("pywebview", "pyobjc-core", "pyobjc-framework-Cocoa", "pyobjc-framework-WebKit", "pythonnet", "clr_loader", "cffi", "pycparser", "bottle", "proxy_tools",
           "typing_extensions", "pyinstaller")


def main(out: Path) -> None:
    places = [Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE", Path(__import__("os").__file__).parent / "LICENSE.txt"]
    python_license = next((p for p in places if p.is_file()), None)
    if python_license is None:
        raise SystemExit("Không tìm thấy giấy phép của Python")
    count = 1
    parts = ["LUNA Voice Studio - third-party components included in this package.\n"
             "Voice engines and voice models are downloaded separately under their own licences.\n",
             f"===== Python {sys.version.split()[0]} =====\n" + python_license.read_text(encoding="utf-8", errors="replace")]
    for name in BUNDLED:
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            # Each system bundles its own window backend: pythonnet on Windows, pyobjc on macOS.
            if name in {"pywebview", "bottle", "pyinstaller"} or (sys.platform == "win32" and name == "pythonnet"):
                raise
            continue
        count += 1
        files = [f for f in dist.files or [] if ".dist-info" in str(f)
                 and Path(str(f)).name.upper().startswith(("LICENSE", "COPYING", "AUTHORS"))]
        texts = [Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace") for f in files]
        declared = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        if not texts and not declared:
            raise SystemExit(f"Không tìm thấy giấy phép của {name}")
        header = f"===== {dist.metadata['Name']} {dist.version} =====\nLicence: {declared[:120] or 'see below'}\n" \
                 f"Home: {dist.metadata.get('Home-page') or ''}\n"
        parts.append(header + "\n".join(texts))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n\n".join(parts), encoding="utf-8")
    print(f"third_party_notices: {count} components")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
