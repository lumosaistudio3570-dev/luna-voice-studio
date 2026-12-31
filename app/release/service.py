from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path
from typing import Any

from .launcher import bundled_webview2_root, install_root, is_frozen_client, program_root


class ClientReleaseError(RuntimeError):
    retryable = False


class ClientReleaseService:
    """Public contract for the immutable Windows Client Release boundary.

    It intentionally does not build/update the application at runtime. The service
    validates the packaged contract and exposes updater/cleaner-safe boundaries so
    future release tooling can replace PROGRAM FILES while preserving USER DATA.
    """

    def __init__(self, app) -> None:
        self.app = app
        self._started = False
        self._manifest: dict[str, Any] = {}
        self._verification: dict[str, Any] = {}

    @property
    def manifest_path(self) -> Path:
        if self.app.identity.name == "LUNA Voice Studio" and is_frozen_client():
            return program_root() / "config" / "voice_release_manifest.json"
        return program_root() / "config" / "release_manifest.json"

    def _load_manifest(self) -> dict[str, Any]:
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ClientReleaseError(f"Release Manifest không đọc được: {type(exc).__name__}") from exc
        if not isinstance(data, dict) or int(data.get("schema_version", 0)) != 1:
            raise ClientReleaseError("Release Manifest sai schema.")
        if data.get("product_id") != self.app.identity.product_id:
            raise ClientReleaseError("Release Manifest không khớp product_id.")
        if self.app.identity.name == "LUNA Voice Studio" and not is_frozen_client():
            # Source Voice shares the Story contract but has its own patch version.
            data = dict(data, version=self.app.identity.version, product=self.app.identity.name)
        if data.get("version") != self.app.identity.version:
            raise ClientReleaseError("Release Manifest không khớp application version.")
        return data

    @staticmethod
    def _match_any(rel: str, patterns: list[str]) -> bool:
        rel = rel.replace("\\", "/")
        return any(fnmatch.fnmatch(rel, pattern) for pattern in patterns)

    def verify_program_files(self) -> dict[str, Any]:
        root = program_root()
        required = [str(v) for v in self._manifest.get("required_program_files", [])]
        missing = [item for item in required if not (root / item).exists()]
        if missing:
            raise ClientReleaseError("Client Release thiếu PROGRAM FILES bắt buộc: " + ", ".join(missing[:8]))

        forbidden = {str(v).lower() for v in self._manifest.get("forbidden_runtime_packages", [])}
        requirement_file = root / "requirements-runtime.txt"
        requirements = requirement_file.read_text(encoding="utf-8", errors="replace").lower() if requirement_file.is_file() else ""
        bad_packages = sorted(pkg for pkg in forbidden if pkg in requirements)
        if bad_packages:
            raise ClientReleaseError("Runtime manifest chứa package bị cấm: " + ", ".join(bad_packages))

        protected = Path(self.app.paths.user_data).resolve(strict=False)
        resource_root = root.resolve(strict=False)
        if protected == resource_root or resource_root in protected.parents or protected in resource_root.parents:
            raise ClientReleaseError("USER DATA và PROGRAM FILES không được chồng lấn.")

        policy=self._manifest.get("runtime", {}).get("fixed_webview2")
        evergreen=policy=="evergreen_if_missing" and self.app.identity.name=="LUNA Voice Studio"
        if is_frozen_client() and os.name == "nt":
            if evergreen:
                from .runtime import system_webview2_available
                if not system_webview2_available():
                    raise ClientReleaseError("Thiếu Microsoft WebView2. Chạy lại Setup khi có Internet.")
            elif not bundled_webview2_root().is_dir():
                raise ClientReleaseError("Client Release thiếu bundled Fixed WebView2 Runtime.")

        return {
            "status": "PASS",
            "frozen_client": is_frozen_client(),
            "program_root": str(root),
            "install_root": str(install_root()),
            "required_files": len(required),
            "bundled_webview2": bundled_webview2_root().is_dir(),
            "webview_policy": policy,
            "user_data_separate": True,
            "forbidden_runtime_packages": sorted(forbidden),
        }

    def start(self) -> None:
        self._manifest = self._load_manifest()
        self._verification = self.verify_program_files()
        self._started = True

    def stop(self) -> None:
        self._started = False

    def update_boundary(self) -> dict[str, Any]:
        policy = dict(self._manifest.get("update_policy") or {})
        return {
            "program_files_replaceable": bool(policy.get("replace_program_files", False)),
            "user_data_must_survive": bool(policy.get("preserve_user_data", True)),
            "workspace_must_survive": bool(policy.get("preserve_workspace", True)),
            "database_backup_before_migration": bool(policy.get("backup_database_before_migration", True)),
            "program_root": str(program_root()),
            "user_data_root": str(self.app.paths.user_data),
        }

    def cleaner_contract(self) -> dict[str, Any]:
        return {
            "protected_user_data": list(self._manifest.get("protected_user_data", [])),
            "disposable_user_data": list(self._manifest.get("disposable_user_data", [])),
            "required_program_files": list(self._manifest.get("required_program_files", [])),
        }

    def health_snapshot(self) -> dict[str, Any]:
        return {
            "ready": self._started,
            "mode": ("windows_client" if os.name == "nt" else "macos_client") if is_frozen_client() else "source_build",
            "verification": dict(self._verification),
            "update_boundary": self.update_boundary() if self._manifest else {},
        }
