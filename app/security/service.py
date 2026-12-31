from __future__ import annotations

import ast
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from .policy import is_within, redact_text, safe_error, sanitize


class SecurityError(RuntimeError):
    retryable = False


class SecurityService:
    """Cross-cutting security/privacy policy and self-audit service.

    This service does not own business data. It exposes narrow validation/redaction
    helpers and audits the executable source/dependency surface used by Client Release.
    """

    def __init__(self, app) -> None:
        self.app = app
        self._started = False
        self._last_audit: dict[str, Any] = {}

    def start(self) -> None:
        self.app.jobs.set_error_sanitizer(lambda value: redact_text(value, limit=4000))
        self._last_audit = self.audit()
        critical = [item for item in self._last_audit.get("findings", []) if item.get("severity") == "CRITICAL"]
        if critical:
            raise SecurityError(f"Security audit phát hiện {len(critical)} lỗi CRITICAL; runtime bị chặn để bảo vệ dữ liệu.")
        self._started = True

    def stop(self) -> None:
        self._started = False

    @staticmethod
    def sanitize(value: Any) -> Any:
        return sanitize(value)

    @staticmethod
    def safe_error(exc: BaseException) -> str:
        return safe_error(exc)

    @staticmethod
    def sanitize_export_payload(value: Any) -> Any:
        return sanitize(value)

    def validate_workspace_root(self, root: Path) -> Path:
        candidate = Path(root).expanduser().resolve(strict=False)
        anchor = Path(candidate.anchor).resolve(strict=False) if candidate.anchor else None
        if anchor is not None and candidate == anchor:
            raise SecurityError("Không thể dùng thư mục gốc của ổ đĩa làm Workspace.")
        protected = {
            "program": Path(self.app.paths.program_root),
            "database": Path(self.app.paths.database),
            "cache": Path(self.app.paths.cache),
            "logs": Path(self.app.paths.logs),
            "temp": Path(self.app.paths.temp),
            "backups": Path(self.app.paths.backups),
            "checkpoints": Path(self.app.paths.checkpoints),
        }
        for label, protected_root in protected.items():
            p = protected_root.resolve(strict=False)
            # Reject either nesting direction: cleanup/update of one boundary must
            # never be able to cross into another protected boundary.
            if is_within(p, candidate) or is_within(candidate, p):
                raise SecurityError(f"Workspace không được chồng lấn vùng {label} được LUNA bảo vệ.")
        return candidate

    def _audit_requirements(self) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        path = Path(self.app.paths.program_root) / "requirements-runtime.txt"
        if not path.is_file():
            return [{"severity": "CRITICAL", "code": "DEPENDENCY_MANIFEST_MISSING", "file": "requirements-runtime.txt", "detail": "Thiếu runtime dependency manifest."}]
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith(("-e ", "--editable", "git+", "http://", "https://")) or " @ " in line:
                findings.append({"severity": "CRITICAL", "code": "UNTRUSTED_DEPENDENCY_SOURCE", "file": str(path.name), "detail": f"line {lineno}: direct/VCS dependency source is forbidden"})
                continue
            if not re.match(r"^[A-Za-z0-9_.-]+\s*(?:\[[A-Za-z0-9_,.-]+\])?\s*(?:[<>=!~].+)?$", line):
                findings.append({"severity": "HIGH", "code": "MALFORMED_DEPENDENCY", "file": str(path.name), "detail": f"line {lineno}: unsupported requirement syntax"})
                continue
            if not re.search(r"(?:==|>=|~=)", line):
                findings.append({"severity": "MEDIUM", "code": "UNBOUNDED_DEPENDENCY_MINIMUM", "file": str(path.name), "detail": f"line {lineno}: dependency has no minimum version"})
            if "==" not in line and not re.search(r"(?:<|<=)", line):
                findings.append({"severity": "MEDIUM", "code": "UNBOUNDED_DEPENDENCY_MAXIMUM", "file": str(path.name), "detail": f"line {lineno}: dependency has no upper bound"})
        return findings

    @staticmethod
    def _call_name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            parent = SecurityService._call_name(node.value)
            return f"{parent}.{node.attr}" if parent else node.attr
        return ""

    def _audit_python_source(self) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        root = Path(self.app.paths.program_root)
        app_root = root / "app"
        banned = {"eval", "exec", "os.system", "pickle.load", "pickle.loads", "zipfile.extractall", "tarfile.extractall"}
        for path in app_root.rglob("*.py"):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except Exception as exc:
                findings.append({"severity": "HIGH", "code": "SOURCE_PARSE_FAILED", "file": path.relative_to(root).as_posix(), "detail": safe_error(exc)})
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = self._call_name(node.func)
                if name in banned:
                    findings.append({"severity": "CRITICAL", "code": "DANGEROUS_RUNTIME_CALL", "file": path.relative_to(root).as_posix(), "detail": f"{name} at line {getattr(node, 'lineno', '?')}"})
                if name in {"subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call", "subprocess.check_output"}:
                    for kw in node.keywords:
                        if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            findings.append({"severity": "CRITICAL", "code": "SUBPROCESS_SHELL_TRUE", "file": path.relative_to(root).as_posix(), "detail": f"shell=True at line {getattr(node, 'lineno', '?')}"})
        return findings

    def _audit_desktop_ui(self) -> list[dict[str, str]]:
        findings: list[dict[str, str]] = []
        root = Path(self.app.paths.program_root)
        html_path = root / "app" / "ui" / "assets" / "index.html"
        bridge_path = root / "app" / "ui" / "bridge.py"
        if not html_path.is_file():
            return [{"severity": "CRITICAL", "code": "UI_ENTRY_MISSING", "file": "app/ui/assets/index.html", "detail": "Desktop UI entry is missing"}]
        html = html_path.read_text(encoding="utf-8", errors="replace")
        lower = html.lower()
        if "content-security-policy" not in lower:
            findings.append({"severity": "HIGH", "code": "CSP_MISSING", "file": "app/ui/assets/index.html", "detail": "Desktop HTML has no Content-Security-Policy"})
        if "'unsafe-eval'" in lower:
            findings.append({"severity": "HIGH", "code": "CSP_UNSAFE_EVAL", "file": "app/ui/assets/index.html", "detail": "unsafe-eval is forbidden in the desktop UI"})
        if "connect-src 'none'" not in lower:
            findings.append({"severity": "MEDIUM", "code": "UI_DIRECT_NETWORK_ENABLED", "file": "app/ui/assets/index.html", "detail": "HTML should not make direct network requests; native services own network access"})
        if bridge_path.is_file():
            bridge = bridge_path.read_text(encoding="utf-8", errors="replace")
            if "Đăng ký đường dẫn trực tiếp đã bị chặn" not in bridge or "Relink Workspace chỉ chấp nhận" not in bridge:
                findings.append({"severity": "HIGH", "code": "NATIVE_PATH_BOUNDARY_WEAK", "file": "app/ui/bridge.py", "detail": "Page JavaScript can submit filesystem paths without a native picker boundary"})
        return findings

    def audit(self) -> dict[str, Any]:
        findings = self._audit_requirements() + self._audit_python_source() + self._audit_desktop_ui()
        severity_order = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
        findings.sort(key=lambda item: (-severity_order.get(item.get("severity", ""), 0), item.get("file", ""), item.get("code", "")))
        return {
            "ran_at": time.time(),
            "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "findings": findings,
            "critical": sum(1 for item in findings if item.get("severity") == "CRITICAL"),
            "high": sum(1 for item in findings if item.get("severity") == "HIGH"),
            "medium": sum(1 for item in findings if item.get("severity") == "MEDIUM"),
            "status": "PASS" if not any(item.get("severity") in {"CRITICAL", "HIGH"} for item in findings) else "REVIEW",
        }

    def health_snapshot(self) -> dict[str, Any]:
        return {
            "ready": self._started,
            "audit": sanitize(self._last_audit),
            "policies": {
                "native_bridge_errors_redacted": True,
                "workspace_boundaries": True,
                "workspace_relative_paths_confined": True,
                "subprocess_secret_inheritance_blocked": True,
                "export_secret_redaction": True,
                "dependency_manifest_audited": True,
            },
        }
