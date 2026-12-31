"""Developer-only Windows build orchestrator. No production approval is implied."""
from __future__ import annotations
import hashlib, json, os, re, shutil, stat, struct, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]

class BuildError(RuntimeError): pass

def configure_utf8_output():
    # Explicitly configure redirected Windows pipes even under -E / -I.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')


def digest(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v): Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def canonical(v): return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def safe_rel(s):
    if not isinstance(s,str) or not s or any(c in s for c in '\\:*?"<>|{}\r\n') or any(ord(c)<32 for c in s): raise BuildError('Invalid path: '+str(s))
    parts=s.split('/')
    if any(not x or x in ('.','..') or x.endswith(('.', ' ')) or re.match(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)',x) for x in parts): raise BuildError('Unsafe path: '+s)
    return Path(*parts)

def link(p):
    s=p.lstat(); return p.is_symlink() or bool(getattr(s,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024))

def files(root):
    root=Path(root)
    if not root.is_dir() or link(root): raise BuildError('Missing or linked directory: '+str(root))
    for base,dirs,names in os.walk(root,followlinks=False):
        base=Path(base)
        for name in sorted(dirs+names):
            p=base/name
            if link(p): raise BuildError('Linked/reparse path not portable: '+str(p))
        dirs[:]=sorted(x for x in dirs if x not in ('__pycache__','.git','.pytest_cache'))
        for name in sorted(names):
            p=base/name
            if not p.is_file(): raise BuildError('Not regular file: '+str(p))
            yield p

def version(root):
    v=read(root/'config/voice_build_version.json'); s=v.get('version',''); n=v.get('patch')
    if not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}(?:\.\d{1,5})?',s) or any(int(x)>65535 for x in s.split('.')) or type(n) is not int or n<0: raise BuildError('Invalid release version metadata')
    return s,n

def source_inventory(root):
    root=Path(root); version(root); out={}
    trees=('app','config','release/assets')
    singles=('voice_main.py','luna_runtime_bootstrap.py','requirements-runtime.txt','release/windows/LUNAVoiceStudio.spec','release/windows/requirements-build-windows.txt','release/windows/build_center.py','release/windows/build_diagnostics.py','release/windows/lightweight.py','release/windows/release_checks.py','release/windows/on_demand.py','release/windows/catalog_probe.py','release/windows/upgrade_check.py','release/windows/clean_machine_qa.ps1','release/windows/build_process.ps1')
    for name in singles:
        p=root/name
        if not p.is_file() or link(p): raise BuildError('Missing source '+name)
        out[name]=digest(p)
    for tree in trees:
        for p in files(root/tree):
            rel=p.relative_to(root).as_posix(); safe_rel(rel)
            if p.suffix.lower() in ('.pyc','.pyo') or p.name.startswith('test_'): continue
            # Source roots are intentional. Reject unexpected secret/local data instead of copying.
            if p.name.lower() in ('settings.json','.env','credentials.json','secrets.json') or p.suffix.lower() in ('.db','.sqlite','.sqlite3','.pem','.pfx','.key'): raise BuildError('Unexpected private source file: '+rel)
            out[rel]=digest(p)
    return dict(sorted(out.items()))

