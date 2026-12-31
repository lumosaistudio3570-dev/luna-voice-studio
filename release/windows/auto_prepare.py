"""Publisher-only preparation. Never infer rights or copy the whole VoiceCore."""
from __future__ import annotations
import json, os, re, shutil, subprocess, sys, tempfile, uuid, urllib.request, urllib.parse
from pathlib import Path
from build_center import BuildError, ROOT, digest, read, write, validate_bundle, safe_rel, link, pe_x64, version

WEBVIEW_API='https://developer.microsoft.com/microsoft-edge/api/webview2'
WEBVIEW_HOST='msedge.sf.dl.delivery.mp.microsoft.com'

def command(args, timeout=1200):
    return subprocess.run([str(x) for x in args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

def run_checked(args, timeout=1200):
    r=command(args,timeout)
    if r.returncode:raise BuildError(f'{Path(args[0]).name}: {r.returncode} · {r.stdout[-2500:]}')
    return r.stdout

def _powershell():
    p=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not p.is_file():raise BuildError('Không tìm thấy Windows PowerShell.')
    return p

def signed_microsoft(path):
    # No unsigned cabinet or exe accepted. Use argument through environment to avoid interpolation.
    env=dict(os.environ,LUNA_SIGN_FILE=str(path.resolve()))
    script="$s=Get-AuthenticodeSignature -LiteralPath $env:LUNA_SIGN_FILE; if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch '(^|,\\s*)O=Microsoft Corporation(,|$)'){exit 2}"
    r=subprocess.run([str(_powershell()),'-NoProfile','-NonInteractive','-Command',script],env=env,capture_output=True,timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if r.returncode:raise BuildError('Chữ ký Microsoft không hợp lệ: '+path.name)

def webview_url(catalog):
    candidates=[]
    for row in catalog:
        v=row.get('version','')
        if not re.fullmatch(r'\d+\.\d+\.\d+\.\d+',v):continue
        for item in row.get('builds',[]):
            if item.get('architecture')!='x64':continue
            u=item.get('url','');p=urllib.parse.urlsplit(u)
            if p.scheme=='https' and p.netloc==WEBVIEW_HOST and p.path.endswith(f'/Microsoft.WebView2.FixedVersionRuntime.{v}.x64.cab'):
                candidates.append((tuple(map(int,v.split('.'))),v,u))
    if not candidates:raise BuildError('Microsoft không trả về gói WebView2 Fixed x64 hợp lệ.')
    _,v,u=max(candidates);return v,u

def fetch(url,dest,log,expected_sha=None,allowed_host=None):
    """Atomic download. Resume only for hash-pinned data; otherwise restart."""
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    if expected_sha and not re.fullmatch('[a-f0-9]{64}',expected_sha):raise BuildError('SHA256 không hợp lệ')
    def url_ok(u):
        p=urllib.parse.urlsplit(u)
        return p.scheme=='https' and bool(p.hostname) and not p.username and not p.password and (allowed_host is None or p.netloc==allowed_host)
    if not url_ok(url):raise BuildError('Nguồn tải không hợp lệ: '+url)
    if dest.is_file() and expected_sha and digest(dest)==expected_sha:return dest
    part=dest.with_suffix(dest.suffix+'.part')
    if not expected_sha:part.unlink(missing_ok=True)
    for attempt in range(3):
        try:
            off=part.stat().st_size if part.is_file() else 0
            if off and expected_sha and digest(part)==expected_sha:part.replace(dest);return dest
            hdr={'User-Agent':'LUNA-Build-Center/3'}
            if off:hdr['Range']=f'bytes={off}-'
            with urllib.request.urlopen(urllib.request.Request(url,headers=hdr),timeout=90) as r:
                if not url_ok(r.geturl()):raise BuildError('Redirect không được phép')
                if off and getattr(r,'status',200)!=206:off=0
                if off and not str(r.headers.get('Content-Range','')).startswith(f'bytes {off}-'):
                    part.unlink(missing_ok=True);raise BuildError('Sai vị trí tiếp tục tải')
                size=int(r.headers.get('Content-Length') or 0);done=0;last=-1
                with part.open('ab' if off else 'wb') as f:
                    while True:
                        block=r.read(1024*1024)
                        if not block:break
                        f.write(block);done+=len(block)
                        pct=int(100*done/size) if size else 0
                        if pct//10!=last:log(f'{dest.name} · {pct}%');last=pct//10
                if size and done!=size:raise BuildError('Tải chưa đủ')
            if expected_sha and digest(part)!=expected_sha:
                part.unlink(missing_ok=True);raise BuildError('Sai SHA256: '+dest.name)
            if not part.stat().st_size:raise BuildError('Tệp tải rỗng')
            part.replace(dest);return dest
        except Exception:
            if not expected_sha:part.unlink(missing_ok=True)
            if attempt==2:raise
    raise BuildError('Tải thất bại')

def find_iscc():
    candidates=[]
    for env in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
        base=os.environ.get(env)
        if not base:continue
        for parent in (Path(base),Path(base)/'Programs'):
            for name in ('Inno Setup 7','Inno Setup 6'):candidates.append(parent/name/'ISCC.exe')
    if os.name=='nt':
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for flag in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
                for key in (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1',r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1'):
                    try:
                        with winreg.OpenKey(hive,key,0,winreg.KEY_READ|flag) as k:candidates.append(Path(winreg.QueryValueEx(k,'InstallLocation')[0])/'ISCC.exe')
                    except OSError:pass
    return next((p for p in candidates if p.is_file()),None)

def ensure_iscc(log):
    p=find_iscc()
    if p:return p
    winget=shutil.which('winget.exe')
    if not winget:raise BuildError('Windows thiếu WinGet/App Installer. Không thể tự cài Inno Setup an toàn.')
    log('Tự cài Inno Setup 6 qua nguồn WinGet chính thức (Windows có thể yêu cầu UAC).')
    log(run_checked([winget,'install','--id','JRSoftware.InnoSetup','--exact','--source','winget','--silent','--accept-source-agreements','--accept-package-agreements','--disable-interactivity'],1800))
    p=find_iscc()
    if not p:raise BuildError('WinGet hoàn tất nhưng không tìm thấy ISCC.exe.')
    return p

def webview_ready(p):
    p=Path(p)
    return pe_x64(p/'msedgewebview2.exe') and (p/'msedge.dll').is_file() and (p/'EBWebView/x64/EmbeddedBrowserWebView.dll').is_file()

def publish_directory(stage,target,log):
    """Publish complete staging tree, retaining old data if replacing it."""
    backup=None
    if target.exists():
        if link(target) or not target.is_dir():raise BuildError('Thư mục đích không an toàn: '+str(target))
        if any(target.iterdir()):
            backup=target.with_name(target.name+'.backup-'+uuid.uuid4().hex[:10]);target.rename(backup)
        else:target.rmdir()
    try:stage.rename(target)
    except Exception:
        if backup is not None and not target.exists():backup.rename(target)
        raise
    if backup is not None:log('Giữ bản cũ tại '+str(backup))


def ensure_webview(root,cache,log):
    target=root/'runtime/webview2'
    if webview_ready(target):
        try:
            signed_microsoft(target/'msedgewebview2.exe');signed_microsoft(target/'msedge.dll');signed_microsoft(target/'EBWebView/x64/EmbeddedBrowserWebView.dll');return target
        except Exception as exc:log('WebView2 hiện có chưa hợp lệ, chuẩn bị bản thay thế: '+str(exc))
    if target.exists() and (link(target) or not target.is_dir()):raise BuildError('WebView2 target không an toàn.')
    with urllib.request.urlopen(WEBVIEW_API,timeout=45) as r:catalog=json.load(r)
    v,url=webview_url(catalog);cab=cache/f'webview2-{v}-x64.cab'
    if not cab.is_file():fetch(url,cab,log,allowed_host=WEBVIEW_HOST)
    try:signed_microsoft(cab)
    except Exception:cab.unlink(missing_ok=True);raise
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='webview-',dir=target.parent) as tmp:
        tmp=Path(tmp);expand=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/expand.exe'
        log('Giải nén WebView2 Fixed '+v)
        run_checked([expand,'-F:*',cab,tmp],600)
        candidates=[p.parent for p in tmp.rglob('msedgewebview2.exe') if webview_ready(p.parent)]
        if len(candidates)!=1:raise BuildError('Gói WebView2 thiếu runtime x64 hoặc cấu trúc không rõ ràng')
        p=candidates[0];signed_microsoft(p/'msedgewebview2.exe');signed_microsoft(p/'msedge.dll');signed_microsoft(p/'EBWebView/x64/EmbeddedBrowserWebView.dll')
        publish_directory(p,target,log)
    return target

def prepare_bundle(root,cache,log,*,allow_local_qa=False):
    """Reuse valid reviewed bundle or construct from explicit hash-pinned allowlist.
    Never treat locally installed voice metadata as redistribution approval.
    """
    target=root/'release/offline_bundle'
    spec=root/'release/windows/offline_sources.json'
    data=read(spec) if spec.is_file() else None
    if (target/'bundle.json').is_file():
        try:current=validate_bundle(target)
        except Exception:
            if data is None and not (root/'release/windows/offline_review.json').is_file():raise
            log('Gói cũ hỏng; xây lại theo danh mục đã duyệt.')
        else:
            if data is None and not (root/'release/windows/offline_review.json').is_file():return target
            if data is None:
                from reviewed_bundle import prepare_reviewed_payload
                return prepare_reviewed_payload(root,target,log,publish_directory)
            expected={k:v.get('sha256') for k,v in data.get('assets',{}).items()}
            if current['files']==expected and current['voices']==data.get('voices') and current.get('engine_settings',{})==data.get('engine_settings',{}):return target
            log('Danh mục phát hành thay đổi; chuẩn bị gói mới.')
    if data is None:
        from reviewed_bundle import prepare_reviewed_payload
        prepared=prepare_reviewed_payload(root,target,log,publish_directory)
        if prepared is not None:return prepared
        if allow_local_qa:
            from smart_release import prepare_local_qa
            core=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'LUNA/VoiceCore'
            return prepare_local_qa(root,core,log,publish_directory)
        raise BuildError('Chưa có danh mục model/runtime được duyệt phân phối: release/windows/offline_sources.json hoặc offline_review.json + release/reviewed_payload. Không tự sao chép kho cá nhân.')
    entries=data.get('assets');voices=data.get('voices')
    if not isinstance(entries,dict) or not entries or not isinstance(voices,list) or not voices or not all(isinstance(v,dict) and v.get('redistribution_reviewed') is True for v in voices):raise BuildError('Danh mục offline chưa được duyệt đầy đủ.')
    if target.exists() and (link(target) or not target.is_dir()):raise BuildError('Thư mục offline không an toàn.')
    core=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'LUNA/VoiceCore'
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='bundle-',dir=target.parent) as tmp:
        stage=Path(tmp)/'payload';stage.mkdir();hashes={}
        for rel,asset in entries.items():
            path=safe_rel(rel);sha=asset.get('sha256','')
            if not re.fullmatch('[a-f0-9]{64}',sha):raise BuildError('Thiếu SHA256 đã duyệt: '+rel)
            if path.parts[0] not in ('models','runtimes','licenses','bin','cache'):raise BuildError('Đường dẫn payload không được phép')
            # Reject private files before copying or downloading.
            if any(x.lower() in ('clones','secrets','token','tokens','logs','previews','installers','__pycache__','.git','checkpoints','settings.json','pyvenv.cfg','voice_quality_v1.json','credentials.json','.env','vieneu350-references') for x in path.parts) or path.suffix.lower() in ('.pfx','.pem','.key','.db','.sqlite','.sqlite3','.part','.lnk'):raise BuildError('Tệp riêng tư hoặc không portable: '+rel)
            dst=stage/path;dst.parent.mkdir(parents=True,exist_ok=True)
            local=core/path;previous=target/path
            if previous.is_file() and previous.resolve().is_relative_to(target.resolve()) and not link(previous) and digest(previous)==sha:
                shutil.copyfile(previous,dst)
            elif asset.get('reuse_local') is True and local.is_file() and local.resolve().is_relative_to(core.resolve()) and not link(local) and digest(local)==sha:
                shutil.copyfile(local,dst)
            elif asset.get('url'):
                f=fetch(asset['url'],cache/'assets'/sha,log,expected_sha=sha);shutil.copyfile(f,dst)
            else:raise BuildError('Thiếu asset đã duyệt: '+rel)
            if digest(dst)!=sha:raise BuildError('Asset thay đổi: '+rel)
            hashes[rel]=sha
        write(stage/'bundle.json',{'schema':1,'voices':voices,'engine_settings':data.get('engine_settings',{}),'files':hashes})
        validate_bundle(stage)
        publish_directory(stage,target,log)
    return target

def prepare(root=ROOT,log=print,status=lambda *_:None):
    root=Path(root);v,_=version(root)
    from upgrade_check import verify_upgrade
    verify_upgrade(root,log)
    if os.name!='nt':raise BuildError('Auto Prepare yêu cầu Windows x64.')
    cache=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'LUNA/BuildCenter/downloads';cache.mkdir(parents=True,exist_ok=True)
    vals={'output':str(root/'RELEASE_EXE'/'LIGHTWEIGHT'/('V'+v))};errors=[]
    def step(key,fn):
        status(key,'Đang chuẩn bị…');log('>> '+key)
        try:
            vals[key]=str(fn());status(key,'Đã kiểm tra')
        except Exception as exc:
            errors.append(f'{key}: {exc}');status(key,'Bị chặn');log('BLOCKED: '+errors[-1])
    def python():
        run_checked([sys.executable,'-c','import sys,struct,venv,ensurepip; assert struct.calcsize("P")==8 and sys.version_info[:2]==(3,12)'],30)
        return sys.executable
    step('python',python);step('iscc',lambda:ensure_iscc(log));
    from lightweight import ensure_bootstrapper
    step('webview',lambda:ensure_bootstrapper(cache,log));
    from on_demand import prepare_on_demand
    step('bundle',lambda:prepare_on_demand(root,log,publish_directory))
    if errors:raise BuildError('\n'.join(errors))
    return {k:v for k,v in vals.items() if k!='python'}
