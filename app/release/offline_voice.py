"""Frozen offline candidate: bind only the installed payload, never the publisher's paths."""
from __future__ import annotations
import hashlib,json,os,re,sys
from pathlib import Path

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def canonical(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def prepare():
    if not getattr(sys,'frozen',False):return None
    program=Path(sys._MEIPASS); path=program/'config/offline_release.json'
    if not path.is_file():return None # legacy frozen build unchanged
    m=read(path)
    if m.get('scope')=='ON_DEMAND_QA':
        from .on_demand_voice import prepare as prepare_on_demand
        return prepare_on_demand(m,os.environ['LOCALAPPDATA'])
    os.environ.pop('LUNA_ON_DEMAND_RELEASE',None)
    bid=m.get('build_id','')
    if not re.fullmatch('[0-9a-f]{20}',bid):raise RuntimeError('Invalid offline build ID')
    local=Path(os.environ['LOCALAPPDATA']); core=local/'LUNA'/'VoiceCoreReleases'/bid
    pack=read(core/'bundle.json')
    if canonical(pack)!=m['bundle_sha256']:raise RuntimeError('Offline bundle metadata mismatch')
    # Check each packaged file at every launch. Fail closed instead of downloading.
    for rel,expected in pack['files'].items():
        p=core/rel
        if not p.resolve().is_relative_to(core.resolve()) or not p.is_file() or sha(p)!=expected:raise RuntimeError('Offline bundle missing or changed: '+rel)
    config=core/'config'; config.mkdir(parents=True,exist_ok=True); target=config/'settings.json'
    # Rebuild only engine-specific config from the approved pack; preserve local preferences.
    try:settings=read(target)
    except (OSError,ValueError):settings={}
    settings.update(pack.get('engine_settings',{})); settings['auto_sync_piper_catalog']=False
    for name in ('vieneu','piper','zerotts','supertonic'):
        py=core/'runtimes'/name/'python312/python.exe';settings[name+'_runtime']=str(py) if py.is_file() else ''
    tmp=target.with_suffix('.tmp');tmp.write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,target)
    os.environ['LUNA_VOICE_CORE_ROOT']=str(core);os.environ['LUNA_OFFLINE_RELEASE']='1';os.environ['LUNA_OFFLINE_VOICE_IDS']=json.dumps(m['voices'],ensure_ascii=False)
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';os.environ['HF_HUB_DISABLE_IMPLICIT_TOKEN']='1';os.environ['PIP_NO_INDEX']='1';os.environ['PYTHONNOUSERSITE']='1'
    for key in ('PYTHONHOME','PYTHONPATH','HF_TOKEN','HUGGING_FACE_HUB_TOKEN'):os.environ.pop(key,None)
    os.environ['PATH']=str(core/'bin')+os.pathsep+os.environ.get('PATH','')
    return m,core

def verify_local(app,state):
    if not state:return
    m,core=state; lib=app.services.get('voice_studio').provider('luna_voice'); results=[]
    for vid in m['voices']:
        try:
            entry=lib._entry(vid)
            if not entry or not entry.get('installed'):raise RuntimeError('Model/runtime not recognized')
            if not lib._quality.ready(entry):lib._verify_downloaded_voice(vid)
            results.append({'id':vid,'status':'PASS'})
        except Exception as e:results.append({'id':vid,'status':'FAIL','error':str(e)[:500]})
        (core/'Voice_QA_local.json').write_text(json.dumps({'build_id':m['build_id'],'voices':results,'scope':'local technical gate only'},ensure_ascii=False,indent=2),encoding='utf-8')
    failed=[r['id'] for r in results if r['status']!='PASS']
    if failed:raise RuntimeError('Offline QA failed: '+', '.join(failed)+'\nReport: '+str(core/'Voice_QA_local.json'))