def validate_bundle(root, *, allow_local_qa=False):
    root=Path(root); manifest=read(root/'bundle.json')
    if manifest.get('scope')=='ON_DEMAND_QA':
        from on_demand import validate
        return validate(root,manifest)
    rows=manifest.get('files'); voices=manifest.get('voices')
    if manifest.get('schema')!=1 or not isinstance(rows,dict) or not rows or not isinstance(voices,list) or not voices: raise BuildError('Bundle manifest must declare files and voices')
    scope=manifest.get('scope','REVIEWED_QA')
    if scope not in ('REVIEWED_QA','LOCAL_QA_ONLY') or (scope=='LOCAL_QA_ONLY' and not allow_local_qa):raise BuildError('Local-only QA payload is not approved for redistribution')
    approved=scope!='LOCAL_QA_ONLY'
    if not all(isinstance(v,dict) and isinstance(v.get('id'),str) and v['id'].strip() and isinstance(v.get('license'),str) and v['license'].strip() and v.get('redistribution_reviewed') is approved and isinstance(v.get('source'),str) and v['source'].startswith('https://') for v in voices): raise BuildError('Each voice needs ID, source, license and explicit redistribution review (or local QA only)')
    if len({v['id'] for v in voices})!=len(voices): raise BuildError('Duplicate voice ID')
    actual={}; lower=set()
    for p in files(root):
        rel=p.relative_to(root).as_posix(); safe_rel(rel)
        if rel=='bundle.json': continue
        parts=rel.split('/'); low=rel.lower()
        if parts[0] not in ('models','runtimes','licenses','bin','cache') or (parts[0]=='cache' and not rel.startswith(('cache/vieneu/huggingface/hub/','cache/vieneu350/huggingface/hub/'))): raise BuildError('Unexpected payload: '+rel)
        if any(x.lower() in ('clones','secrets','token','tokens','logs','previews','installers','__pycache__','.git','checkpoints','settings.json','pyvenv.cfg','voice_quality_v1.json','credentials.json','.env') for x in parts) or p.suffix.lower() in ('.pfx','.pem','.key','.db','.sqlite','.sqlite3','.part','.lnk'): raise BuildError('Private or non-portable payload: '+rel)
        if low in lower: raise BuildError('Case collision: '+rel)
        lower.add(low); actual[rel]=digest(p)
    if any(x.startswith('models/vieneu350-references/') for x in actual):raise BuildError('Private reference audio not allowed')
    if rows!=actual: raise BuildError('Bundle file list/hash mismatch (missing, added or changed file)')
    if not any(x.startswith('models/') or (scope=='LOCAL_QA_ONLY' and x.startswith('cache/vieneu350/huggingface/hub/') and '/snapshots/' in x) for x in actual):raise BuildError('Bundle missing models/')
    for prefix in ('runtimes/','licenses/'):
        if not any(x.startswith(prefix) for x in actual): raise BuildError('Bundle missing '+prefix)
    if not all('bin/'+x in actual for x in ('ffmpeg.exe','ffprobe.exe')): raise BuildError('Bundle missing FFmpeg/FFprobe')
    for v in voices:
        evidence=v.get('license_file'); safe_rel(evidence)
        if not evidence.startswith('licenses/') or evidence not in actual: raise BuildError('Missing license evidence: '+v['id'])
    settings=manifest.get('engine_settings',{})
    allowed={'vieneu_activated_voices','vieneu_asset_sizes_009','vieneu350_rows','vieneu350_activated','vieneu350_sizes_nano','vieneu350_sizes_turbo','vieneu350_runtime_ready'}
    if not isinstance(settings,dict) or set(settings)-allowed:raise BuildError('Unsupported engine settings')
    if any(not isinstance(row,dict) or row.get('reference') or str(row.get('key','')).startswith('reference:') for row in settings.get('vieneu350_rows',[])):raise BuildError('Private reference voice not allowed')
    return manifest

def copy_verified(src,dst,inventory):
    for rel,sha in inventory.items():
        p=Path(src)/safe_rel(rel); q=Path(dst)/safe_rel(rel)
        if link(p): raise BuildError('Linked source: '+rel)
        q.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(p,q)
        if digest(q)!=sha: raise BuildError('File changed during snapshot: '+rel)

def pe_x64(p):
    try:
        with Path(p).open('rb') as f:
            if f.read(2)!=b'MZ':return False
            f.seek(60); off=struct.unpack('<I',f.read(4))[0]; f.seek(off)
            return f.read(4)==b'PE\0\0' and f.read(2)==b'd\x86'
    except (OSError,struct.error):return False

def check_payload_executables(root,pack):
    """Reject missing/wrong-architecture executable files before compiling a candidate.
    This is only a static format check; it does not prove DLLs or models work.
    """
    root=Path(root)
    for rel in ('bin/ffmpeg.exe','bin/ffprobe.exe'):
        if not pe_x64(root/rel):raise BuildError('Missing or non-x64 offline executable: '+rel)
    if pack.get('scope')=='ON_DEMAND_QA':return
    executables=[rel for rel in pack['files'] if rel.startswith('runtimes/') and Path(rel).name.lower() in ('python.exe','run.exe','voicevox_engine.exe','engine.exe')]
    if not executables:raise BuildError('No offline engine executable in reviewed payload')
    for rel in executables:
        if not pe_x64(root/rel):raise BuildError('Non-x64 or invalid engine executable: '+rel)

