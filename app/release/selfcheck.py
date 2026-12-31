from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from .runtime import bundled_webview2_root, is_frozen_client, standard_user_data_root


def run_client_self_check() -> int:
    """Frozen-client local smoke used by the Windows release builder.

    It deliberately does not call network/AI/voice providers. It proves that a
    built EXE can open its database/module graph and local Voice services under
    standard-user Unicode/space paths with no AI credential.
    """
    result: dict[str, object] = {"time": time.time(), "version": "0.25.0", "ok": False}
    app = None
    try:
        if is_frozen_client() and bundled_webview2_root() is None:
            raise RuntimeError("bundled Fixed WebView2 Runtime missing")
        from app.bootstrap import bootstrap_application

        data_root = standard_user_data_root()
        temp_parent = data_root / "temp"
        temp_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="Client Self Check - Đường dẫn có dấu - ", dir=temp_parent) as td:
            base = Path(td)
            app = bootstrap_application(data_override=base / "Dữ liệu ứng dụng")
            app.start()
            release = app.services.get("client_release").health_snapshot()
            if not release.get("ready"):
                raise RuntimeError("client_release module is not ready")
            if not app.database.integrity_ok():
                raise RuntimeError("database integrity check failed")
            for service_id in ("story_projects", "voice_studio", "desktop_shell"):
                if app.services.try_get(service_id) is None:
                    raise RuntimeError(f"required local service missing: {service_id}")
            workspace = app.services.get("workspace_manager")
            ws_path = base / "Tài liệu của Khách Hàng" / "LUNA Voice Workspace"
            ws = workspace.create_workspace("Kiểm tra Client Unicode", ws_path)
            if Path(ws["path"]).resolve() != ws_path.resolve():
                raise RuntimeError("workspace Unicode path mismatch")
            app.services.get("desktop_shell").prepare()
            result.update({
                "ok": True,
                "frozen": is_frozen_client(),
                "webview2_bundled": bool(bundled_webview2_root()),
                "workspace_unicode_spaces": True,
                "voice_local_ready": True,
                "ai_credentials_required": False,
            })
            # Đóng database trước khi TemporaryDirectory dọn dẹp (Windows không xóa được file đang mở).
            app.shutdown()
            result["clean_shutdown"] = True
            result["remaining_processes"] = app.processes.tracked_count()
            app = None
        return 0
    except Exception as exc:
        result.update({"error_type": type(exc).__name__, "message": str(exc)[:1200]})
        return 51
    finally:
        if app is not None:
            try:
                app.shutdown()
                result["clean_shutdown"] = True
                result["remaining_processes"] = app.processes.tracked_count()
            except Exception:
                result["clean_shutdown"] = False
        try:
            log_dir = standard_user_data_root() / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "client-self-check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
