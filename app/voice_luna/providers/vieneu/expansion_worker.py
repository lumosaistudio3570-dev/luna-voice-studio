"""Worker for pinned VieNeu SDK 3.5.0. No remote executable code or arbitrary model repos."""
import hashlib, importlib.metadata, json, os, sys, traceback, wave, uuid
from pathlib import Path
MODEL=None
MODEL_MODE=None
REF_KEY=None
REF_VOICE=None
VERSION='3.5.0'
REPOS={'turbo':'pnnbao-ump/VieNeu-TTS-v3-Turbo','nano':'pnnbao-ump/VieNeu-TTS-v3-Nano'}
CODEC='OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX'

def catalog(mode):
    from importlib.util import find_spec
    root=Path(find_spec('vieneu').origin).parent
    file=root/'assets'/('voices_v3_'+mode+'.json')
    rows=json.loads(file.read_text(encoding='utf-8'))['presets']; result=[]
    for key,r in rows.items():
        if not isinstance(r,dict) or not r.get('speaker_emb') or not r.get('style' if mode=='nano' else 'codes'):continue
        desc=str(r.get('description','')); parts=[x.strip() for x in desc.split('·')]
        region=next((x for x in parts if x in ('Bắc','Trung','Nam')),'')
        result.append({'key':key,'label':key,'gender':r.get('gender',''),'region':region,'revision':hashlib.sha256(json.dumps(r,sort_keys=True).encode()).hexdigest()})
    return result

def model(mode):
    global MODEL,MODEL_MODE,REF_KEY,REF_VOICE
    if MODEL is None or MODEL_MODE!=mode:
        MODEL=None;REF_KEY=None;REF_VOICE=None
        import gc;gc.collect()
        from vieneu import Vieneu
        kwargs={'mode':'v3'+mode,'threads':min(8,max(1,int(os.environ.get('LUNA_CPU_THREADS','2'))))}
        if mode=='turbo':kwargs.update(device='cpu',backend='onnx',precision='fp32')
        MODEL=Vieneu(**kwargs);MODEL_MODE=mode
    return MODEL

def run(cfg):
    global REF_KEY,REF_VOICE
    if importlib.metadata.version('vieneu')!=VERSION:raise RuntimeError('Sai phiên bản VieNeu mở rộng.')
    mode=cfg.get('mode');action=cfg.get('action')
    if mode not in REPOS:raise ValueError('Bộ giọng không hợp lệ.')
    if action=='catalog':return {'voices':catalog(mode)}
    if action=='download':
        from huggingface_hub import hf_hub_download
        for repo,row in cfg['assets'].items():
            if repo not in ({REPOS[mode],CODEC} if mode=='turbo' else {REPOS[mode]}):raise ValueError('Nguồn model không được hỗ trợ.')
            for name,size in row['files'].items():
                p=Path(hf_hub_download(repo,name,revision=row['revision'],token=False))
                if p.stat().st_size!=size:raise RuntimeError('File model không đúng dung lượng.')
                # SDK opens the main ref. Reject changed upstream rather than mix revisions.
                main=Path(hf_hub_download(repo,name,token=False))
                if main.resolve()!=p.resolve():raise RuntimeError('Nguồn model vừa thay đổi. Hãy thử lại.')
        return {'downloaded':True}
    try:m=model(mode)
    except Exception as exc:raise RuntimeError(f'VieNeu {mode}: lỗi nạp model ({type(exc).__name__}): {exc}') from exc
    key=cfg['key'];ref=cfg.get('reference')
    if ref:
        if mode!='turbo':raise ValueError('Nano không hỗ trợ nhân bản trong SDK này.')
        if REF_KEY!=key:
            if REF_KEY: m.remove_voice(REF_KEY,save=False)
            m.add_voice(key,ref,save=False);REF_KEY=key;REF_VOICE=m.get_preset_voice(key)
        voice=REF_VOICE
    else:voice=m.get_preset_voice(key)
    if action=='warm':return {'warm':True}
    if action!='synthesize':raise ValueError('Thao tác không hợp lệ.')
    count=0
    for item in cfg.get('items',[]):
        text=str(item.get('text') or '').strip()
        if not text:raise ValueError('Chưa có văn bản.')
        out=Path(item['out']);out.parent.mkdir(parents=True,exist_ok=True)
        tmp=out.with_name(out.stem+'.'+uuid.uuid4().hex+'.wav')
        try:
            try:audio=m.infer(text,voice=voice)
            except Exception as exc:raise RuntimeError(f'VieNeu {mode}: lỗi tổng hợp ({type(exc).__name__}): {exc}') from exc
            if audio is None or getattr(audio,'size',None)==0 or (isinstance(audio,(list,tuple,bytes)) and not audio):
                raise RuntimeError(f'VieNeu {mode}: model trả về tín hiệu rỗng ({len(text)} ký tự). Kiểm tra đoạn văn và model.')
            try:
                m.save(audio,str(tmp))
                with wave.open(str(tmp),'rb') as wav:
                    frames=wav.getnframes();width=wav.getnchannels()*wav.getsampwidth()
                    if frames<=0 or width<=0 or wav.getframerate()<=0:raise ValueError('WAV không có mẫu âm thanh')
                    while frames:
                        n=min(frames,65536)
                        if len(wav.readframes(n))!=n*width:raise ValueError('WAV bị cắt cụt')
                        frames-=n
                os.replace(tmp,out);count+=1
            except Exception as exc:raise RuntimeError(f'VieNeu {mode}: lỗi xuất WAV ({type(exc).__name__}): {exc}') from exc
        finally:tmp.unlink(missing_ok=True)
    return {'made':count,'total':count}

if __name__=='__main__':
    for line in sys.stdin:
        try: print('LUNA_RESULT='+json.dumps(run(json.loads(line)),ensure_ascii=False),flush=True)
        except Exception as exc:
            print('LUNA_ERROR='+str(exc).replace('\r',' ').replace('\n',' '),flush=True);traceback.print_exc(file=sys.stderr)
