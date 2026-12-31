from __future__ import annotations
import os, sys, shutil, subprocess
from pathlib import Path
from .paths import LEGACY_ROOT, PROGRAM_ROOT, RUNTIMES

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _python_from_path(p: Path):
    if p.is_file() and p.name.lower().startswith("python"):
        return p
    for c in (p / "python.exe", p / "Scripts" / "python.exe", p / "venv" / "Scripts" / "python.exe", p / ".venv" / "Scripts" / "python.exe", p / "bin" / "python3.12", p / "bin" / "python3", p / "bin" / "python"):
        if c.exists():
            return c
    return None


def candidate_pythons(preferred=""):
    out=[]; seen=set()
    def add(x):
        if not x:return
        try:p=Path(os.path.expandvars(str(x))).expanduser().resolve(strict=False)
        except Exception:return
        py=_python_from_path(p) or (p if p.is_file() else None)
        if py and py.exists():
            key=str(py).lower()
            if key not in seen:seen.add(key);out.append(py)
    offline=os.environ.get("LUNA_OFFLINE_RELEASE")=="1"
    isolated=offline or os.environ.get("LUNA_ON_DEMAND_RELEASE")=="1"
    if not isolated or (preferred and Path(preferred).resolve().is_relative_to(RUNTIMES.resolve())):add(preferred)
    # Story Studio-owned runtimes are checked before machine-global runtimes.
    for p in (RUNTIMES / "vieneu" / "python312", RUNTIMES / "piper" / "python312", RUNTIMES / "zerotts" / "python312", RUNTIMES / "supertonic" / "python312", RUNTIMES / "shared" / "python312", PROGRAM_ROOT / "runtime" / "voice" / "piper"):
        add(p)
    if isolated:return [p for p in out if p.resolve().is_relative_to(RUNTIMES.resolve())]
    # sys.executable is useful in source mode, but a frozen Story Studio exe is not a Python interpreter.
    # The packaged app never borrows the customer's own Python from PATH either: it may change or vanish.
    if not getattr(sys, "frozen", False):
        add(sys.executable)
        for cmd in ("python3.12", "python", "python3"):
            q=shutil.which(cmd)
            if q:add(q)
    if os.name=="nt":
        local=Path(os.environ.get("LOCALAPPDATA", ""))
        for base in (LEGACY_ROOT, local / "LUNA", Path.home() / "SubForgeNext", Path.home() / "LUNA"):
            if not base.exists():continue
            try:
                for py in base.glob("**/python.exe"):
                    add(py)
                    if len(out)>=30:break
            except Exception:pass
    return out


def test_import(python: Path, module: str, timeout=10):
    try:
        cp=subprocess.run([str(python),"-c",f"import {module}; print('LUNA_OK')"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout,creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0,shell=False)
        return cp.returncode==0 and "LUNA_OK" in cp.stdout,(cp.stderr or cp.stdout).strip()[-1200:]
    except Exception as e:return False,str(e)


def find_vieneu_runtime(preferred=""):
    checked=[]
    for py in candidate_pythons(preferred):
        ok,msg=test_import(py,"vieneu");checked.append({"python":str(py),"ok":ok,"message":msg})
        if ok:return {"ready":True,"python":str(py),"checked":checked}
    return {"ready":False,"python":"","checked":checked}


def find_piper_runtime(preferred=""):
    checked=[]
    for py in candidate_pythons(preferred):
        ok,msg=test_import(py,"piper");checked.append({"python":str(py),"ok":ok,"message":msg})
        if ok:return {"ready":True,"python":str(py),"checked":checked}
    return {"ready":False,"python":"","checked":checked}


def find_zerotts_runtime(preferred=""):
    checked=[]
    code="import zerotts; v=str(getattr(zerotts,'__version__','')); assert v=='0.1.1', v; print('LUNA_ZEROTTS_011')"
    for py in candidate_pythons(preferred):
        try:
            cp=subprocess.run([str(py),'-c',code],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=15,creationflags=CREATE_NO_WINDOW if os.name=='nt' else 0,shell=False)
            ok=cp.returncode==0 and 'LUNA_ZEROTTS_011' in cp.stdout
            msg=(cp.stderr or cp.stdout).strip()[-1200:]
        except Exception as exc:
            ok=False;msg=str(exc)
        checked.append({"python":str(py),"ok":ok,"message":msg})
        if ok:return {"ready":True,"python":str(py),"checked":checked}
    return {"ready":False,"python":"","checked":checked}



def find_supertonic_runtime(preferred=""):
    checked=[]
    code="import importlib.metadata as m; import supertonic; v=m.version('supertonic'); assert v=='1.3.1',v; print('LUNA_SUPERTONIC_131')"
    for py in candidate_pythons(preferred):
        try:
            cp=subprocess.run([str(py),'-c',code],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=20,creationflags=CREATE_NO_WINDOW if os.name=='nt' else 0,shell=False)
            ok=cp.returncode==0 and 'LUNA_SUPERTONIC_131' in cp.stdout
            msg=(cp.stderr or cp.stdout).strip()[-1200:]
        except Exception as exc:
            ok=False;msg=str(exc)
        checked.append({"python":str(py),"ok":ok,"message":msg})
        if ok:return {"ready":True,"python":str(py),"checked":checked}
    return {"ready":False,"python":"","checked":checked}
