from __future__ import annotations

import json
import os
import re
import sys
import time
import subprocess
from pathlib import Path
from typing import Any

APP_DIR_NAME = "LUNA Story Studio"
_SECRET = re.compile(r"(?i)(bearer\s+[A-Za-z0-9._~+\-/=]{8,}|sk-[A-Za-z0-9_-]{8,}|(?:api[_-]?key|token|secret|password|authorization)\s*[:=]\s*[^\s,;]+)")


def is_frozen_client() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    root = getattr(sys, "_MEIPASS", None)
    if root:
        return Path(root).resolve()
    return Path(__file__).resolve().parents[2]


def executable_root() -> Path:
    if is_frozen_client():
        return Path(sys.executable).resolve().parent
    return resource_root()


def standard_user_data_root() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return (Path(local) / APP_DIR_NAME).resolve(strict=False)
    return (Path.home() / ".luna_story_studio").resolve(strict=False)


def system_webview2_available() -> bool:
    if os.name != 'nt':
        return False
    import winreg
    key=r'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for flag in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive,key,0,winreg.KEY_READ|flag) as handle:
                    pv=winreg.QueryValueEx(handle,'pv')[0]
                if isinstance(pv,str) and re.fullmatch(r'\d+\.\d+\.\d+\.\d+',pv) and any(int(x) for x in pv.split('.')):
                    return True
            except OSError:
                pass
    return False


def _fixed_webview2_candidates() -> tuple[Path, ...]:
    roots = (resource_root(), executable_root(), executable_root() / "_internal")
    seen: set[str] = set()
    candidates: list[Path] = []
    for root in roots:
        candidate = (root / "runtime" / "webview2").resolve(strict=False)
        key = str(candidate).lower()
        if key not in seen:
            seen.add(key)
            candidates.append(candidate)
    return tuple(candidates)


def bundled_webview2_root() -> Path | None:
    for candidate in _fixed_webview2_candidates():
        if (candidate / "msedgewebview2.exe").is_file():
            return candidate
    return None




def _prepare_webview2_acl(runtime_root: Path, data_root: Path) -> bool:
    """Best-effort Win10 Fixed Runtime AppContainer ACL preparation.

    Microsoft requires ALL APPLICATION PACKAGES and ALL RESTRICTED APPLICATION
    PACKAGES read/execute access for newer Fixed Version runtimes on Windows 10.
    The command uses a trusted System32 executable, an argv list and shell=False.
    """
    if os.name != "nt" or not is_frozen_client():
        return True
    marker = data_root / "runtime" / "webview2_acl_0.25.0.ok"
    if marker.is_file():
        return True
    system_root = Path(os.environ.get("SystemRoot") or r"C:\Windows")
    icacls = system_root / "System32" / "icacls.exe"
    if not icacls.is_file():
        return False
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        args = [
            str(icacls), str(runtime_root),
            "/grant", "*S-1-15-2-2:(OI)(CI)(RX)",
            "/grant", "*S-1-15-2-1:(OI)(CI)(RX)",
            "/T", "/C", "/Q",
        ]
        flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=20, shell=False, check=False, creationflags=flags)
        if result.returncode == 0:
            marker.write_text("ok\n", encoding="utf-8")
            return True
    except Exception:
        return False
    return False


def prepare_runtime_environment() -> dict[str, Any]:
    """Prepare deterministic client runtime paths without touching project/user content.

    The Client Release is an onedir bundle. Program files are read-only; WebView2
    browser state is redirected to LOCALAPPDATA and the bundled fixed runtime is
    selected when present. Source/development mode keeps working without pretending
    a client runtime exists.
    """
    root = executable_root()
    data_root = standard_user_data_root()
    webview_data = data_root / "webview2"
    webview_data.mkdir(parents=True, exist_ok=True)

    # Never allow WebView2 to create <exe>.WebView2 beside Program Files/the portable app.
    os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(webview_data)
    os.environ["PYTHONNOUSERSITE"] = "1"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

    fixed = bundled_webview2_root()
    acl_prepared = True
    if fixed is not None:
        acl_prepared = _prepare_webview2_acl(fixed, data_root)
        os.environ["WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"] = str(fixed)
        # Force the renderer whose runtime is explicitly shipped by the release.
        if os.name == "nt": os.environ["PYWEBVIEW_GUI"] = "edgechromium"
    elif is_frozen_client():
        # Lightweight Setup installs system Evergreen if missing. Do not select
        # a publisher-specific runtime path; pywebview uses installed Evergreen.
        os.environ.pop("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", None)
        if os.name == "nt": os.environ["PYWEBVIEW_GUI"] = "edgechromium"

    if is_frozen_client():
        # Working directory must not depend on the shortcut, Unicode username or shell.
        try:
            os.chdir(root)
        except OSError:
            pass

    return {
        "frozen": is_frozen_client(),
        "executable_root": str(root),
        "resource_root": str(resource_root()),
        "user_data_root": str(data_root),
        "webview2_user_data": str(webview_data),
        "bundled_webview2": str(fixed) if fixed else "",
        "webview2_acl_prepared": acl_prepared,
    }


def _redact(value: Any) -> str:
    text = str(value or "")
    text = _SECRET.sub("[REDACTED]", text)
    return text[:4000]


def write_early_crash_report(kind: str, exc: BaseException | str) -> Path | None:
    """Best-effort startup report for failures occurring before DataSafety is ready."""
    try:
        root = standard_user_data_root() / "logs"
        root.mkdir(parents=True, exist_ok=True)
        path = root / "startup-crash.jsonl"
        payload = {
            "time": time.time(),
            "kind": _redact(kind),
            "error_type": type(exc).__name__ if isinstance(exc, BaseException) else "RuntimeError",
            "message": _redact(exc),
            "version": "0.25.0",
            "frozen": is_frozen_client(),
        }
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        return path
    except Exception:
        return None
