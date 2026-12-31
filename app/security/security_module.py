from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class SecurityModule:
    descriptor = ModuleDescriptor(
        module_id="security",
        display_name="Security + Privacy",
        version="0.22.0",
        dependencies=("data_safety", "voice"),
        capabilities=(
            "dom_native_boundary_hardening", "safe_path_policy", "subprocess_policy", "credential_redaction",
            "export_privacy_filter", "dependency_audit", "source_security_audit", "sanitized_errors",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Security hardening is not initialized"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Security + Privacy hardened"

    def health(self):
        return ModuleHealth(self._state, self._message, self.service.health_snapshot() if self._state == ModuleState.READY else {})

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Security + Privacy stopped"
