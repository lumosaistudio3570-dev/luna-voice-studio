"""Win32 GDI startup window: no WebView, Tcl/Tk, or third-party packages."""
from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import time
from pathlib import Path


def show(session, pid, prefs, root_path, greeting, parent_alive, min_visible, max_visible):
    user=C.WinDLL('user32',use_last_error=True);gdi=C.WinDLL('gdi32',use_last_error=True);kernel=C.WinDLL('kernel32',use_last_error=True)
    H=W.HANDLE; LRESULT=C.c_ssize_t; UINT_PTR=C.c_size_t
    WNDPROC=C.WINFUNCTYPE(LRESULT,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
    class WNDCLASS(C.Structure):
        _fields_=[('style',W.UINT),('lpfnWndProc',WNDPROC),('cbClsExtra',C.c_int),('cbWndExtra',C.c_int),('hInstance',H),('hIcon',H),('hCursor',H),('hbrBackground',H),('lpszMenuName',W.LPCWSTR),('lpszClassName',W.LPCWSTR)]
    class PAINT(C.Structure):
        _fields_=[('hdc',H),('fErase',W.BOOL),('rcPaint',W.RECT),('fRestore',W.BOOL),('fIncUpdate',W.BOOL),('rgbReserved',W.BYTE*32)]
    def api(lib,name,result,*args):
        f=getattr(lib,name);f.restype=result;f.argtypes=list(args);return f
    default=api(user,'DefWindowProcW',LRESULT,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
    register=api(user,'RegisterClassW',W.ATOM,C.POINTER(WNDCLASS))
    unregister=api(user,'UnregisterClassW',W.BOOL,W.LPCWSTR,H)
    create=api(user,'CreateWindowExW',W.HWND,W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,C.c_int,C.c_int,W.HWND,H,H,C.c_void_p)
    destroy=api(user,'DestroyWindow',W.BOOL,W.HWND)
    show_window=api(user,'ShowWindow',W.BOOL,W.HWND,C.c_int);update=api(user,'UpdateWindow',W.BOOL,W.HWND)
    get_metric=api(user,'GetSystemMetrics',C.c_int,C.c_int)
    load_image=api(user,'LoadImageW',H,H,W.LPCWSTR,W.UINT,C.c_int,C.c_int,W.UINT)
    load_cursor=api(user,'LoadCursorW',H,H,C.c_void_p)
    begin=api(user,'BeginPaint',H,W.HWND,C.POINTER(PAINT));end=api(user,'EndPaint',W.BOOL,W.HWND,C.POINTER(PAINT))
    invalidate=api(user,'InvalidateRect',W.BOOL,W.HWND,C.POINTER(W.RECT),W.BOOL)
    set_timer=api(user,'SetTimer',UINT_PTR,W.HWND,UINT_PTR,W.UINT,C.c_void_p);kill_timer=api(user,'KillTimer',W.BOOL,W.HWND,UINT_PTR)
    post_quit=api(user,'PostQuitMessage',None,C.c_int)
    get_message=api(user,'GetMessageW',C.c_int,C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT)
    translate=api(user,'TranslateMessage',W.BOOL,C.POINTER(W.MSG));dispatch=api(user,'DispatchMessageW',LRESULT,C.POINTER(W.MSG))
    draw_text=api(user,'DrawTextW',C.c_int,H,W.LPCWSTR,C.c_int,C.POINTER(W.RECT),W.UINT)
    fill_rect=api(user,'FillRect',C.c_int,H,C.POINTER(W.RECT),H)
    get_module=api(kernel,'GetModuleHandleW',H,W.LPCWSTR)
    dc_create=api(gdi,'CreateCompatibleDC',H,H);dc_delete=api(gdi,'DeleteDC',W.BOOL,H)
    bitmap_create=api(gdi,'CreateCompatibleBitmap',H,H,C.c_int,C.c_int)
    select=api(gdi,'SelectObject',H,H,H);delete=api(gdi,'DeleteObject',W.BOOL,H)
    stretch=api(gdi,'StretchBlt',W.BOOL,H,C.c_int,C.c_int,C.c_int,C.c_int,H,C.c_int,C.c_int,C.c_int,C.c_int,W.DWORD)
    mode=api(gdi,'SetStretchBltMode',C.c_int,H,C.c_int)
    blit=api(gdi,'BitBlt',W.BOOL,H,C.c_int,C.c_int,C.c_int,C.c_int,H,C.c_int,C.c_int,W.DWORD)
    font_create=api(gdi,'CreateFontW',H,*([C.c_int]*5),*([W.DWORD]*8),W.LPCWSTR)
    text_color=api(gdi,'SetTextColor',W.DWORD,H,W.DWORD);bk_mode=api(gdi,'SetBkMode',C.c_int,H,C.c_int)
    brush_create=api(gdi,'CreateSolidBrush',H,W.DWORD)
    try:api(user,'SetProcessDPIAware',W.BOOL)()
    except Exception:pass
    dpi=96
    try:dpi=api(user,'GetDpiForSystem',W.UINT)() or 96
    except Exception:pass
    sw,sh=get_metric(0),get_metric(1);scale=min(max(1,dpi/96),max(.5,(sw-32)/720),max(.5,(sh-48)/460))
    if scale<.7:return 0
    w,h=round(720*scale),round(460*scale);s=lambda x:round(x*scale)
    english=bool(prefs.get('english'));reduced=bool(prefs.get('reduced'))
    hello,wish=greeting(time.localtime().tm_hour,english);version='V'+str(prefs.get('version','3'))
    bmp=load_image(None,str(Path(root_path)/'app/ui/assets/brand/luna-native-background.bmp'),0,0,0,0x2010)
    if not bmp:raise C.WinError(C.get_last_error())
    fonts={};brushes={};session=Path(session);stage='';start=time.monotonic();ready_at=None
    status='Starting LUNA Core…' if english else 'Đang khởi tạo LUNA Core…'
    def rgb(hex_color):
        r,g,b=bytes.fromhex(hex_color.lstrip('#'));return r|(g<<8)|(b<<16)
    def brush(color):
        if color not in brushes:brushes[color]=brush_create(rgb(color))
        return brushes[color]
    def rect(x,y,x2,y2):return W.RECT(s(x),s(y),s(x2),s(y2))
    def fill(dc,x,y,x2,y2,color):
        r=rect(x,y,x2,y2);fill_rect(dc,C.byref(r),brush(color))
    def txt(dc,text,x,y,x2,y2,size,color,bold=False):
        key=(size,bold)
        if key not in fonts:fonts[key]=font_create(-s(size),0,0,0,600 if bold else 400,0,0,0,1,0,0,5,0,'Segoe UI')
        old=select(dc,fonts[key]);bk_mode(dc,1);text_color(dc,rgb(color));r=rect(x,y,x2,y2)
        draw_text(dc,text,-1,C.byref(r),0x1|0x4|0x20|0x800) # center, middle, single-line, no prefix
        select(dc,old)
    def paint(hwnd):
        ps=PAINT();dest=begin(hwnd,C.byref(ps));buffer=None;src=None;back=None;old_back=None;old_src=None
        try:
            buffer=dc_create(dest);src=dc_create(dest);back=bitmap_create(dest,w,h)
            if not (buffer and src and back):return
            old_back=select(buffer,back);old_src=select(src,bmp);mode(buffer,4)
            stretch(buffer,0,0,w,h,src,0,0,720,460,0x00CC0020)
            txt(buffer,hello,24,301,696,338,24,'eef9ff',True);txt(buffer,wish,24,338,696,366,15,'c1dff0')
            fill(buffer,633,13,705,39,'102b42');txt(buffer,'Skip  ›' if english else 'Bỏ qua  ›',633,13,705,39,12,'c0e8ff')
            t=time.monotonic()-start
            if ready_at is not None:fill(buffer,228,380,492,384,'65d5ff')
            else:
                x=228+(0 if reduced else int((t*100)%211));fill(buffer,x,380,x+53,384,'65d5ff')
            txt(buffer,status,20,392,700,420,13,'a6c9e0');txt(buffer,version,20,426,700,449,11,'7098b0')
            blit(dest,0,0,w,h,buffer,0,0,0x00CC0020)
        finally:
            if old_src:select(src,old_src)
            if old_back:select(buffer,old_back)
            if back:delete(back)
            if src:dc_delete(src)
            if buffer:dc_delete(buffer)
            end(hwnd,C.byref(ps))
    @WNDPROC
    def wndproc(hwnd,msg,wp,lp):
        nonlocal stage,status,ready_at
        try:
            if msg==0x000F:paint(hwnd);return 0 # WM_PAINT
            if msg==0x0014:return 1 # WM_ERASEBKGND, double buffered
            if msg==0x0113:
                t=time.monotonic()-start
                try:new=(session/'stage').read_text(encoding='ascii')
                except OSError:new=stage
                if new=='close' or t>=max_visible or not parent_alive(pid):destroy(hwnd);return 0
                if new!=stage:
                    stage=new
                    if stage=='interface':status='Preparing your studio…' if english else 'Đang chuẩn bị giao diện…'
                    if stage=='ready':status='Your studio is ready.' if english else 'Không gian sáng tạo đã sẵn sàng.';ready_at=t
                if ready_at is not None and t>=max(0 if reduced else min_visible,ready_at+.12):destroy(hwnd);return 0
                invalidate(hwnd,None,False);return 0
            if msg==0x0100 and wp==27:destroy(hwnd);return 0
            if msg==0x0202: # mouse release inside Skip
                x=C.c_short(lp&0xffff).value;y=C.c_short((lp>>16)&0xffff).value
                if s(633)<=x<=s(705) and s(13)<=y<=s(39):destroy(hwnd);return 0
            if msg==0x0010:destroy(hwnd);return 0
            if msg==0x0002:kill_timer(hwnd,1);post_quit(0);return 0
        except Exception:
            if msg!=0x0002:destroy(hwnd)
            return 0
        return default(hwnd,msg,wp,lp)
    instance=get_module(None);clsname='LUNA_Native_Welcome_034'
    wc=WNDCLASS(0,wndproc,0,0,instance,None,load_cursor(None,C.c_void_p(32512)),None,None,clsname)
    hwnd=None;registered=False
    try:
        if not register(C.byref(wc)):raise C.WinError(C.get_last_error())
        registered=True
        hwnd=create(0x00000008|0x00000080,clsname,'LUNA Voice Studio',0x80000000,(sw-w)//2,(sh-h)//2,w,h,None,None,instance,None)
        if not hwnd:raise C.WinError(C.get_last_error())
        show_window(hwnd,5);update(hwnd);start=time.monotonic()
        (session/'shown').touch()
        if not set_timer(hwnd,1,60,None):raise C.WinError(C.get_last_error())
        msg=W.MSG();result=get_message(C.byref(msg),None,0,0)
        while result>0:
            translate(C.byref(msg));dispatch(C.byref(msg));result=get_message(C.byref(msg),None,0,0)
        return 0 if result==0 else 1
    finally:
        if hwnd:destroy(hwnd)
        if registered:unregister(clsname,instance)
        for obj in [bmp,*fonts.values(),*brushes.values()]:
            if obj:delete(obj)
