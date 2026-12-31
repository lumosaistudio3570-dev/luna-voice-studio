"""Publisher-local QA collector. Does not grant redistribution rights.
Only known catalog packs and LUNA-owned standalone runtimes are collected.
No project, voice reference, cache tree, global Python or settings is copied.
"""
from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, tempfile
from pathlib import Path
from build_center import canonical, BuildError, digest, read, write, safe_rel, link, files, pe_x64, validate_bundle

PRIVATE = {'clones','secrets','token','tokens','logs','previews','installers','__pycache__','.git','checkpoints','settings.json','pyvenv.cfg','voice_quality_v1.json','credentials.json','.env','vieneu350-references','direct_url.json','pip.ini','pip.conf','.netrc','auth.json','config.ini'}
PRIVATE_EXT = {'.pfx','.pem','.key','.db','.sqlite','.sqlite3','.part','.lnk','.pyc','.pyo','.wav','.mp3','.flac','.ogg','.m4a'}
SOURCES={'en':'https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0','zh':'https://huggingface.co/xun/kokoro-v1.1-zh-onnx','vi':'https://huggingface.co/contextboxai/Kokoro-Vietnamese'}


def safe_file(base, path):
    base=Path(base);path=Path(path)
    try:
        rel=path.relative_to(base);safe_rel(rel.as_posix())
        if not path.is_file() or any(link(x) for x in [base,*[base.joinpath(*rel.parts[:i]) for i in range(1,len(rel.parts)+1)]]):return False
        return path.resolve().is_relative_to(base.resolve())
    except (OSError,ValueError,BuildError):return False


def rows(path):
    try:
        data=read(path);data=data.get('voices',[]) if isinstance(data,dict) else data
        return [x for x in data if isinstance(x,dict) and isinstance(x.get('id'),str)] if isinstance(data,list) else []
    except (OSError,ValueError):return []


def known_kokoro(root):
    # Read the shipped catalog in an isolated namespace; no app initialization.
    import runpy
    return runpy.run_path(str(root/'app/voice_luna/providers/kokoro/catalog.py'))


# Matches expansion.py ASSETS. Restrict to known official, revision-pinned files.
TURBO='pnnbao-ump/VieNeu-TTS-v3-Turbo'; NANO='pnnbao-ump/VieNeu-TTS-v3-Nano'; CODEC='OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX'
VIENEU_ASSETS={
    'nano':{NANO:('text_encoder.onnx','duration_predictor.onnx','vector_estimator.onnx','codec_decoder.onnx','config.json','constants.npz')},
    'turbo':{TURBO:tuple('onnx_update/'+n for n in ('vieneu_prefill.onnx','vieneu_decode_step.onnx','vieneu_acoustic_cached.onnx','vieneu_backbone_shared.data','vieneu_v3_heads.npz','config.json','tokenizer.json'))+('config.json','denoiser.onnx','speaker_encoder.onnx'),CODEC:('moss_audio_tokenizer_decode_full.onnx','moss_audio_tokenizer_decode_shared.data','moss_audio_tokenizer_decode_step.onnx','codec_browser_onnx_meta.json','moss_audio_tokenizer_encode.onnx','moss_audio_tokenizer_encode.data')}
}


def snapshot_file(core,repo_root,p):
    # HF cache can use symlinks to blobs. Flatten ONLY the final link, never a
    # linked directory or a path outside the same repository's blob folder.
    if safe_file(core,p):return p
    if not p.is_file() or not link(p):raise BuildError('Missing snapshot asset: '+p.name)
    rel=p.relative_to(core)
    if any(link(x) for x in [core,*[core.joinpath(*rel.parts[:i]) for i in range(1,len(rel.parts))]]):raise BuildError('Linked cache directory')
    blob=p.resolve();blobs=repo_root/'blobs'
    if blob.parent!=blobs.resolve() or not safe_file(core,blob):raise BuildError('Unsafe HF snapshot link: '+p.name)
    return blob


