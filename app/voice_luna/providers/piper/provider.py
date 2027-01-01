from __future__ import annotations
from pathlib import Path
import os, subprocess, shutil, uuid
from ...core.runtime_discovery import find_piper_runtime, test_import
from ...core.private_python import ensure_private_python312
from ...core.process_manager import JsonLineWorker, performance_worker_env
from ...core.paths import CACHE, DATA
from .catalog import PiperCatalog
from app.voice.quality_gate import sample_for, inspect_wav

CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

class PiperProvider:
    id='piper'; name='Piper Local'
    def __init__(self,settings,registry):
        self.settings=settings; self.registry=registry; self.worker=None; self.runtime=''; self.catalog=PiperCatalog(settings.get('piper_catalog_limit',150))

    def discover(self):
        if self.runtime and Path(self.runtime).is_file():
            ok,_=test_import(Path(self.runtime),'piper')
            if ok:return {'ready':True,'python':self.runtime}
        r=find_piper_runtime(self.settings.get('piper_runtime',''))
        if r.get('ready'):
            self.runtime=r['python']; self.settings.set('piper_runtime',self.runtime)
        return r

    def ensure_runtime(self,progress=None):
        r=self.discover()
        if r.get('ready'):return Path(r['python'])
        if os.environ.get('LUNA_OFFLINE_RELEASE')=='1':raise RuntimeError('Offline Piper runtime missing; repair installer required.')
        py=ensure_private_python312('piper',progress)
        ok,_=test_import(py,'piper')
        if not ok:
            if progress:progress(1,2,'Cài Piper engine (chỉ lần đầu)')
            cp=subprocess.run([str(py),'-m','pip','install','--disable-pip-version-check','--no-warn-script-location','piper-tts==1.4.2'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=2400,creationflags=CREATE_NO_WINDOW if os.name=='nt' else 0,shell=False)
            if cp.returncode!=0:
                raise RuntimeError('Không cài được Piper Voice runtime: '+(cp.stdout or '')[-4000:])
            ok,msg=test_import(py,'piper')
            if not ok:raise RuntimeError('Piper đã cài nhưng chưa READY: '+msg)
        self.runtime=str(py);self.settings.set('piper_runtime',self.runtime)
        if progress:progress(2,2,'Piper runtime READY')
        return py

    def install_runtime(self):
        py=self.ensure_runtime()
        return {'ready':True,'python':str(py)}

    def _get_worker(self):
        if not self.runtime:
            r=self.discover()
            if not r.get('ready'):raise RuntimeError('Piper Runtime chưa có trên máy.')
        if not self.worker:
            self.worker=self.registry.add(JsonLineWorker(self.runtime,Path(__file__).with_name('worker.py'),'Piper Stable',performance_worker_env(self.settings.get('performance_mode','auto'))))
        return self.worker

    def list_voices(self):return self.catalog.refresh_installed()
    def sync_catalog(self):return self.catalog.sync()

    def install_voice(self,voice_id,progress=None):
        # Runtime is part of the first explicit voice download, never app startup.
        self.ensure_runtime(progress)
        entry = self.catalog.install(voice_id,progress)
        if str(entry.get('sourceKind') or '') in {'hf_repo_folder', 'hf_repo_file', 'online_url_file'}:
            target = CACHE / 'piper_verify' / ('verify-' + uuid.uuid4().hex + '.wav')
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                if progress: progress(1, 2, 'Đang tạo WAV kiểm tra thật')
                self.synthesize([{'text':sample_for(entry.get('language')),'out':str(target)}], voice_id, batch_size=1, speed=1.0, quality_check=True)
                inspect_wav(target)
                self.catalog.mark_verified(entry['key'], True)
                if progress: progress(2, 2, 'Giọng đã tạo WAV thành công')
            except Exception as exc:
                self.catalog.mark_verified(entry['key'], False, str(exc))
                raise RuntimeError('Model đã tải nhưng kiểm tra giọng thất bại: ' + str(exc)) from exc
            finally:
                try: target.unlink(missing_ok=True)
                except Exception: pass
            entry = self.catalog.get(voice_id) or entry
        return entry

    def delete_voice(self,voice_id):
        e=self.catalog.get(voice_id)
        if not e:raise RuntimeError('Không tìm thấy giọng Piper.')
        self.shutdown()
        key=str(e.get('key') or '')
        removed=0;deleted=[]
        def remove_file(fp):
            nonlocal removed
            p=Path(fp)
            if not p.exists() or not p.is_file():return
            try:removed+=p.stat().st_size
            except Exception:pass
            p.unlink();deleted.append(str(p))
        actual=self.catalog.model_path(key,e)
        if actual and Path(actual).exists():
            actual=Path(actual);remove_file(actual)
            for fp in [Path(str(actual)+'.json'),actual.with_suffix('.onnx.json'),actual.with_suffix('.json')]:
                if fp.exists() and fp.is_file():remove_file(fp)
        d=self.catalog.model_dir(key)
        if d.exists():
            for f in d.rglob('*'):
                if f.is_file():
                    try:removed+=f.stat().st_size
                    except Exception:pass
            shutil.rmtree(d,ignore_errors=True);deleted.append(str(d))
        cache_dir=CACHE/'piper'
        if cache_dir.exists():shutil.rmtree(cache_dir,ignore_errors=True)
        try:self.catalog._legacy_models=None
        except Exception:pass
        for x in self.catalog.entries:
            if x.get('key')==key:
                x['installed']=False;x.pop('resolvedModelPath',None)
        self.catalog._save()
        return {'removedBytes':removed,'sharedVoices':sum(1 for x in self.catalog.entries if x.get('key')==key),'deleted':deleted}

    def warm_voice(self,voice_id,**kwargs):
        e=self.catalog.get(voice_id)
        if not e:raise RuntimeError('Không tìm thấy giọng Piper.')
        model=self.catalog.model_path(e['key'],e)
        if not model.exists():raise RuntimeError('Giọng Piper chưa được tải.')
        return self._get_worker().call({'warm_only':True,'model_path':str(model),'model_key':e['key'],'speaker_id':e.get('speaker_id'),'cache_dir':str(CACHE/'piper')},timeout=600)

    def synthesize(self,items,voice_id,batch_size=1,**kwargs):
        e=self.catalog.get(voice_id)
        if not e:raise RuntimeError('Không tìm thấy giọng Piper.')
        model=self.catalog.model_path(e['key'],e)
        if not model.exists():raise RuntimeError('Giọng Piper chưa được tải. Hãy bấm TẢI GIỌNG trước.')
        speed=max(.82,min(1.18,float(kwargs.get('speed') or 1.0)))
        return self._get_worker().call({'items':items,'model_path':str(model),'model_key':e['key'],'speaker_id':e.get('speaker_id'),'speed':speed,'quality_check':bool(kwargs.get('quality_check')),'cache_dir':str(CACHE/'piper')},timeout=float(kwargs.get("timeout_seconds") or 3600))

    def shutdown(self):
        if self.worker:self.worker.stop();self.worker=None
