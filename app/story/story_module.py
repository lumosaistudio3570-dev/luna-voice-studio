from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class StoryProjectsModule:
    descriptor = ModuleDescriptor(
        module_id="story_projects",
        display_name="Story Projects",
        version="0.7.0",
        dependencies=("core",),
        capabilities=(
            "multi_reference_projects",
            "read_only_reference_links",
            "story_configuration",
            "autosave_state",
            "project_versions",
            "compare_rollback",
            "project_duplicate",
            "restart_recovery",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Story Projects is not initialized"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Story Project System ready"

    def health(self) -> ModuleHealth:
        details = self.service.health_snapshot() if self._state == ModuleState.READY else {}
        return ModuleHealth(self._state, self._message, details)

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Story Projects stopped"
