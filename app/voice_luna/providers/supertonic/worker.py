from __future__ import annotations
import hashlib, json, os, shutil, sys, traceback, wave
from pathlib import Path

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

_TTS=None
_TTS_KEY=None


def _clean_text(value):
    return " ".join(str(value or "").replace("\u00a0", " ").split()).strip()


def _get_tts(cache_dir, revision, allow_download=False):
    global _TTS, _TTS_KEY
    cache_dir=Path(cache_dir); cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ["SUPERTONIC_CACHE_DIR"]=str(cache_dir)
    if revision: os.environ["SUPERTONIC_MODEL_REVISION"]=str(revision)
    key=(str(cache_dir), str(revision))
    if _TTS is not None and _TTS_KEY==key:
        return _TTS
    from supertonic import TTS
    threads=max(1,int(os.environ.get("LUNA_CPU_THREADS", "4") or 4))
    # Supertonic 1.3.1 supports explicit ONNX thread counts and cache/revision env vars.
    _TTS=TTS(
        auto_download=bool(allow_download),
        intra_op_num_threads=threads,
        inter_op_num_threads=max(1,min(threads,4)),
    )
    _TTS_KEY=key
    return _TTS


def _write_with_tts(tts, wav, out_path):
    out=Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    tts.save_audio(wav, str(out))
    if not out.is_file() or out.stat().st_size<=256:
        raise RuntimeError("Supertonic 3 tạo WAV không hợp lệ: "+str(out))
    with wave.open(str(out), "rb") as wf:
        if wf.getframerate()!=44100 or wf.getnchannels()!=1 or wf.getnframes()<=1000:
            raise RuntimeError("WAV Supertonic 3 phải là mono 44.1 kHz.")


def run(cfg):
    cache_dir=Path(cfg.get("model_cache") or (Path.cwd()/"supertonic3"))
    revision=str(cfg.get("revision") or "")
    allow_download=bool(cfg.get("allow_download", False))
    tts=_get_tts(cache_dir, revision, allow_download)
    voice_key=str(cfg.get("voice_key") or "M1").strip().upper()
    lang=str(cfg.get("lang") or "vi").strip().lower()
    if lang not in {"vi","en"}: lang="vi"
    if voice_key not in {"M1","M2","M3","M4","M5","F1","F2","F3","F4","F5"}:
        raise RuntimeError("Preset Supertonic 3 không hợp lệ: "+voice_key)
    style=tts.get_voice_style(voice_name=voice_key)
    if cfg.get("warm_only"):
        return {"warm":True,"provider":"supertonic","voice":voice_key,"sample_rate":int(getattr(tts,"sample_rate",44100))}

    speed=max(0.82,min(1.18,float(cfg.get("speed") or 1.0)))
    total_steps=max(5,min(12,int(cfg.get("total_steps") or 10)))
    items=[x for x in (cfg.get("items") or []) if _clean_text(x.get("text")) and x.get("out")]
    audio_cache=Path(cfg.get("audio_cache") or (Path.cwd()/"supertonic_audio")); audio_cache.mkdir(parents=True, exist_ok=True)
    hits=0; made=0
    for item in items:
        text=_clean_text(item.get("text"))
        out=Path(item["out"]); out.parent.mkdir(parents=True, exist_ok=True)
        key=hashlib.sha256((lang+"\0"+voice_key+"\0"+text+"\0"+str(speed)+"\0"+str(total_steps)+"\0v282").encode("utf-8")).hexdigest()
        cached=audio_cache/(key+".wav")
        if not cfg.get("quality_check") and cached.is_file() and cached.stat().st_size>256:
            shutil.copy2(cached,out); hits+=1; continue
        wav,_duration=tts.synthesize(
            text=text,
            voice_style=style,
            lang=lang,
            total_steps=total_steps,
            speed=speed,
            max_chunk_length=300,
            silence_duration=0.28,
            verbose=False,
        )
        _write_with_tts(tts,wav,out)
        try:
            if not cfg.get("quality_check"): shutil.copy2(out,cached)
        except Exception: pass
        made+=1
    return {"hits":hits,"made":made,"total":len(items),"provider":"supertonic","sample_rate":44100}


def emit_result(result):
    print("LUNA_RESULT="+json.dumps(result,ensure_ascii=False),flush=True)

def emit_error(exc):
    print("LUNA_ERROR="+str(exc),flush=True)

def server_loop():
    for raw in sys.stdin:
        raw=raw.strip()
        if not raw: continue
        try: emit_result(run(json.loads(raw)))
        except Exception as exc:
            emit_error(exc); traceback.print_exc(file=sys.stderr)

def main():
    if len(sys.argv)>=2 and sys.argv[1]=="--server":
        server_loop(); return
    if len(sys.argv)<2: raise RuntimeError("Thiếu config JSON")
    emit_result(run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))))

if __name__=="__main__":
    try: main()
    except Exception as exc:
        emit_error(exc); traceback.print_exc(); sys.exit(2)
