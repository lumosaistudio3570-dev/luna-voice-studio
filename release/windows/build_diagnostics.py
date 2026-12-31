"""Build-only diagnostics. Never publish a compiler probe as a real installer."""
from __future__ import annotations
import json, tempfile, time, traceback
from pathlib import Path


def compiler_probe(iscc, output, run, log, bootstrap=None):
    from build_center import BuildError
    from release_checks import pe_setup
    # Exercise the same architecture directives and output mode as the real build.
    # A mere ISCC.exe existence check is not sufficient.
    with tempfile.TemporaryDirectory(prefix='iscc-', dir=output) as tmp:
        root=Path(tmp); (root/'probe.txt').write_text('LUNA compiler probe only',encoding='utf-8')
        iss=root/'probe.iss'
        iss.write_text('[Setup]\nAppId=LUNA.CompilerProbe\nAppName=LUNA Compiler Probe\nAppVersion=1.0\nDefaultDirName={localappdata}\\LUNACompilerProbe\nPrivilegesRequired=lowest\nArchitecturesAllowed=x64\nArchitecturesInstallIn64BitMode=x64\nMinVersion=10.0\nOutputDir=.\nOutputBaseFilename=probe\nCompression=lzma2/fast\nSolidCompression=yes\nDiskSpanning=no\n[Files]\nSource: "probe.txt"; DestDir: "{app}"\n',encoding='utf-8-sig')
        if bootstrap is not None:
            from lightweight import INNO_CODE,BOOTSTRAPPER
            import shutil
            shutil.copyfile(bootstrap,root/BOOTSTRAPPER)
            text=iss.read_text(encoding='utf-8-sig')
            text=text.replace('[Files]\n',f'[Files]\nSource: "{BOOTSTRAPPER}"; DestDir: "{{tmp}}"; Flags: dontcopy\n')
            iss.write_text(text+'\n'+INNO_CODE,encoding='utf-8-sig')
        run([iscc,iss],root,log)
        p=root/'probe.exe'
        if not p.is_file() or p.stat().st_size<1024 or not pe_setup(p):
            raise BuildError('Inno Setup compiler probe did not produce a valid PE. Check the ISCC output/version.')
    log('ISCC compiler probe passed (temporary probe removed; not the application installer).')


def save_failure(output, stage, phase, exc, messages):
    """Retain small actionable logs, never copy voice data or a partial executable."""
    root=Path(output)/'BUILD_DIAGNOSTICS';root.mkdir(parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix=time.strftime('%Y%m%d-%H%M%S-'),dir=root))
    (folder/'Build_Error.json').write_text(json.dumps({'status':'FAILED','phase':phase,'error':str(exc),'commercial_release_approved':False},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (folder/'Build.log').write_text('\n'.join(messages)+'\n'+''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)),encoding='utf-8',errors='backslashreplace')
    if stage is not None:
        for i,p in enumerate(sorted((Path(stage)/'work').rglob('warn-*.txt'))):
            if i>=10:break
            if p.is_file() and not p.is_symlink():
                with p.open('rb') as f: (folder/f'PyInstaller-warnings-{i}.txt').write_bytes(f.read(2*1024*1024))
    return folder

from contextlib import contextmanager

@contextmanager
def publisher_lock(root):
    """OS lock released automatically on process exit; never delete a user's data."""
    import os
    from build_center import BuildError
    directory=Path(root)/'RELEASE_EXE';directory.mkdir(parents=True,exist_ok=True)
    with (directory/'.publisher.lock').open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:raise BuildError('Another LUNA publisher task is running for this project. Close it before retrying.') from exc
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)
