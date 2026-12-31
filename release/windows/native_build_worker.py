"""Headless publisher worker: no Tk import, no approval of untested releases."""
from __future__ import annotations
import argparse, os, sys, traceback, datetime
from pathlib import Path
from build_center import ROOT, build, version, configure_utf8_output, read
from auto_prepare import prepare

def execute(action, *, root=ROOT, prepare_fn=prepare, build_fn=build, log=print):
    v,p=version(root)
    log(f'LUNA {v} / PATCH {p:03d}')
    values=prepare_fn(root,log=log,status=lambda key,state:log(f'{key}: {state}'))
    if action=='prepare':
        if Path(values.get('bundle','')).name=='local_qa_bundle':
            report=Path(root)/'RELEASE_EXE/Local_Collection_Report.json'
            if report.is_file():
                data=read(report)
                log(f'LUNA_COVERAGE included={len(data["voices"])} omitted={len(data["omitted_installed_voices"])} issues={len(data["issues"])}')
            log('LUNA_LOCAL_QA_ONLY')
        if Path(values.get('bundle','')).name=='on_demand_qa_bundle':
            report=read(Path(root)/'RELEASE_EXE/On_Demand_Report.json')
            log(f'LUNA_ON_DEMAND catalog={report["visible_voice_count"]} preinstalled=0')
        log('LUNA_PREPARE_OK');return 0
    if action!='build':raise ValueError('Unknown action')
    output=build_fn(root,values['bundle'],values['webview'],values['iscc'],values['output'],log=log)
    log(f'QA candidate: {output}')
    log('LUNA_BUILD_QA_OK');return 0

def main():
    configure_utf8_output()
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['prepare','build']);a=parser.parse_args()
    # Persist the entire worker log, including preparation failures and direct builds.
    folder=ROOT/'RELEASE_EXE'/'BUILD_DIAGNOSTICS'
    try:folder.mkdir(parents=True,exist_ok=True)
    except OSError:folder=None
    path=folder/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-'+a.action+'.log') if folder else None
    def log(s):
        print(s,flush=True)
        if path:
            try:
                with path.open('a',encoding='utf-8',errors='backslashreplace') as f:f.write(str(s)+'\n')
            except OSError:pass
    # Separate launcher and native GUI share a single publisher lock per project.
    try:
        from build_diagnostics import publisher_lock
        with publisher_lock(ROOT):
            rc=execute(a.action,log=log)
        if path:log('Full worker log: '+str(path))
        return rc
    except Exception as exc:
        log('BLOCKED: '+str(exc));log(traceback.format_exc())
        if path:log('Full worker log: '+str(path))
        return 1
if __name__=='__main__':raise SystemExit(main())
