"""Installed on-demand client: immutable seed, persistent per-user download store."""
from pathlib import Path
import json, os, re
from .offline_voice import read, sha, canonical

SEED_FILES={'bin/ffmpeg.exe','bin/ffprobe.exe','licenses/QA_NOTICE.txt'}

def prepare(meta, local):
    local=Path(local);bid=meta.get('build_id','')
    if not re.fullmatch('[0-9a-f]{20}',bid) or meta.get('scope')!='ON_DEMAND_QA' or meta.get('model_policy')!='ON_DEMAND' or meta.get('voices')!=[] or meta.get('commercial_release_approved') is not False:
        raise RuntimeError('Invalid on-demand release metadata')
    seed=local/'LUNA/VoiceCoreReleases'/bid;pack=read(seed/'bundle.json')
    if canonical(pack)!=meta.get('bundle_sha256') or pack.get('scope')!='ON_DEMAND_QA' or pack.get('voices')!=[] or set(pack.get('files',{}))!=SEED_FILES:
        raise RuntimeError('On-demand seed metadata mismatch')
    for rel,expected in pack['files'].items():
        p=seed/rel
        if not p.resolve().is_relative_to(seed.resolve()) or not p.is_file() or sha(p)!=expected:raise RuntimeError('On-demand seed missing or changed: '+rel)
    # Stable across on-demand QA updates. Do not overwrite publisher/development
    # core or old offline QA candidates; do not hash mutable downloaded files.
    core=local/'LUNA/VoiceCoreOnDemandQA';core.mkdir(parents=True,exist_ok=True)
    for key in ('LUNA_OFFLINE_RELEASE','LUNA_OFFLINE_VOICE_IDS','HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','PIP_NO_INDEX','PYTHONHOME','PYTHONPATH','HF_TOKEN','HUGGING_FACE_HUB_TOKEN'):
        os.environ.pop(key,None)
    os.environ.update(LUNA_VOICE_CORE_ROOT=str(core),LUNA_ON_DEMAND_RELEASE='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1',PYTHONNOUSERSITE='1')
    os.environ['PATH']=str(seed/'bin')+os.pathsep+os.environ.get('PATH','')
    return meta,core

def catalog_qa(app,state,path):
    from .clean_qa import save_report
    meta,core=state;path=Path(path)
    if path.exists():raise RuntimeError('QA report exists; choose a new path')
    lib=app.services.get('voice_studio').provider('luna_voice')
    rows=lib.list_voices(); ids={r.voice_id for r in rows};counts={}
    for r in rows:
        # VoiceDescriptor source engine is exposed via metadata; count actual IDs.
        key=r.voice_id.split('|')[0] if r.voice_id.startswith('@') else 'vieneu'
        counts[key]=counts.get(key,0)+1
    model_files=[p for p in (core/'models').rglob('*') if p.is_file()]
    runtime_files=[p for p in (core/'runtimes').rglob('*') if p.is_file()]
    ok=bool(ids) and len(ids)==len(rows) and not model_files and not runtime_files
    save_report(path,{'schema':1,'status':'PASS_CATALOG_ONLY' if ok else 'BLOCKED','build_id':meta['build_id'],'bundle_sha256':meta['bundle_sha256'],'version':meta['version'],'unique_visible_ids':len(ids),'counts_by_id_prefix':counts,'model_files':len(model_files),'runtime_files':len(runtime_files),'commercial_release_approved':False,'ids':sorted(ids),'remaining_qa':['online selected download','offline fresh WAV','all engines','mixed voices','rights']})
    return 0 if ok else 1
