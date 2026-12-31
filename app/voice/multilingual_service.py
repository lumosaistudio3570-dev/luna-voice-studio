from __future__ import annotations

import json
import re
import time
import uuid
import wave
from array import array
from pathlib import Path
from typing import Any

from app.security.policy import safe_error
from app.core.jobs import JobCancelled, JobPaused, JobInterrupted
from .quality_gate import inspect_wav
from . import output_folder
from .errors import VoiceConfigurationError
from .models import VoiceSynthesisRequest
from .audio import inspect_audio
from .multi_voice_service import MultiVoiceService, MultiVoiceError
from .studio_engine import normalize_studio_config, split_text_units, merge_studio_wav


class MultilingualVoiceService:
    """Deterministic N-language line-by-line reading.

    No language is hard-coded. Slot 1 reads line 1, slot 2 line 2 ... slot N line N,
    then the cycle repeats. The user supplies already arranged multilingual text and
    chooses a voice for each slot.
    """

    JOB_TYPE = "voice_multilingual_generate"
    MAX_LINES = 20000
    MAX_CHARS = 300000

    def __init__(self, app, studio) -> None:
        self.app = app
        self.studio = studio
        self.db = app.database
        self.events = app.events
        self._started = False

    @property
    def quick(self): return self.studio.quick

    def start(self) -> None:
        with self.db.transaction() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS voice_multilingual_runs (
                run_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL DEFAULT '',
                source_label TEXT NOT NULL DEFAULT '',
                source_text TEXT NOT NULL,
                status TEXT NOT NULL,
                slots_json TEXT NOT NULL DEFAULT '[]',
                settings_json TEXT NOT NULL DEFAULT '{}',
                total_lines INTEGER NOT NULL DEFAULT 0,
                completed_lines INTEGER NOT NULL DEFAULT 0,
                output_relpath TEXT NOT NULL DEFAULT '',
                metadata_relpath TEXT NOT NULL DEFAULT '',
                job_id TEXT NOT NULL DEFAULT '',
                last_error TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_voice_multilingual_project ON voice_multilingual_runs(project_id, created_at DESC);
            """)
        self.app.jobs.register_handler(self.JOB_TYPE, self._job_generate, resource_category="voice")
        self._started = True

    def stop(self) -> None: self._started = False

    @staticmethod
    def parse_lines(text: str, language_count: int) -> dict[str, Any]:
        count = int(language_count or 0)
        if count < 2 or count > 20: raise VoiceConfigurationError("Số ngôn ngữ phải từ 2 đến 20.")
        normalized = str(text or "").replace("\r\n","\n").replace("\r","\n").strip()
        lines = [line.strip() for line in normalized.split("\n") if line.strip()]
        if not lines: raise VoiceConfigurationError("Văn bản đa ngôn ngữ đang rỗng.")
        if len(lines) > MultilingualVoiceService.MAX_LINES or len(normalized) > MultilingualVoiceService.MAX_CHARS:
            raise VoiceConfigurationError("Văn bản quá dài cho một lần tạo. Hãy chia thành nhiều lượt.")
        remainder = len(lines) % count
        groups=[]
        for offset in range(0,len(lines),count):
            chunk=lines[offset:offset+count]
            groups.append({"group": offset//count+1, "lines":[{"slot":i+1,"line_number":offset+i+1,"text":v} for i,v in enumerate(chunk)]})
        return {"language_count":count,"line_count":len(lines),"group_count":len(groups),"remainder":remainder,"complete":remainder==0,"groups":groups,"lines":lines}

    def preview(self, payload: dict[str, Any]) -> dict[str, Any]:
        project_id=str(payload.get("project_id") or "").strip()
        text,label,_kind=self.quick._source_text(project_id,payload)
        result=self.parse_lines(text,int(payload.get("language_count") or 2))
        result["source_label"]=label
        # UI preview stays lightweight.
        result["groups"]=result["groups"][:50]
        result.pop("lines",None)
        return result

    def _normalize_slots(self, slots: list[dict[str,Any]], count:int) -> list[dict[str,Any]]:
        if len(slots or []) != count: raise VoiceConfigurationError(f"Hãy cấu hình đủ {count} ngôn ngữ/giọng.")
        out=[]
        seen=set()
        for i,cfg in enumerate(slots,1):
            slot=int(cfg.get("slot") or i)
            if slot in seen or slot<1 or slot>count: raise VoiceConfigurationError("Thứ tự ngôn ngữ không hợp lệ.")
            seen.add(slot)
            provider_id=str(cfg.get("provider_id") or "").strip().lower(); voice_id=str(cfg.get("voice_id") or "").strip()
            if not provider_id or not voice_id: raise VoiceConfigurationError(f"Chưa chọn giọng cho ngôn ngữ {slot}.")
            _provider,voice=self.studio._voice(provider_id,voice_id)
            if provider_id=="luna_voice" and not bool((voice.get("metadata") or {}).get("installed")):
                raise VoiceConfigurationError(f"Giọng của ngôn ngữ {slot} chưa được tải.")
            caps=_provider.capabilities()
            provider_settings=self.studio.normalize_settings(caps,cfg.get("settings") or {})
            studio_cfg=normalize_studio_config(cfg.get("studio") or {},str(cfg.get("performance_preset") or "storytelling"))
            out.append({"slot":slot,"name":str(cfg.get("name") or f"Ngôn ngữ {slot}")[:60],"provider_id":provider_id,"voice_id":voice_id,"voice_name":str(voice.get("name") or voice_id),"pause_ms":max(0,min(10000,int(cfg.get("pause_ms") or 500))),"performance_preset":str(cfg.get("performance_preset") or "storytelling"),"settings":provider_settings,"studio":studio_cfg})
        return sorted(out,key=lambda x:x["slot"])

    def start_generation(self, project_id: str, payload: dict[str,Any]) -> dict[str,Any]:
        project_id=str(project_id or "").strip()
        text,label,_kind=self.quick._source_text(project_id,payload)
        parsed=self.parse_lines(text,int(payload.get("language_count") or 2))
        if not parsed["complete"]:
            missing=parsed["language_count"]-parsed["remainder"]
            raise VoiceConfigurationError(f"Nhóm cuối đang thiếu {missing} dòng. Hãy bổ sung đủ dòng hoặc sửa số ngôn ngữ.")
        slots=self._normalize_slots(list(payload.get("slots") or []),parsed["language_count"])
        run_id=f"mlang-{uuid.uuid4().hex}"; now=time.time()
        with self.db.transaction() as c:
            c.execute("INSERT INTO voice_multilingual_runs(run_id,project_id,source_label,source_text,status,slots_json,settings_json,total_lines,completed_lines,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (run_id,project_id,label,text,"QUEUED",json.dumps(slots,ensure_ascii=False),json.dumps(payload.get("settings") or {},ensure_ascii=False),parsed["line_count"],0,now,now))
        jid=self.app.jobs.enqueue(self.JOB_TYPE,{"run_id":run_id},priority=76,max_attempts=1,timeout_seconds=None)
        self._update(run_id,job_id=jid)
        return self.status(run_id)

    def _row(self, run_id:str)->dict[str,Any]|None:
        row=self.db.query_one("SELECT * FROM voice_multilingual_runs WHERE run_id=?",(str(run_id),))
        if not row:return None
        d=dict(row)
        for key,default in (("slots_json",[]),("settings_json",{})):
            try:d[key[:-5]]=json.loads(d.pop(key) or json.dumps(default))
            except Exception:d[key[:-5]]=default
        return d

    def _update(self,run_id:str,**changes:Any)->None:
        allowed={"status","completed_lines","output_relpath","metadata_relpath","job_id","last_error"}; fields=[]; params=[]
        for k,v in changes.items():
            if k in allowed:fields.append(f"{k}=?");params.append(v)
        if not fields:return
        fields.append("updated_at=?");params.extend([time.time(),run_id]);self.db.execute(f"UPDATE voice_multilingual_runs SET {','.join(fields)} WHERE run_id=?",tuple(params))

    def status(self,run_id:str)->dict[str,Any]:
        row=self._row(run_id)
        if not row:raise VoiceConfigurationError("Không tìm thấy phiên đọc đa ngôn ngữ.")
        total=max(1,int(row.get("total_lines") or 0));done=int(row.get("completed_lines") or 0)
        row["progress"]=100 if row.get("status")=="COMPLETED" else min(99,round(done*100/total))
        current=self.quick.workspaces.current_workspace()
        if current and row.get("output_relpath"):
            path=Path(current["path"])/str(row["output_relpath"])
            if path.is_file():row["audio_uri"]=path.resolve().as_uri()
        if current:
            row = output_folder.result_fields(self.quick.app, str(current["workspace_id"]), Path(current["path"]), row)
        row.pop("source_text",None)
        return row

    @staticmethod
    def _merge_with_pauses(files:list[tuple[Path,int]], output:Path, target_rate:int=24000)->dict[str,Any]:
        output.parent.mkdir(parents=True,exist_ok=True)
        with wave.open(str(output),"wb") as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(target_rate);out.setcomptype("NONE","not compressed")
            for i,(path,pause_ms) in enumerate(files):
                out.writeframes(MultiVoiceService._read_pcm16_mono(path,target_rate).tobytes())
                if i<len(files)-1 and pause_ms>0:
                    silence=array("h",[0])*max(0,round(target_rate*pause_ms/1000));out.writeframes(silence.tobytes())
        check=inspect_audio(output,"wav")
        if not check.get("ok"):raise MultiVoiceError(check.get("error") or "Không ghép được audio đa ngôn ngữ.")
        return check

    def _job_generate(self,ctx,payload:dict[str,Any])->dict[str,Any]:
        run_id=str(payload.get("run_id") or "")
        try:return self._generate(ctx,payload)
        except JobCancelled:
            self._update(run_id,status="CANCELLED",last_error="Đã hủy tác vụ.");raise
        except (JobPaused,JobInterrupted):raise
        except Exception as exc:
            self._update(run_id,status="FAILED",last_error=safe_error(exc));raise

    def _generate(self,ctx,payload:dict[str,Any])->dict[str,Any]:
        run_id=str(payload.get("run_id") or "");run=self._row(run_id)
        if not run:raise MultiVoiceError("Phiên đọc đa ngôn ngữ không tồn tại.")
        parsed=self.parse_lines(str(run.get("source_text") or ""),len(run.get("slots") or []));slots={int(x["slot"]):x for x in run.get("slots") or []}
        _wid,workspace=self.quick._workspace();root=self.quick.audio_run_root(workspace,str(run.get("project_id") or ""),"multilingual",run_id);segdir=root/"segments";segdir.mkdir(parents=True,exist_ok=True)
        self._update(run_id,status="RUNNING",last_error="");files=[];meta=[]
        for pos,text in enumerate(parsed["lines"],1):
            ctx.raise_if_interrupted();slot_no=((pos-1)%parsed["language_count"])+1;slot=slots[slot_no]
            provider,voice=self.studio._voice(slot["provider_id"],slot["voice_id"]);caps=provider.capabilities();settings=self.studio.normalize_settings(caps,slot.get("settings") or run.get("settings") or {})
            studio_cfg=normalize_studio_config(slot.get("studio") or {},str(slot.get("performance_preset") or "storytelling"))
            out=segdir/f"line_{pos:05d}_L{slot_no:02d}.wav"
            units=split_text_units(text,studio_cfg) if studio_cfg.get("enabled") else []
            if not units: units=split_text_units(text,{**studio_cfg,"enabled":True,"auto_punctuation":False})
            part_items=[]
            for sub_pos,unit in enumerate(units,1):
                target=out if len(units)==1 else segdir/f"line_{pos:05d}_L{slot_no:02d}_part_{sub_pos:03d}.wav"
                req=VoiceSynthesisRequest(f"mlang-{uuid.uuid4().hex}",slot["voice_id"],str(voice.get("name") or slot["voice_id"]),str(unit.text or ""),target,"wav",settings,600.0)
                try:
                    ctx.raise_if_interrupted();result=provider.synthesize(req)
                    inspect_wav(Path(result.output_path),min_duration=.05,max_duration=None)
                except (JobCancelled,JobPaused,JobInterrupted):raise
                except Exception as exc:
                    raise MultiVoiceError(f"Dòng {pos}/{len(parsed['lines'])} · phần {sub_pos} · {slot['name']} · {slot['voice_name']}: {safe_error(exc)}") from exc
                check_part=inspect_audio(Path(result.output_path),"wav")
                if not check_part.get("ok"):self._update(run_id,status="FAILED",last_error=str(check_part.get("error") or "Audio lỗi"));raise MultiVoiceError(str(check_part.get("error") or "Audio lỗi"))
                part_items.append((Path(result.output_path),int(unit.pause_after_ms or 0)))
            check=merge_studio_wav(part_items,out,target_rate=24000,normalize_loudness=bool(studio_cfg.get("normalize_loudness",True)),fade_ms=int(studio_cfg.get("fade_ms",8))) if len(part_items)>1 else inspect_audio(out,"wav")
            if not check.get("ok"):self._update(run_id,status="FAILED",last_error=str(check.get("error") or "Audio lỗi"));raise MultiVoiceError(str(check.get("error") or "Audio lỗi"))
            files.append((out,int(slot["pause_ms"])));meta.append({"line":pos,"group":(pos-1)//parsed["language_count"]+1,"slot":slot_no,"language_name":slot["name"],"text":text,"provider_id":slot["provider_id"],"voice_id":slot["voice_id"],"voice_name":slot["voice_name"],"performance_preset":slot.get("performance_preset") or "storytelling","studio":studio_cfg,"pause_ms":slot["pause_ms"],"audio":out.relative_to(root).as_posix()})
            self._update(run_id,completed_lines=pos);ctx.set_progress(pos,len(parsed["lines"]),f"{slot['name']} · dòng {pos}/{len(parsed['lines'])}");self.studio.repo.touch_recent(slot["provider_id"],slot["voice_id"])
        try:
            self._update(run_id,status="MERGING");final=root/f"{self.quick._safe_name(str(run.get('source_label') or 'Multilingual'),'Multilingual')}_MULTILINGUAL.wav";merged=merge_studio_wav(files,final,target_rate=24000,normalize_loudness=True,fade_ms=8)
            md=root/"multilingual_segments.json";md.write_text(json.dumps({"version":2,"run_id":run_id,"project_id":run.get("project_id") or "","source_label":run.get("source_label") or "","language_count":parsed["language_count"],"duration_seconds":merged.get("duration_seconds") or 0,"slots":run.get("slots") or [],"segments":meta},ensure_ascii=False,indent=2),encoding="utf-8")
            outrel=final.resolve().relative_to(workspace).as_posix();mdrel=md.resolve().relative_to(workspace).as_posix()
            published = output_folder.publish(self.quick.app, _wid, workspace, run_id, final)
        except Exception as exc:
            message = f"Không thể hoàn tất hoặc lưu audio: {safe_error(exc)}"
            self._update(run_id,status="FAILED",last_error=message)
            raise MultiVoiceError(message) from exc
        self._update(run_id,status="COMPLETED",completed_lines=len(parsed["lines"]),output_relpath=outrel,metadata_relpath=mdrel,last_error="");self.events.publish("voice.multilingual.completed",{"run_id":run_id,"project_id":run.get("project_id") or "","output_relpath":outrel});return {"run_id":run_id,"output_relpath":outrel,"metadata_relpath":mdrel}
