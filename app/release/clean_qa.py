"""Technical test of the installed offline executable. No license/quality certification."""
from __future__ import annotations
import json, os, uuid, platform, time
from pathlib import Path
from .offline_voice import sha


def save_report(path, report):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp'); tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.replace(tmp,path)


def run_installed_qa(app,state,report_path):
    from app.voice.models import VoiceSynthesisRequest
    from app.voice.quality_gate import sample_for,inspect_wav
    from app.voice.studio_engine import merge_studio_wav
    if not state: raise RuntimeError('QA requires installed offline release')
    meta,core=state; report_path=Path(report_path).resolve()
    if report_path.exists():raise RuntimeError('QA report already exists; use new output directory')
    audio=report_path.parent/'audio';audio.mkdir(parents=True,exist_ok=False)
    report={'schema':1,'status':'RUNNING','build_id':meta['build_id'],'version':meta['version'],'bundle_sha256':meta['bundle_sha256'],'expected_voices':meta['voices'],'voices':[],'mixed':{'status':'PENDING'},'os':platform.platform(),'commercial_release_approved':False,'scope':'fresh installed technical WAV only; human listening and license review still required'}
    save_report(report_path,report)
    lib=app.services.get('voice_studio').provider('luna_voice'); completed=[]
    for i,vid in enumerate(meta['voices']):
        row={'id':vid,'status':'FAIL'};target=audio/f'{i+1:04d}.wav'
        try:
            entry=lib._entry(vid)
            if not entry or not entry.get('installed'):raise RuntimeError('Installed model/runtime not recognized')
            # Always generate fresh output even if local quality metadata says PASS.
            lib._verify_downloaded_voice(vid)
            text=sample_for(entry.get('language') or entry.get('locale'))
            request=VoiceSynthesisRequest(uuid.uuid4().hex,vid,str(entry.get('label') or vid),text,target,'wav',{'_luna_fresh_audio':True},600)
            result=lib.synthesize(request)
            if Path(result.output_path).resolve()!=target.resolve():raise RuntimeError('Unexpected output path')
            metrics=inspect_wav(target)
            row.update(status='PASS',engine=str(entry.get('provider') or ''),language=str(entry.get('language') or entry.get('locale') or ''),file='audio/'+target.name,sha256=sha(target),metrics=metrics,text=text)
            completed.append((target,row))
        except Exception as exc:
            target.unlink(missing_ok=True);row['error']=str(exc)[:1000]
        report['voices'].append(row);save_report(report_path,report)
    if len(completed)>=2:
        try:
            # Prefer distinct engine and language, never substitute speaker IDs.
            first=completed[0];second=max(completed[1:],key=lambda item:(item[1]['engine']!=first[1]['engine'],item[1]['language']!=first[1]['language']))
            output=audio/'mixed.wav';merge_studio_wav([(first[0],90),(second[0],0)],output)
            metrics=inspect_wav(output,max_duration=None)
            report['mixed']={'status':'PASS','ids':[first[1]['id'],second[1]['id']],'cross_engine':first[1]['engine']!=second[1]['engine'],'cross_language':first[1]['language']!=second[1]['language'],'sha256':sha(output),'file':'audio/mixed.wav','metrics':metrics}
        except Exception as exc:report['mixed']={'status':'FAIL','error':str(exc)[:1000]}
    else:report['mixed']={'status':'NOT_TESTED','reason':'Fewer than two successful voices'}
    report['status']='PASS_TECHNICAL' if completed and len(completed)==len(meta['voices']) and report['mixed']['status']=='PASS' else 'BLOCKED'
    report['finished_at']=time.time();save_report(report_path,report)
    return 0 if report['status']=='PASS_TECHNICAL' else 1
