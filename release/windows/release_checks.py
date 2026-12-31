"""Static QA gates for the publisher. Never authorizes distribution or executes Setup."""
from __future__ import annotations
import re, shutil, struct
from pathlib import Path

WELCOME_ASSETS=('index.html','js/ocean-welcome.js','css/ocean-welcome.css','brand/luna-ocean-icon.svg','brand/luna-ocean-wordmark.svg')
RESERVE=512*1024*1024

def require_space(directory, required, phase, log=print, *, usage=shutil.disk_usage):
    from build_center import BuildError
    free=usage(directory).free
    log(f'Disk check ({phase}): free={free:,} bytes; minimum={required:,} bytes')
    if free<required:raise BuildError(f'Insufficient free disk space for {phase}: need at least {required:,} bytes; free {free:,}. No voices removed.')

def check_welcome(source, frozen):
    from build_center import BuildError,digest,link
    assets = WELCOME_ASSETS + (('brand/luna-native-background.bmp','brand/luna-native-background.png') if (Path(source)/'app/startup_splash_win.py').is_file() else ())
    for rel in assets:
        a=Path(source)/'app/ui/assets'/rel;b=Path(frozen)/'app/ui/assets'/rel
        if not a.is_file() or not b.is_file() or link(b) or digest(a)!=digest(b):raise BuildError('Frozen welcome asset missing or changed: '+rel)

def collection_summary(report, pack):
    from build_center import BuildError,canonical
    if report.get('scope')!='LOCAL_QA_ONLY' or report.get('status')!='READY_FOR_LOCAL_QA_BUILD' or report.get('commercial_release_approved') is not False or report.get('bundle_sha256')!=canonical(pack):raise BuildError('Local collection report is stale or incomplete. Re-run Prepare.')
    ids=[v['id'] for v in pack['voices']]
    if report.get('voices')!=ids:raise BuildError('Local collection voice list differs from bundle')
    omitted=report.get('omitted_installed_voices');issues=report.get('issues')
    if not isinstance(omitted,list) or not isinstance(issues,list) or any(not isinstance(x,dict) or not isinstance(x.get('id'),str) or x['id'] in ids for x in omitted):raise BuildError('Invalid collection report')
    return {'included_count':len(ids),'omitted_installed_voices':omitted,'collector_issues':issues,'coverage':'KNOWN_OMISSIONS' if omitted or issues else 'NO_KNOWN_OMISSIONS_NOT_PROOF_OF_COMPLETENESS'}

def pe_setup(path):
    # Inno may emit an x86 loader for an x64 application.
    try:
        with Path(path).open('rb') as f:
            if f.read(2)!=b'MZ':return False
            f.seek(60);off=struct.unpack('<I',f.read(4))[0]
            if off<64 or off>Path(path).stat().st_size-24:return False
            f.seek(off);return f.read(4)==b'PE\0\0' and f.read(2) in (b'L\x01',b'd\x86')
    except (OSError,struct.error):return False

def verify_candidate(directory, expected, log=print):
    from build_center import BuildError,canonical,digest,read,link
    directory=Path(directory);meta=read(directory/'Build_Report.json')
    if meta!=expected or meta.get('commercial_release_approved') is not False:raise BuildError('Candidate metadata mismatch')
    if meta.get('scope') not in ('LOCAL_QA_ONLY','REVIEWED_QA','ON_DEMAND_QA') or meta.get('status')!=('LOCAL_QA_ONLY' if meta['scope']=='LOCAL_QA_ONLY' else 'QA_CANDIDATE_ONLY'):raise BuildError('Invalid candidate QA scope')
    identity={k:meta[k] for k in ('source_sha256','bundle_sha256','webview_sha256')}
    if any(not re.fullmatch('[0-9a-f]{64}',str(v)) for v in identity.values()) or canonical(identity)[:20]!=meta.get('build_id'):raise BuildError('Candidate identity mismatch')
    stem=f"LUNA_V{meta['version']}_P{meta['patch']:03d}_{meta['build_id']}"+('_LOCAL_ONLY' if meta['scope']=='LOCAL_QA_ONLY' else '_ON_DEMAND' if meta['scope']=='ON_DEMAND_QA' else '')+'_QA_Setup.exe'
    if not re.fullmatch(r'LUNA_[A-Za-z0-9_.-]+_QA_Setup\.exe',stem) or meta.get('setup')!=stem:raise BuildError('Invalid installer name/version')
    setup=directory/stem
    if not setup.is_file() or link(setup) or not pe_setup(setup) or setup.stat().st_size<1024 or setup.stat().st_size!=meta.get('setup_bytes'):raise BuildError('Missing, invalid or truncated installer')
    if {p.name for p in directory.iterdir() if p.suffix.lower() in ('.exe','.bin')}!={stem}:raise BuildError('Expected exactly one Setup.exe and no external slices')
    if digest(setup)!=meta['setup_sha256'] or (directory/'SHA256.txt').read_text(encoding='utf-8').strip()!=meta['setup_sha256']+'  '+stem:raise BuildError('Installer SHA256 mismatch')
    inventory=read(directory/'Source_Inventory.json')
    if canonical(inventory)!=meta['source_sha256']:raise BuildError('Source inventory mismatch')
    for rel in ('clean_machine_qa.ps1','build_process.ps1','THIRD_PARTY_LOCK.txt'):
        if not (directory/rel).is_file() or link(directory/rel):raise BuildError('Missing QA kit file: '+rel)
        if rel.endswith('.ps1') and digest(directory/rel)!=inventory.get('release/windows/'+rel):raise BuildError('QA kit script differs from source snapshot: '+rel)
    if meta['scope']=='LOCAL_QA_ONLY':
        report=directory/'Local_Collection_Report.json'
        if not report.is_file() or link(report) or digest(report)!=meta.get('collection_report_sha256') or not (directory/'DO_NOT_DISTRIBUTE.txt').is_file():raise BuildError('Local QA report or warning missing/changed')
    if meta['scope']=='ON_DEMAND_QA':
        report=directory/'On_Demand_Report.json'
        if not report.is_file() or link(report) or digest(report)!=meta.get('on_demand_report_sha256') or not (directory/'DO_NOT_DISTRIBUTE.txt').is_file() or meta.get('voices')!=[] or meta.get('model_policy')!='ON_DEMAND' or meta.get('preinstalled_model_voice_ids')!=0:raise BuildError('On-demand QA report or policy mismatch')
    if meta.get('installer_policy')=='LIGHTWEIGHT_EVERGREEN':
        sizes=directory/'Size_Report.json'
        if not sizes.is_file() or link(sizes) or digest(sizes)!=meta.get('size_report_sha256'):raise BuildError('Lightweight size report missing/changed')
        s=read(sizes)
        if s.get('setup_bytes')!=meta['setup_bytes'] or s.get('policy')!='LIGHTWEIGHT_EVERGREEN' or s.get('ai_runtime_preinstalled') is not False or s.get('fixed_webview_preinstalled') is not False:raise BuildError('Lightweight size report inconsistent')
    log(f'Installer verified (static only): {setup.name} | {meta["setup_bytes"]:,} bytes | SHA256 {meta["setup_sha256"]}')
    return setup
