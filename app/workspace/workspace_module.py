from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class WorkspaceModule:
    descriptor = ModuleDescriptor(
        module_id="workspace",
        display_name="Workspace Experience",
        version="0.4.0",
        dependencies=("core",),
        capabilities=(
            "first_run",
            "multi_workspace",
            "recent_projects",
            "restore_last_view",
            "storage_overview",
            "safe_cleanup",
            "missing_relink",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Workspace service is not initialized"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Workspace service ready"

    def health(self) -> ModuleHealth:
        current = self.service.current_workspace() if self._state == ModuleState.READY else None
        return ModuleHealth(
            self._state,
            self._message,
            {
                "workspace_count": len(self.service.list_workspaces()) if self._state == ModuleState.READY else 0,
                "current_status": (current or {}).get("status", "none"),
            },
        )

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Workspace service stopped"