def vieneu_expansion(core):
    path=core/'config/settings.json';out={};voices=[];settings={};issues=[]
    if not safe_file(core,path):return out,voices,settings,issues
    try:data=read(path)
    except (OSError,ValueError):return out,voices,settings,issues
    if not isinstance(data,dict):return out,voices,settings,issues
    rr=data.get('vieneu350_rows',[]);activated=data.get('vieneu350_activated',[])
    if not isinstance(rr,list) or not isinstance(activated,list):return out,voices,settings,issues
    chosen=[]
    for mode,repos in VIENEU_ASSETS.items():
        group=[];tmp={};sizes={}
        relevant=[r for r in rr if isinstance(r,dict) and r.get('mode')==mode and r.get('id') in activated and not r.get('reference') and not str(r.get('key','')).startswith('reference:')]
        if not relevant:continue
        try:
            preset=core/'runtimes/vieneu350/python312/Lib/site-packages/vieneu/assets'/('voices_v3_'+mode+'.json')
            if not safe_file(core,preset):raise BuildError('Missing official SDK presets')
            keys=read(preset)['presets']
            for r in relevant:
                key=r.get('key');vid=r.get('id')
                if not isinstance(key,str) or len(key)>180 or key not in keys or vid!='@vieneu350|'+mode+'|'+hashlib.sha256(key.encode()).hexdigest()[:32]:raise BuildError('Unrecognized official preset')
                entry=keys[key]
                if not isinstance(entry,dict) or not entry.get('speaker_emb') or not entry.get('style' if mode=='nano' else 'codes'):raise BuildError('Incomplete SDK preset')
                revision=hashlib.sha256(json.dumps(entry,sort_keys=True).encode()).hexdigest()
                # Rebuild rows using SDK source, not arbitrary user labels/paths.
                group.append({'id':vid,'key':key,'label':key,'mode':mode,'revision':revision})
            raw=data.get('vieneu350_sizes_'+mode,{})
            for repo,names in repos.items():
                src=raw[repo];rev=src['revision'];sizes[repo]={'revision':rev,'files':{}}
                if not isinstance(rev,str) or not re.fullmatch('[0-9a-f]{40}',rev):raise BuildError('Invalid VieNeu revision')
                base=core/'cache/vieneu350/huggingface/hub'/('models--'+repo.replace('/','--'));ref=base/'refs/main'
                if not safe_file(core,ref) or ref.read_text(encoding='utf-8').strip()!=rev:raise BuildError('VieNeu cached main revision mismatch')
                tmp[ref.relative_to(core).as_posix()]=ref
                for n in names:
                    size=src['files'][n];p=base/'snapshots'/rev/n;source=snapshot_file(core,base,p)
                    if type(size) is not int or size<=0 or source.stat().st_size!=size:raise BuildError('Incomplete VieNeu asset: '+n)
                    tmp[p.relative_to(core).as_posix()]=source;sizes[repo]['files'][n]=size
        except (BuildError,OSError,ValueError,KeyError,TypeError) as e:issues.append({'group':'vieneu350:'+mode,'reason':str(e)});continue
        out.update(tmp);chosen.extend(group);settings['vieneu350_sizes_'+mode]=sizes
        for r in group:voices.append({'id':r['id'],'source':'https://huggingface.co/'+(NANO if mode=='nano' else TURBO),'license':'UNREVIEWED - LOCAL QA ONLY','redistribution_reviewed':False})
    if chosen:settings.update(vieneu350_rows=chosen,vieneu350_activated=[r['id'] for r in chosen],vieneu350_runtime_ready=True)
    return out,voices,settings,issues


