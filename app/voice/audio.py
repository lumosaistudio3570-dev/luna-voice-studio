from __future__ import annotations

import hashlib
import wave
from pathlib import Path
from typing import Iterable


class AudioIntegrityError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def inspect_audio(path: Path, output_format: str) -> dict:
    if not path.is_file():
        return {"ok": False, "status": "MISSING", "error": "Không tìm thấy file audio.", "bytes": 0, "duration_seconds": 0.0}
    size = path.stat().st_size
    if size <= 0:
        return {"ok": False, "status": "CORRUPT", "error": "File audio rỗng.", "bytes": size, "duration_seconds": 0.0}
    fmt = str(output_format or path.suffix.lstrip(".")).lower()
    if fmt == "wav":
        try:
            with wave.open(str(path), "rb") as wav:
                frames = wav.getnframes(); rate = wav.getframerate()
                if frames <= 0 or rate <= 0 or wav.getnchannels() <= 0 or wav.getsampwidth() <= 0:
                    raise AudioIntegrityError("WAV không có frame audio hợp lệ.")
                # A valid header is not enough: read all declared PCM frames in bounded blocks.
                remaining = frames
                width = wav.getnchannels() * wav.getsampwidth()
                while remaining:
                    n = min(remaining, 65536)
                    if len(wav.readframes(n)) != n * width:
                        raise AudioIntegrityError("WAV bị cắt cụt.")
                    remaining -= n
                duration = frames / float(rate)
                params = {"channels": wav.getnchannels(), "sample_width": wav.getsampwidth(), "frame_rate": rate, "compression": wav.getcomptype()}
            return {"ok": True, "status": "OK", "bytes": size, "duration_seconds": round(duration, 4), "params": params, "sha256": sha256_file(path)}
        except Exception as exc:
            return {"ok": False, "status": "CORRUPT", "error": f"WAV không hợp lệ: {exc}", "bytes": size, "duration_seconds": 0.0}
    if size < 16:
        return {"ok": False, "status": "CORRUPT", "error": "File audio quá nhỏ để hợp lệ.", "bytes": size, "duration_seconds": 0.0}
    return {"ok": True, "status": "OK", "bytes": size, "duration_seconds": 0.0, "sha256": sha256_file(path)}


def merge_wav(inputs: Iterable[Path], output: Path, *, silence_ms: int = 500) -> dict:
    paths = list(inputs)
    if not paths:
        raise AudioIntegrityError("Không có Voice Part để ghép.")
    params = None
    chunks: list[bytes] = []
    total_frames = 0
    for path in paths:
        with wave.open(str(path), "rb") as wav:
            current = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype(), wav.getcompname())
            if current[3] != "NONE":
                raise AudioIntegrityError("Audio Merger chỉ hỗ trợ PCM WAV không nén ở runtime hiện tại.")
            if params is None:
                params = current
            elif current[:4] != params[:4]:
                raise AudioIntegrityError("Voice Parts có WAV format/sample metadata không tương thích để ghép an toàn.")
            frames = wav.readframes(wav.getnframes())
            chunks.append(frames)
            total_frames += wav.getnframes()
    assert params is not None
    channels, sample_width, frame_rate, _comp, _name = params
    silence_frames = max(0, round(frame_rate * max(0, int(silence_ms)) / 1000.0))
    silence = b"\x00" * silence_frames * channels * sample_width
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), "wb") as out:
        out.setnchannels(channels); out.setsampwidth(sample_width); out.setframerate(frame_rate); out.setcomptype("NONE", "not compressed")
        for index, chunk in enumerate(chunks):
            if index:
                out.writeframes(silence)
                total_frames += silence_frames
            out.writeframes(chunk)
    result = inspect_audio(output, "wav")
    if not result.get("ok"):
        raise AudioIntegrityError(result.get("error") or "Final WAV không hợp lệ sau khi ghép.")
    return result
