from __future__ import annotations
import sys,json,traceback,re,os
from collections import OrderedDict
from pathlib import Path

MODELS=OrderedDict()
G2P={}
VI_RUNTIMES=OrderedDict()
VI_SESSIONS=OrderedDict()

def _asset_key(path):
    if not path:return None
    p=Path(path);st=p.stat();return (str(p.resolve()),st.st_size,st.st_mtime_ns)

def _pool_limit():
    return 1 if os.environ.get("LUNA_PERFORMANCE_MODE")=="eco" else 2

def _limit(pool,limit=None):
    while len(pool)>(limit or _pool_limit()):pool.popitem(last=False)


def _vi_split_text(text):
    normalized=re.sub(r"\s+"," ",str(text or "").strip())
    if not normalized:return []
    chunks=[];start=0
    for match in re.finditer(r'[.!?…]+(?:["”’)]*)',normalized):
        end=match.end()
        if end<len(normalized) and not normalized[end].isspace():continue
        chunk=normalized[start:end].strip()
        if chunk:chunks.append(chunk)
        start=end
    remainder=normalized[start:].strip()
    if remainder:chunks.append(remainder)
    return chunks


def _vi_runtime(model_path,voice_path,config_path):
    import json as _json
    import numpy as np
    import onnxruntime as ort
    from vig2p import phonemize_text

    shared_key=(_asset_key(model_path),_asset_key(config_path))
    key=(shared_key,_asset_key(voice_path))
    if key in VI_RUNTIMES:
        VI_RUNTIMES.move_to_end(key);return VI_RUNTIMES[key]
    with Path(config_path).open("r",encoding="utf-8") as f:
        config=_json.load(f)
    # Provider converts the official .pt voicepack once at install time.
    # Runtime inference then loads a small, non-pickle NumPy tensor and does
    # not need to import PyTorch, which reduces RAM on weaker machines.
    voicepack=np.asarray(np.load(str(voice_path),allow_pickle=False),dtype=np.float32)
    if voicepack.ndim!=3 or tuple(voicepack.shape[1:])!=(1,256):
        raise RuntimeError(f"Voicepack Kokoro Vietnamese sai shape: {tuple(voicepack.shape)}")
    providers=["CPUExecutionProvider"]
    if shared_key not in VI_SESSIONS:
        options=ort.SessionOptions()
        options.intra_op_num_threads=max(1,int(os.environ.get("LUNA_CPU_THREADS","2")))
        options.inter_op_num_threads=1
        VI_SESSIONS[shared_key]=ort.InferenceSession(str(model_path),sess_options=options,providers=providers)
    VI_SESSIONS.move_to_end(shared_key);_limit(VI_SESSIONS,1)
    session=VI_SESSIONS[shared_key]
    runtime={
        "session":session,
        "voicepack":voicepack,
        "config":config,
        "phonemize":phonemize_text,
        "context":int(config.get("plbert",{}).get("max_position_embeddings") or 512),
    }
    VI_RUNTIMES[key]=runtime;_limit(VI_RUNTIMES,2)
    return runtime


def _vi_merge(chunks,crossfade_samples):
    import numpy as np
    valid=[np.asarray(x,dtype=np.float32).reshape(-1) for x in chunks if len(x)>0]
    if not valid:return np.array([],dtype=np.float32)
    merged=valid[0]
    for chunk in valid[1:]:
        overlap=min(int(crossfade_samples),len(merged),len(chunk))
        if overlap<=0:
            merged=np.concatenate([merged,chunk]);continue
        fade_out=np.linspace(1.0,0.0,overlap+2,dtype=np.float32)[1:-1]
        fade_in=1.0-fade_out
        cross=(merged[-overlap:]*fade_out)+(chunk[:overlap]*fade_in)
        merged=np.concatenate([merged[:-overlap],cross,chunk[overlap:]])
    return merged.astype(np.float32,copy=False)


def _vi_synthesize(q):
    import numpy as np
    rt=_vi_runtime(q["model"],q["voices"],q["config"])
    text=str(q.get("text") or "").strip()
    if not text:raise RuntimeError("Nội dung trống.")
    audio=[]
    speed=float(q.get("speed") or 1.0)
    if speed<=0:raise RuntimeError("Tốc độ đọc phải lớn hơn 0.")
    speed_value=np.asarray(speed,dtype=np.float32)
    vocab=rt["config"].get("vocab") or {}
    context=rt["context"]
    for chunk in _vi_split_text(text):
        ps=str(rt["phonemize"](chunk) or "")
        if not ps:continue
        ids=[vocab[p] for p in ps if p in vocab]
        if len(ids)+2>context:
            raise RuntimeError(f"Câu quá dài sau G2P ({len(ids)+2}>{context}). Hãy chia câu ngắn hơn.")
        input_ids=np.asarray([[0,*ids,0]],dtype=np.int64)
        idx=min(len(ps),rt["voicepack"].shape[0])-1
        if idx<0:continue
        ref_s=np.asarray(rt["voicepack"][idx],dtype=np.float32)
        waveform,_duration=rt["session"].run(None,{
            "input_ids":input_ids,
            "ref_s":ref_s,
            "speed":speed_value,
        })
        audio.append(np.asarray(waveform,dtype=np.float32).reshape(-1))
    samples=_vi_merge(audio,round(24000*50/1000))
    if len(samples)==0:raise RuntimeError("Kokoro Vietnamese không tạo được audio.")
    return samples,24000


