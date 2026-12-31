from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class DataSafetyModule:
    descriptor = ModuleDescriptor(
        module_id="data_safety",
        display_name="Data Safety + Recovery",
        version="0.21.0",
        dependencies=("workspace", "story_projects", "voice"),
        capabilities=(
            "protected_user_data_policy", "pre_migration_backup", "settings_recovery", "database_recovery",
            "file_integrity_scan", "missing_changed_relink", "destructive_preview_confirm", "recovery_vault",
            "undo", "sanitized_activity_history", "sanitized_crash_reports", "checkpoint_recovery_audit",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Data Safety is not initialized"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Data Safety + Recovery ready"

    def health(self):
        return ModuleHealth(self._state, self._message, self.service.health_snapshot() if self._state == ModuleState.READY else {})

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Data Safety stopped"
