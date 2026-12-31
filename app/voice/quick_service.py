from __future__ import annotations

import hashlib
import json
import os
import shutil
import re
import time
import uuid
from pathlib import Path
from typing import Any

from app.security.policy import SecurityBoundaryError, is_within, safe_error, safe_resolve_under
from .audio import inspect_audio, merge_wav
from .mastering import prepare_text
from .quality_gate import inspect_wav
from app.core.jobs import JobPaused, JobCancelled, JobInterrupted
from app.contracts.job import JobStatus
from . import output_folder
from .errors import VoiceConfigurationError
from .models import VoiceSynthesisRequest
from .studio_engine import normalize_studio_config, split_text_units, merge_studio_wav, studio_summary


class QuickVoiceError(RuntimeError):
    retryable = False


class VoiceQuickService:
    """Simple Voice Studio V2 flow.

    Source -> selected installed voice -> background synthesis -> WAV + segment map.
    It is intentionally independent from Story/GPT AUTO and from legacy sequential
    Voice Production. Segment metadata is produced now so Production can later map
    1 narration segment to 1 image without re-analysing the audio.
    """

    JOB_TYPE = "voice_quick_generate"
    MAX_SOURCE_BYTES = 8 * 1024 * 1024
    MAX_SOURCE_CHARS = 1_500_000
    MAX_SEGMENT_CHARS = 700
    SILENCE_MS = 120

    def __init__(self, app, studio) -> None:
        self.app = app
        self.studio = studio
        self.db = app.database
        self.events = app.events
        self._started = False

    @property
    def workspaces(self):
        return self.app.services.get("workspace_manager")

    @property
    def stories(self):
        return self.app.services.get("story_projects")

    def start(self) -> None:
        self._ensure_schema()
        output_folder.ensure_schema(self.db)
        self.app.jobs.register_handler(self.JOB_TYPE, self._job, resource_category="voice")
        self._recover()
        self._started = True

    def stop(self) -> None:
        self._started = False

    def _ensure_schema(self) -> None:
        with self.db.transaction() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS voice_quick_runs (
                    run_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    source_kind TEXT NOT NULL,
                    source_label TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    voice_id TEXT NOT NULL,
                    voice_name TEXT NOT NULL,
                    output_format TEXT NOT NULL DEFAULT 'wav',
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL,
                    job_id TEXT NOT NULL DEFAULT '',
                    total_segments INTEGER NOT NULL DEFAULT 0,
                    completed_segments INTEGER NOT NULL DEFAULT 0,
                    output_relpath TEXT NOT NULL DEFAULT '',
                    segments_relpath TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_voice_quick_project_created
                    ON voice_quick_runs(project_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_voice_quick_status
                    ON voice_quick_runs(status, updated_at DESC);
                """
            )
            columns = {r[1] for r in c.execute("PRAGMA table_info(voice_quick_runs)")}
            if "batch_id" not in columns:
                c.execute("ALTER TABLE voice_quick_runs ADD COLUMN batch_id TEXT NOT NULL DEFAULT ''")
            c.execute("CREATE INDEX IF NOT EXISTS idx_voice_quick_batch ON voice_quick_runs(workspace_id,batch_id,created_at)")

    def _recover(self) -> None:
        self.db.execute(
            "UPDATE voice_quick_runs SET status='QUEUED',last_error='Recovered after application restart',updated_at=? "
            "WHERE status IN ('RUNNING','MERGING')",
            (time.time(),),
        )
        rows = self.db.query_all("SELECT run_id,job_id FROM voice_quick_runs WHERE status='QUEUED'")
        for row in rows:
            jid = row['job_id'] or 'voice_quick_generate-' + row['run_id']
            if not self.app.jobs.repository.get(jid):
                self.app.jobs.enqueue(self.JOB_TYPE, {"run_id": row["run_id"]}, priority=75, max_attempts=1, timeout_seconds=None, job_id=jid)
            self._update(row["run_id"], job_id=jid)

    def _workspace(self) -> tuple[str, Path]:
        current = self.workspaces.current_workspace()
        if not current or not current.get("exists"):
            raise VoiceConfigurationError("Hãy mở Workspace trước khi tạo Voice.")
        return str(current["workspace_id"]), Path(current["path"]).resolve()

    def _project_root(self, project_id: str) -> Path:
        _wid, workspace = self._workspace()
        project = self.stories.detail(project_id)
        root = (workspace / str(project.get("project_relpath") or f"Projects/{project_id}")).resolve()
        if not is_within(workspace, root):
            raise VoiceConfigurationError("Story Project path vượt ra ngoài Workspace.")
        root.mkdir(parents=True, exist_ok=True)
        return root

    @staticmethod
    def _safe_name(value: str, fallback: str = "voice") -> str:
        text = " ".join(str(value or "").strip().split())
        text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
        text = " ".join(text.split()).strip(" .")
        return (text or fallback)[:120].rstrip(" .")

    @staticmethod
    def _read_text(path: Path) -> str:
        with path.open("rb") as stream:
            raw = stream.read(VoiceQuickService.MAX_SOURCE_BYTES + 1)
        if len(raw) > VoiceQuickService.MAX_SOURCE_BYTES:
            raise VoiceConfigurationError("Tệp văn bản quá lớn để tạo Voice trong một lần.")
        encodings = ("utf-16",) if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "cp1258", "latin-1")
        for enc in encodings:
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        raise VoiceConfigurationError("Không đọc được bảng mã văn bản.")

    @staticmethod
    def clean_caption_text(text: str, suffix: str = "") -> str:
        value = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        if str(suffix or "").lower() in {".srt", ".vtt"}:
            lines = []
            for raw in value.splitlines():
                line = raw.strip()
                if not line or line.upper() == "WEBVTT" or line.isdigit():
                    continue
                if "-->" in line:
                    continue
                if re.match(r"^(NOTE|STYLE|REGION)(\s|$)", line, re.I):
                    continue
                line = re.sub(r"<[^>]+>", "", line).strip()
                if line:
                    lines.append(line)
            value = "\n".join(lines)
        return value.strip()

    def project_sources(self, project_id: str) -> dict[str, Any]:
        if not project_id:
            return {"project_id": "", "sources": []}
        root = self._project_root(project_id)
        candidates: list[Path] = []
        for pattern in ("exports/*_FULL_STORY.txt", "exports/parts/*_PART_*.txt", "FULL_STORY.txt", "parts/part_*/current.txt"):
            candidates.extend(root.glob(pattern))
        seen: set[str] = set()
        rows: list[dict[str, Any]] = []
        for path in candidates:
            try:
                resolved = path.resolve()
                if not path.is_file() or not is_within(root, resolved):
                    continue
                rel = resolved.relative_to(root).as_posix()
                key = rel.casefold()
                if key in seen:
                    continue
                seen.add(key)
                size = path.stat().st_size
                if size <= 0 or size > self.MAX_SOURCE_BYTES:
                    continue
                name = path.name
                kind = "full" if "FULL_STORY" in name.upper() or rel == "FULL_STORY.txt" else "part"
                rows.append({"relpath": rel, "name": name, "kind": kind, "bytes": size})
            except OSError:
                continue
        def sort_key(row: dict[str, Any]):
            full_rank = 0 if row["kind"] == "full" else 1
            m = re.search(r"PART[_ -]?(\d+)", row["name"], re.I)
            part = int(m.group(1)) if m else 999999
            return (full_rank, part, row["name"].casefold())
        rows.sort(key=sort_key)
        return {"project_id": project_id, "sources": rows}

    def project_source_preview(self, project_id: str, relpath: str) -> dict[str, Any]:
        root = self._project_root(project_id)
        try:
            path = safe_resolve_under(root, relpath)
        except SecurityBoundaryError as exc:
            raise VoiceConfigurationError("Đường dẫn kịch bản không an toàn.") from exc
        if path.suffix.lower() != ".txt" or not path.is_file():
            raise VoiceConfigurationError("Không tìm thấy tệp kịch bản trong Project.")
        text = self._read_text(path).strip()
        return {"relpath": relpath, "name": path.name, "chars": len(text), "preview": text[:6000]}

    @staticmethod
    def _sha256_path(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _part_number(name: str) -> int:
        match = re.search(r"PART[_ -]?(\d+)", str(name or ""), re.I)
        return int(match.group(1)) if match else 0

    def _voice_document_data(self, project_id: str) -> dict[str, Any]:
        project = self.stories.detail(project_id)
        doc = ((project.get("documents") or {}).get("voice") or {})
        data = doc.get("data") or {}
        return dict(data) if isinstance(data, dict) else {}

    def _save_voice_document_data(self, project_id: str, data: dict[str, Any], *, state: str = "IN_PROGRESS") -> None:
        self.stories.save_document(project_id, "voice", data, state=state)

    def prepare_project_handoff(self, project_id: str, mode: str = "full") -> dict[str, Any]:
        """Persist Story -> Voice selection so Voice Studio opens already prepared.

        `full` selects the named FULL_STORY export when available. `parts` selects one
        canonical exported TXT per Part. The handoff stores content hashes so later UI
        can flag stale Voice results after a user edits/replaces a Story TXT.
        """
        mode = str(mode or "full").strip().lower()
        if mode not in {"full", "parts"}:
            raise VoiceConfigurationError("Chế độ chuyển sang Voice không hợp lệ.")
        root = self._project_root(project_id)
        sources = list(self.project_sources(project_id).get("sources") or [])
        if not sources:
            raise VoiceConfigurationError("Story chưa có TXT để đưa sang Voice.")

        selected: list[dict[str, Any]] = []
        if mode == "full":
            fulls = [row for row in sources if row.get("kind") == "full"]
            if not fulls:
                raise VoiceConfigurationError("Chưa có FULL_STORY.txt. Hãy hoàn tất Story trước.")
            fulls.sort(key=lambda row: (0 if str(row.get("relpath") or "").startswith("exports/") else 1, len(str(row.get("relpath") or ""))))
            selected = [fulls[0]]
        else:
            by_part: dict[int, dict[str, Any]] = {}
            for row in sources:
                if row.get("kind") != "part":
                    continue
                number = self._part_number(str(row.get("name") or row.get("relpath") or ""))
                if number <= 0:
                    continue
                old = by_part.get(number)
                score = 0 if str(row.get("relpath") or "").startswith("exports/parts/") else 1
                old_score = 0 if old and str(old.get("relpath") or "").startswith("exports/parts/") else 1
                if old is None or score < old_score:
                    by_part[number] = row
            selected = [by_part[k] for k in sorted(by_part)]
            if not selected:
                raise VoiceConfigurationError("Không tìm thấy TXT Part riêng trong Project.")

        payload_sources = []
        for row in selected:
            rel = str(row.get("relpath") or "")
            try:
                path = safe_resolve_under(root, rel)
            except SecurityBoundaryError as exc:
                raise VoiceConfigurationError("Đường dẫn TXT Story không an toàn.") from exc
            if not path.is_file():
                raise VoiceConfigurationError(f"Không tìm thấy kịch bản: {row.get('name') or rel}")
            payload_sources.append({
                "relpath": rel,
                "name": path.name,
                "kind": str(row.get("kind") or "part"),
                "part_number": self._part_number(path.name),
                "bytes": path.stat().st_size,
                "sha256": self._sha256_path(path),
            })

        voice_data = self._voice_document_data(project_id)
        handoff = {
            "schema_version": 1,
            "mode": mode,
            "sources": payload_sources,
            "status": "READY",
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        voice_data["handoff_v13"] = handoff
        self._save_voice_document_data(project_id, voice_data, state="READY")
        self.events.publish("project.handoff.story_to_voice", {"project_id": project_id, "mode": mode, "source_count": len(payload_sources)})
        return self.project_handoff(project_id)

    def project_handoff(self, project_id: str) -> dict[str, Any]:
        data = self._voice_document_data(project_id)
        handoff = dict(data.get("handoff_v13") or {})
        if not handoff:
            return {"project_id": project_id, "available": False, "mode": "", "sources": [], "runs": [], "stale": False}
        root = self._project_root(project_id)
        rows = []
        stale = False
        for source in list(handoff.get("sources") or []):
            row = dict(source)
            rel = str(row.get("relpath") or "")
            current_hash = ""
            exists = False
            try:
                path = safe_resolve_under(root, rel)
                exists = path.is_file()
                if exists:
                    current_hash = self._sha256_path(path)
            except Exception:
                exists = False
            changed = (not exists) or (bool(row.get("sha256")) and current_hash != row.get("sha256"))
            stale = stale or changed
            row.update({"exists": exists, "current_sha256": current_hash, "stale": changed})
            rows.append(row)
        runs=[]
        for run_id in list(handoff.get("run_ids") or []):
            try:
                runs.append(self.status(str(run_id)))
            except Exception:
                runs.append({"run_id":str(run_id),"status":"MISSING","last_error":"Voice Run không còn tồn tại."})
        base_status=str(handoff.get("status") or "READY")
        if runs:
            states={str(r.get("status") or "") for r in runs}
            if states and states <= {"COMPLETED"}: base_status="COMPLETED"
            elif "FAILED" in states: base_status="FAILED"
            else: base_status="VOICE_RUNNING"
        return {
            "project_id": project_id,
            "available": bool(rows),
            "mode": str(handoff.get("mode") or "full"),
            "sources": rows,
            "runs": runs,
            "run_ids": list(handoff.get("run_ids") or []),
            "stale": stale,
            "status": "STALE" if stale else base_status,
            "created_at": handoff.get("created_at"),
            "updated_at": handoff.get("updated_at"),
        }

    def record_handoff_runs(self, project_id: str, run_ids: list[str]) -> dict[str, Any]:
        data = self._voice_document_data(project_id)
        handoff = dict(data.get("handoff_v13") or {})
        if not handoff:
            raise VoiceConfigurationError("Story chưa được đưa sang Voice.")
        ids = list(dict.fromkeys(str(x or "").strip() for x in (run_ids or []) if str(x or "").strip()))
        handoff["run_ids"] = ids
        handoff["status"] = "VOICE_RUNNING" if ids else "READY"
        handoff["updated_at"] = time.time()
        data["handoff_v13"] = handoff
        self._save_voice_document_data(project_id, data, state="IN_PROGRESS" if ids else "READY")
        return self.project_handoff(project_id)

    def _source_text(self, project_id: str, payload: dict[str, Any]) -> tuple[str, str, str]:
        kind = str(payload.get("source_kind") or "paste").strip().lower()
        if kind == "project":
            if not project_id:
                raise VoiceConfigurationError("Hãy chọn Story Project chứa kịch bản.")
            root = self._project_root(project_id)
            rel = str(payload.get("source_relpath") or "").strip()
            try:
                path = safe_resolve_under(root, rel)
            except SecurityBoundaryError as exc:
                raise VoiceConfigurationError("Đường dẫn kịch bản Project không an toàn.") from exc
            if path.suffix.lower() != ".txt" or not path.is_file():
                raise VoiceConfigurationError("Không tìm thấy kịch bản đã chọn trong Project.")
            text = self._read_text(path)
            return self.clean_caption_text(text, path.suffix), path.stem, kind
        text = str(payload.get("text") or "")
        label = self._safe_name(str(payload.get("source_label") or ("Văn bản đã dán" if kind == "paste" else "Kịch bản")), "Kịch bản")
        suffix = str(payload.get("source_suffix") or "")
        return self.clean_caption_text(text, suffix), label, kind

    @classmethod
    def _split_long_line(cls, line: str) -> list[str]:
        line = " ".join(line.split()).strip()
        if len(line) <= cls.MAX_SEGMENT_CHARS:
            return [line] if line else []
        # Use the same bounded punctuation-aware splitter as Studio mode.
        units = split_text_units(line, {"enabled": True, "max_chunk_chars": min(cls.MAX_SEGMENT_CHARS, 700)})
        return [unit.text for unit in units]

    @classmethod
    def split_text(cls, text: str) -> list[str]:
        # Preserve user/GPT paragraph-line boundaries first. Long lines are split only
        # for engine safety. These segment boundaries become Production timing anchors.
        segments: list[str] = []
        for raw in str(text or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            segments.extend(cls._split_long_line(line))
        if not segments:
            compact = " ".join(str(text or "").split()).strip()
            segments = cls._split_long_line(compact)
        return segments

    def project_audio_root(self, workspace: Path, project_id: str) -> Path:
        if project_id:
            project_root = self._project_root(project_id)
            if not is_within(workspace, project_root):
                raise VoiceConfigurationError("Dự án không thuộc Workspace hiện tại.")
        else:
            project_root = safe_resolve_under(workspace, "Projects/Standalone")
        return safe_resolve_under(project_root, "Audio")

    def audio_run_root(self, workspace: Path, project_id: str, mode: str, run_id: str) -> Path:
        project_piece = self._safe_name(project_id or "standalone", "standalone")
        legacy = safe_resolve_under(workspace, Path("Voice") / project_piece / mode / run_id)
        if legacy.is_dir():  # existing or interrupted runs remain readable
            return legacy
        return safe_resolve_under(self.project_audio_root(workspace, project_id), Path(mode) / run_id)

    def _run_root(self, workspace: Path, project_id: str, run_id: str) -> Path:
        return self.audio_run_root(workspace, project_id, "quick", run_id)

    def start_generation(self, project_id: str, payload: dict[str, Any] | None = None, *, batch_id: str = "") -> dict[str, Any]:
        payload = payload or {}
        workspace_id, workspace = self._workspace()
        project_id = str(project_id or "").strip()
        if project_id:
            self.stories.detail(project_id)
        text, label, kind = self._source_text(project_id, payload)
        text = text.strip()
        if not text:
            raise VoiceConfigurationError("Kịch bản đang rỗng.")
        if len(text) > self.MAX_SOURCE_CHARS:
            raise VoiceConfigurationError("Kịch bản quá dài cho một lần tạo Voice. Hãy chia thành các Part.")
        provider_id = str(payload.get("provider_id") or "").strip().lower()
        voice_id = str(payload.get("voice_id") or "").strip()
        provider_id = self.studio.route_provider(provider_id, voice_id)
        provider, voice = self.studio._voice(provider_id, voice_id)
        self.studio.repo.touch_recent(provider_id, voice_id)
        meta = dict(voice.get("metadata") or {})
        if provider_id == "luna_voice" and not bool(meta.get("installed")):
            raise VoiceConfigurationError("Giọng này chưa được tải. Hãy tải giọng trước khi tạo Voice.")
        caps = provider.capabilities()
        if not caps.synthesize or "wav" not in caps.output_formats:
            raise VoiceConfigurationError("Giọng này chưa hỗ trợ tạo WAV trong Voice Studio V2.")
        settings = self.studio.normalize_settings(caps, payload.get("settings") or {})
        studio_cfg = normalize_studio_config(payload.get("studio") or {}, str(payload.get("performance_preset") or "storytelling"))
        studio_cfg["speech_language"] = str(voice.get("locale") or voice.get("language") or "")[:2].lower()
        if studio_cfg["enabled"]:
            spoken = prepare_text(text, studio_cfg)
        else:
            spoken = text
        if len(spoken)>self.MAX_SOURCE_CHARS:
            raise VoiceConfigurationError("Văn bản sau chuẩn hóa quá dài.")
        settings["__studio__"] = studio_cfg
        segments = [unit.text for unit in split_text_units(spoken, studio_cfg)] if studio_cfg.get("enabled") else self.split_text(spoken)
        if not segments:
            raise VoiceConfigurationError("Không tìm thấy nội dung có thể đọc.")
        run_id = f"quick-{uuid.uuid4().hex}"
        folder = self._run_root(workspace, project_id, run_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "source.txt").write_text(text, encoding="utf-8")
        now = time.time()
        jid = 'voice_quick_generate-' + run_id
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO voice_quick_runs(run_id,workspace_id,project_id,source_kind,source_label,provider_id,voice_id,voice_name,output_format,settings_json,status,total_segments,completed_segments,created_at,updated_at,batch_id,job_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, workspace_id, project_id, kind, self._safe_name(label, "Kịch bản"), provider_id, voice_id, str(voice.get("name") or voice_id), "wav", json.dumps(settings, ensure_ascii=False), "QUEUED", len(segments), 0, now, now, batch_id, jid),
            )
        jid = self.app.jobs.enqueue(self.JOB_TYPE, {"run_id": run_id}, priority=75, max_attempts=1, timeout_seconds=None, job_id=jid)
        self._update(run_id, job_id=jid)
        self.events.publish("voice.quick.queued", {"run_id": run_id, "project_id": project_id, "segments": len(segments)})
        return self.status(run_id)

    def start_batch(self, files, payload):
        """Native-picker files only, bounded input; one independent durable run/file."""
        if not 1 <= len(files) <= 100:
            raise VoiceConfigurationError("Chọn từ 1 đến 100 tệp.")
        paths = [Path(f) for f in files]
        if len({str(p.resolve()) for p in paths}) != len(paths):
            raise VoiceConfigurationError("Danh sách chứa tệp trùng nhau.")
        total = 0
        sources = []
        for path in paths:
            if path.suffix.lower() not in {'.txt','.srt','.vtt','.md'} or not path.is_file():
                raise VoiceConfigurationError("Chỉ hỗ trợ TXT, SRT, VTT, MD.")
            size = path.stat().st_size
            total += size
            if size > self.MAX_SOURCE_BYTES or total > 32*1024*1024:
                raise VoiceConfigurationError("Tối đa 8 MB/tệp, 32 MB/lô.")
            text = self.clean_caption_text(self._read_text(path), path.suffix)
            if not text or len(text)>self.MAX_SOURCE_CHARS:
                raise VoiceConfigurationError(f"Tệp rỗng hoặc quá dài: {path.name}")
            sources.append((path, text))
        batch_id = 'batch-' + uuid.uuid4().hex
        errors = []
        for path, text in sources:
            try:
                self.start_generation('', {**payload, 'source_kind':'file', 'source_label':path.stem, 'text':text, 'source_suffix':''}, batch_id=batch_id)
            except Exception as exc:
                errors.append({'name':path.name,'error':safe_error(exc)})
        return {**self.batch_status(batch_id), 'errors':errors}

    def _effective_status(self, row):
        if row['status'] in ('COMPLETED','FAILED','CANCELLED'):
            return row['status'], row['last_error']
        job = self.app.jobs.repository.get(row['job_id']) if row['job_id'] else None
        if job and job.status in (JobStatus.PAUSED,JobStatus.CANCELLED,JobStatus.FAILED):
            return job.status.value, job.last_error
        return row['status'], row['last_error']

    def batch_status(self, batch_id=''):
        wid, workspace = self._workspace()
        if not batch_id:
            latest = self.db.query_one("SELECT batch_id FROM voice_quick_runs WHERE workspace_id=? AND batch_id<>'' ORDER BY created_at DESC LIMIT 1", (wid,))
            batch_id = latest['batch_id'] if latest else ''
        rows = self.db.query_all("SELECT * FROM voice_quick_runs WHERE workspace_id=? AND batch_id=? AND batch_id<>'' ORDER BY created_at,run_id", (wid,batch_id))
        runs = []
        for row in rows:
            status, error = self._effective_status(row)
            if status=='COMPLETED':
                fields=output_folder.status_fields(self.app,wid,row['run_id'])
                if not fields.get('audio_uri'):
                    status,error='FAILED','Không tìm thấy audio đã xuất.'
            done, total = row['completed_segments'], row['total_segments']
            runs.append({'run_id':row['run_id'],'name':row['source_label'],'status':status,'error':error,'progress':100 if status=='COMPLETED' else min(99, round(100*done/max(1,total)))})
        return {'batch_id':batch_id if runs else '', 'runs':runs}

    def batch_control(self, batch_id, action):
        if not batch_id or action not in ('pause','resume','cancel'):
            raise VoiceConfigurationError('Lệnh hàng đợi không hợp lệ.')
        wid, _ = self._workspace()
        rows = self.db.query_all("SELECT job_id FROM voice_quick_runs WHERE workspace_id=? AND batch_id=? AND batch_id<>''", (wid,batch_id))
        for row in rows:
            if row['job_id']:
                getattr(self.app.jobs, action)(row['job_id'])
        return self.batch_status(batch_id)

    def _row(self, run_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_quick_runs WHERE run_id=?", (str(run_id),))
        if not row:
            return None
        data = dict(row)
        try:
            data["settings"] = json.loads(data.pop("settings_json") or "{}")
        except Exception:
            data["settings"] = {}
        return data

    def _update(self, run_id: str, **changes: Any) -> None:
        allowed = {"status", "job_id", "completed_segments", "output_relpath", "segments_relpath", "last_error"}
        sets, params = [], []
        for key, value in changes.items():
            if key not in allowed:
                continue
            sets.append(f"{key}=?")
            params.append(value)
        if not sets:
            return
        sets.append("updated_at=?")
        params.append(time.time())
        params.append(str(run_id))
        self.db.execute(f"UPDATE voice_quick_runs SET {','.join(sets)} WHERE run_id=?", tuple(params))

    def status(self, run_id: str) -> dict[str, Any]:
        row = self._row(run_id)
        if not row:
            raise VoiceConfigurationError("Không tìm thấy tác vụ Voice.")
        _wid, workspace = self._workspace()
        result = {k: v for k, v in row.items() if k != "settings"}
        result["status"], result["last_error"] = self._effective_status(row)
        total = max(1, int(row.get("total_segments") or 0))
        completed = int(row.get("completed_segments") or 0)
        result["progress"] = min(100, round(completed * 100 / total)) if row.get("status") != "COMPLETED" else 100
        result["settings"] = row.get("settings") or {}
        rel = str(row.get("output_relpath") or "")
        if rel:
            try:
                path = safe_resolve_under(workspace, rel)
                if path.is_file():
                    result["audio_uri"] = path.resolve().as_uri()
                    result["bytes"] = path.stat().st_size
            except Exception:
                pass
        if str(row.get("workspace_id")) != _wid:
            raise VoiceConfigurationError("Tác vụ thuộc workspace khác.")
        return output_folder.result_fields(self.app, _wid, workspace, result)

    def latest(self, project_id: str = "") -> dict[str, Any] | None:
        row = self.db.query_one(
            "SELECT run_id FROM voice_quick_runs WHERE workspace_id=? AND project_id=? AND batch_id='' ORDER BY created_at DESC LIMIT 1",
            (self._workspace()[0], str(project_id or "")),
        )
        return self.status(row["run_id"]) if row else None

    def _job(self, ctx, payload: dict[str, Any]) -> dict[str, Any]:
        run_id = str(payload.get('run_id') or '')
        for attempt in (1, 2):
            try:
                return self._generate(ctx, payload)
            except (JobPaused, JobCancelled, JobInterrupted):
                raise
            except Exception as exc:
                if attempt == 1:
                    # Tự khắc phục: khởi động lại engine rồi chạy tiếp từ đoạn đang dở (đoạn đã xong được giữ lại).
                    self._update(run_id, status='RUNNING', last_error='')
                    try:
                        ctx.set_progress(int((self._row(run_id) or {}).get('completed_segments') or 0), int((self._row(run_id) or {}).get('total_segments') or 1), 'Đang tự khắc phục và tiếp tục…')
                    except Exception:
                        pass
                    self._restart_engine_for(run_id)
                    time.sleep(2.0)
                    continue
                row = self._row(run_id)
                if row and row.get('status') != 'FAILED':
                    self._update(run_id, status='FAILED', last_error=f"{safe_error(exc)} · Bấm “Tạo tiếp phần còn thiếu” để tiếp tục.")
                raise
        raise QuickVoiceError('Không thể tạo audio.')

    def _restart_engine_for(self, run_id: str) -> None:
        row = self._row(run_id) or {}
        try:
            provider = self.studio.provider(str(row.get('provider_id') or 'luna_voice'))
            shutdown = getattr(provider, 'shutdown', None)
            if callable(shutdown):
                shutdown()
        except Exception:
            pass

    def retry(self, run_id: str) -> dict[str, Any]:
        """Tạo tiếp phần còn thiếu của một lần tạo đã thất bại/bị hủy (giữ các đoạn đã xong)."""
        row = self._row(str(run_id or ''))
        if not row:
            raise VoiceConfigurationError('Không tìm thấy lần tạo audio này.')
        if str(row.get('status') or '') not in {'FAILED', 'CANCELLED'}:
            return self.status(row['run_id'])
        jid = f"voice_quick_generate-{row['run_id']}-r{int(time.time() * 1000)}"
        self._update(row['run_id'], status='QUEUED', last_error='')
        jid = self.app.jobs.enqueue(self.JOB_TYPE, {"run_id": row['run_id']}, priority=80, max_attempts=1, timeout_seconds=None, job_id=jid)
        self._update(row['run_id'], job_id=jid)
        return self.status(row['run_id'])

    # ---- Tổng hợp một đoạn có khả năng tự phục hồi ----
    _TTS_KEEP = set(".,!?;:'\"-()…%/&+")

    @classmethod
    def _sanitize_for_tts(cls, text: str) -> str:
        import unicodedata
        out = []
        for ch in str(text or ''):
            cat = unicodedata.category(ch)
            if cat[0] in 'LNZ' or ch in cls._TTS_KEEP:
                out.append(' ' if cat[0] == 'Z' else ch)
        return re.sub(r'\s+', ' ', ''.join(out)).strip()

    @staticmethod
    def _fallback_pieces(text: str, limit: int = 120) -> list[str]:
        pieces: list[str] = []
        for sentence in re.split(r'(?<=[.!?…;:])\s+', str(text or '').strip()):
            for clause in re.split(r'(?<=[,，、])\s*', sentence):
                clause = clause.strip()
                while len(clause) > limit:
                    cut = clause.rfind(' ', 0, limit)
                    cut = cut if cut > limit // 3 else limit
                    pieces.append(clause[:cut].strip()); clause = clause[cut:].strip()
                if clause:
                    pieces.append(clause)
        return [p for p in pieces if p]

    def _synth_segment(self, ctx, provider, row, segment: str, output: Path, settings: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """Trả (kết quả kiểm tra WAV, số mẩu phải bỏ qua). Không để một đoạn lỗi làm hỏng cả bản audio."""
        def once(text: str, out: Path) -> dict[str, Any]:
            out.unlink(missing_ok=True)
            synth = provider.synthesize(VoiceSynthesisRequest(f"voice-quick-{uuid.uuid4().hex}", str(row["voice_id"]), str(row["voice_name"]), text, out, "wav", settings, 600.0))
            if Path(synth.output_path).resolve() != out.resolve():
                shutil.copyfile(synth.output_path, out)
            chk = inspect_audio(out, 'wav')
            if not chk.get('ok'):
                raise QuickVoiceError(chk.get('error') or 'WAV không hợp lệ.')
            inspect_wav(out, min_duration=0.05, max_duration=None)
            return chk

        def restart() -> None:
            shutdown = getattr(provider, 'shutdown', None)
            if callable(shutdown):
                try: shutdown()
                except Exception: pass

        first_error: Exception | None = None
        # 1) Cả đoạn (provider đã tự thử lại 1 lần); thêm 1 lần sau khi khởi động lại engine, trừ khi bị quá thời gian.
        for attempt in range(2):
            try:
                return once(segment, output), 0
            except (JobPaused, JobCancelled, JobInterrupted):
                raise
            except Exception as exc:
                first_error = first_error or exc
                restart()
                if 'timeout' in type(exc).__name__.lower() or 'quá thời gian' in str(exc).lower() or 'timed out' in str(exc).lower():
                    break
                time.sleep(1.0)
        # 2) Chia nhỏ theo câu/dấu phẩy; mẩu nào lỗi thì thử bản đã lọc ký tự lạ; chỉ bỏ qua mẩu thật sự không đọc được.
        pieces = self._fallback_pieces(segment)
        part_dir = output.parent / f"{output.stem}_parts"
        shutil.rmtree(part_dir, ignore_errors=True)
        part_dir.mkdir(parents=True, exist_ok=True)
        parts: list[Path] = []
        skipped = 0
        for i, piece in enumerate(pieces, 1):
            ctx.raise_if_interrupted()
            target = part_dir / f"p{i:03d}.wav"
            done = False
            for candidate in dict.fromkeys([piece, self._sanitize_for_tts(piece)]):
                if not candidate:
                    continue
                try:
                    once(candidate, target); done = True; break
                except (JobPaused, JobCancelled, JobInterrupted):
                    raise
                except Exception:
                    restart()
            if done:
                parts.append(target)
            else:
                skipped += 1
        if not parts:
            shutil.rmtree(part_dir, ignore_errors=True)
            raise QuickVoiceError(safe_error(first_error) if first_error else 'Engine không tạo được đoạn này.')
        merge_wav(parts, output, silence_ms=80)
        shutil.rmtree(part_dir, ignore_errors=True)
        chk = inspect_audio(output, 'wav')
        if not chk.get('ok'):
            raise QuickVoiceError(chk.get('error') or 'WAV ghép không hợp lệ.')
        return chk, skipped

    def _generate(self, ctx, payload: dict[str, Any]) -> dict[str, Any]:
        run_id = str(payload.get("run_id") or "")
        row = self._row(run_id)
        if not row:
            raise QuickVoiceError("Voice Run không tồn tại.")
        _wid, workspace = self._workspace()
        if _wid != row['workspace_id']:
            raise QuickVoiceError('Hãy mở đúng Workspace chứa tác vụ Voice.')
        folder = self._run_root(workspace, str(row.get("project_id") or ""), run_id)
        source_path = folder / "source.txt"
        if not source_path.is_file():
            raise QuickVoiceError("Không tìm thấy snapshot kịch bản của Voice Run.")
        text = source_path.read_text(encoding="utf-8")
        row_settings = dict(row.get("settings") or {})
        studio_cfg = normalize_studio_config(row_settings.pop("__studio__", {}) or {})
        spoken = prepare_text(text, studio_cfg) if studio_cfg.get("enabled") else text
        units = split_text_units(spoken, studio_cfg) if studio_cfg.get("enabled") else []
        segments = [unit.text for unit in units] if units else self.split_text(spoken)
        if not units:
            units = [type("LegacyUnit", (), {"text": segment, "pause_after_ms": self.SILENCE_MS, "boundary": "legacy"})() for segment in segments]
            if units:
                units[-1].pause_after_ms = 0
        provider, voice = self.studio._voice(str(row["provider_id"]), str(row["voice_id"]))
        caps = provider.capabilities()
        settings = self.studio.normalize_settings(caps, row_settings)
        self._update(run_id, status="RUNNING", last_error="")
        plan = hashlib.sha256(json.dumps([text,row['provider_id'],row['voice_id'],row.get('settings'),voice.get('metadata',{}), '014'],sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
        segment_dir = folder / "segments"
        segment_dir.mkdir(parents=True, exist_ok=True)
        audio_paths: list[Path] = []
        timing: list[dict[str, Any]] = []
        cursor = 0.0
        skipped_total = 0
        for index, unit in enumerate(units, 1):
            segment = str(unit.text or "")
            ctx.raise_if_interrupted()
            output = segment_dir / f"segment_{index:04d}.wav"
            request_id = f"voice-quick-{uuid.uuid4().hex}"
            marker = output.with_suffix('.json')
            check = None
            try:
                cached = json.loads(marker.read_text(encoding='utf-8'))
                if cached == {'plan':plan,'sha256':self._sha256_path(output)}:
                    inspect_wav(output,min_duration=0.05,max_duration=None)
                    check = inspect_audio(output,'wav')
            except Exception:
                pass
            if not check or not check.get('ok'):
                marker.unlink(missing_ok=True)
                output.unlink(missing_ok=True)
                try:
                    check, skipped = self._synth_segment(ctx, provider, row, segment, output, settings)
                    skipped_total += skipped
                    tmp = marker.with_suffix('.tmp')
                    tmp.write_text(json.dumps({'plan':plan,'sha256':check['sha256']}),encoding='utf-8')
                    os.replace(tmp,marker)
                except (JobPaused,JobCancelled,JobInterrupted):
                    raise
                except Exception as exc:
                    raise QuickVoiceError(f"Đoạn {index}/{len(units)} · {row['voice_name']}: {safe_error(exc)}") from exc
            duration = float(check.get('duration_seconds') or 0.0)
            start = cursor
            end = start + duration
            timing.append({
                "segment": index,
                "text": segment,
                "start_seconds": round(start, 4),
                "end_seconds": round(end, 4),
                "duration_seconds": round(duration, 4),
                "audio": output.relative_to(folder).as_posix(),
            })
            pause_after_ms = int(getattr(unit, "pause_after_ms", self.SILENCE_MS) or 0)
            cursor = end + (pause_after_ms / 1000.0 if index < len(units) else 0.0)
            timing[-1]["pause_after_ms"] = pause_after_ms
            timing[-1]["boundary"] = str(getattr(unit, "boundary", "sentence"))
            audio_paths.append(output)
            self._update(run_id, completed_segments=index)
            ctx.set_progress(index, len(units), f"Studio Voice {index}/{len(units)}")
        ctx.raise_if_interrupted()
        self._update(run_id, status="MERGING")
        label = self._safe_name(str(row.get("source_label") or "Kịch bản"), "Kịch bản")
        voice_label = self._safe_name(str(row.get("voice_name") or "Voice"), "Voice")
        final = folder / f"{label}_{voice_label}_VOICE.wav"
        try:
            if studio_cfg.get("enabled"):
                merged = merge_studio_wav(
                    [(path, int(units[i].pause_after_ms if i < len(units) else 0)) for i, path in enumerate(audio_paths)],
                    final,
                    normalize_loudness=bool(studio_cfg.get("normalize_loudness", True)),
                    fade_ms=int(studio_cfg.get("fade_ms", 8)),
                    mastering=studio_cfg.get("mastering", "off"),
                )
            else:
                merged = merge_wav(audio_paths, final, silence_ms=self.SILENCE_MS)
            meta = {
                "version": 2,
                "run_id": run_id,
                "project_id": str(row.get("project_id") or ""),
                "source_label": label,
                "provider_id": str(row["provider_id"]),
                "voice_id": str(row["voice_id"]),
                "voice_name": str(row["voice_name"]),
                "silence_ms": self.SILENCE_MS,
                "studio": studio_cfg,
                "studio_summary": studio_summary(studio_cfg),
                "duration_seconds": float(merged.get("duration_seconds") or 0.0),
                "segments": timing,
                "skipped_fragments": skipped_total,
            }
            meta_path = folder / "segments.json"
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            final_rel = final.resolve().relative_to(workspace).as_posix()
            meta_rel = meta_path.resolve().relative_to(workspace).as_posix()
            ctx.raise_if_interrupted()
            published = output_folder.publish(self.app, _wid, workspace, run_id, final)
        except (JobPaused,JobCancelled,JobInterrupted):
            raise
        except Exception as exc:
            raise QuickVoiceError(f"Không thể hoàn tất hoặc lưu audio: {safe_error(exc)}") from exc
        self._update(run_id, status="COMPLETED", completed_segments=len(units), output_relpath=final_rel, segments_relpath=meta_rel, last_error="")
        self.events.publish("voice.quick.completed", {"run_id": run_id, "project_id": str(row.get("project_id") or ""), "output_relpath": final_rel})
        return {"run_id": run_id, "output_relpath": final_rel, "segments": len(units), "studio": studio_cfg}
