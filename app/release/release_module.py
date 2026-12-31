from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class ClientReleaseModule:
    descriptor = ModuleDescriptor(
        module_id="client_release",
        display_name="Windows Client Release",
        version="0.25.0",
        dependencies=("core", "security", "data_safety"),
        capabilities=(
            "bundled_python_runtime",
            "bundled_webview2_runtime",
            "windows_metadata",
            "standard_user_data",
            "immutable_program_files",
            "update_preserves_user_data",
            "release_manifest",
            "clean_machine_contract",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Client Release contract not verified"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Windows Client Release contract verified"

    def health(self) -> ModuleHealth:
        return ModuleHealth(self._state, self._message, self.service.health_snapshot())

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Client Release contract stopped"
