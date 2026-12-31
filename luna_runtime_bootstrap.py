"""Source-only desktop runtime repair. No application data or TTS changes."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
KEY = hashlib.sha256(os.path.normcase(str(ROOT)).encode('utf-8')).hexdigest()[:16]
BASE = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'LUNA' / 'DesktopRuntime' / KEY
ENV_DIR = BASE / 'venv'
LOG = BASE / 'startup.log'
REQUIREMENT = 'pywebview>=6.2.1,<7'
GUARD = 'LUNA_DESKTOP_RUNTIME_REEXEC'


def _say(message):
    try:
        print('[LUNA] ' + message, flush=True)
    except Exception:
        pass


def _record(message):
    BASE.mkdir(parents=True, exist_ok=True)
    with LOG.open('a', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + message + '\n')


def _console_exe(exe):
    p = Path(exe)
    if p.name.lower() == 'pythonw.exe':
        p = p.with_name('python.exe')
    return str(p)


def _run(args, timeout=None, env=None):
    _record('Run: ' + repr(args))
    with LOG.open('ab') as out:
        result = subprocess.run(args, cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, timeout=timeout, env=env,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=False)
    _record('Exit: ' + str(result.returncode))
    return result.returncode


def _works(exe):
    if not Path(exe).is_file():
        return False
    try:
        return _run([str(exe), '-c', 'import webview; import clr'], timeout=35) == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _compatible_python():
    # Python 3.10-3.13 are conservative choices for the Windows pythonnet backend.
    # Prefer the already running interpreter when it is in this range.
    current = _console_exe(sys.executable)
    if (3, 10) <= sys.version_info[:2] <= (3, 13) and Path(current).is_file():
        return [current]
    for version in ('3.12', '3.11', '3.13', '3.10'):
        try:
            if _run(['py.exe', '-' + version, '-c', 'import venv'], timeout=15) == 0:
                return ['py.exe', '-' + version]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return [current]


def _notify(message, error=False):
    _say(message)
    # A GUI launch (pythonw) has no terminal, so surface actionable failures.
    if error or sys.stdout is None:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, 'LUNA Desktop Runtime', 0x10 if error else 0x40)
        except Exception:
            pass


def _relaunch(exe, entry):
    env = os.environ.copy()
    env[GUARD] = KEY
    env['PYTHONUNBUFFERED'] = '1'
    _say('Starting application...')
    return _run([str(exe), str(entry), *sys.argv[1:]], env=env)


def ensure_desktop_runtime(entry, *, on_repair=None):
    """Return None to continue normally, or the exit code of the repaired launch."""
    if os.name != 'nt' or getattr(sys, 'frozen', False):
        return None
    try:
        # Check the actual interpreter, before touching the application's data/lock.
        import webview  # noqa: F401
        import clr  # noqa: F401
        return None
    except Exception as exc:
        first_error = str(exc)
    if on_repair is not None:
        try: on_repair()
        except Exception: pass
    try:
        _record('Desktop runtime not available: ' + first_error)
        if os.environ.get(GUARD) == KEY:
            raise RuntimeError('Runtime still cannot load after repair.')
        entry = Path(entry).resolve()
        if entry not in (ROOT / 'main.py', ROOT / 'voice_main.py'):
            raise RuntimeError('Unexpected application entry point.')
        # Do not change the existing TTS or user-managed virtual environment.
        existing = ROOT / '.venv' / 'Scripts' / 'python.exe'
        managed = ENV_DIR / 'Scripts' / 'python.exe'
        for exe in (existing, managed):
            if _works(exe):
                return _relaunch(exe, entry)
        _notify('LUNA se tu dong cai desktop runtime con thieu. Can ket noi Internet trong lan cai dau tien.')
        # An isolated runtime avoids altering system Python and voice engine packages.
        if not managed.is_file():
            if _run([*_compatible_python(), '-m', 'venv', str(ENV_DIR)], timeout=180) != 0:
                raise RuntimeError('Cannot create desktop Python environment.')
        if _run([str(managed), '-m', 'pip', '--disable-pip-version-check', 'install', '--timeout', '30', '--retries', '2', REQUIREMENT], timeout=600) != 0:
            raise RuntimeError('Cannot install pywebview from configured Python package index.')
        if not _works(managed):
            raise RuntimeError('pywebview or its Windows .NET backend still cannot load.')
        _record('Runtime verified. Launching ' + entry.name)
        return _relaunch(managed, entry)
    except Exception as exc:
        try:
            _record('ERROR: ' + str(exc))
        except Exception:
            pass
        _notify('Khong the chuan bi desktop runtime.\n' + str(exc) + '\n\nKiem tra Internet, Python 3.10-3.13 (64-bit) va Microsoft Edge WebView2 Runtime.\nLog: ' + str(LOG), error=True)
        return 31
