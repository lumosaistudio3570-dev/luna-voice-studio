"""Read actual visible catalog in a fresh temporary store, without network/model downloads."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
from build_center import BuildError

CODE=r'''
import json, os, socket, urllib.request
from pathlib import Path
from types import SimpleNamespace
from collections import Counter

def blocked(*args, **kwargs): raise RuntimeError('Network disabled during catalog probe')
urllib.request.urlopen=blocked
socket.create_connection=blocked
socket.socket.connect=blocked
socket.socket.connect_ex=blocked
from app.voice.luna_voice_provider import LunaVoiceLibraryProvider
core=Path(os.environ['LUNA_VOICE_CORE_ROOT'])
lib=LunaVoiceLibraryProvider(SimpleNamespace(paths=SimpleNamespace(user_data=core.parent/'user')))
rows=lib.list_voices()
ids=[r.voice_id for r in rows]
counts=Counter(x.split('|')[0] if x.startswith('@') else 'vieneu' for x in ids)
models=sum(p.is_file() for p in (core/'models').rglob('*'))
runtimes=sum(p.is_file() for p in (core/'runtimes').rglob('*'))
assert ids and len(ids)==len(set(ids)) and not models and not runtimes, 'Catalog invalid or unexpected payload'
print(json.dumps({'visible_voice_count':len(ids),'visible_counts_by_provider':dict(counts),'model_files':models,'runtime_files':runtimes,'visible_ids':sorted(ids)}))
'''

def probe(root):
    with tempfile.TemporaryDirectory(prefix='LUNA-catalog-') as tmp:
        env=os.environ.copy()
        for key in ('LUNA_OFFLINE_RELEASE','LUNA_OFFLINE_VOICE_IDS','PYTHONPATH','PYTHONHOME','HF_TOKEN','HUGGING_FACE_HUB_TOKEN'):
            env.pop(key,None)
        env.update(LUNA_VOICE_CORE_ROOT=str(Path(tmp)/'core'),LOCALAPPDATA=tmp,LUNA_ON_DEMAND_RELEASE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1',PYTHONNOUSERSITE='1')
        cp=subprocess.run([sys.executable,'-E','-s','-B','-X','utf8','-c',CODE],cwd=Path(root),env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if cp.returncode:raise BuildError('Catalog probe failed: '+cp.stderr[-2500:])
        try: result=json.loads(cp.stdout.strip().splitlines()[-1])
        except (ValueError,IndexError) as e:raise BuildError('Catalog probe returned no valid report') from e
        if not result.get('visible_voice_count') or result['model_files'] or result['runtime_files']:raise BuildError('Invalid clean catalog probe')
        return result
