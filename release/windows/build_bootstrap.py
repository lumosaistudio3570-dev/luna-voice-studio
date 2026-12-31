"""Publisher bootstrap; never install packages into existing Python or voice runtimes."""
from __future__ import annotations
import ctypes, datetime, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VERSION = (3, 12)

class BootstrapError(RuntimeError): pass

def clean_env():
    env = {k:v for k,v in os.environ.items() if k.upper() not in {'PYTHONHOME','PYTHONPATH','PYTHONSTARTUP','PYTHONUSERBASE','TCL_LIBRARY','TK_LIBRARY','VIRTUAL_ENV','PYTHONOPTIMIZE','PYTHONIOENCODING','PYTHONUTF8'}}
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8:backslashreplace')
    return env

def run(args, timeout):
    return subprocess.run([str(x) for x in args], env=clean_env(), cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', timeout=timeout, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

def known_paths(root, local):
    yield local/'LUNA/BuildCenter/python312-nuget/tools/python.exe'
    yield local/'LUNA/BuildCenter/python312/python.exe'
    yield root/'.venv/Scripts/python.exe'
    yield root/'venv/Scripts/python.exe'
    for name in ('Python312','Python312-64'):
        yield local/'Programs/Python'/name/'python.exe'
        for key in ('ProgramFiles','ProgramW6432','SystemDrive'):
            base=os.environ.get(key)
            if base: yield Path(base + ('\\' if key=='SystemDrive' else ''))/name/'python.exe'
    for p in sorted((local/'LUNA/DesktopRuntime').glob('*/venv/Scripts/python.exe')): yield p

def registered_paths():
    if os.name!='nt': return
    import winreg as w
    for hive in (w.HKEY_CURRENT_USER,w.HKEY_LOCAL_MACHINE):
        for flag in (w.KEY_WOW64_64KEY,w.KEY_WOW64_32KEY):
            try:
                with w.OpenKey(hive,r'SOFTWARE\Python\PythonCore',0,w.KEY_READ|flag) as core:
                    i=0
                    while True:
                        try: tag=w.EnumKey(core,i); i+=1
                        except OSError: break
                        if tag.split('-')[0]!='3.12': continue
                        try:
                            with w.OpenKey(core,tag+r'\InstallPath') as k:
                                try: yield Path(w.QueryValueEx(k,'ExecutablePath')[0])
                                except OSError: pass
                                try: yield Path(w.QueryValueEx(k,None)[0])/'python.exe'
                                except OSError: pass
                        except OSError: pass
            except OSError: pass

def candidates(root,local,log):
    yield from known_paths(root,local)
    yield from registered_paths()
    for p in (sys.executable,getattr(sys,'_base_executable',None),shutil.which('python.exe'),shutil.which('python3.exe')):
        if p: yield Path(p)
    # Explicit version; never invoke the Microsoft Store alias.
    launcher=shutil.which('py.exe')
    if launcher and 'windowsapps' not in Path(launcher).as_posix().lower():
        try:
            r=run([launcher,'-3.12','-I','-c','import sys;print(sys.executable)'],20)
            if r.returncode==0 and r.stdout.strip(): yield Path(r.stdout.strip().splitlines()[-1])
            else: log('Python launcher: '+r.stdout[-1000:])
        except (OSError,subprocess.TimeoutExpired) as e: log('Python launcher: '+str(e))

def unique_existing(paths):
    seen=set()
    for p in paths:
        try:
            p=Path(p)
            if not p.is_absolute() or 'windowsapps' in p.as_posix().lower() or not p.is_file():continue
            key=os.path.normcase(str(p.resolve()))
            if key in seen:continue
            seen.add(key);yield p
        except (OSError,ValueError):continue

def verify_python(exe,log,*,expected=VERSION,require_windows=True,require_tk=True,runner=run):
    """Actual Tk startup, real temporary venv + pip. Test overrides only for Linux CI."""
    code=("import sys,struct,platform,venv,ensurepip; "
          f"assert sys.version_info[:2]=={expected!r}, sys.version; "
          "assert struct.calcsize('P')==8, '32-bit Python'; "
          + ("assert sys.platform=='win32' and platform.machine().lower() in ('amd64','x86_64'), platform.machine(); " if require_windows else '')
          + ("import tkinter;r=tkinter.Tk();r.withdraw();r.update_idletasks();r.destroy();" if require_tk else "")
          + "print('LUNA_FULL_PYTHON_OK')")
    try:
        r=runner([exe,'-I','-c',code],30)
        if r.returncode or 'LUNA_FULL_PYTHON_OK' not in r.stdout:
            log(f'Rejected {exe}: import/runtime probe exit={r.returncode} {r.stdout[-1500:]}');return False
        with tempfile.TemporaryDirectory(prefix='LUNA-build-probe-') as tmp:
            env=Path(tmp)/'probe env'
            r=runner([exe,'-I','-m','venv',env],120)
            if r.returncode:
                log(f'Rejected {exe}: venv exit={r.returncode} {r.stdout[-1500:]}');return False
            py=env/('Scripts/python.exe' if require_windows else 'bin/python')
            if not py.is_file():log(f'Rejected {exe}: venv executable missing');return False
            r=runner([py,'-I','-m','pip','--version'],30)
            if r.returncode or not r.stdout.strip().startswith('pip '):
                log(f'Rejected {exe}: venv pip exit={r.returncode} {r.stdout[-1500:]}');return False
        log('Verified Python + venv + pip'+(' + Tk' if require_tk else '')+': '+str(exe));return True
    except (OSError,subprocess.TimeoutExpired) as e:
        log(f'Rejected {exe}: {e}');return False

def choose_runtime(discover,verify,install,log):
    def scan():
        for p in unique_existing(discover()):
            if verify(p,log):return p
        return None
    found=scan()
    if found is not None:return found
    log('No compatible full Python found; preparing Python 3.12 x64 once.')
    rc=install()
    log(f'Python installer exit={rc}; rediscovering actual installed paths (not only private target).')
    found=scan()
    if found is not None:return found
    raise BootstrapError(f'No verified Python 3.12 x64 after setup (exit={rc}). See rejected candidates and installer log. Existing Python and voice files have not been removed.')

def install_python(log, *, native=False):
    ps=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    # Helper enforces signature and logs setup. On timeout do not start another installation.
    r=run([ps,'-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',HERE/('install_build_nuget.ps1' if native else 'install_build_python.ps1')],1650)
    log(r.stdout);return r.returncode

def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    local=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))
    base=local/'LUNA/BuildCenter';base.mkdir(parents=True,exist_ok=True)
    path=base/('bootstrap-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.log')
    def log(s):
        with path.open('a',encoding='utf-8') as f:f.write(str(s)+'\n')
        try:print(str(s),flush=True)
        except OSError:pass
    try:
        if os.name!='nt':raise BootstrapError('Windows x64 required.')
        log('Build Center bootstrap. Seed: '+sys.executable)
        native = '--native' in sys.argv
        action = 'build' if '--build' in sys.argv else 'prepare'
        def install_once():
            if '--no-install' in sys.argv:raise BootstrapError('Python setup already attempted; no full runtime passed verification.')
            return install_python(log,native=native)
        exe=choose_runtime(lambda:candidates(ROOT,local,log),lambda p,l:verify_python(p,l,require_tk=not native),install_once,log)
        if native:
            return subprocess.run([str(exe),'-E','-s','-X','utf8','-u',str(HERE/'native_build_worker.py'),action],cwd=str(HERE),env=clean_env(),stdin=subprocess.DEVNULL).returncode
        log('Launching GUI with '+str(exe))
        # GUI needs its sibling imports, hence -E -s (not -I). Never modify the selected interpreter.
        with path.open('ab') as out:
            result=subprocess.run([str(exe),'-E','-s','-X','utf8',str(HERE/'build_center_gui.py')],cwd=str(HERE),env=clean_env(),stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT)
        if result.returncode:raise BootstrapError(f'Build Center GUI exited {result.returncode}.')
        return 0
    except Exception as e:
        log('BLOCKED: '+str(e));log('Log: '+str(path))
        try:
            if '--native' not in sys.argv:ctypes.windll.user32.MessageBoxW(None,'Khong the mo LUNA Build Center.\n'+str(e)+'\n\nNhat ky: '+str(path),'LUNA Build Center',0x10)
        except Exception:pass
        return 1

if __name__=='__main__':raise SystemExit(main())
