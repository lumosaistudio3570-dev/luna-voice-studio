"""Opt-in separate SDK; the legacy 3.2.5 runtime and identities stay untouched."""
from __future__ import annotations
import hashlib, json, os, shutil, threading, urllib.request, uuid, wave
from pathlib import Path
from ...core.paths import CACHE, RUNTIMES, MODELS
from ...core.private_python import ensure_private_python312, runtime_python
from ...core.process_manager import JsonLineWorker, performance_worker_env
from .provider import VieNeuProvider, VIENEU_MODEL_REPO, VIENEU_MODEL_FILES, VIENEU_CODEC_REPO, VIENEU_CODEC_FILES, INTEL_MAC, INTEL_MAC_PINS

VERSION = '3.5.0'
NANO_REPO = 'pnnbao-ump/VieNeu-TTS-v3-Nano'
ASSETS = {
 'turbo': {VIENEU_MODEL_REPO: ['onnx_update/'+x for x in VIENEU_MODEL_FILES]+['config.json','denoiser.onnx','speaker_encoder.onnx'], VIENEU_CODEC_REPO: list(VIENEU_CODEC_FILES)},
 'nano': {NANO_REPO: ['text_encoder.onnx','duration_predictor.onnx','vector_estimator.onnx','codec_decoder.onnx','config.json','constants.npz']},
}
PREFIX = '@vieneu350|'
ROOT = CACHE / 'vieneu350'
REFERENCES = MODELS / 'vieneu350-references'

def voice_id(mode, key):
    return PREFIX+mode+'|'+hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]

