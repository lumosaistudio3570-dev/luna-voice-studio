"""Automatic packaging from a separately reviewed, hash-pinned clean staging tree.
Never scans the publisher's private VoiceCore, never invents review approval.
"""
from pathlib import Path
import tempfile
from build_center import BuildError, read, write, validate_bundle, copy_verified, link, safe_rel, files


def prepare_reviewed_payload(root, target, log, publish):
    root=Path(root);target=Path(target)
    review=root/'release/windows/offline_review.json';source=root/'release/reviewed_payload'
    if not review.is_file():return None
    if not source.is_dir() or link(source):raise BuildError('Missing clean reviewed_payload folder')
    data=read(review)
    if data.get('schema')!=1 or not isinstance(data.get('files'),dict) or not data['files']:
        raise BuildError('Reviewed payload requires explicit SHA256 file inventory and voice rights review')
    if any(not isinstance(x,str) or len(x)!=64 or any(c not in '0123456789abcdef' for c in x) for x in data['files'].values()):raise BuildError('Invalid reviewed hash')
    for rel in data['files']:safe_rel(rel)
    if set(p.relative_to(source).as_posix() for p in files(source))!=set(data['files']):raise BuildError('Reviewed payload has missing or unreviewed files')
    pack={k:data[k] for k in ('schema','files','voices')};pack['engine_settings']=data.get('engine_settings',{})
    if (target/'bundle.json').is_file():
        try:
            if validate_bundle(target)==pack:return target
        except Exception:pass
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='reviewed-',dir=target.parent) as tmp:
        stage=Path(tmp)/'payload';stage.mkdir();copy_verified(source,stage,pack['files']);write(stage/'bundle.json',pack)
        validate_bundle(stage);publish(stage,target,log)
    log('Prepared approved offline bundle from reviewed staging; Windows audio QA still required.')
    return target
