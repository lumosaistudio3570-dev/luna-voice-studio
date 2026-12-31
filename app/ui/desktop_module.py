from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class DesktopUIModule:
    """Lifecycle adapter for the native desktop presentation layer.

    Window creation remains explicit and blocking in ``NativeDesktopShell.run`` so
    the Core owns startup/shutdown while this module stays on the public module
    boundary.
    """

    descriptor = ModuleDescriptor(
        module_id="desktop_ui",
        display_name="LUNA Desktop UI",
        version="0.25.0",
        dependencies=("core",),
        capabilities=(
            "native_html_shell",
            "frameless_window",
            "appearance_preferences",
            "responsive_design_system",
            "product_journey",
            "adaptive_density",
            "dpi_accessibility_polish",
            "bundled_webview2_client_runtime",
        ),
    )

    def __init__(self, shell) -> None:
        self.shell = shell
        self._state = ModuleState.PLANNED
        self._message = "Desktop shell is not prepared"

    def start(self) -> None:
        self.shell.prepare()
        self._state = ModuleState.READY
        self._message = "Native HTML desktop shell prepared"

    def health(self) -> ModuleHealth:
        return ModuleHealth(
            self._state,
            self._message,
            {
                "engine": "pywebview",
                "entry": str(self.shell.entry_path),
                "native_only": True,
            },
        )

    def stop(self) -> None:
        self.shell.request_close(from_shutdown=True)
        self._state = ModuleState.STOPPED
        self._message = "Desktop shell stopped"