class ExpansionProvider:
    id='vieneu'
    def __init__(self,settings,registry):
        self.settings=settings; self.registry=registry; self.worker=None; self.lock=threading.RLock(); self.offline=False
        self.runtime=runtime_python(RUNTIMES/'vieneu350'/'python312')
    def _rows(self):
        raw=self.settings.get('vieneu350_rows',[])
        if not isinstance(raw,list):return []
        return [dict(r) for r in raw if isinstance(r,dict) and r.get('mode') in ASSETS and r.get('key') and r.get('id')==voice_id(r['mode'],r['key'])]
    def _save_rows(self,rows): self.settings.set('vieneu350_rows',rows)
    def _runtime_ready(self): return self.runtime.is_file() and bool(self.settings.get('vieneu350_runtime_ready'))
    def ensure_runtime(self,progress=None):
        if self._runtime_ready() and VieNeuProvider._sdk_version(self.runtime)==VERSION and VieNeuProvider._tokenizers_ok(self.runtime): return
        if progress: progress(1,10,'Chuẩn bị bộ giọng mở rộng')
        py=ensure_private_python312('vieneu350')
        if py.resolve()!=self.runtime.resolve(): raise RuntimeError('Sai thư mục cài VieNeu mở rộng.')
        self.shutdown()
        if VieNeuProvider._sdk_version(py)!=VERSION or not VieNeuProvider._tokenizers_ok(py):
            VieNeuProvider._pip(py,['install','--disable-pip-version-check','--no-warn-script-location','--prefer-binary','--index-url','https://pypi.org/simple','vieneu=='+VERSION,'tokenizers>=0.20,<1',*(INTEL_MAC_PINS if INTEL_MAC else ())],timeout=5400)
        if VieNeuProvider._sdk_version(py)!=VERSION: raise RuntimeError('Cài VieNeu không thành công.')
        self.settings.set('vieneu350_runtime_ready',True)
    def _call(self,payload,offline=False,timeout=3600):
        if not self._runtime_ready(): raise RuntimeError('Hãy đồng bộ kho VieNeu mở rộng trước.')
        if self.worker and self.offline!=offline: self.shutdown()
        if not self.worker:
            env=performance_worker_env(self.settings.get('performance_mode','auto'))
            env.update({'HF_HOME':str(ROOT/'huggingface'),'HUGGINGFACE_HUB_CACHE':str(ROOT/'huggingface'/'hub'),'HF_HUB_OFFLINE':'1' if offline else '0','HF_HUB_DISABLE_XET':'1','HF_HUB_DISABLE_IMPLICIT_TOKEN':'1','TOKENIZERS_PARALLELISM':'false','CUDA_VISIBLE_DEVICES':'-1'})
            self.worker=self.registry.add(JsonLineWorker(self.runtime,Path(__file__).with_name('expansion_worker.py'),'VieNeu mở rộng',env)); self.offline=offline
        try:return self.worker.call(payload,timeout=timeout)
        except Exception:
            self.shutdown(); raise
    def shutdown(self):
        if self.worker: self.worker.stop(); self.worker=None
    def discover_presets(self,mode,progress=None):
        if mode not in ASSETS: raise ValueError('Bộ giọng không hợp lệ.')
        with self.lock:
            self.ensure_runtime(progress)
            raw=self._call({'action':'catalog','mode':mode})['voices']
            cleaned=[]; seen=set()
            for r in raw:
                key=str(r.get('key') or '').strip()
                if not key or key in seen or len(key)>180:continue
                seen.add(key); cleaned.append({'id':voice_id(mode,key),'key':key,'label':str(r.get('label') or key)[:180],'mode':mode,'gender':str(r.get('gender') or ''),'region':str(r.get('region') or ''),'revision':str(r.get('revision') or '')})
            if not cleaned:raise RuntimeError('Không tìm thấy giọng trong bộ cài chính thức.')
            self._save_rows([r for r in self._rows() if r['mode']!=mode or r.get('reference')]+cleaned)
            try:self.refresh_size_metadata(mode)
            except Exception:pass # unknown is shown explicitly, never fabricate MB
            return cleaned
    def refresh_size_metadata(self,mode):
        if mode not in ASSETS:raise ValueError('Bộ giọng không hợp lệ.')
        data={}
        for repo,names in ASSETS[mode].items():
            req=urllib.request.Request('https://huggingface.co/api/models/'+repo+'?blobs=true',headers={'User-Agent':'LUNA-Voice-Studio/011'})
            with urllib.request.urlopen(req,timeout=20) as response: info=json.loads(response.read(4_000_000))
            sizes={x.get('rfilename'):x.get('size') for x in info.get('siblings',[])}
            if any(not isinstance(sizes.get(n),int) or sizes[n]<=0 for n in names):raise RuntimeError('Chưa có đủ dung lượng từ nguồn model.')
            revision=str(info.get('sha') or '')
            if len(revision)!=40 or any(c not in '0123456789abcdef' for c in revision):raise RuntimeError('Không xác định được phiên bản model.')
            data[repo]={'revision':revision,'files':{n:sizes[n] for n in names}}
        if data!=self.settings.get('vieneu350_sizes_'+mode,{}): self.shutdown()
        self.settings.set('vieneu350_sizes_'+mode,data);return self._sizes(mode)[:2]
    def _sizes(self,mode):
        data=self.settings.get('vieneu350_sizes_'+mode,{}) or {}; total=remaining=0; stamps=[]
        for repo,names in ASSETS[mode].items():
            row=data.get(repo,{}) or {}; rev=str(row.get('revision') or '')
            if len(rev)!=40 or any(c not in '0123456789abcdef' for c in rev):return None,None,''
            base=ROOT/'huggingface'/'hub'/('models--'+repo.replace('/','--'))/'snapshots'/rev
            for n in names:
                size=(row.get('files') or {}).get(n)
                if not isinstance(size,int) or size<=0:return None,None,''
                total+=size
                try:
                    st=(base/n).stat(); present=st.st_size==size
                    if present: stamps.append((repo,rev,n,st.st_size,st.st_mtime_ns))
                except OSError:present=False
                if not present:remaining+=size
            # The SDK resolves the local main ref. Never call a different cached revision.
            try: active=(base.parent.parent/'refs'/'main').read_text(encoding='utf-8').strip()==rev
            except OSError:active=False
            if not active:stamps.append(('main-ref-mismatch',repo))
        stamp=hashlib.sha256(repr(stamps).encode()).hexdigest() if remaining==0 and not any(x[0]=='main-ref-mismatch' for x in stamps) else ''
        return total,remaining,stamp
    def _find(self,vid):
        for r in self._rows():
            if r['id']==vid:return r
        raise RuntimeError('Không tìm thấy giọng VieNeu này.')
    def _reference_path(self,row):
        if not row.get('reference'):return None
        return REFERENCES/(row['id'].rsplit('|',1)[1]+'.wav')
    def list_voices(self):
        activated=set(self.settings.get('vieneu350_activated',[])); sizes={m:self._sizes(m) for m in ASSETS}; result=[]
        for r in self._rows():
            mode=r['mode']; total,remaining,stamp=sizes[mode]; name='Turbo' if mode=='turbo' else 'Nano'; ref=self._reference_path(r)
            if ref:
                try:st=ref.stat();stamp+=f':{st.st_size}:{st.st_mtime_ns}'
                except OSError:continue
            result.append({'id':r['id'],'label':r['label']+' · '+name+' 3.5','provider':'vieneu','language':'vi-VN','languageName':'Tiếng Việt','country':'Việt Nam','gender':r.get('gender',''),'engine':'VieNeu '+name,'styles':[x for x in ['VieNeu '+name,'Miền '+r['region'] if r.get('region') else '', 'Giọng tự thêm' if ref else ''] if x],'roleHint':'Miền '+r['region'] if r.get('region') else '', 'runtimeVersion':VERSION,'sourceRepo':NANO_REPO if mode=='nano' else VIENEU_MODEL_REPO,'sourceRevision':r.get('revision','')+':'+stamp,'officialInstallRoute':True,'downloadReady':True,'installed':self._runtime_ready() and remaining==0 and bool(sizes[mode][2]) and r['id'] in activated,'modelTotalBytes':total,'modelRemainingBytes':remaining,'downloadBytes':remaining,'downloadLabel':'Chưa xác định' if remaining is None else f'{remaining/1_000_000:.1f} MB tải thêm','sharedPackVoices':sum(x['mode']==mode for x in self._rows()),'licenseNote':'Cần đối chiếu giấy phép và quyền sử dụng giọng.'})
        return result
    def add_reference(self,name,path):
        name=str(name).strip();path=Path(path)
        if not name or len(name)>100:raise ValueError('Tên giọng cần từ 1 đến 100 ký tự.')
        if path.suffix.lower()!='.wav' or not path.is_file() or path.stat().st_size>20_000_000:raise ValueError('Chọn WAV hợp lệ dưới 20 MB.')
        with wave.open(str(path),'rb') as w:
            if not 3<=w.getnframes()/w.getframerate()<=8:raise ValueError('Chọn mẫu giọng WAV dài 3–8 giây.')
            if w.getcomptype()!='NONE' or len(w.readframes(w.getnframes()))!=w.getnframes()*w.getnchannels()*w.getsampwidth():raise ValueError('File WAV bị lỗi.')
        with self.lock:
            digest=hashlib.sha256(path.read_bytes()).hexdigest();key='reference:'+digest;vid=voice_id('turbo',key)
            if any(r['id']==vid for r in self._rows()):raise ValueError('Mẫu giọng này đã được thêm.')
            REFERENCES.mkdir(parents=True,exist_ok=True);dest=REFERENCES/(vid.rsplit('|',1)[1]+'.wav');shutil.copy2(path,dest)
            self._save_rows(self._rows()+[{'id':vid,'key':key,'label':name,'mode':'turbo','reference':True,'revision':digest}]);return vid
    def install_voice(self,vid,progress=None):
        with self.lock:
            row=self._find(vid);mode=row['mode'];self.ensure_runtime(progress)
            if progress:progress(3,10,'Kiểm tra dung lượng')
            self.refresh_size_metadata(mode)
            total,remaining,_=self._sizes(mode)
            ROOT.mkdir(parents=True,exist_ok=True)
            if remaining is None or shutil.disk_usage(ROOT).free < remaining+300_000_000:raise RuntimeError('Không đủ dung lượng hoặc chưa biết kích thước model.')
            if progress:progress(5,10,'Tải model dùng chung')
            data=self.settings.get('vieneu350_sizes_'+mode)
            self._call({'action':'download','mode':mode,'assets':data})
            if not self._sizes(mode)[2]:raise RuntimeError('Model tải chưa đầy đủ hoặc đã đổi phiên bản.')
            if progress:progress(8,10,'Chuẩn bị kiểm định giọng')
            self.warm_voice(vid)
            self.settings.set('vieneu350_activated',sorted(set(self.settings.get('vieneu350_activated',[]))|{vid}))
            return {'voiceId':vid,'ready':True}
    def _payload(self,vid):
        row=self._find(vid);ref=self._reference_path(row)
        if not self._sizes(row['mode'])[2]:raise RuntimeError('Model chưa đủ dữ liệu hoặc đã đổi phiên bản. Hãy tải lại giọng.')
        return {'mode':row['mode'],'key':row['key'],'reference':str(ref) if ref else '', 'assets':self.settings.get('vieneu350_sizes_'+row['mode'],{})}
    def warm_voice(self,vid,**kwargs):
        with self.lock:return self._call({'action':'warm',**self._payload(vid)},offline=True)
    def synthesize(self,items,voice,**kwargs):
        with self.lock:
            return self._call({'action':'synthesize','items':items,**self._payload(voice)},offline=True,timeout=float(kwargs.get('timeout_seconds') or 3600))
    def delete_voice(self,vid):
        self._find(vid); self.settings.set('vieneu350_activated',sorted(set(self.settings.get('vieneu350_activated',[]))-{vid}));return {'removedBytes':0,'deactivated':True}
