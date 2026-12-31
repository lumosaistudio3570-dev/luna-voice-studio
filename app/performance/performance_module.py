from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class PerformanceModule:
    descriptor = ModuleDescriptor(
        module_id="performance",
        display_name="Performance + Long Session",
        version="0.23.0",
        dependencies=("security", "voice"),
        capabilities=(
            "runtime_metrics", "sqlite_tuning", "query_indexes", "wal_maintenance",
            "long_session_guard", "resource_profile", "ui_visibility_policy",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Performance service is not initialized"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Performance + long-session tuning active"

    def health(self) -> ModuleHealth:
        return ModuleHealth(
            self._state,
            self._message,
            self.service.health_snapshot() if self._state == ModuleState.READY else {},
        )

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Performance service stopped"