def discover(root,core,log=print):
    root,core=Path(root),Path(core); assets={};voices=[];missing=[];engines=set();marks={}
    def add(rel,p=None):
        safe_rel(rel);p=Path(p) if p is not None else core/rel
        if not safe_file(core,p):raise BuildError('Missing or unsafe local asset: '+rel)
        assets[rel]=p
    def voice(vid,source):
        voices.append({'id':vid,'source':source,'license':'UNREVIEWED - LOCAL QA ONLY','redistribution_reviewed':False})
    # Only IDs shipped with the source. Do not trust arbitrary online catalog rows.
    piper=rows(root/'app/voice_luna/resources/piper_catalog.json')
    piper_groups={}
    for r in piper:
        key=str(r.get('key',''));vid=r['id'];f=r.get('files') or {}
        if not re.fullmatch(r'[A-Za-z0-9_-]+',key) or not re.fullmatch(r'@piper\|'+re.escape(key)+r'(?:\|speaker\|\d+)?',vid):continue
        if r.get('sourceKind') in ('hf_repo_folder','hf_repo_file','online_url_file') or not str(f.get('onnx','')).endswith('/'+key+'.onnx'):continue
        piper_groups.setdefault(key,[]).append(r)
    for key,group in piper_groups.items():
        model=f'models/piper/{key}/{key}.onnx';conf=model+'.json'
        if not (core/model).is_file():continue
        try:
            if not safe_file(core,core/model) or not safe_file(core,core/conf) or (core/model).stat().st_size<=102400 or not isinstance(read(core/conf),dict):raise BuildError('Model/config incomplete')
            add(model);add(conf)
        except (BuildError,OSError,ValueError) as e:missing.append({'group':'piper:'+key,'reason':str(e)});continue
        for r in group:
            if key=='vi_VN-vivos-x_low' and r.get('speaker_id') is None:
                card=str(r['files'].get('model_card') or r['files']['onnx']);safe_rel(card)
                count=int(r.get('num_speakers') or 0)
                for i in range(min(count,500)):voice(f'@piper|{key}|speaker|{i}','https://huggingface.co/rhasspy/piper-voices/blob/main/'+card)
                continue
            card=str(r['files'].get('model_card') or r['files']['onnx']);safe_rel(card)
            voice(r['id'],'https://huggingface.co/rhasspy/piper-voices/blob/main/'+card)
        card_path=f'models/piper/{key}/MODEL_CARD'
        if safe_file(core,core/card_path):add(card_path)
        engines.add('piper')
    k=known_kokoro(root)
    for pack in ('en','zh','vi'):
        m=k['pack_meta'](pack);base=f'models/kokoro_onnx/{pack}/'; markerbase='models/kokoro_onnx/markers/'
        model=base+m['modelFile']
        if not (core/model).is_file():continue
        required=[(model,m['modelExpectedBytes'],100_000_000 if pack=='vi' else 20_000_000)]
        if m['configFile']:required.append((base+m['configFile'],m['configExpectedBytes'],500))
        if pack!='vi':required.append((base+m['voicesFile'],m['voicesExpectedBytes'],5_000_000))
        def good(rel,expected,minimum):
            p=core/rel
            return safe_file(core,p) and p.stat().st_size>=minimum and (not expected or abs(p.stat().st_size-expected)<=4096)
        if not all(good(*x) for x in required):missing.append({'group':'kokoro:'+pack,'reason':'Incomplete model/config/voice data'});continue
        if pack!='vi':
            mark=markerbase+('zh.v23.ready.json' if pack=='zh' else 'en.v15.ready.json')
            try:
                if not safe_file(core,core/mark):raise ValueError('missing marker')
                v=read(core/mark);fmt=int(v.get('format',0));eng=v.get('engine')
                if not ((fmt>=6 and eng==m['markerEngine'] and v.get('pack',pack)==pack) or (pack=='zh' and fmt>=5 and eng=='kokoro-onnx-py312-v23')):raise ValueError('invalid marker')
            except (OSError,ValueError,TypeError) as e:missing.append({'group':'kokoro:'+pack,'reason':str(e)});continue
            # Recreate readiness metadata without copying publisher's absolute paths.
            marks[mark]={'format':6,'engine':m['markerEngine'],'pack':pack,'voices':k['pack_voice_keys'](pack),'verified':[],'local_qa_pending':True}
            for key in k['pack_voice_keys'](pack):voice(f'@kokoro23|{pack}|{key}',SOURCES[pack])
        else:
            any_voice=False
            for key in k['pack_voice_keys'](pack):
                mark=markerbase+f'vi.{key}.v28.ready.json';npy=base+'voicepacks/'+key+'.npy'
                if not (core/npy).exists() and not (core/mark).exists():continue
                try:
                    if not good(npy,0,100_000) or not safe_file(core,core/mark):raise ValueError('missing voice data/marker')
                    v=read(core/mark)
                    if int(v.get('format',0))<8 or v.get('engine')!='kokoro-vietnamese-onnx-v28' or v.get('voice')!=key or not v.get('verifiedWav'):raise ValueError('invalid voice marker')
                except (OSError,ValueError,TypeError) as e:missing.append({'group':'kokoro:vi:'+key,'reason':str(e)});continue
                add(npy);marks[mark]={'format':8,'engine':'kokoro-vietnamese-onnx-v28','pack':'vi','voice':key,'verifiedWav':True,'local_qa_pending':True};voice(f'@kokoro23|vi|{key}',SOURCES[pack]);any_voice=True
            if not any_voice:continue
        for rel,_,_ in required:add(rel)
        engines.add('kokoro_onnx')
    va,vv,settings,vi_issues=vieneu_expansion(core);assets.update(va);voices.extend(vv);missing.extend(vi_issues)
    if vv:engines.add('vieneu350')
    voices=list({v['id']:v for v in voices}.values())
    ids={v['id'] for v in voices}
    master=rows(core/'library/voice_library_master.json') if safe_file(core,core/'library/voice_library_master.json') else []
    omitted=[{'id':r['id'],'provider':str(r.get('provider',''))} for r in master if r.get('installed') and r['id'] not in ids and re.fullmatch(r'[@A-Za-z0-9_|.\-]+',r['id'])]
    # Describe only what is known; no guessing about the identity of uncollected models.
    for row in omitted:
        parts=row['id'].split('|');prefix=parts[0];group=parts[1] if len(parts)>1 else ''
        key={'@piper':'piper:'+group,'@kokoro23':'kokoro:'+group,'@vieneu350':'vieneu350:'+group}.get(prefix)
        matches=[str(x.get('reason','')) for x in missing if key and (str(x.get('group',''))==key or str(x.get('group','')).startswith(key+':'))]
        row['reason']='; '.join(dict.fromkeys(matches)) if matches else ('Not matched to an eligible complete known pack; inspect model and catalog metadata' if key else 'No automatic collector for this voice ID; review engine and distribution scope')
    # Other engine roots are reported even when the cached catalog is absent.
    for group in ('vieneu','vieneu350','zerotts','supertonic','voicevox'):
        if group not in engines and (core/'runtimes'/group).is_dir():missing.append({'group':group,'reason':'Engine not yet supported by automatic local QA collector'})
    return assets,voices,engines,marks,missing,omitted,settings