def _allow_accented_espeak_path():
    """espeak-ng cannot open a folder whose path has accents (e.g. C:\\Users\\Triệu).

    phonemizer always resolves the path to an absolute one, so hand espeak a
    relative path at the last step. Every other path in this worker is absolute.
    """
    import espeakng_loader
    data=Path(espeakng_loader.get_data_path())
    if str(data).isascii():return
    from phonemizer.backend.espeak import wrapper
    if getattr(wrapper.EspeakAPI,"_luna_relative",False):return
    os.chdir(data.parent)
    class RelativeEspeakAPI(wrapper.EspeakAPI):
        _luna_relative=True
        def __init__(self,library,data_path):super().__init__(library,data.name)
    wrapper.EspeakAPI=RelativeEspeakAPI


def _runtime(pack,model_path,voices_path,config_path=""):
    from kokoro_onnx import Kokoro
    _allow_accented_espeak_path()
    pack=str(pack or "").lower()
    if pack=="vi":
        return _vi_runtime(model_path,voices_path,config_path),None
    key=(pack,_asset_key(model_path),_asset_key(voices_path),_asset_key(config_path))
    if key not in MODELS:
        if pack=="zh":
            MODELS[key]=Kokoro(str(model_path),str(voices_path),vocab_config=str(config_path))
            from misaki import zh
            G2P[key]=zh.ZHG2P(version="1.1")
        else:
            # English Kokoro v1.0 uses the runtime's built-in English tokenizer.
            MODELS[key]=Kokoro(str(model_path),str(voices_path))
            G2P[key]=None
    MODELS.move_to_end(key);_limit(MODELS)
    for old in list(G2P):
        if old not in MODELS:G2P.pop(old,None)
    return MODELS[key],G2P[key]


def _zh_phoneme_chunks(text,g2p,limit=160):
    # Keep whole sentences/clauses when possible. The official v1.1 model card
    # warns about long-context rushing. Recheck the actual G2P length.
    pending=[x for x in re.split(r"(?<=[。！？；，、])|(?<=[.!?])\s+",text) if x.strip()]
    for piece in pending:
        got=g2p(piece);ps=got[0] if isinstance(got,tuple) else got
        ps=str(ps or "").strip()
        if not ps:raise RuntimeError("Không chuyển được câu tiếng Trung thành âm vị.")
        if len(ps)<=limit:
            yield ps
        elif len(piece)>1:
            middle=len(piece)//2
            cuts=[m.end() for m in re.finditer(r"\s+|[，、；：]",piece) if 0<m.end()<len(piece)]
            cut=min(cuts,key=lambda x:abs(x-middle)) if cuts else middle
            yield from _zh_phoneme_chunks(piece[:cut],g2p,limit)
            yield from _zh_phoneme_chunks(piece[cut:],g2p,limit)
        else:raise RuntimeError("Âm vị vượt giới hạn model.")

def synthesize(q):
    import soundfile as sf
    pack=str(q.get("pack") or "").lower()
    text=str(q.get("text") or "").strip()
    if not text:raise RuntimeError("Nội dung trống.")
    if pack=="vi":
        samples,sample_rate=_vi_synthesize(q)
    else:
        model,g2p=_runtime(pack,q["model"],q["voices"],q.get("config") or "")
        if pack=="zh":
            import numpy as np
            audio=[];sample_rate=None
            for phonemes in _zh_phoneme_chunks(text,g2p):
                chunk,rate=model.create(phonemes,voice=q["voice_key"],speed=float(q.get("speed") or 1.0),is_phonemes=True)
                chunk=np.asarray(chunk,dtype=np.float32).reshape(-1)
                if not len(chunk) or not np.isfinite(chunk).all():raise RuntimeError("Kokoro trả tín hiệu lỗi.")
                if sample_rate is not None and rate!=sample_rate:raise RuntimeError("Sample rate thay đổi giữa các câu.")
                sample_rate=rate
                # Model int8 tiếng Trung xuất tín hiệu lệch DC (~0.02): khử lệch để không mất headroom,
                # không "bụp" ở chỗ nối câu và không bị bộ kiểm tra chất lượng từ chối.
                chunk=chunk-np.float32(chunk.mean())
                audio.append(chunk)
            if not audio:raise RuntimeError("Không có audio tiếng Trung.")
            samples=np.concatenate(audio)
        else:
            voice=str(q.get("voice_key") or "")
            lang="en-gb" if voice.startswith("b") else "en-us"
            samples,sample_rate=model.create(
                text,voice=voice,speed=float(q.get("speed") or 1.0),lang=lang
            )
    out=Path(q["out"]);out.parent.mkdir(parents=True,exist_ok=True)
    sf.write(str(out),samples,sample_rate)
    return {"output":str(out),"sample_rate":int(sample_rate),"samples":len(samples),"device":"ONNX CPU"}


def main():
    for raw in sys.stdin:
        raw=raw.strip()
        if not raw:continue
        try:
            q=json.loads(raw);cmd=q.get("cmd")
            if cmd=="ping":
                print(json.dumps({"ok":True,"pong":True}),flush=True);continue
            if cmd=="load":
                _runtime(q["pack"],q["model"],q["voices"],q.get("config") or "")
                print(json.dumps({"ok":True,"warm":True,"device":"ONNX CPU"}),flush=True);continue
            if cmd=="synthesize":
                print(json.dumps({"ok":True,**synthesize(q)},ensure_ascii=False),flush=True);continue
            print(json.dumps({"ok":False,"error":"Unknown command"}),flush=True)
        except Exception as e:
            print(json.dumps({
                "ok":False,"error":str(e),"trace":traceback.format_exc(limit=5)
            },ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
