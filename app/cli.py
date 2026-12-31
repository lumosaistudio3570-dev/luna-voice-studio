"""Đọc văn bản bằng dòng lệnh, không mở cửa sổ. Cùng engine, cùng kho giọng với giao diện.

  --danh-sach [từ khoá]                      liệt kê giọng
  --doc <tệp .txt> --giong <tên> --ra <.wav>  đọc tệp; tự tải giọng nếu chưa có
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
import unicodedata
from pathlib import Path


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower()).replace("đ", "d")
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def _say(message: str) -> None:
    if sys.stdout is not None:
        try:
            print(message, flush=True)
        except UnicodeEncodeError:
            print(message.encode("ascii", "replace").decode(), flush=True)


def find_voice(voices, wanted: str):
    key = _plain(wanted)
    exact = [v for v in voices if v.voice_id == wanted or _plain(v.name) == key]
    return (exact or [v for v in voices if key and key in _plain(v.name)] or [None])[0]


def wait(check, done, failed, timeout: float, label: str):
    deadline, last = time.time() + timeout, ""
    while time.time() < deadline:
        row = check()
        message = f"{row.get('progress', '')} {row.get('message', '')}".strip()
        if message and message != last:
            _say("  " + message)
            last = message
        if row.get("status") in done:
            return row
        if row.get("status") in failed:
            raise RuntimeError(row.get("error") or row.get("last_error") or row.get("message") or label + " thất bại")
        time.sleep(0.5)
    raise TimeoutError(label + " quá thời gian chờ")


def read_text(app, text: str, wanted: str, out: Path) -> dict:
    studio = app.services.get("voice_studio")
    library = studio.provider("luna_voice")
    voice = find_voice(library.list_voices(), wanted)
    if voice is None:
        raise ValueError(f"Không tìm thấy giọng: {wanted}")
    _say(f"Giọng: {voice.name} ({voice.locale})")
    job = library.install_voice_async(voice.voice_id)
    wait(lambda: library.install_status(job.get("job_id", "")), {"COMPLETED"}, {"FAILED"}, 3600, "Tải giọng")
    library.list_voices(force_refresh=True)
    started = time.time()
    run = studio.quick_start("", {"source_kind": "text", "text": text, "provider_id": "luna_voice", "voice_id": voice.voice_id})
    done = wait(lambda: studio.quick_status(run["run_id"]), {"COMPLETED"}, {"FAILED", "CANCELLED"}, 3600, "Tạo audio")
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(done["output_path"], out)
    _say(f"Xong: {out} ({out.stat().st_size / 1024:.0f} KB, làm trong {time.time() - started:.1f} giây)")
    return done


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="LUNA Voice Studio", description="Đọc văn bản thành giọng nói bằng dòng lệnh.")
    p.add_argument("--danh-sach", nargs="?", const="", metavar="TỪ_KHOÁ", help="liệt kê giọng")
    p.add_argument("--doc", type=Path, metavar="TỆP", help="tệp văn bản UTF-8")
    p.add_argument("--giong", metavar="TÊN", help="tên giọng hoặc mã giọng")
    p.add_argument("--ra", type=Path, metavar="WAV", help="tệp WAV xuất ra")
    a = p.parse_args(argv)
    if a.danh_sach is None and not (a.doc and a.giong and a.ra):
        p.error("cần --danh-sach, hoặc đủ --doc, --giong, --ra")
    from app.core.single_instance import AlreadyRunningError
    from app.bootstrap import bootstrap_application
    app = None
    try:
        app = bootstrap_application(app_mode="voice")
        app.start()
        ws = app.services.get("workspace_manager")
        if ws.first_run_required():
            ws.create_workspace("LUNA Voice Workspace", str(Path(app.paths.user_data) / "VoiceStandaloneWorkspace"))
        if a.danh_sach is not None:
            key = _plain(a.danh_sach)
            rows = [v for v in app.services.get("voice_studio").provider("luna_voice").list_voices()
                    if key in _plain(f"{v.name} {v.locale} {v.language}")]
            for v in rows:
                _say(f"{v.locale}\t{v.name}\t{v.voice_id}")
            _say(f"{len(rows)} giọng")
            return 0
        read_text(app, a.doc.read_text(encoding="utf-8-sig"), a.giong, a.ra.expanduser().resolve())
        return 0
    except AlreadyRunningError:
        _say("LUNA Voice Studio đang mở. Hãy đóng cửa sổ trước khi dùng dòng lệnh.")
        return 20
    except Exception as exc:
        _say(f"Lỗi: {exc}")
        return 1
    finally:
        if app is not None:
            app.shutdown()