def runtime_files(core,engine):
    base=core/'runtimes'/engine/'python312';exe=base/'python.exe'
    if not safe_file(core,exe) or not pe_x64(exe) or (base/'pyvenv.cfg').exists():raise BuildError('No standalone x64 runtime for '+engine)
    result={}
    for p in files(base):
        rel=p.relative_to(base);lower=[x.lower() for x in rel.parts]
        if any(x in PRIVATE for x in lower) or p.suffix.lower() in PRIVATE_EXT or lower[0] in ('scripts','share','include'):continue
        # Reject absolute external search paths in Python path config; executable .pth
        # hooks are only used from the publisher's own runtime in internal QA.
        if p.suffix.lower() in ('.pth','._pth'):
            for line in p.read_text(encoding='utf-8-sig',errors='strict').splitlines():
                line=line.strip()
                if not line or line.startswith(('#','import ')):continue
                if ':' in line or line.startswith(('/', '\\')) or '..' in re.split(r'[/\\]',line):raise BuildError('Nonportable Python search path: '+str(rel))
        name=p.relative_to(core).as_posix();safe_rel(name)
        if not safe_file(core,p):raise BuildError('Unsafe runtime file: '+name)
        result[name]=p
    return result


def ffmpeg_pair(core):
    candidates=[core/'bin']
    for base in (Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Microsoft/WinGet/Packages',Path(os.environ.get('ProgramFiles','C:/Program Files'))/'WinGet/Packages'):
        if base.is_dir():
            for pkg in sorted(base.glob('Gyan.FFmpeg*')):
                candidates.extend(x.parent for x in pkg.glob('*/bin/ffmpeg.exe'))
    path=shutil.which('ffmpeg.exe')
    if path:candidates.append(Path(path).resolve().parent)
    for d in candidates:
        a,b=d/'ffmpeg.exe',d/'ffprobe.exe'
        if safe_file(d,a) and safe_file(d,b) and pe_x64(a) and pe_x64(b):return a,b
    raise BuildError('Missing standalone FFmpeg + FFprobe x64; install/repair FFmpeg via Build Center.')


def ensure_ffmpeg_pair(core):
    try:return ffmpeg_pair(core)
    except BuildError:
        from auto_prepare import run_checked
        winget=shutil.which('winget.exe')
        if not winget:raise
        # WinGet verifies the publisher manifest's installer hash. No hash bypass.
        run_checked([winget,'install','--id','Gyan.FFmpeg','--exact','--source','winget','--silent','--accept-source-agreements','--accept-package-agreements','--disable-interactivity'],1800)
        return ffmpeg_pair(core)


def probe_runtime(stage,engine):
    base=stage/'runtimes'/engine/'python312';py=base/'python.exe'
    mods={'piper':['piper'],'kokoro_onnx':['kokoro_onnx','misaki','onnxruntime','soundfile'],'vieneu350':['vieneu','onnxruntime','huggingface_hub']}[engine]
    code='import sys, pathlib, importlib, struct; root=pathlib.Path(sys.executable).parent.resolve(); assert struct.calcsize("P")==8 and sys.version_info[:2]==(3,12); assert pathlib.Path(sys.base_prefix).resolve()==root; mods='+repr(mods)+'; assert all(pathlib.Path(importlib.import_module(m).__file__).resolve().is_relative_to(root) for m in mods); print("LUNA_LOCAL_RUNTIME_OK")'
    env={k:v for k,v in os.environ.items() if k not in ('PYTHONHOME','PYTHONPATH','HF_TOKEN','HUGGING_FACE_HUB_TOKEN')};env.update(PYTHONNOUSERSITE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PIP_NO_INDEX='1')
    cp=subprocess.run([str(py),'-I','-B','-X','utf8','-c',code],cwd=base,env=env,stdin=subprocess.DEVNULL,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if cp.returncode or 'LUNA_LOCAL_RUNTIME_OK' not in cp.stdout:raise BuildError('Copied runtime not independent: '+engine+' · '+cp.stderr[-1200:])


def prepare_local_qa(root,core,log,publish,*,probe=probe_runtime,find_ffmpeg=ensure_ffmpeg_pair):
    root,core=Path(root),Path(core);target=root/'release/local_qa_bundle';report=root/'RELEASE_EXE/Local_Collection_Report.json';report.parent.mkdir(parents=True,exist_ok=True)
    assets,voices,engines,marks,missing,omitted,settings=discover(root,core,log)
    info={'scope':'LOCAL_QA_ONLY','commercial_release_approved':False,'voices':[v['id'] for v in voices],'omitted_installed_voices':omitted,'sources':[{k:v[k] for k in ('id','source','license','redistribution_reviewed')} for v in voices],'issues':missing,'status':'BLOCKED','file_count':0}
    write(report,info)
    log(f'Local QA collector: {len(voices)} known voice IDs; {len(omitted)} installed catalog IDs not included. Report: {report}')
    if len(voices)<2:raise BuildError('Local QA needs at least two known installed voices (Piper, Kokoro or VieNeu 3.5). See '+str(report))
    try:
        for engine in sorted(engines):
            log('Collecting standalone runtime: '+engine);assets.update(runtime_files(core,engine))
        ff,fp=find_ffmpeg(core);assets.update({'bin/ffmpeg.exe':ff,'bin/ffprobe.exe':fp})
        target.parent.mkdir(parents=True,exist_ok=True)
        generated={rel:(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8') for rel,data in marks.items()}
        generated['licenses/LOCAL_QA_ONLY.txt']=b'Internal technical QA only. No redistribution review or commercial approval. Do not distribute this installer.\n'
        log(f'Computing SHA256 for {len(assets)} local assets...')
        hashes={rel:digest(src) for rel,src in sorted(assets.items())}
        hashes.update({rel:hashlib.sha256(data).hexdigest() for rel,data in generated.items()})
        for v in voices:v['license_file']='licenses/LOCAL_QA_ONLY.txt'
        pack={'schema':1,'scope':'LOCAL_QA_ONLY','voices':voices,'engine_settings':settings,'files':hashes}
        info['payload_bytes']=sum(p.stat().st_size for p in assets.values())+sum(map(len,generated.values()))
        same=False
        if (target/'bundle.json').is_file():
            try:same=validate_bundle(target,allow_local_qa=True)==pack
            except Exception:pass
        if same:
            for engine in sorted(engines):probe(target,engine)
            validate_bundle(target,allow_local_qa=True)
            log('Reused identical local QA bundle.')
        else:
            if shutil.disk_usage(target.parent).free < info['payload_bytes']+64*1024*1024:raise BuildError('Not enough disk space to stage local QA payload')
            with tempfile.TemporaryDirectory(prefix='local-qa-',dir=target.parent) as tmp:
                stage=Path(tmp)/'payload';stage.mkdir()
                log('Staging local assets: '+str(info['payload_bytes'])+' bytes')
                for i,(rel,src) in enumerate(sorted(assets.items()),1):
                    if i==1 or i%100==0 or i==len(assets):log(f'Staging files: {i}/{len(assets)}')
                    dest=stage/safe_rel(rel);dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(src,dest)
                    if digest(dest)!=hashes[rel]:raise BuildError('Source changed during collection: '+rel)
                for rel,data in generated.items():
                    dest=stage/safe_rel(rel);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
                write(stage/'bundle.json',pack);validate_bundle(stage,allow_local_qa=True)
                for engine in sorted(engines):probe(stage,engine)
                validate_bundle(stage,allow_local_qa=True)
                publish(stage,target,log)
        info.update(status='READY_FOR_LOCAL_QA_BUILD',file_count=len(hashes),bundle_sha256=canonical(pack));write(report,info)
        for row in omitted:log('OMITTED INSTALLED VOICE: '+row['id']+' | '+row['provider']+' | '+row['reason'])
        for row in missing:log('COLLECTION ISSUE: '+str(row.get('group',''))+' | '+str(row.get('reason','')))
        log('LOCAL QA ONLY. Do not distribute. Other engines/voices may be omitted; see collection report.')
        return target
    except Exception as exc:
        info['error']=str(exc);write(report,info);raise
