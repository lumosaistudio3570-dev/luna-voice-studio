"""Evergreen prerequisite and size accounting for model-free QA installers."""
from pathlib import Path
import re

BOOTSTRAPPER='MicrosoftEdgeWebview2Setup.exe'
BOOTSTRAPPER_URL='https://go.microsoft.com/fwlink/p/?LinkId=2124703'
MAX_BOOTSTRAPPER=10*1024*1024
AI_PACKAGES=('torch','torchvision','torchaudio','transformers','onnxruntime','numpy','scipy','soundfile','librosa','tensorflow','triton','nvidia','cupy','piper','kokoro','huggingface_hub','safetensors','accelerate','vieneu')
MODEL_SUFFIXES={'.onnx','.pt','.pth','.safetensors','.gguf','.ckpt','.tflite','.onnx_data'}

def check_bootstrapper(path, *, signer=None):
    from build_center import BuildError,link
    from release_checks import pe_setup
    path=Path(path)
    if not path.is_file() or link(path) or path.name!=BOOTSTRAPPER or not 1024<=path.stat().st_size<=MAX_BOOTSTRAPPER or not pe_setup(path):
        raise BuildError('Invalid or oversized WebView2 Evergreen bootstrapper')
    if signer is None:
        from auto_prepare import signed_microsoft as signer
    signer(path)
    return path

def ensure_bootstrapper(cache,log,*,fetcher=None,signer=None):
    from auto_prepare import fetch
    target=Path(cache)/'evergreen'/BOOTSTRAPPER
    if target.exists():
        try:return check_bootstrapper(target,signer=signer)
        except Exception:target.unlink()
    (fetcher or fetch)(BOOTSTRAPPER_URL,target,log)
    try:return check_bootstrapper(target,signer=signer)
    except Exception:target.unlink(missing_ok=True);raise

def size_report(client,seed,bootstrap):
    from build_center import files,BuildError
    client=Path(client); seed=Path(seed)
    groups={}; biggest=[]; bad=[]
    for p in files(client):
        rel=p.relative_to(client); parts=rel.parts; n=p.stat().st_size
        key=parts[1] if len(parts)>1 and parts[0]=='_internal' else parts[0]
        groups[key]=groups.get(key,0)+n;biggest.append((n,rel.as_posix()))
        if p.suffix.lower() in MODEL_SUFFIXES or (len(parts)>1 and parts[0]=='_internal' and (parts[1].lower().split('.')[0] in AI_PACKAGES or parts[1].lower()=='runtime')) or re.match(r'(?i)^(torch|cudnn|cublas|cudart|onnxruntime|nvcuda|nvrtc)[_.-]',p.name):bad.append(rel.as_posix())
    if bad:raise BuildError('Unexpected AI or fixed runtime in lightweight client: '+', '.join(bad[:15]))
    payload={p.relative_to(seed).as_posix():p.stat().st_size for p in files(seed)}
    return {'policy':'LIGHTWEIGHT_EVERGREEN','client_bytes':sum(groups.values()),'client_groups_bytes':dict(sorted(groups.items(),key=lambda x:-x[1])),'seed_files_bytes':payload,'seed_bytes':sum(payload.values()),'webview_bootstrapper_bytes':Path(bootstrap).stat().st_size,'largest_client_files':[{'file':p,'bytes':n} for n,p in sorted(biggest,reverse=True)[:30]],'ai_runtime_preinstalled':False,'fixed_webview_preinstalled':False}

# Inno Setup Pascal Script: reuse system Evergreen; if missing install signed
# bootstrapper (embedded in the Setup, signature checked during publisher build).
# Abort before installing LUNA if WebView2 still missing. Internet may be needed.
INNO_CODE=r'''[Code]
function WebViewReady(): Boolean;
var V: String;
    K: String;
begin
  K := 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Result := False;
  if RegQueryStringValue(HKLM32, K, 'pv', V) then
    if (V <> '') and (V <> '0.0.0.0') then Result := True;
  if RegQueryStringValue(HKLM64, K, 'pv', V) then
    if (V <> '') and (V <> '0.0.0.0') then Result := True;
  if RegQueryStringValue(HKCU, K, 'pv', V) then
    if (V <> '') and (V <> '0.0.0.0') then Result := True;
end;
function PrepareToInstall(var NeedsRestart: Boolean): String;
var ExitCode: Integer;
begin
  Result := '';
  if WebViewReady() then exit;
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  if not Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_SHOW, ewWaitUntilTerminated, ExitCode) then begin
    Result := 'Cannot start Microsoft WebView2 installer. Connect Internet and retry.';
    exit;
  end;
  if not WebViewReady() then
    Result := 'Microsoft WebView2 is missing. Connect Internet and retry. Exit code: ' + IntToStr(ExitCode);
end;
'''


def voice_manifest(source, version, *, light):
    """Frozen Voice contract lists actual packaged resources, not developer .py/.bat files."""
    from build_center import read
    source=Path(source)
    manifest=read(source/'config/release_manifest.json')
    manifest.update(product='LUNA Voice Studio',version=version)
    manifest['runtime']['fixed_webview2']='evergreen_if_missing' if light else 'bundled_required'
    manifest['runtime']['network_required_for_local_startup']=False
    manifest['runtime_dependencies']=[x for x in manifest['runtime_dependencies'] if 'WebView2' not in x]+['Microsoft Edge WebView2 Evergreen (Setup installs if missing)' if light else 'Microsoft Edge WebView2 Fixed Version Runtime']
    from release_checks import WELCOME_ASSETS
    required=[p for p in manifest['required_program_files'] if p.startswith(('config/','app/ui/assets/','app/voice_luna/resources/'))]
    required+=['config/voice_build_version.json','config/offline_release.json','config/voice_release_manifest.json','app/voice/clone_worker.py']
    required+=['app/ui/assets/'+p for p in WELCOME_ASSETS]
    if (source/'app/startup_splash_win.py').is_file():required+=['app/ui/assets/brand/'+p for p in ('luna-native-background.bmp','luna-native-background.png')]
    required += [p.relative_to(source).as_posix() for p in (source/'app/voice_luna/providers').rglob('*worker.py')]
    if not light:required.append('runtime/webview2/msedgewebview2.exe')
    manifest['required_program_files']=sorted(set(required))
    return manifest
