from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

APP_DIR_NAME = "LUNA Story Studio"
APP_USER_MODEL_ID = "LUNA.StoryStudio.Desktop"
_SECRET_PATTERNS = (
    re.compile(r"(?i)authorization\s*[:=]\s*bearer\s+[^\s,;]+"),
    re.compile(r"(?i)bearer\s+[^\s,;]+"),
    re.compile(r"(?i)(api[_-]?key|token|password|secret)\s*[:=]\s*([^\s,;]+)"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
)


def is_frozen_client() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_root() -> Path:
    if is_frozen_client():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def program_root() -> Path:
    """Root containing bundled Python resources.

    PyInstaller one-dir stores imported resources under ``sys._MEIPASS`` while the
    public EXE lives one level above. Source mode keeps the repository root.
    """
    frozen_root = getattr(sys, "_MEIPASS", None)
    if is_frozen_client() and frozen_root:
        return Path(frozen_root).resolve()
    return Path(__file__).resolve().parents[2]


def bundled_webview2_root() -> Path:
    return program_root() / "runtime" / "webview2"


def _redact(value: Any) -> str:
    text = str(value or "")[:4000]
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 1 and "api[_-]?key" in pattern.pattern:
            text = pattern.sub(lambda m: f"{m.group(1)}=[REDACTED]", text)
        else:
            text = pattern.sub("[REDACTED]", text)
    return text


def _local_user_root() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_DIR_NAME
    return Path.home() / ".luna_story_studio"


def early_crash_log(error_type: str, message: Any) -> Path | None:
    """Write a minimal, local, secret-redacted launcher crash record.

    This path works even when application bootstrap fails before DataSafety starts.
    No environment variables, command line, clipboard data or headers are recorded.
    """
    try:
        logs = _local_user_root() / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path = logs / f"launcher_crash_{stamp}_{os.getpid()}.json"
        payload = {
            "schema_version": 1,
            "product": APP_DIR_NAME,
            "error_type": _redact(error_type),
            "message": _redact(message),
            "timestamp": time.time(),
            "pid": os.getpid(),
            "frozen_client": is_frozen_client(),
        }
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)
        return path
    except Exception:
        return None


def configure_client_process() -> dict[str, Any]:
    """Normalize Windows process behavior without requiring administrator rights."""
    state: dict[str, Any] = {"frozen": is_frozen_client(), "webview2": "system_or_source"}
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

    if is_frozen_client():
        # Stable CWD means launching from a shortcut, Downloads, a Unicode folder or
        # a path containing spaces cannot redirect relative helper output elsewhere.
        os.chdir(install_root())
        webview2 = bundled_webview2_root()
        if webview2.is_dir():
            os.environ["WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"] = str(webview2)
            state["webview2"] = "bundled_fixed_runtime"
        else:
            os.environ.pop("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", None)
            if os.name == "nt": os.environ["PYWEBVIEW_GUI"] = "edgechromium"

    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
            state["app_user_model_id"] = APP_USER_MODEL_ID
        except Exception:
            state["app_user_model_id"] = "unavailable"
    return state