def installer_text(client,payload,out,stem,meta,bootstrap=None):
    def quote(p):
        # Inno uses { for constants even in quoted paths; reject ambiguous paths.
        s=str(Path(p).resolve())
        if any(c in s for c in '"{}\r\n'):raise BuildError('Unsupported build directory characters')
        return s
    title='LUNA Voice Studio (INTERNAL QA - DO NOT DISTRIBUTE)' if meta.get('scope')=='LOCAL_QA_ONLY' else ('LUNA Voice Studio (ON-DEMAND QA - DO NOT DISTRIBUTE)' if meta.get('scope')=='ON_DEMAND_QA' else 'LUNA Voice Studio (QA Candidate)')
    ver=meta['version']; num='.'.join((ver.split('.')+['0']*4)[:4]); bid=meta['build_id']
    extra_file='';extra_code='';compression='lzma2/fast'
    if bootstrap is not None:
        from lightweight import INNO_CODE
        extra_file=f'Source: "{quote(bootstrap)}"; DestDir: "{{tmp}}"; Flags: dontcopy\n';extra_code=INNO_CODE;compression='lzma2/normal'
    return f'''[Setup]
AppId=LUNA.VoiceStudio.V3.Candidate.{bid}
AppName={title}
AppVersion={ver}
VersionInfoVersion={num}
AppPublisher=LUNA
DefaultDirName={{localappdata}}\\Programs\\LUNA Voice Studio QA\\{bid}
UsePreviousAppDir=no
DefaultGroupName=LUNA Voice Studio QA {bid}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=10.0
OutputDir={quote(out)}
OutputBaseFilename={stem}
SetupIconFile={quote(client/'_internal'/'luna_voice_v3.ico')}
UninstallDisplayIcon={{app}}\\LUNA Voice Studio.exe
Compression={compression}
SolidCompression=yes
DiskSpanning=no
WizardStyle=modern
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
{extra_file}Source: "{quote(client)}\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{quote(payload)}\\*"; DestDir: "{{localappdata}}\\LUNA\\VoiceCoreReleases\\{bid}"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall
[Icons]
Name: "{{group}}\\LUNA Voice Studio QA"; Filename: "{{app}}\\LUNA Voice Studio.exe"
Name: "{{autodesktop}}\\LUNA Voice Studio QA"; Filename: "{{app}}\\LUNA Voice Studio.exe"; Tasks: desktopicon
[Run]
Filename: "{{app}}\\LUNA Voice Studio.exe"; Description: "Open LUNA Voice Studio"; Flags: nowait postinstall skipifsilent
{extra_code}'''

