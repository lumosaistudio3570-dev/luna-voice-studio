"""Thử thật từng bộ giọng: tải, đọc, đo tệp WAV. Dùng Internet.

  python tests/thu_giong.py <thư mục kết quả> [đường dẫn phần mềm đã đóng gói]
"""
import array
import json
import math
import subprocess
import sys
import time
import wave
from pathlib import Path

VI = "Xin chào cả nhà. Tôi là giọng đọc vừa được tải về cách đây một phút, chạy ngay trên máy này."
GIONG = [
    ("Piper", "An Nhiên", VI, True),
    ("VieNeu", "Trúc Ly", VI, True),
    ("Kokoro", "Heart", "Hello everyone. This voice was installed one minute ago, and it already speaks.", True),
    ("ZeroTTS", "Mai Chi", VI, False),
    ("Supertonic", "Supertonic M1", VI, False),
    ("VOICEVOX", "Zundamon", "こんにちは。今日はとてもいい天気ですね。一緒に散歩に行きましょう。", False),
]


def measure(path: Path) -> dict:
    with wave.open(str(path)) as w:
        assert w.getsampwidth() == 2, "không phải WAV 16 bit"
        data = array.array("h", w.readframes(w.getnframes()))
        seconds = w.getnframes() / w.getframerate()
        rate = w.getframerate()
    rms = math.sqrt(sum(v * v for v in data[::4]) / max(1, len(data[::4])))
    if seconds < 1.5 or rms < 100:
        raise AssertionError(f"âm thanh hỏng: {seconds:.1f} giây, độ to {rms:.0f}")
    return {"giay_audio": round(seconds, 1), "hz": rate, "do_to": round(rms)}


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    app = [sys.argv[2]] if len(sys.argv) > 2 else [sys.executable, str(Path(__file__).resolve().parents[1] / "voice_main.py")]
    rows, bad = [], 0
    for engine, voice, text, required in GIONG:
        src, wav = out / f"{engine}.txt", out / f"{engine}.wav"
        src.write_text(text, encoding="utf-8")
        start = time.time()
        row = {"bo_giong": engine, "giong": voice, "bat_buoc": required}
        try:
            cp = subprocess.run([*app, "--doc", str(src), "--giong", voice, "--ra", str(wav)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=1500)
            (out / f"{engine}.log").write_text(cp.stdout or "", encoding="utf-8")
            if cp.returncode:
                raise AssertionError((cp.stdout or "").strip()[-900:])
            row.update(dat=True, **measure(wav))
        except Exception as exc:
            row.update(dat=False, loi=str(exc)[-900:])
            bad += required
        row["tong_giay"] = round(time.time() - start, 1)
        rows.append(row)
        print(("ĐẠT  " if row["dat"] else "HỎNG ") + json.dumps(row, ensure_ascii=False), flush=True)
    (out / "ket-qua.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
