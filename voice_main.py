from __future__ import annotations
import ctypes, os, sys
from pathlib import Path

if sys.platform=='darwin':
    # Everything below reads one per-user data root; on macOS that is Application Support.
    os.environ.setdefault('LOCALAPPDATA',str(Path.home()/'Library'/'Application Support'))

def _show(message):
    if sys.platform=='darwin':
        import subprocess
        try:
            subprocess.run(['/usr/bin/osascript','-e','on run argv','-e','display alert "LUNA Voice Studio" message (item 1 of argv)','-e','end run',message],timeout=300,check=True); return
        except Exception: pass
    if os.name=='nt':
        try: ctypes.windll.user32.MessageBoxW(None,message,'LUNA Voice Studio',0x10); return
        except Exception: pass
    print('[LUNA Voice] '+message,file=sys.stderr)

def main(splash=None):
    from app.release import configure_client_process, early_crash_log
    from app.core.single_instance import AlreadyRunningError
    from app.ui import NativeShellUnavailable
    configure_client_process(); app=None
    qa_report=None
    qa_mode=sys.argv[1] if len(sys.argv)>1 else ''
    if qa_mode in ('--offline-qa','--on-demand-catalog-qa'):
        if len(sys.argv)!=3 or not getattr(sys,'frozen',False) or os.name!='nt': return 40
        qa_report=Path(sys.argv[2]).resolve()
    try:
        from app.release.offline_voice import prepare, verify_local
        offline_state=prepare()
        if qa_report is not None and not offline_state:return 41
        on_demand=bool(offline_state and offline_state[0].get('scope')=='ON_DEMAND_QA')
        if qa_report is not None and on_demand!=(qa_mode=='--on-demand-catalog-qa'):return 41
        from app.bootstrap import bootstrap_application
        qa_data=(offline_state[1].parent/'VoiceStudioOnDemandQA') if on_demand else ((offline_state[1].parent.parent/'VoiceStudioQA'/offline_state[0]['build_id']) if offline_state else None)
        app=bootstrap_application(data_override=qa_data,app_mode='voice'); app.start()
        # Standalone Voice should work immediately without first-run Story wizard.
        ws=app.services.get('workspace_manager')
        if ws.first_run_required():
            target=Path(app.paths.user_data)/'VoiceStandaloneWorkspace'
            try: ws.create_workspace('LUNA Voice Workspace',str(target))
            except Exception: pass
        if qa_report is not None:
            if on_demand:
                from app.release.on_demand_voice import catalog_qa
                return catalog_qa(app,offline_state,qa_report)
            from app.release.clean_qa import run_installed_qa
            return run_installed_qa(app,offline_state,qa_report)
        if not on_demand:verify_local(app,offline_state)
        shell=app.services.get('desktop_shell')
        if splash is not None:
            shell.startup_splash=splash
            splash.signal('interface')
        shell.run(); return 0
    except AlreadyRunningError:
        if splash is not None:splash.finish()
        if qa_report is not None:return 20
        _show('Một ứng dụng LUNA đang dùng cùng dữ liệu. Hãy đóng cửa sổ đó trước.'); return 20
    except NativeShellUnavailable as exc:
        if splash is not None:splash.finish()
        early_crash_log('VOICE_SHELL_UNAVAILABLE',exc)
        if qa_report is None:_show(str(exc))
        return 31
    except Exception as exc:
        if splash is not None:splash.finish()
        early_crash_log(type(exc).__name__,exc)
        if qa_report is None:_show(f'Không thể mở LUNA Voice Studio.\\n\\n{type(exc).__name__}: {exc}')
        return 32
    finally:
        if splash is not None:splash.finish()
        if app is not None: app.shutdown()
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--native-splash':
        from app.startup_splash import child_main
        raise SystemExit(child_main(sys.argv[2:]))
    if len(sys.argv)>1 and sys.argv[1] in ('--danh-sach','--doc','--giong','--ra','--help','-h'):
        from app.release import configure_client_process
        from app.cli import main as cli_main
        work=os.getcwd(); configure_client_process(); os.chdir(work)
        raise SystemExit(cli_main(sys.argv[1:]))
    splash=None
    if not sys.argv[1:]:
        from app.startup_splash import NativeSplash
        splash=NativeSplash.start()
    try:
        from luna_runtime_bootstrap import ensure_desktop_runtime
        runtime_exit = ensure_desktop_runtime(__file__, on_repair=splash.finish if splash is not None else None)
        if runtime_exit is not None:raise SystemExit(runtime_exit)
        raise SystemExit(main(splash))
    finally:
        if splash is not None:splash.finish()
