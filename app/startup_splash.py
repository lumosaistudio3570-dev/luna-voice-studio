"""Independent, optional native startup UI. No network or voice imports."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from threading import RLock

MIN_VISIBLE = 1.8
MAX_VISIBLE = 45.0


def resource_root():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))


def read_json(path):
    try:
        v = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def preferences():
    root = resource_root()
    local = Path(os.environ.get('LOCALAPPDATA') or Path.home())
    meta = read_json(root / 'config/offline_release.json') if getattr(sys, 'frozen', False) else {}
    if meta.get('scope') == 'ON_DEMAND_QA':
        data = local / 'LUNA/VoiceStudioOnDemandQA'
    elif re.fullmatch('[0-9a-f]{20}', str(meta.get('build_id', ''))):
        data = local / 'LUNA/VoiceStudioQA' / meta['build_id']
    else:
        data = local / 'LUNA Story Studio' if os.environ.get('LOCALAPPDATA') else local / '.luna_story_studio'
    settings = read_json(data / 'settings.json')
    a = settings.get('appearance'); a = a if isinstance(a, dict) else {}
    g = settings.get('general'); g = g if isinstance(g, dict) else {}
    v = str(read_json(root / 'config/voice_build_version.json').get('version', '3'))
    return {'enabled': a.get('welcome_enabled') is not False, 'reduced': a.get('reduced_effects') is True,
            'english': str(g.get('language','vi-VN')).lower().startswith('en'),
            'version': v if re.fullmatch(r'\d+(?:\.\d+){0,3}', v) else '3'}


def greeting(hour, english=False):
    i = 0 if hour < 5 else 1 if hour < 12 else 2 if hour < 14 else 3 if hour < 18 else 4
    vi = [('Chào mừng bạn đến với LUNA!', 'Chúc bạn những phút giây sáng tạo thật tuyệt vời.'),
          ('Chào buổi sáng!', 'Chúc bạn một ngày tràn đầy năng lượng và cảm hứng.'),
          ('Chào buổi trưa!', 'Chúc bạn một buổi trưa vui vẻ và làm việc hiệu quả.'),
          ('Chào buổi chiều!', 'Chúc bạn biến những ý tưởng tuyệt vời thành giọng nói.'),
          ('Chào buổi tối!', 'Chúc bạn một buổi tối thư giãn và đầy cảm hứng.')]
    en = [('Welcome to LUNA!', 'Wishing you a peaceful and inspiring creative session.'),
          ('Good morning!', 'Wishing you a day filled with energy and inspiration.'),
          ('Enjoy your midday!', 'Wishing you a refreshing and productive midday.'),
          ('Good afternoon!', 'May your ideas find their perfect voice today.'),
          ('Good evening!', 'Wishing you a relaxing evening filled with inspiration.')]
    return (en if english else vi)[i]


def log_status(message):
    if os.name != 'nt':return
    try:
        root=Path(os.environ['LOCALAPPDATA'])/'LUNA/Startup';root.mkdir(parents=True,exist_ok=True)
        p=root/'native_splash.log'
        if p.exists() and p.stat().st_size>256*1024:p.unlink()
        with p.open('a',encoding='utf-8') as f:f.write(time.strftime('%Y-%m-%d %H:%M:%S')+' '+message+'\n')
    except OSError:pass
    except KeyError:pass


class NativeSplash:
    def __init__(self, process, directory):
        self.process, self.directory = process, directory
        self.lock = RLock()
        self.closed = False

    @classmethod
    def start(cls, *, allow_non_windows=False):
        if os.name != 'nt' and not allow_non_windows:
            return None
        directory = None
        try:
            prefs = preferences()
            if not prefs['enabled']:
                log_status('Disabled in preferences');return None
            directory = tempfile.TemporaryDirectory(prefix='luna-welcome-')
            session = Path(directory.name)
            (session/'prefs.json').write_text(json.dumps(prefs), encoding='utf-8')
            args = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, str(resource_root()/'voice_main.py')]
            env = os.environ.copy()
            if getattr(sys, 'frozen', False): env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
            proc = subprocess.Popen([*args, '--native-splash', str(session), str(os.getpid())],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), env=env)
            log_status("Native helper started")
            return cls(proc, directory)
        except Exception as exc:
            log_status("Fallback: "+type(exc).__name__)
            if directory is not None:directory.cleanup()
            return None  # existing WebView welcome remains the fallback

    def signal(self, stage):
        with self.lock:
            if self.closed or self.process.poll() is not None: return
            try:
                p = Path(self.directory.name)/'stage'
                tmp = p.with_suffix('.tmp'); tmp.write_text(stage, encoding='ascii'); os.replace(tmp,p)
            except OSError: pass

    def finish(self, ready=False):
        with self.lock:
            if self.closed: return
            self.signal('ready' if ready else 'close')
            try:
                self.process.wait(timeout=3.5 if ready else 0.6)
            except subprocess.TimeoutExpired:
                try: self.process.terminate(); self.process.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired): pass
            finally:
                self.closed = True
                shown=(Path(self.directory.name)/'shown').exists()
                log_status(f'Native helper finished: shown={shown}, exit={self.process.returncode}, ready={ready}')
                try: self.directory.cleanup()
                except OSError: pass


def parent_alive(pid):
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]; k.OpenProcess.restype = wintypes.HANDLE
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]; k.WaitForSingleObject.restype = wintypes.DWORD
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k.OpenProcess(0x100000, False, pid)
        if not handle: return False
        try: return k.WaitForSingleObject(handle, 0) == 258
        finally: k.CloseHandle(handle)
    try: os.kill(pid,0); return True
    except ProcessLookupError: return False
    except PermissionError: return True


def show_native(session, pid):
    if os.name == "nt":
        from app.startup_splash_win import show
        return show(session, pid, read_json(Path(session)/"prefs.json"), resource_root(), greeting, parent_alive, MIN_VISIBLE, MAX_VISIBLE)
    # Non-Windows visual/lifecycle test harness. Frozen Windows build excludes Tk.
    import tkinter as tk
    from math import sin, pi
    session = Path(session)
    prefs = read_json(session/'prefs.json'); english = prefs.get('english', False); reduced = prefs.get('reduced', False)
    root = tk.Tk(); root.withdraw(); root.title('LUNA Voice Studio'); root.overrideredirect(True)
    root.attributes('-topmost', True)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w, h = min(720, sw-32), min(460, sh-48)
    if w != 720 or h != 460: root.destroy(); return 0  # QA harness only
    root.geometry(f'{w}x{h}+{(sw-w)//2}+{(sh-h)//2}')
    c = tk.Canvas(root, width=w,height=h,highlightthickness=0,bg='#041324'); c.pack(fill='both',expand=True)
    cx=w/2; scale=h/460
    # Same local artwork as Windows, rendered by Tk for cross-platform QA.
    background = tk.PhotoImage(file=str(resource_root()/'app/ui/assets/brand/luna-native-background.png'))
    c.create_image(cx,h/2,image=background)
    def txt(y,s,size,color='#eaf8ff',weight='normal'):
        return c.create_text(cx,y*scale,text=s,fill=color,font=('Segoe UI',max(9,round(size*scale)),weight),width=w-50,justify='center')
    hello,wish=greeting(time.localtime().tm_hour,english)
    txt(322,hello,18,weight='bold');txt(350,wish,11,'#c1dff0')
    bar_y=382*scale; left=cx-132;right=cx+132
    c.create_line(left,bar_y,right,bar_y,fill='#24445a',width=3,capstyle='round')
    bar=c.create_line(left,bar_y,left+55,bar_y,fill='#65d5ff',width=3,capstyle='round')
    status=txt(405,'Starting LUNA Core…' if english else 'Đang khởi tạo LUNA Core…',10,'#a6c9e0')
    txt(438,'V'+str(prefs.get('version','3')),9,'#7098b0')
    skip=tk.Button(root,text='Skip  ›' if english else 'Bỏ qua  ›',command=root.destroy,relief='flat',bg='#102b42',fg='#c0e8ff',activebackground='#174d70',activeforeground='white',font=('Segoe UI',9),takefocus=True,cursor='hand2')
    skip.place(relx=1,x=-14,y=14,anchor='ne');root.bind('<Escape>',lambda _:root.destroy())
    root.deiconify(); root.update_idletasks(); root.lift()
    start=time.monotonic(); stage='';ready_at=None
    try: (session/'shown').touch()
    except OSError: pass
    def tick():
        nonlocal stage,ready_at
        t=time.monotonic()-start
        try: new=(session/'stage').read_text(encoding='ascii')
        except OSError: new=stage
        if new=='close' or t>=MAX_VISIBLE or not parent_alive(pid): root.destroy();return
        if new!=stage:
            stage=new
            if stage=='interface':c.itemconfigure(status,text='Preparing your studio…' if english else 'Đang chuẩn bị giao diện…')
            if stage=='ready':
                c.itemconfigure(status,text='Your studio is ready.' if english else 'Không gian sáng tạo đã sẵn sàng.');ready_at=t
        if ready_at is not None:
            c.coords(bar,left,bar_y,right,bar_y)
            if t>=max(MIN_VISIBLE if not reduced else 0,ready_at+.12): root.destroy();return
        elif not reduced:
            x=left+(right-left-55)*(.5+.5*sin(t*2-pi/2));c.coords(bar,x,bar_y,x+55,bar_y)
        root.after(60,tick)
    root.after(30,tick);root.mainloop();return 0


def child_main(args):
    if len(args)!=2: return 2
    try:return show_native(args[0],int(args[1]))
    except Exception as exc:
        log_status("Native helper error: "+type(exc).__name__+": "+str(exc)[:300]);return 1
