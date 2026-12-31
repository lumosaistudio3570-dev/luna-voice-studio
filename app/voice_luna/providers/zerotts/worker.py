from __future__ import annotations
import hashlib, json, os, shutil, sys, traceback, wave
from pathlib import Path

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

_TTS = None
_TTS_KEY = None


def _clean_text(value):
    return " ".join(str(value or "").replace("\u00a0", " ").split()).strip()


def _get_tts(repo_id, revision, cache_dir, local_files_only=False):
    global _TTS, _TTS_KEY
    key = (str(repo_id), str(revision), str(cache_dir))
    if _TTS is not None and _TTS_KEY == key:
        return _TTS
    from zerotts import ZeroTTS
    threads = max(1, int(os.environ.get("LUNA_CPU_THREADS", "4") or 4))
    _TTS = ZeroTTS.from_pretrained(
        repo_id,
        revision=revision or None,
        cache_dir=str(cache_dir),
        local_files_only=bool(local_files_only),
        intra_op_num_threads=threads,
        codec_intra_op_num_threads=threads,
        warmup=True,
    )
    _TTS_KEY = key
    return _TTS


def _segments(text):
    from zerotts import normalize_vi_text
    try:
        from zerotts.chunking import chunk_text, clean_segment_punctuation, normalize_punctuation
        normalized = normalize_vi_text(text)
        chunks = chunk_text(normalize_punctuation(normalized), max_chunk_sec=15)
        out = [clean_segment_punctuation(x) for x in chunks]
        return [x for x in out if _clean_text(x)] or [normalized]
    except Exception:
        normalized = normalize_vi_text(text)
        return [normalized] if _clean_text(normalized) else []


def _merge_audio(chunks, sample_rate):
    import numpy as np
    valid = [np.asarray(x, dtype=np.float32).reshape(-1) for x in chunks if getattr(x, "size", 0)]
    if not valid:
        return np.zeros((1, 0), dtype=np.float32)
    merged = valid[0]
    fade = max(1, int(sample_rate * 0.035))
    for chunk in valid[1:]:
        overlap = min(fade, len(merged), len(chunk))
        if overlap <= 0:
            merged = np.concatenate([merged, chunk])
            continue
        fo = np.linspace(1.0, 0.0, overlap, dtype=np.float32)
        fi = 1.0 - fo
        cross = merged[-overlap:] * fo + chunk[:overlap] * fi
        merged = np.concatenate([merged[:-overlap], cross, chunk[overlap:]])
    return merged.reshape(1, -1)


def _write_wav(path, audio, sample_rate):
    import numpy as np
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        raise RuntimeError("ZeroTTS không tạo được mẫu âm thanh.")
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1.0:
        arr = arr / peak
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    out = Path(path); out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(int(sample_rate)); wf.writeframes(pcm)


def _synthesize_one(tts, text, voice_key, out_path):
    chunks=[]
    for segment in _segments(text):
        audio = tts.synthesize(segment, voice=voice_key)
        chunks.append(audio)
    merged = _merge_audio(chunks, int(tts.sample_rate))
    _write_wav(out_path, merged, int(tts.sample_rate))


def run(cfg):
    repo_id = str(cfg.get("repo_id") or "zeroweight-ai/ZeroTTS")
    revision = str(cfg.get("revision") or "")
    cache_dir = Path(cfg.get("model_cache") or (Path.cwd()/"zerotts_hf"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    tts = _get_tts(repo_id, revision, cache_dir, bool(cfg.get("local_files_only", False)))
    voice_key = str(cfg.get("voice_key") or "maichi").strip()
    available = set(str(x) for x in tts.list_voices())
    if voice_key not in available:
        raise RuntimeError("Preset ZeroTTS không tồn tại trong model đã tải: " + voice_key)
    if cfg.get("warm_only"):
        tts.load_voice(voice_key)
        return {"warm": True, "provider": "zerotts", "voice": voice_key, "sample_rate": int(tts.sample_rate)}

    items = [x for x in (cfg.get("items") or []) if _clean_text(x.get("text")) and x.get("out")]
    cache = Path(cfg.get("audio_cache") or (Path.cwd()/"zerotts_audio")); cache.mkdir(parents=True, exist_ok=True)
    hits=0; made=0
    for item in items:
        text = _clean_text(item.get("text"))
        out = Path(item["out"]); out.parent.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256((voice_key + "\0" + text + "\0v279").encode("utf-8")).hexdigest()
        cached = cache/(key+".wav")
        if not cfg.get("quality_check") and cached.is_file() and cached.stat().st_size > 256:
            shutil.copy2(cached, out); hits += 1; continue
        _synthesize_one(tts, text, voice_key, out)
        if not out.is_file() or out.stat().st_size <= 256:
            raise RuntimeError("ZeroTTS tạo WAV không hợp lệ: " + str(out))
        try:
            if not cfg.get("quality_check"): shutil.copy2(out, cached)
        except Exception: pass
        made += 1
    return {"hits": hits, "made": made, "total": len(items), "provider": "zerotts", "sample_rate": int(tts.sample_rate)}


def emit_result(result):
    print("LUNA_RESULT=" + json.dumps(result, ensure_ascii=False), flush=True)


def emit_error(exc):
    print("LUNA_ERROR=" + str(exc), flush=True)


def server_loop():
    for raw in sys.stdin:
        raw=raw.strip()
        if not raw: continue
        try: emit_result(run(json.loads(raw)))
        except Exception as exc:
            emit_error(exc); traceback.print_exc(file=sys.stderr)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--server":
        server_loop(); return
    if len(sys.argv) < 2: raise RuntimeError("Thiếu config JSON")
    emit_result(run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))))

if __name__ == "__main__":
    try: main()
    except Exception as exc:
        emit_error(exc); traceback.print_exc(); sys.exit(2)
