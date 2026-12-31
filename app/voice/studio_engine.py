from __future__ import annotations

import math
import re
import wave
import tempfile
import os
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .audio import inspect_audio
from .performance import PRESETS
from .mastering import PROFILES, master_pcm, pronunciation_rules


@dataclass(frozen=True)
class StudioUnit:
    text: str
    pause_after_ms: int
    boundary: str = "sentence"


CLARITY_LIMITS = {
    "natural": 420,
    "clear": 280,
    "very_clear": 190,
}

PAUSE_PROFILES = {
    "short": {"comma": 80, "clause": 130, "sentence": 210, "paragraph": 380},
    "natural": {"comma": 110, "clause": 170, "sentence": 300, "paragraph": 520},
    "long": {"comma": 140, "clause": 230, "sentence": 430, "paragraph": 720},
}

EMOTION_PAUSE_MULTIPLIER = {
    "natural": 1.00,
    "warm": 1.06,
    "happy": 0.92,
    "sad": 1.18,
    "tense": 0.92,
    "mystery": 1.14,
    "horror": 1.18,
    "cinematic": 1.12,
    "review": 0.96,
    "news": 0.86,
    "whisper": 1.18,
    "strong": 0.90,
}


def _clamp_int(value: Any, low: int, high: int, fallback: int) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        number = fallback
    return max(low, min(high, number))


