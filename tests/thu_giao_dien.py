"""Mở giao diện thật từ mã nguồn, bấm nút thật, chụp màn hình. Chạy trên macOS (máy kiểm thử).

  python tests/thu_giao_dien.py <thư mục ảnh> [tệp WAV để thử phát]
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform == "darwin":
    os.environ.setdefault("LOCALAPPDATA", str(Path.home() / "Library" / "Application Support"))
OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
WAV = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
RESULT = {}


def shot(name):
    if sys.platform == "darwin":
        subprocess.run(["/usr/sbin/screencapture", "-x", str(OUT / f"{name}.png")], timeout=30)


def drive(shell):
    try:
        until = time.time() + 90
        while time.time() < until and not (shell._window and shell._window.events.loaded.is_set()):
            time.sleep(0.5)
        run = shell._window.run_js

        def js(expr):  # run_js: không dùng eval, đúng như lớp bảo mật (CSP) của trang yêu cầu
            raw = run("JSON.stringify(%s)" % expr)
            return json.loads(raw) if isinstance(raw, str) else raw

        time.sleep(4)
        shot("0-man-hinh-chao")
        js("(document.getElementById('oceanWelcomeSkip')||[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Bỏ qua'))||{click(){}}).click()")
        time.sleep(12)
        shot("1-mo-ung-dung")
        RESULT["cau_noi"] = js("LUNA.bridgeReady()")
        RESULT["nut"] = js("document.querySelectorAll('button').length")
        RESULT["bao_loi"] = js("[...document.querySelectorAll('.toast,[class*=toast]')].map(x=>x.textContent.trim()).filter(Boolean).slice(0,5)")
        run("window.__thu={};LUNA.call('voice_catalog',{provider_id:'luna_voice'}).then(r=>window.__thu.catalog=JSON.stringify(r).slice(0,300)).catch(e=>window.__thu.catalog='LOI '+e);1")
        if WAV:
            run("""(()=>{const a=document.createElement('audio');a.src=%s;a.onloadedmetadata=()=>window.__thu.audio='DOC DUOC '+a.duration;
                  a.onerror=()=>window.__thu.audio='LOI '+(a.error&&a.error.message);a.load();return 1})()""" % json.dumps(WAV.as_uri()))
        time.sleep(4)
        RESULT.update(js("window.__thu") or {})
        for i, label in enumerate(("Kho giọng", "Tạo audio", "Cài đặt"), 2):
            RESULT["bam " + label] = js("""(()=>{const b=[...document.querySelectorAll('button,[role=button],a')]
                .find(x=>x.offsetParent&&x.textContent.trim().startsWith(%s));if(!b)return 'KHONG THAY';b.click();return 'DA BAM'})()""" % json.dumps(label))
            time.sleep(5)
            shot(f"{i}-{label.replace(' ', '-')}")
        shell.bridge.window_toggle_maximize()
        time.sleep(3)
        shot("5-phong-to")
    except Exception as exc:
        RESULT["loi"] = f"{type(exc).__name__}: {exc}"
    finally:
        (OUT / "giao-dien.json").write_text(json.dumps(RESULT, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(RESULT, ensure_ascii=False, indent=2), flush=True)
        shell.bridge.window_close()


from app.bootstrap import bootstrap_application  # noqa: E402

app = bootstrap_application(app_mode="voice")
app.start()
ws = app.services.get("workspace_manager")
if ws.first_run_required():
    ws.create_workspace("LUNA Voice Workspace", str(Path(app.paths.user_data) / "VoiceStandaloneWorkspace"))
window = app.services.get("desktop_shell")
threading.Thread(target=drive, args=(window,), daemon=True).start()
window.run()
app.shutdown()
ok = not RESULT.get("loi") and RESULT.get("cau_noi") is True and not str(RESULT.get("catalog", "LOI")).startswith("LOI") and (not WAV or str(RESULT.get("audio", "")).startswith("DOC DUOC"))
raise SystemExit(0 if ok else 1)
