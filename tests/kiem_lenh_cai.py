"""Mọi lệnh "pip install" của LUNA phải có --no-warn-script-location (hoặc --target).

Không có nó, pip dò từng thư mục trong PATH sau khi cài. Trên máy có thư mục nối trong PATH (Scoop, nvm...) và LUNA được
mở từ bộ cài, Windows chặn việc đó: "WinError 448 ... untrusted mount point", và giọng không cài được.
Chạy: python tests/kiem_lenh_cai.py
"""
import ast
import sys
from pathlib import Path

GOC = Path(__file__).resolve().parents[1]


def lenh_thieu(ma: str) -> list[int]:
    thieu = []
    for nut in ast.walk(ast.parse(ma)):
        if isinstance(nut, (ast.List, ast.Tuple)):
            chu = [x.value for x in nut.elts if isinstance(x, ast.Constant) and isinstance(x.value, str)]
            if "install" in chu and any(x.startswith("--") for x in chu) and not {"--no-warn-script-location", "--target"} & set(chu):
                thieu.append(nut.lineno)
    return thieu


if __name__ == "__main__":
    assert lenh_thieu('a=[py,"-m","pip","install","--upgrade","x"]') == [1]
    assert lenh_thieu('a=[py,"-m","pip","install","--no-warn-script-location","x"]') == []
    loi, dem = [], 0
    for tep in sorted((GOC / "app").rglob("*.py")):
        ma = tep.read_text(encoding="utf-8-sig")
        dem += ma.count('"install"')
        loi += [f"{tep.relative_to(GOC)}:{d}" for d in lenh_thieu(ma)]
    assert dem >= 8, f"Chỉ thấy {dem} lệnh cài, kiểm lại cách dò"
    print("\n".join(["Thiếu --no-warn-script-location:", *loi]) if loi else f"ĐẠT: {dem} lệnh cài đều đủ")
    sys.exit(1 if loi else 0)
