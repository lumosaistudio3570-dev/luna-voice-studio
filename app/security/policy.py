from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Mapping


_SECRET_KEY = re.compile(
    r"(api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|password|passwd|authorization|credential|cookie|session[_-]?id|client[_-]?secret)",
    re.I,
)
_SECRET_TEXT_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+\-/=]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|password|client[_-]?secret)\s*[:=]\s*[^\s,;]+"),
)
_SAFE_SEGMENT = re.compile(r"[^A-Za-z0-9._-]+")


class SecurityBoundaryError(ValueError):
    """Raised when untrusted input attempts to cross a filesystem/security boundary."""


def is_within(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except (OSError, ValueError):
        return False


def safe_resolve_under(root: Path, relative: str | os.PathLike[str], *, allow_root: bool = False) -> Path:
    root = Path(root).expanduser().resolve(strict=False)
    rel = Path(relative)
    if rel.is_absolute():
        raise SecurityBoundaryError("Đường dẫn tuyệt đối không được phép trong vùng dữ liệu tương đối.")
    candidate = (root / rel).resolve(strict=False)
    if not is_within(root, candidate):
        raise SecurityBoundaryError("Đường dẫn vượt ra ngoài vùng dữ liệu được phép.")
    if not allow_root and candidate == root:
        raise SecurityBoundaryError("Không được thao tác trực tiếp trên thư mục gốc được bảo vệ.")
    return candidate


def safe_segment(value: Any, *, fallback: str = "item", max_length: int = 100) -> str:
    raw = str(value or "").strip()
    cleaned = _SAFE_SEGMENT.sub("_", raw).strip(" ._")
    if not cleaned or cleaned in {".", ".."}:
        cleaned = fallback
    return cleaned[:max(8, int(max_length))]


def redact_text(value: Any, *, limit: int = 6000) -> str:
    text = str(value or "")
    for pattern in _SECRET_TEXT_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    # Environment-style secrets embedded in diagnostic strings.
    text = re.sub(r"(?i)\b(OPENAI_API_KEY|LUNA_[A-Z0-9_]+_API_KEY)\s*=\s*[^\s,;]+", r"\1=[REDACTED]", text)
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def sanitize(value: Any, *, depth: int = 0) -> Any:
    if depth > 8:
        return "[TRUNCATED]"
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, item in list(value.items())[:160]:
            label = str(key)
            out[label] = "[REDACTED]" if _SECRET_KEY.search(label) else sanitize(item, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [sanitize(item, depth=depth + 1) for item in list(value)[:160]]
    if isinstance(value, bytes):
        return f"[BYTES:{len(value)}]"
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        return redact_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return redact_text(value, limit=1200)


def safe_error(exc: BaseException) -> str:
    # Never expose traceback/internal exception representation to the web UI.
    return redact_text(str(exc), limit=1200) or type(exc).__name__


def minimal_subprocess_environment(extra: Mapping[str, Any] | None = None) -> dict[str, str]:
    """Build a small child-process environment without inheriting API tokens/secrets."""
    allowed = {
        "SystemRoot", "WINDIR", "PATH", "PATHEXT", "ComSpec", "TEMP", "TMP", "TMPDIR",
        "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "APPDATA", "ProgramData",
        "ProgramFiles", "ProgramFiles(x86)", "PROCESSOR_ARCHITECTURE", "PSModulePath",
        "LANG", "LC_ALL", "LC_CTYPE", "HOME", "USER", "LOGNAME",
    }
    env = {key: value for key, value in os.environ.items() if key in allowed and value}
    for key, value in (extra or {}).items():
        name = str(key)
        if _SECRET_KEY.search(name) and not name.startswith("LUNA_VOICE_"):
            continue
        env[name] = str(value)
    return env