def normalize_studio_config(payload: dict[str, Any] | None = None, preset_id: str = "storytelling") -> dict[str, Any]:
    source = dict(payload or {})
    preset_key = str(source.get("performance_preset") or preset_id or "storytelling").strip().lower()
    preset = PRESETS.get(preset_key, PRESETS["storytelling"])
    pause_profile = str(source.get("pause_profile") or preset.get("pause") or "natural").strip().lower()
    if pause_profile not in PAUSE_PROFILES:
        pause_profile = "natural"
    clarity = str(source.get("clarity") or "clear").strip().lower()
    if clarity not in CLARITY_LIMITS:
        clarity = "clear"
    emotion = str(source.get("emotion") or "natural").strip().lower()
    if emotion not in EMOTION_PAUSE_MULTIPLIER:
        # Performance preset names are useful fallbacks for Studio timing.
        emotion = {
            "emotional": "sad",
            "movie_review_horror": "horror",
            "movie_review_mystery": "mystery",
            "movie_review_cinematic": "cinematic",
            "movie_review_fast": "review",
            "movie_review_action": "strong",
            "movie_review_emotional": "sad",
            "news": "news",
            "energetic": "happy",
            "calm": "warm",
            "podcast": "warm",
            "us_warm_deep": "warm",
            "us_movie_review": "review",
            "us_podcast": "warm",
            "us_documentary": "cinematic",
        }.get(preset_key, "natural")
    base = PAUSE_PROFILES[pause_profile]
    intensity = _clamp_int(source.get("intensity", 55), 0, 100, 55)
    # Keep the influence intentionally modest so Studio mode improves rhythm
    # without turning unsupported "emotion" knobs into fake provider features.
    emotion_factor = EMOTION_PAUSE_MULTIPLIER[emotion]
    intensity_factor = 1.0 + ((intensity - 50) / 500.0)
    factor = emotion_factor * intensity_factor
    sentence = _clamp_int(source.get("sentence_pause_ms"), 80, 1600, int(base["sentence"] * factor))
    paragraph = _clamp_int(source.get("paragraph_pause_ms"), 120, 2600, int(base["paragraph"] * factor))
    comma = _clamp_int(source.get("comma_pause_ms"), 40, 600, int(base["comma"] * factor))
    clause = _clamp_int(source.get("clause_pause_ms"), 60, 900, int(base["clause"] * factor))
    max_chunk = _clamp_int(source.get("max_chunk_chars"), 120, 700, CLARITY_LIMITS[clarity])
    mastering = str(source.get("mastering") or "off")
    pronunciation = source.get("pronunciation", "")
    pronunciation_rules(pronunciation)
    return {
        "mastering": mastering if mastering in PROFILES else "off",
        "pronunciation": pronunciation,
        "normalize_text": bool(source.get("normalize_text", False)),
        "speech_language": str(source.get("speech_language") or "")[:2].lower(),
        "enabled": bool(source.get("enabled", True)),
        "performance_preset": preset_key,
        "emotion": emotion,
        "intensity": intensity,
        "clarity": clarity,
        "auto_punctuation": bool(source.get("auto_punctuation", True)),
        "normalize_loudness": bool(source.get("normalize_loudness", True)),
        "fade_ms": _clamp_int(source.get("fade_ms"), 0, 30, 8),
        "comma_pause_ms": comma,
        "clause_pause_ms": clause,
        "sentence_pause_ms": sentence,
        "paragraph_pause_ms": paragraph,
        "max_chunk_chars": max_chunk,
    }


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _split_long_unit(text: str, max_chars: int, cfg: dict[str, Any]) -> list[StudioUnit]:
    text = _compact(text)
    out = []
    while len(text) > max_chars:
        prefix = text[:max_chars]
        # Prefer punctuation, then whitespace, then a hard limit for CJK.
        candidates = [m.end() for m in re.finditer(r"[,;:，、；：。！？!?—–]|\s", prefix)
                      if m.end() >= max_chars // 3]
        cut = candidates[-1] if candidates else max_chars
        piece, text = text[:cut].strip(), text[cut:].lstrip()
        if piece:
            comma = piece.endswith((",", "，", "、"))
            out.append(StudioUnit(piece, int(cfg["comma_pause_ms"] if comma else cfg["clause_pause_ms"]), "comma" if comma else "clause"))
    if text:
        out.append(StudioUnit(text, 0, "sentence"))
    return out


def split_text_units(text: str, config: dict[str, Any] | None = None) -> list[StudioUnit]:
    cfg = normalize_studio_config(config)
    if not cfg["enabled"]:
        compact = _compact(text)
        return [StudioUnit(compact, 0, "sentence")] if compact else []

    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", raw) if p.strip()]
    if not paragraphs:
        paragraphs = [raw.strip()] if raw.strip() else []
    units: list[StudioUnit] = []
    max_chars = int(cfg["max_chunk_chars"])

    for p_index, paragraph in enumerate(paragraphs):
        paragraph = _compact(paragraph)
        if not paragraph:
            continue
        if cfg["auto_punctuation"]:
            sentences = [x.strip() for x in re.split(r"(?<=[。！？])|(?<=[.!?…])\s+", paragraph) if x.strip()]
        else:
            sentences = [paragraph]
        if not sentences:
            sentences = [paragraph]
        for s_index, sentence in enumerate(sentences):
            chunks = _split_long_unit(sentence, max_chars, cfg)
            if not chunks:
                continue
            for c_index, chunk in enumerate(chunks):
                is_last_chunk = c_index == len(chunks) - 1
                is_last_sentence = s_index == len(sentences) - 1
                is_last_paragraph = p_index == len(paragraphs) - 1
                if not is_last_chunk:
                    units.append(chunk)
                    continue
                if is_last_sentence and not is_last_paragraph:
                    pause = int(cfg["paragraph_pause_ms"])
                    boundary = "paragraph"
                elif not is_last_sentence:
                    pause = int(cfg["sentence_pause_ms"])
                    boundary = "sentence"
                else:
                    pause = 0
                    boundary = "final"
                units.append(StudioUnit(chunk.text, pause, boundary))
    return join_punctuation_units(units)


def join_punctuation_units(units):
    result=[]; prefix=""
    for unit in units:
        if not any(c.isalnum() for c in unit.text):
            if result:
                prior=result[-1]
                result[-1]=StudioUnit(prior.text+" "+unit.text,unit.pause_after_ms,unit.boundary)
            else:prefix += unit.text+" "
        else:
            result.append(StudioUnit(prefix+unit.text,unit.pause_after_ms,unit.boundary));prefix=""
    if not result and prefix.strip():
        raise ValueError("Văn bản chỉ có dấu câu/ký hiệu, không có nội dung chữ hoặc số để đọc.")
    return result


def _read_pcm16_mono(path: Path, target_rate: int | None = None) -> tuple[array, int]:
    with wave.open(str(path), "rb") as wf:
        if wf.getcomptype() != "NONE" or wf.getsampwidth() != 2:
            raise RuntimeError("Studio Voice cần PCM WAV 16-bit không nén.")
        channels, rate, frames = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = array("h")
        raw.frombytes(wf.readframes(frames))
    if channels > 1:
        mono = array("h")
        for i in range(0, len(raw), channels):
            mono.append(int(sum(raw[i:i + channels]) / channels))
        raw = mono
    target = int(target_rate or rate or 24000)
    if rate == target or not raw:
        return raw, target
    try:
        import audioop
        converted, _ = audioop.ratecv(raw.tobytes(), 2, 1, rate, target, None)
        result = array("h"); result.frombytes(converted)
        return result, target
    except ImportError:
        pass
    out_len = max(1, round(len(raw) * target / rate))
    out = array("h")
    scale = (len(raw) - 1) / max(1, out_len - 1)
    for i in range(out_len):
        pos = i * scale
        lo = int(pos)
        hi = min(len(raw) - 1, lo + 1)
        frac = pos - lo
        out.append(int(raw[lo] * (1.0 - frac) + raw[hi] * frac))
    return out, target


def _fade_edges(samples: array, rate: int, fade_ms: int) -> array:
    fade = min(len(samples) // 2, max(0, round(rate * fade_ms / 1000.0)))
    if fade <= 1:
        return samples
    for i in range(fade):
        gain = i / float(fade)
        samples[i] = int(samples[i] * gain)
        j = len(samples) - 1 - i
        samples[j] = int(samples[j] * gain)
    return samples


def _normalize_peak(samples: array, target_peak: float = 0.91, max_gain: float = 1.65) -> array:
    if not samples:
        return samples
    peak = max(abs(int(x)) for x in samples)
    if peak <= 0:
        return samples
    desired = int(32767 * max(0.1, min(0.98, target_peak)))
    gain = min(max_gain, desired / float(peak))
    # Never boost a file that is already at or above the target.
    if gain <= 1.001:
        return samples
    for i, value in enumerate(samples):
        samples[i] = max(-32768, min(32767, int(value * gain)))
    return samples


def merge_studio_wav(
    inputs: Iterable[tuple[Path, int]],
    output: Path,
    *,
    target_rate: int | None = None,
    normalize_loudness: bool = True,
    fade_ms: int = 8,
    mastering: str = "off",
) -> dict[str, Any]:
    items = list(inputs)
    if not items:
        raise RuntimeError("Không có đoạn audio để Studio ghép.")
    rate = int(target_rate or 0)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep one segment in RAM, spool the merged PCM to disk and normalize in blocks.
    # Peak ceiling with bounded gain; attenuation prevents hot output.
    peak = 0
    fd, raw_name = tempfile.mkstemp(prefix=".merge-", suffix=".pcm", dir=output.parent)
    try:
        with os.fdopen(fd, "w+b") as raw:
            for index, (path, pause_ms) in enumerate(items):
                samples, actual_rate = _read_pcm16_mono(path, rate or None)
                if not rate:
                    rate = actual_rate
                samples = master_pcm(samples, mastering)
                samples = _fade_edges(samples, rate, fade_ms)
                if normalize_loudness and samples:
                    peak = max(peak, max(abs(int(x)) for x in samples))
                raw.write(samples.tobytes())
                del samples
                if index < len(items) - 1:
                    remaining = max(0, round(rate * max(0, int(pause_ms)) / 1000.0)) * 2
                    while remaining:
                        n = min(remaining, 65536)
                        raw.write(b"\x00" * n)
                        remaining -= n
            gain = min(1.65, int(32767 * 0.91) / float(peak)) if normalize_loudness and peak else 1.0
            if mastering != "off":
                gain = min(gain, 1.0)  # preserve per-segment target and ceiling
            raw.seek(0)
            with wave.open(str(output), "wb") as out:
                out.setparams((1, 2, rate or 24000, 0, "NONE", "not compressed"))
                for block in iter(lambda: raw.read(131072), b""):
                    if abs(gain - 1.0) > 0.001:
                        try:
                            import audioop
                            block = audioop.mul(block, 2, gain)
                        except ImportError:
                            buf = array("h"); buf.frombytes(block)
                            for i, value in enumerate(buf):
                                buf[i] = max(-32768, min(32767, int(value * gain)))
                            block = buf.tobytes()
                    out.writeframesraw(block)
    finally:
        Path(raw_name).unlink(missing_ok=True)
    check = inspect_audio(output, "wav")
    if not check.get("ok"):
        raise RuntimeError(check.get("error") or "Studio Voice tạo WAV không hợp lệ.")
    return check


def studio_summary(config: dict[str, Any]) -> str:
    cfg = normalize_studio_config(config)
    return (
        f"Studio {'ON' if cfg['enabled'] else 'OFF'} · {cfg['clarity']} · "
        f"pause {cfg['sentence_pause_ms']}/{cfg['paragraph_pause_ms']} ms · "
        f"emotion {cfg['emotion']} {cfg['intensity']}%"
    )
