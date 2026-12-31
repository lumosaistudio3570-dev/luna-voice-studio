from __future__ import annotations

import json
import re
import sys
from urllib.parse import urlencode
from pathlib import Path
from threading import RLock

from .bridge import DesktopBridge


class NativeShellUnavailable(RuntimeError):
    pass


class NativeDesktopShell:
    """pywebview-backed shell; no HTTP server and no browser chrome is used."""

    def __init__(self, application, entry_path: Path, *, app_mode: str = "story") -> None:
        self.app = application
        self.entry_path = Path(entry_path).resolve()
        self.app_mode = "voice" if str(app_mode).lower() == "voice" else "story"
        self._window = None
        self.startup_splash = None
        self._webview = None
        self._prepared = False
        self._running = False
        self._maximized = False
        self._lock = RLock()
        self.bridge = DesktopBridge(
            application,
            window_action=self._window_action,
            choose_background=self._choose_background,
            choose_workspace_folder=self._choose_workspace_folder,
            choose_production_assets=self._choose_production_assets,
            choose_recovery_file=self._choose_recovery_file,
            choose_voice_text_file=self._choose_voice_text_file,
            choose_voice_batch_files=self._choose_voice_batch_files,
            choose_voice_sample_file=self._choose_voice_sample_file,
            choose_translation_save=self._choose_translation_save,
            startup_ready=self._startup_ready,
        )
        self.bridge._choose_gallery_files = self._choose_gallery_files

    def _startup_ready(self, ready):
        splash = self.startup_splash
        if splash is not None:
            splash.finish(ready=ready is True)

    def prepare(self) -> None:
        if not self.entry_path.is_file():
            raise FileNotFoundError(f"desktop UI entry not found: {self.entry_path}")
        if self.entry_path.suffix.lower() != ".html":
            raise ValueError("desktop UI entry must be an HTML document")
        self._prepared = True

    @staticmethod
    def runtime_available() -> bool:
        try:
            import webview  # noqa: F401
            return True
        except Exception:
            return False

    def _entry_url(self) -> str:
        url = self.entry_path.as_uri()
        if self.app_mode != "voice":
            return url
        # Only non-sensitive display preferences in the local URL fragment.
        version = "V3"
        try:
            data = json.loads((self.app.paths.program_root / "config" / "voice_build_version.json").read_text(encoding="utf-8"))
            candidate = str(data.get("version", ""))
            if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", candidate):
                version = candidate
        except (OSError, ValueError, AttributeError):
            pass
        return url + "#" + urlencode({
            "luna-voice": "1", "version": version,
            "welcome": "0" if self.app.settings.get("appearance.welcome_enabled", True) is False else "1",
            "motion": "0" if self.app.settings.get("appearance.reduced_effects", False) else "1",
            "lang": "en" if str(self.app.settings.get("general.language", "vi-VN")).lower().startswith("en") else "vi",
        })

    def run(self) -> None:
        if not self._prepared:
            self.prepare()
        try:
            import webview
        except Exception as exc:
            raise NativeShellUnavailable(
                "Thiếu desktop runtime 'pywebview' trong SOURCE BUILD. "
                "Client Release sẽ đóng gói runtime này; development runtime cần cài requirements-runtime.txt."
            ) from exc

        self._webview = webview
        title = "LUNA Voice Studio V3" if self.app_mode == "voice" else self.app.identity.name
        url = self._entry_url()
        window = webview.create_window(
            title,
            url=url,
            js_api=self.bridge,
            width=1440,
            height=900,
            min_size=(1080, 680),
            frameless=True,
            easy_drag=False,
            background_color="#020b18" if self.app_mode == "voice" else "#050713",
        )
        if sys.platform == "darwin":
            # evaluate_js wraps every script in eval(), which the page's CSP forbids in WKWebView.
            # The only caller is pywebview's own "return value to JavaScript" step; run it as plain script.
            window.evaluate_js = lambda script, callback=None: window.run_js(script)
        self._window = window
        with self._lock:
            self._running = True
        try:
            webview.start(debug=False, gui="edgechromium" if __import__("os").name == "nt" else None)
        finally:
            with self._lock:
                self._running = False
            self._window = None

    def _choose_background(self) -> str | None:
        window = self._window
        webview = self._webview
        if window is None or webview is None:
            return None
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=(
                "Ảnh (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp)",
                "Video (*.mp4;*.webm;*.m4v;*.mov)",
                "Tất cả tệp (*.*)",
            ),
        )
        if not result:
            return None
        return str(result[0])

    def _choose_gallery_files(self) -> list[str]:
        """Chọn nhiều ảnh/video cùng lúc cho Bộ nền."""
        if self._window is None or self._webview is None:
            return []
        result = self._window.create_file_dialog(
            self._webview.OPEN_DIALOG,
            allow_multiple=True,
            file_types=(
                "Ảnh và video (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.mp4;*.webm;*.m4v;*.mov)",
                "Ảnh (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp)",
                "Video (*.mp4;*.webm;*.m4v;*.mov)",
            ),
        )
        return [str(p) for p in result] if result else []

    def _choose_workspace_folder(self) -> str | None:
        window = self._window
        webview = self._webview
        if window is None or webview is None:
            return None
        result = window.create_file_dialog(webview.FOLDER_DIALOG, allow_multiple=False)
        if not result:
            return None
        return str(result[0])


    def _choose_translation_save(self) -> str | None:
        if self._window is None or self._webview is None:
            return None
        result = self._window.create_file_dialog(
            self._webview.SAVE_DIALOG, save_filename="ban_dich.txt",
            file_types=("Văn bản UTF-8 (*.txt)",),
        )
        return str(result[0]) if result else None

    def _choose_voice_text_file(self) -> str | None:
        window = self._window
        webview = self._webview
        if window is None or webview is None:
            return None
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=(
                "Kịch bản (*.txt;*.srt;*.vtt;*.md)",
                "Tệp văn bản (*.txt)",
                "Tất cả tệp (*.*)",
            ),
        )
        if not result:
            return None
        return str(result[0])

    def _choose_voice_batch_files(self) -> list[str]:
        if self._window is None or self._webview is None:
            return []
        result = self._window.create_file_dialog(self._webview.OPEN_DIALOG, allow_multiple=True,
            file_types=("Kịch bản (*.txt;*.srt;*.vtt;*.md)",))
        return [str(p) for p in result] if result else []

    def _choose_voice_sample_file(self) -> str | None:
        window = self._window
        webview = self._webview
        if window is None or webview is None:
            return None
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=(
                "Mẫu giọng (*.wav;*.mp3;*.m4a;*.aac;*.flac;*.ogg)",
                "Âm thanh (*.wav;*.mp3;*.m4a;*.aac;*.flac;*.ogg)",
                "Tất cả tệp (*.*)",
            ),
        )
        if not result:
            return None
        return str(result[0])

    def _choose_recovery_file(self) -> str | None:
        window = self._window
        webview = self._webview
        if window is None or webview is None:
            return None
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=(
                "Tệp cần Relink (*.txt;*.json;*.wav;*.mp3;*.m4a;*.aac;*.flac;*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.mp4;*.mov;*.webm;*.mkv;*.avi)",
                "Tất cả tệp (*.*)",
            ),
        )
        if not result:
            return None
        return str(result[0])

    def _choose_production_assets(self, allow_multiple: bool = True) -> list[str]:
        window = self._window
        webview = self._webview
        if window is None or webview is None:
            return []
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=bool(allow_multiple),
            file_types=(
                "Production assets (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.mp4;*.mov;*.webm;*.mkv;*.avi;*.wav;*.mp3;*.m4a;*.aac;*.flac)",
                "Tất cả tệp (*.*)",
            ),
        )
        if not result:
            return []
        return [str(item) for item in result]

    def _window_action(self, action: str):
        window = self._window
        if window is None:
            return self._maximized
        if action == "minimize":
            window.minimize()
        elif action == "toggle_maximize":
            if self._maximized:
                window.restore()
                self._maximized = False
            else:
                window.maximize()
                self._maximized = True
            return self._maximized
        elif action == "close":
            window.destroy()
        return self._maximized

    def request_close(self, *, from_shutdown: bool = False) -> None:
        window = self._window
        if window is not None and self._running and not from_shutdown:
            try:
                window.destroy()
            except Exception:
                pass