def run(args,cwd,log,env=None):
    log('> '+str(args[0])+' '+ ' '.join(map(str,args[1:])))
    with subprocess.Popen([str(x) for x in args],cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as p:
        for line in p.stdout:log(line.rstrip())
        rc=p.wait()
        if rc:raise BuildError(f'Build command failed (exit={rc}): '+str(args[0])+' '+ ' '.join(map(str,args[1:])))

def _build(root,bundle,webview,iscc,output,log=print, state=None):
    if state is None:state={}
    def phase(name):
        state['phase']=name;log('LUNA_BUILD_PHASE ' + name)
    phase('VERIFY_INPUT')
    root,bundle,webview,iscc,output=map(lambda x:Path(x).resolve(),(root,bundle,webview,iscc,output))
    if os.name!='nt' or struct.calcsize('P')!=8 or os.environ.get('PROCESSOR_ARCHITECTURE','').upper()!='AMD64':raise BuildError('Build requires native Windows x64 Python')
    if not iscc.is_file() or iscc.name.lower()!='iscc.exe':raise BuildError('Missing Inno Setup ISCC.exe')
    from lightweight import check_bootstrapper, size_report
    light=webview.is_file()
    if light:check_bootstrapper(webview)
    elif not pe_x64(webview/'msedgewebview2.exe'):raise BuildError('Missing x64 Fixed WebView2 runtime')
    if any(output==p or output.is_relative_to(p) for p in (bundle,webview,root/'app',root/'config',root/'release/assets')):raise BuildError('Output must be outside source/payload trees')
    from upgrade_check import verify_upgrade
    verify_upgrade(root,log)
    log('Checking source and selected QA deployment payload...'); inv=source_inventory(root); pack=validate_bundle(bundle,allow_local_qa=bundle.name=='local_qa_bundle' and bundle.parent==root/'release'); check_payload_executables(bundle,pack); v,patch=version(root)
    if patch>=33 and (not light or pack.get('scope')!='ON_DEMAND_QA'):raise BuildError('Current build requires lightweight on-demand input; old payloads are not accepted')
    if light and pack.get('scope')!='ON_DEMAND_QA':raise BuildError('Evergreen bootstrapper only supported for on-demand builds')
    webinv={webview.name:digest(webview)} if light else {p.relative_to(webview).as_posix():digest(p) for p in files(webview)}
    identity={'source_sha256':canonical(inv),'bundle_sha256':canonical(pack),'webview_sha256':canonical(webinv)}
    bid=canonical(identity)[:20]; meta={'version':v,'patch':patch,'build_id':bid,**identity,'voices':[x['id'] for x in pack['voices']], 'commercial_release_approved':False,'scope':pack.get('scope','REVIEWED_QA')}
    from release_checks import require_space, check_welcome, collection_summary, verify_candidate, RESERVE
    if light:meta['webview_policy']='EVERGREEN_IF_MISSING';meta['installer_policy']='LIGHTWEIGHT_EVERGREEN'
    collection=None; collection_bytes=None; demand_report=None
    if meta['scope']=='ON_DEMAND_QA':
        from on_demand import catalog_report
        demand_report=read(root/'RELEASE_EXE/On_Demand_Report.json')
        if demand_report.get('bundle_sha256')!=canonical(pack) or any(demand_report.get(k)!=val for k,val in catalog_report(root).items()):raise BuildError('On-demand report stale; prepare again')
        
        ids=demand_report.get('visible_ids',[])
        if not isinstance(ids,list) or not ids or any(not isinstance(x,str) or not x for x in ids) or len(set(ids))!=len(ids) or demand_report.get('visible_voice_count')!=len(ids) or demand_report.get('model_files')!=0 or demand_report.get('runtime_files')!=0:raise BuildError('Clean catalog report missing or invalid; prepare again')
        meta['model_policy']='ON_DEMAND';meta['preinstalled_model_voice_ids']=0;meta['visible_voice_count']=len(ids)
        if any(Path(rel).suffix.lower() in ('.onnx','.pt','.pth','.safetensors','.gguf','.ckpt','.tflite') for rel in inv):raise BuildError('Unexpected model bytes in source; on-demand installer must not ship models')
    if meta['scope']=='LOCAL_QA_ONLY':
        collection_bytes=(root/'RELEASE_EXE/Local_Collection_Report.json').read_bytes()
        collection=collection_summary(json.loads(collection_bytes.decode('utf-8-sig')),pack)
    output.mkdir(parents=True,exist_ok=True)
    payload_bytes=sum((bundle/safe_rel(rel)).stat().st_size for rel in pack['files'])
    web_bytes=webview.stat().st_size if light else sum((webview/safe_rel(rel)).stat().st_size for rel in webinv)
    source_bytes=sum((root/safe_rel(rel)).stat().st_size for rel in inv)
    log(f'Build input: {len(pack["voices"])} preinstalled voice IDs; payload={payload_bytes:,} bytes; WebView2={web_bytes:,} bytes')
    require_space(output,payload_bytes+web_bytes+source_bytes+RESERVE,'snapshot',log)
    final=output/f'V{v}_P{patch:03d}_{bid}_{time.strftime("%Y%m%d-%H%M%S")}'
    if final.exists():raise BuildError('Build output already exists')
    phase('COMPILER_PROBE')
    from build_diagnostics import compiler_probe
    compiler_probe(iscc,output,run,log,bootstrap=webview if light else None)
    stage=Path(tempfile.mkdtemp(prefix='b-',dir=output)); state['stage']=stage; log('Build ID: '+bid)
    try:
        phase('SNAPSHOT')
        snap=stage/'source'; copy_verified(root,snap,inv)
        if source_inventory(root)!=inv:raise BuildError('Source changed during build snapshot')
        seed=stage/'seed'; copy_verified(bundle,seed,pack['files']); write(seed/'bundle.json',pack)
        if validate_bundle(seed,allow_local_qa=pack.get('scope')=='LOCAL_QA_ONLY')!=pack:raise BuildError('Payload changed')
        web=stage/'webview'; copy_verified(webview.parent if light else webview,web,webinv)
        bootstrap=check_bootstrapper(web/webview.name) if light else None
        write(snap/'config/offline_release.json',meta)
        from lightweight import voice_manifest
        contract=voice_manifest(snap,v,light=light);write(snap/'config/voice_release_manifest.json',contract)
        # Dynamic Windows version resource (no legacy Story Studio 0.25 metadata).
        n=tuple(map(int,(v.split('.')+['0']*4)[:4])); (snap/'release/windows/voice_version_generated.txt').write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={n},prodvers={n},mask=0x3f,flags=0,OS=0x40004,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[StringStruct('CompanyName','LUNA'),StringStruct('FileDescription','LUNA Voice Studio'),StringStruct('FileVersion','{v}'),StringStruct('ProductVersion','{v}'),StringStruct('ProductName','LUNA Voice Studio')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])",encoding='utf-8')
        phase('PYTHON_VENV')
        venv=stage/'venv'; run([sys.executable,'-m','venv',venv],snap,log); py=venv/'Scripts/python.exe'
        env=os.environ.copy(); env.pop('PYTHONPATH',None); env.pop('PYTHONHOME',None); env['PYTHONNOUSERSITE']='1'; env['PYTHONUNBUFFERED']='1'; env['PYTHONUTF8']='1'; env['PYTHONIOENCODING']='utf-8:backslashreplace'; env['LUNA_WEBVIEW2_FIXED_RUNTIME']=str(web); env['LUNA_VOICE_CORE_ROOT']=str(stage/'isolated_build_core'); env.pop('LUNA_OFFLINE_RELEASE',None); env.pop('LUNA_OFFLINE_VOICE_IDS',None)
        env.pop('LUNA_LIGHTWEIGHT_BUILD',None)
        if light:env['LUNA_LIGHTWEIGHT_BUILD']='1';env.pop('LUNA_WEBVIEW2_FIXED_RUNTIME',None)
        phase('DEPENDENCIES')
        run([py,'-m','pip','install','--disable-pip-version-check','--retries','5','--timeout','60','-r',snap/'requirements-runtime.txt','-r',snap/'release/windows/requirements-build-windows.txt'],snap,log,env)
        run([py,'-m','pip','check'],snap,log,env)
        lock=subprocess.check_output([str(py),'-m','pip','freeze'],cwd=snap,env=env,text=True,encoding='utf-8',errors='replace')
        run([py,'-m','compileall','-q',snap/'app',snap/'voice_main.py'],snap,log,env)
        phase('PYINSTALLER')
        run([py,'-m','PyInstaller','--noconfirm','--clean','--distpath',stage/'dist','--workpath',stage/'work',snap/'release/windows/LUNAVoiceStudio.spec'],snap,log,env)
        phase('VERIFY_FROZEN')
        client=stage/'dist/LUNA Voice Studio'; exe=client/'LUNA Voice Studio.exe'
        if not pe_x64(exe) or (not light and not pe_x64(client/'_internal/runtime/webview2/msedgewebview2.exe')):raise BuildError('Frozen EXE or WebView2 missing/not x64')
        if read(client/'_internal/config/offline_release.json')!=meta or read(client/'_internal/config/voice_release_manifest.json')!=contract:raise BuildError('Frozen metadata mismatch')
        for rel in contract['required_program_files']:
            if not (client/'_internal'/safe_rel(rel)).is_file():raise BuildError('Frozen release contract file missing: '+rel)
        for p in (snap/'app/voice_luna/providers').rglob('*worker.py'):
            if not (client/'_internal'/p.relative_to(snap)).is_file():raise BuildError('Worker missing: '+p.name)
        check_welcome(snap,client/'_internal')
        log('Frozen Ocean Blue welcome assets verified.')
        client_bytes=sum(p.stat().st_size for p in files(client))
        sizes=size_report(client,seed,bootstrap) if light else None
        if sizes:log(f'LIGHTWEIGHT: client={client_bytes:,}; audio seed={sizes["seed_bytes"]:,}; WebView bootstrapper={sizes["webview_bootstrapper_bytes"]:,} bytes; no fixed runtime or AI model.')
        require_space(output,RESERVE,'installer working space',log)
        log(f'Uncompressed installer input: {client_bytes+payload_bytes:,} bytes; actual compressed size depends on ISCC.')
        dest=stage/'result'; dest.mkdir(); stem=f'LUNA_V{v}_P{patch:03d}_{bid}'+('_LOCAL_ONLY' if meta['scope']=='LOCAL_QA_ONLY' else '_ON_DEMAND' if meta['scope']=='ON_DEMAND_QA' else '')+'_QA_Setup'; iss=stage/'setup.iss'
        iss.write_text(installer_text(client,seed,dest,stem,meta,bootstrap),encoding='utf-8-sig')
        phase('INNO_SETUP')
        try:run([iscc,iss],snap,log)
        except BuildError as exc:
            raise BuildError(str(exc)+'; see ISCC output above (disk space / single EXE size limit / compiler error). No models were removed or split.') from exc
        setup=dest/(stem+'.exe')
        if not setup.is_file() or setup.stat().st_size<1024 or list(dest.glob('*.bin')):raise BuildError('Single-file installer not produced; check compiler size limits')
        meta.update({'status':'LOCAL_QA_ONLY' if meta['scope']=='LOCAL_QA_ONLY' else 'QA_CANDIDATE_ONLY','setup':setup.name,'setup_sha256':digest(setup),'setup_bytes':setup.stat().st_size,'required_qa':['Windows 10 x64 clean CPU offline','Windows 11 x64 clean CPU offline','all declared voices real WAV','listening and mixed voices','upgrade/uninstall','signature and rights']})
        if sizes is not None:
            sizes['setup_bytes']=setup.stat().st_size;write(dest/'Size_Report.json',sizes);meta['size_report_sha256']=digest(dest/'Size_Report.json')
            meta['setup_target_200MiB_met']=setup.stat().st_size<=200*1024*1024
            log(f'Setup size: {setup.stat().st_size/1024**2:.1f} MiB; 200 MiB target met: {meta["setup_target_200MiB_met"]}')
        if demand_report is not None:
            meta['required_qa']=['clean Windows 10/11 x64 catalog launch (Internet if WebView2 missing)','online selected voice runtime/model download','disconnect network and generate fresh WAV','repeat for each supported engine and mixed voices','rights and signing']
            write(dest/'On_Demand_Report.json',demand_report);meta['on_demand_report_sha256']=digest(dest/'On_Demand_Report.json')
            (dest/'DO_NOT_DISTRIBUTE.txt').write_text('On-demand internal QA only. No commercial approval.\n',encoding='utf-8')
        if collection is not None:
            meta.update(coverage=collection,collection_report_sha256=hashlib.sha256(collection_bytes).hexdigest())
        (dest/'THIRD_PARTY_LOCK.txt').write_text(lock,encoding='utf-8'); write(dest/'Build_Report.json',meta); (dest/'SHA256.txt').write_text(meta['setup_sha256']+'  '+setup.name+'\n',encoding='utf-8'); write(dest/'Source_Inventory.json',inv)
        # Developer QA kit travels with the exact candidate, never installed on customer PCs.
        for name in ('clean_machine_qa.ps1','build_process.ps1'):
            shutil.copyfile(snap/'release/windows'/name,dest/name)
        if meta['scope']=='LOCAL_QA_ONLY':
            (dest/'DO_NOT_DISTRIBUTE.txt').write_text('Internal QA only. Redistribution rights not reviewed. Not a commercial release.\n',encoding='utf-8')
            (dest/'Local_Collection_Report.json').write_bytes(collection_bytes)
        phase('VERIFY_SETUP')
        verify_candidate(dest,meta,log)
        phase('PUBLISH_SETUP')
        dest.rename(final); log('LUNA_SETUP_PATH '+str(final/setup.name)); log('QA CANDIDATE ONLY: '+str(final)); return final
    except Exception:
        # Wrapper copies small diagnostics before removing the failed workspace.
        raise

def build(root,bundle,webview,iscc,output,log=print):
    from collections import deque
    from build_diagnostics import save_failure
    messages=deque(maxlen=4000); state={}
    def record(line):
        messages.append(str(line));log(line)
    try:
        return _build(root,bundle,webview,iscc,output,record,state)
    except Exception as exc:
        try:
            folder=save_failure(Path(output).parent.parent if Path(output).parent.name=='LIGHTWEIGHT' else output,state.get('stage'),state.get('phase','INITIALIZE'),exc,messages)
            log('LUNA_BUILD_DIAGNOSTICS '+str(folder))
        except Exception as diagnostic_error:
            log('Cannot save build diagnostics: '+str(diagnostic_error))
        raise
    finally:
        if state.get('stage') is not None:shutil.rmtree(state['stage'],ignore_errors=True)

if __name__=='__main__':
    configure_utf8_output()
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--bundle',required=True);p.add_argument('--webview',required=True);p.add_argument('--iscc',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    try:build(ROOT,a.bundle,a.webview,a.iscc,a.output)
    except Exception as e:print('BUILD BLOCKED:',e,file=sys.stderr);raise SystemExit(1)
