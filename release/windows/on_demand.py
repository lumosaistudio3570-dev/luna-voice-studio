"""Model-free candidate: never copy the publisher's voice library or settings."""
from pathlib import Path
import tempfile, shutil
from build_center import BuildError, digest, read, write, files, pe_x64, canonical

SCOPE='ON_DEMAND_QA'
PAYLOAD={'bin/ffmpeg.exe','bin/ffprobe.exe','licenses/QA_NOTICE.txt'}
NOTICE='Internal QA only. FFmpeg and third-party redistribution review pending. No model or voice runtime is preinstalled. Internet required for first selected voice.\n'

def validate(root, pack):
    root=Path(root)
    if pack.get('schema')!=1 or pack.get('scope')!=SCOPE or pack.get('voices')!=[] or pack.get('engine_settings')!={} or pack.get('commercial_release_approved') is not False:
        raise BuildError('Invalid on-demand QA manifest')
    actual={p.relative_to(root).as_posix():digest(p) for p in files(root) if p.relative_to(root).as_posix()!='bundle.json'}
    if set(actual)!=PAYLOAD or actual!=pack.get('files'):raise BuildError('On-demand payload must contain only verified FFmpeg pair and QA notice')
    if not all(pe_x64(root/r) for r in ('bin/ffmpeg.exe','bin/ffprobe.exe')):raise BuildError('Invalid FFmpeg x64 pair')
    return pack

def catalog_report(root):
    # Count only explicit unique IDs in bundled metadata. Dynamic provider cards are
    # counted by the running client, not guessed from the publisher's installed store.
    resources=Path(root)/'app/voice_luna/resources'; groups={}; ids=set()
    for p in sorted(resources.glob('*catalog.json')):
        rows=read(p)
        if not isinstance(rows,list):raise BuildError('Invalid catalog: '+p.name)
        unique={r['id'] for r in rows if isinstance(r,dict) and isinstance(r.get('id'),str) and r['id']}
        groups[p.name]=len(unique);ids.update(unique)
    if not ids:raise BuildError('Missing bundled voice catalog IDs')
    return {'scope':SCOPE,'commercial_release_approved':False,'bundled_metadata_unique_ids':len(ids),'metadata_by_file':groups,'preinstalled_model_voice_ids':0,'publisher_installed_count':'NOT_SCANNED','runtime_policy':'automatic first selected voice','catalog_count_note':'Raw metadata IDs, not validated/downloadable UI count; dynamic providers may add cards.'}

def prepare_on_demand(root,log,publish,*,find_ffmpeg=None,catalog_probe=None):
    from smart_release import ensure_ffmpeg_pair
    root=Path(root);target=root/'release/on_demand_qa_bundle';target.parent.mkdir(parents=True,exist_ok=True)
    report=catalog_report(root)
    if catalog_probe is None:
        from catalog_probe import probe as catalog_probe
    report.update(catalog_probe(root))
    # Only the existing FFmpeg discovery helper is used. Never scan voice models.
    import os
    core=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'LUNA/VoiceCore'
    ff,fp=(find_ffmpeg or ensure_ffmpeg_pair)(core)
    with tempfile.TemporaryDirectory(prefix='on-demand-',dir=target.parent) as temp:
        stage=Path(temp)/'payload';(stage/'bin').mkdir(parents=True);(stage/'licenses').mkdir()
        for src,name in ((ff,'ffmpeg.exe'),(fp,'ffprobe.exe')):shutil.copyfile(src,stage/'bin'/name)
        (stage/'licenses/QA_NOTICE.txt').write_text(NOTICE,encoding='utf-8')
        pack={'schema':1,'scope':SCOPE,'commercial_release_approved':False,'voices':[],'engine_settings':{},'files':{rel:digest(stage/rel) for rel in sorted(PAYLOAD)}}
        write(stage/'bundle.json',pack);validate(stage,pack)
        same=False
        if (target/'bundle.json').is_file():
            try:same=validate(target,read(target/'bundle.json'))==pack
            except Exception:pass
        if not same:publish(stage,target,log)
    report.update(bundle_sha256=canonical(pack),payload_bytes=sum((target/r).stat().st_size for r in PAYLOAD),status='READY_FOR_ON_DEMAND_QA_BUILD')
    out=root/'RELEASE_EXE';out.mkdir(parents=True,exist_ok=True);write(out/'On_Demand_Report.json',report)
    log(f'On-demand QA: {report["bundled_metadata_unique_ids"]} unique raw catalog IDs; 0 preinstalled model voice IDs. No publisher model copied.')
    log(f'Actual visible catalog on clean source: {report["visible_voice_count"]} voices; no model/runtime downloaded.')
    return target
