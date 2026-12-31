from __future__ import annotations

import json
import hashlib
import shutil
import re
import time
import uuid
import wave
from array import array
from pathlib import Path
from typing import Any

from app.security.policy import safe_error
from app.core.jobs import JobCancelled, JobPaused, JobInterrupted
from . import output_folder
from .errors import VoiceConfigurationError
from .models import VoiceSynthesisRequest
from .audio import inspect_audio
from .studio_engine import normalize_studio_config, split_text_units, merge_studio_wav
from .quality_gate import inspect_wav


class MultiVoiceError(RuntimeError):
    retryable = False


class MultiVoiceService:
    """Speaker-aware Voice workflow.

    Local parsing handles explicit speakers/narration immediately. Only ambiguous
    dialogue is sent to the existing AI connector. GPT is asked for speaker labels
    only; source text remains authoritative and is never rewritten.
    """

    JOB_TYPE = "voice_multi_generate"
    MAX_ANALYSIS_CHARS = 180_000
    SILENCE_MS = 90
    _SPEAK_VERBS = (
        "said|asked|replied|answered|whispered|shouted|yelled|murmured|cried|added|"
        "nói|hỏi|đáp|trả lời|thì thầm|quát|kêu|la|nói thêm|lẩm bẩm"
    )

    def __init__(self, app, studio) -> None:
        self.app = app
        self.studio = studio
        self.db = app.database
        self.events = app.events
        self._started = False

    @property
    def ai(self):
        # Bản LUNA Voice không kèm AI: nhận diện nhân vật chạy bằng luật cục bộ + người dùng duyệt.
        return self.app.services.try_get("ai_connector")

    @property
    def quick(self):
        return self.studio.quick

    def start(self) -> None:
        self._ensure_schema()
        self.app.jobs.register_handler(self.JOB_TYPE, self._job_generate, resource_category="voice")
        self._recover()
        self._started = True

    def stop(self) -> None:
        self._started = False

    def _ensure_schema(self) -> None:
        with self.db.transaction() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS voice_speaker_analyses (
                    analysis_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL DEFAULT '',
                    source_kind TEXT NOT NULL,
                    source_label TEXT NOT NULL,
                    source_text TEXT NOT NULL,
                    status TEXT NOT NULL,
                    use_gpt INTEGER NOT NULL DEFAULT 1,
                    ai_request_id TEXT NOT NULL DEFAULT '',
                    segments_json TEXT NOT NULL DEFAULT '[]',
                    speakers_json TEXT NOT NULL DEFAULT '[]',
                    unresolved_json TEXT NOT NULL DEFAULT '[]',
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_voice_speaker_analysis_project
                    ON voice_speaker_analyses(project_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS voice_multi_runs (
                    run_id TEXT PRIMARY KEY,
                    analysis_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    voice_map_json TEXT NOT NULL DEFAULT '{}',
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    total_segments INTEGER NOT NULL DEFAULT 0,
                    completed_segments INTEGER NOT NULL DEFAULT 0,
                    output_relpath TEXT NOT NULL DEFAULT '',
                    segments_relpath TEXT NOT NULL DEFAULT '',
                    job_id TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_voice_multi_run_project
                    ON voice_multi_runs(project_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS voice_speaker_memory (
                    project_id TEXT NOT NULL,
                    speaker_name TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    voice_id TEXT NOT NULL,
                    voice_name TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(project_id, speaker_name)
                );
                CREATE INDEX IF NOT EXISTS idx_voice_speaker_memory_project
                    ON voice_speaker_memory(project_id, updated_at DESC);
                """
            )

    def _recover(self) -> None:
        self.db.execute(
            "UPDATE voice_multi_runs SET status='QUEUED',last_error='Recovered after application restart',updated_at=? "
            "WHERE status IN ('RUNNING','MERGING')",
            (time.time(),),
        )
        rows = self.db.query_all("SELECT run_id FROM voice_multi_runs WHERE status='QUEUED' AND job_id='' ORDER BY created_at")
        for row in rows:
            jid = self.app.jobs.enqueue(self.JOB_TYPE, {"run_id": row["run_id"]}, priority=76, max_attempts=1, timeout_seconds=None)
            self._update_run(row["run_id"], job_id=jid)

    @staticmethod
    def _speaker_name(value: str) -> str:
        value = " ".join(str(value or "").strip().split())
        value = re.sub(r"^[\[\(<{]+|[\]\)>}]+$", "", value).strip()
        if not value:
            return "UNKNOWN"
        low = value.casefold()
        if low in {"narrator", "narration", "người dẫn chuyện", "lời dẫn", "dẫn chuyện"}:
            return "Narrator"
        if low in {"unknown", "không rõ", "?", "unassigned"}:
            return "UNKNOWN"
        return value[:80]

    @staticmethod
    def _quote_spans(text: str) -> list[tuple[int, int, str]]:
        spans: list[tuple[int, int, str]] = []
        # Deliberately avoid straight single quote: it breaks English contractions.
        for pattern in (r'“([^”]+)”', r'"([^"\n]+)"', r'‘([^’]+)’'):
            for m in re.finditer(pattern, text):
                spans.append((m.start(), m.end(), m.group(1).strip()))
        spans.sort(key=lambda x: x[0])
        # Drop overlaps when mixed quote styles match the same span.
        clean: list[tuple[int, int, str]] = []
        last_end = -1
        for row in spans:
            if row[0] >= last_end:
                clean.append(row); last_end = row[1]
        return clean

    @classmethod
    def _attributed_speaker(cls, before: str, after: str) -> str:
        name = r"([A-ZÀ-ỸĐ][\wÀ-ỹĐđ'’.-]*(?:\s+[A-ZÀ-ỸĐ][\wÀ-ỹĐđ'’.-]*){0,3})"
        verb = rf"(?:{cls._SPEAK_VERBS})"
        candidates = [
            rf"{name}\s+{verb}\s*[,.:;-]?\s*$",
            rf"{verb}\s+{name}\s*[,.:;-]?\s*$",
        ]
        for pat in candidates:
            m = re.search(pat, before.strip(), re.I)
            if m:
                return cls._speaker_name(m.group(1))
        candidates_after = [
            rf"^\s*[,.;:!?-]*\s*{name}\s+{verb}\b",
            rf"^\s*[,.;:!?-]*\s*{verb}\s+{name}\b",
        ]
        for pat in candidates_after:
            m = re.search(pat, after.strip(), re.I)
            if m:
                return cls._speaker_name(m.group(1))
        return "UNKNOWN"

    @classmethod
    def _valid_explicit_label(cls, label: str) -> bool:
        label = label.strip()
        if cls._speaker_name(label) == "Narrator":
            return True
        if re.search(r"[.!?…;,。！？；，]", label) or len(label.split()) > 5:
            return False
        # Prefer unresolved dialogue over treating ordinary prose as a name.
        if re.search(r"[\u3400-\u9fff]", label):
            return bool(re.fullmatch(r"[\u3400-\u9fff]{1,6}", label))
        return bool(re.fullmatch(r"[A-ZÀ-ỸĐ][\w’' -]*", label)) and all(w[0].isupper() or w.isdigit() for w in label.split())

    @classmethod
    def local_analyze(cls, text: str) -> tuple[list[dict[str, Any]], list[str], list[int]]:
        segments: list[dict[str, Any]] = []
        explicit_re = re.compile(r"^\s*([^:\n]{1,80})\s*:\s*(.+)$")
        idx = 1
        for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").splitlines():
            paragraph = raw.strip()
            if not paragraph:
                continue
            explicit = explicit_re.match(paragraph)
            if explicit and cls._valid_explicit_label(explicit.group(1)):
                speaker = cls._speaker_name(explicit.group(1))
                body = explicit.group(2).strip()
                if body:
                    segments.append({"index": idx, "speaker": speaker, "text": body, "confidence": 1.0, "source": "explicit"}); idx += 1
                continue
            spans = cls._quote_spans(paragraph)
            if not spans:
                segments.append({"index": idx, "speaker": "Narrator", "text": paragraph, "confidence": 1.0, "source": "narration"}); idx += 1
                continue
            cursor = 0
            for start, end, quote in spans:
                before = paragraph[cursor:start].strip()
                if before:
                    segments.append({"index": idx, "speaker": "Narrator", "text": before, "confidence": 1.0, "source": "narration"}); idx += 1
                context_before = paragraph[max(0, start-160):start]
                context_after = paragraph[end:min(len(paragraph), end+160)]
                speaker = cls._attributed_speaker(context_before, context_after)
                segments.append({"index": idx, "speaker": speaker, "text": quote, "confidence": 0.88 if speaker != "UNKNOWN" else 0.0, "source": "attribution" if speaker != "UNKNOWN" else "ambiguous"}); idx += 1
                cursor = end
            tail = paragraph[cursor:].strip()
            if tail:
                segments.append({"index": idx, "speaker": "Narrator", "text": tail, "confidence": 1.0, "source": "narration"}); idx += 1
        for item in segments:
            item["segment_id"] = f"SEG_{int(item['index']):04d}"
        speakers = list(dict.fromkeys([s["speaker"] for s in segments if s["speaker"] != "UNKNOWN"]))
        if "Narrator" in speakers:
            speakers = ["Narrator"] + [x for x in speakers if x != "Narrator"]
        unresolved = [int(s["index"]) for s in segments if s["speaker"] == "UNKNOWN"]
        return segments, speakers, unresolved

    def _analysis_row(self, analysis_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_speaker_analyses WHERE analysis_id=?", (str(analysis_id),))
        if not row:
            return None
        data = dict(row)
        for key, fallback in (("segments_json", []), ("speakers_json", []), ("unresolved_json", [])):
            try: data[key[:-5]] = json.loads(data.pop(key) or "[]")
            except Exception: data[key[:-5]] = fallback
        data["use_gpt"] = bool(data.get("use_gpt"))
        return data

    def _save_analysis_payload(self, analysis_id: str, *, status: str | None = None, segments=None, speakers=None, unresolved=None, ai_request_id: str | None = None, last_error: str | None = None) -> None:
        fields, params = [], []
        if status is not None: fields.append("status=?"); params.append(status)
        if segments is not None: fields.append("segments_json=?"); params.append(json.dumps(segments, ensure_ascii=False))
        if speakers is not None: fields.append("speakers_json=?"); params.append(json.dumps(speakers, ensure_ascii=False))
        if unresolved is not None: fields.append("unresolved_json=?"); params.append(json.dumps(unresolved, ensure_ascii=False))
        if ai_request_id is not None: fields.append("ai_request_id=?"); params.append(ai_request_id)
        if last_error is not None: fields.append("last_error=?"); params.append(str(last_error)[:4000])
        fields.append("updated_at=?"); params.append(time.time()); params.append(analysis_id)
        self.db.execute(f"UPDATE voice_speaker_analyses SET {','.join(fields)} WHERE analysis_id=?", tuple(params))

    def analyze(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        project_id = str(project_id or "").strip()
        kind = str(payload.get("source_kind") or "paste").strip().lower()
        if kind == "project_many":
            if not project_id:
                raise VoiceConfigurationError("Hãy chọn Story Project chứa các Part.")
            chunks, labels = [], []
            for rel in payload.get("source_relpaths") or []:
                part_text, part_label, _ = self.quick._source_text(project_id, {"source_kind": "project", "source_relpath": str(rel)})
                if part_text.strip(): chunks.append(part_text.strip()); labels.append(part_label)
            text = "\n\n".join(chunks)
            label = f"{len(chunks)} Part" if chunks else "Các Part"
        else:
            text, label, kind = self.quick._source_text(project_id, payload)
        text = text.strip()
        if not text:
            raise VoiceConfigurationError("Kịch bản đang rỗng.")
        if len(text) > self.MAX_ANALYSIS_CHARS:
            raise VoiceConfigurationError("Kịch bản quá dài cho một lần phân tích nhân vật. Hãy dùng từng Part.")
        segments, speakers, unresolved = self.local_analyze(text)
        analysis_id = f"speaker-{uuid.uuid4().hex}"
        use_gpt = False  # Voice-only: never send customer text to GPT.
        now = time.time()
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO voice_speaker_analyses(analysis_id,project_id,source_kind,source_label,source_text,status,use_gpt,segments_json,speakers_json,unresolved_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (analysis_id, project_id, kind, label, text, "LOCAL_READY", 1 if use_gpt else 0, json.dumps(segments, ensure_ascii=False), json.dumps(speakers, ensure_ascii=False), json.dumps(unresolved), now, now),
            )
        self._save_analysis_payload(analysis_id, status="READY" if not unresolved else "NEEDS_REVIEW")
        return self.analysis_status(analysis_id)

    @classmethod
    def manual_segments(cls, text: str, default_speaker: str = "Default") -> tuple[list[dict[str, Any]], list[str], list[int]]:
        """Split authoritative input into simple editable blocks for manual assignment.

        Manual mode deliberately avoids AI and literary inference. Non-empty lines are
        blocks; when a pasted script has one giant line, sentence/paragraph fallbacks
        create manageable blocks without changing the source words.
        """
        normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        lines = [x.strip() for x in normalized.split("\n") if x.strip()]
        if len(lines) <= 1 and normalized:
            # Preserve sentence punctuation; only create UI/render boundaries.
            lines = [x.strip() for x in re.split(r"(?<=[.!?…])\s+(?=[A-ZÀ-ỸĐ0-9\"“‘])", normalized) if x.strip()]
        speaker = cls._speaker_name(default_speaker) if default_speaker else "Default"
        segments = [
            {"index": i, "segment_id": f"SEG_{i:04d}", "speaker": speaker, "text": line,
             "confidence": 1.0, "source": "manual"}
            for i, line in enumerate(lines, 1)
        ]
        return segments, ([speaker] if segments else []), []

    def manual_prepare(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        project_id = str(project_id or "").strip()
        kind = str(payload.get("source_kind") or "paste").strip().lower()
        if kind == "project_many":
            chunks = []
            for rel in payload.get("source_relpaths") or []:
                part_text, _part_label, _ = self.quick._source_text(project_id, {"source_kind":"project","source_relpath":str(rel)})
                if part_text.strip(): chunks.append(part_text.strip())
            text = "\n\n".join(chunks); label = f"{len(chunks)} Part" if chunks else "Các Part"
        else:
            text, label, kind = self.quick._source_text(project_id, payload)
        text = text.strip()
        if not text: raise VoiceConfigurationError("Kịch bản đang rỗng.")
        if len(text) > self.MAX_ANALYSIS_CHARS: raise VoiceConfigurationError("Kịch bản quá dài cho một lần gán giọng. Hãy dùng từng Part.")
        segments, speakers, unresolved = self.manual_segments(text, str(payload.get("default_speaker") or "Default"))
        analysis_id = f"speaker-{uuid.uuid4().hex}"
        now = time.time()
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO voice_speaker_analyses(analysis_id,project_id,source_kind,source_label,source_text,status,use_gpt,segments_json,speakers_json,unresolved_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (analysis_id, project_id, kind, label, text, "READY", 0,
                 json.dumps(segments, ensure_ascii=False), json.dumps(speakers, ensure_ascii=False), json.dumps(unresolved), now, now),
            )
        return self.analysis_status(analysis_id)

    def speaker_memory(self, project_id: str) -> dict[str, Any]:
        rows = self.db.query_all(
            "SELECT speaker_name,provider_id,voice_id,voice_name,updated_at FROM voice_speaker_memory WHERE project_id=? ORDER BY updated_at DESC",
            (str(project_id or ""),),
        )
        return {"project_id": str(project_id or ""), "assignments": [dict(r) for r in rows]}

    def save_speaker_memory(self, project_id: str, voice_map: dict[str, Any]) -> None:
        project_id = str(project_id or "").strip()
        if not project_id: return
        now = time.time()
        with self.db.transaction() as c:
            for speaker, cfg in (voice_map or {}).items():
                if not isinstance(cfg, dict): continue
                provider_id = str(cfg.get("provider_id") or "").strip().lower()
                voice_id = str(cfg.get("voice_id") or "").strip()
                if not provider_id or not voice_id: continue
                c.execute(
                    "INSERT INTO voice_speaker_memory(project_id,speaker_name,provider_id,voice_id,voice_name,updated_at) VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(project_id,speaker_name) DO UPDATE SET provider_id=excluded.provider_id,voice_id=excluded.voice_id,voice_name=excluded.voice_name,updated_at=excluded.updated_at",
                    (project_id, self._speaker_name(speaker), provider_id, voice_id, str(cfg.get("voice_name") or voice_id), now),
                )

    def _enqueue_gpt(self, analysis_id: str, segments: list[dict[str, Any]], speakers: list[str], project_id: str) -> None:
        unknown = [s for s in segments if s.get("speaker") == "UNKNOWN"]
        if not unknown:
            self._save_analysis_payload(analysis_id, status="READY")
            return
        if self.ai is None:
            self._save_analysis_payload(analysis_id, status="NEEDS_REVIEW", last_error="Hãy chọn nhân vật cho lời thoại chưa rõ.")
            return
        context_lines = []
        for seg in segments:
            tag = "UNKNOWN" if seg.get("speaker") == "UNKNOWN" else str(seg.get("speaker") or "UNKNOWN")
            seg_id = str(seg.get("segment_id") or f"SEG_{int(seg.get('index') or 0):04d}")
            context_lines.append(f"[{seg_id}] [{tag}] {seg.get('text') or ''}")
        prompt = (
            "Bạn là LUNA SPEAKER MAPPER. Không viết lại, sửa, rút gọn hay dịch bất kỳ chữ nào. "
            "Chỉ phân vai cho segment đang UNKNOWN. Dùng ngữ cảnh toàn bộ câu chuyện để suy luận lượt thoại. "
            "Nếu không chắc, giữ UNKNOWN và confidence thấp.\n\n"
            f"Nhân vật đã biết: {', '.join(speakers) if speakers else 'chưa có'}\n"
            "Phản hồi chỉ chứa marker và JSON, không thêm giải thích:\n"
            "LUNA_SPEAKER_MAP_BEGIN\n"
            '{"assignments":[{"segment_id":"SEG_0002","speaker":"Lan","confidence":0.97}]}\n'
            "LUNA_SPEAKER_MAP_END\n\nSEGMENTS:\n" + "\n".join(context_lines)
        )
        schema = {
            "type": "object",
            "required": ["assignments"],
            "properties": {
                "assignments": {"type": "array", "items": {"type": "object", "required": ["segment_id", "speaker"], "properties": {
                    "segment_id": {"type": "string"}, "speaker": {"type": "string"}, "confidence": {"type": "number"}
                }}}
            },
        }
        provider = str(self.app.settings.get("ai.provider", "") or "chatgpt_assist").strip().lower() or "chatgpt_assist"
        model = str(self.app.settings.get("ai.model", "") or "").strip()
        result = self.ai.enqueue({
            "prompt": prompt,
            "provider_id": provider,
            "model": model,
            "story_id": project_id,
            "workflow_node": "VOICE_SPEAKER_ANALYSIS",
            "output_schema": schema,
            "required_keys": ["assignments"],
            "metadata": {"analysis_id": analysis_id, "bridge_return_mode": "direct_json"},
            "dedupe_key": f"voice-speaker:{analysis_id}",
            "timeout_seconds": 900,
            "max_attempts": 2,
        })
        req = result.get("request") or {}
        self._save_analysis_payload(analysis_id, status="AWAITING_GPT", ai_request_id=str(req.get("request_id") or ""), last_error="")

    @staticmethod
    def _parse_speaker_response(response_text: str) -> dict[str, Any]:
        raw = str(response_text or "").strip()
        if not raw:
            return {}
        begin = "LUNA_SPEAKER_MAP_BEGIN"
        end = "LUNA_SPEAKER_MAP_END"
        if begin in raw and end in raw:
            raw = raw.split(begin, 1)[1].split(end, 1)[0].strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S).strip()
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {}
        except Exception:
            match = re.search(r"\{.*\}", raw, re.S)
            if not match:
                return {}
            try:
                value = json.loads(match.group(0))
                return value if isinstance(value, dict) else {}
            except Exception:
                return {}

    def _apply_ai_if_ready(self, row: dict[str, Any]) -> dict[str, Any]:
        if row.get("status") != "AWAITING_GPT":
            return row
        self._save_analysis_payload(row["analysis_id"], status="NEEDS_REVIEW", last_error="Hãy chọn nhân vật cho lời thoại chưa rõ.")
        return self._analysis_row(row["analysis_id"])

    def analysis_status(self, analysis_id: str) -> dict[str, Any]:
        row = self._analysis_row(analysis_id)
        if not row:
            raise VoiceConfigurationError("Không tìm thấy phiên phân tích nhân vật.")
        row = self._apply_ai_if_ready(row)
        counts: dict[str, int] = {}
        for seg in row.get("segments") or []:
            counts[seg["speaker"]] = counts.get(seg["speaker"], 0) + 1
        row["speaker_counts"] = counts
        row["ready_for_voice"] = not row.get("unresolved") and bool(row.get("segments"))
        row.pop("source_text", None)
        return row

    def update_segments(self, analysis_id: str, updates: list[dict[str, Any]]) -> dict[str, Any]:
        row = self._analysis_row(analysis_id)
        if not row:
            raise VoiceConfigurationError("Không tìm thấy phiên phân tích nhân vật.")
        by_index = {int(s["index"]): dict(s) for s in row.get("segments") or []}
        for item in updates or []:
            try: idx = int(item.get("index"))
            except Exception: continue
            if idx in by_index:
                speaker = self._speaker_name(item.get("speaker"))
                if "text" in item:
                    value = str(item.get("text") or "").strip()
                    if not value or len(value) > self.MAX_ANALYSIS_CHARS:
                        raise VoiceConfigurationError("Lời thoại không được để trống hoặc quá dài.")
                    by_index[idx]["text"] = value
                by_index[idx]["speaker"] = speaker
                by_index[idx]["confidence"] = 1.0 if speaker != "UNKNOWN" else 0.0
                by_index[idx]["source"] = "user"
        segments = [by_index[k] for k in sorted(by_index)]
        if sum(len(x.get("text") or "") for x in segments) > self.MAX_ANALYSIS_CHARS:
            raise VoiceConfigurationError("Kịch bản sau chỉnh sửa quá dài.")
        unresolved = [s["index"] for s in segments if s["speaker"] == "UNKNOWN"]
        speakers = list(dict.fromkeys([s["speaker"] for s in segments if s["speaker"] != "UNKNOWN"]))
        if "Narrator" in speakers: speakers = ["Narrator"] + [x for x in speakers if x != "Narrator"]
        self._save_analysis_payload(analysis_id, status="READY" if not unresolved else "NEEDS_REVIEW", segments=segments, speakers=speakers, unresolved=unresolved)
        return self.analysis_status(analysis_id)

    def start_generation(self, analysis_id: str, voice_map: dict[str, Any], settings: dict[str, Any] | None = None) -> dict[str, Any]:
        row = self._analysis_row(analysis_id)
        if not row:
            raise VoiceConfigurationError("Không tìm thấy phiên phân vai.")
        row = self._apply_ai_if_ready(row)
        unresolved = row.get("unresolved") or []
        if unresolved:
            raise VoiceConfigurationError("Còn đoạn chưa xác định người nói. Hãy kiểm tra phân vai trước khi tạo Multi-Voice.")
        speakers = row.get("speakers") or []
        normalized: dict[str, dict[str, Any]] = {}
        for speaker in speakers:
            cfg = voice_map.get(speaker) if isinstance(voice_map, dict) else None
            if not isinstance(cfg, dict):
                raise VoiceConfigurationError(f"Chưa chọn giọng cho {speaker}.")
            provider_id = str(cfg.get("provider_id") or "").strip().lower()
            voice_id = str(cfg.get("voice_id") or "").strip()
            if not provider_id or not voice_id:
                raise VoiceConfigurationError(f"Chưa chọn giọng cho {speaker}.")
            provider, voice = self.studio._voice(provider_id, voice_id)
            if provider_id == "luna_voice" and not bool((voice.get("metadata") or {}).get("installed")):
                raise VoiceConfigurationError(f"Giọng của {speaker} chưa được tải.")
            caps = provider.capabilities()
            provider_settings = self.studio.normalize_settings(caps, cfg.get("settings") or {})
            studio_cfg = normalize_studio_config(cfg.get("studio") or {}, str(cfg.get("performance_preset") or "storytelling"))
            normalized[speaker] = {
                "provider_id": provider_id,
                "voice_id": voice_id,
                "voice_name": str(voice.get("name") or voice_id),
                "performance_preset": str(cfg.get("performance_preset") or "storytelling"),
                "settings": provider_settings,
                "studio": studio_cfg,
            }
        # Freeze the exact script before enqueue, so subsequent UI edits cannot change a running job.
        options = dict(settings or {})
        reuse_id = str(options.pop("reuse_run_id", "") or "")
        redo = options.pop("regenerate_index", None)
        options.pop("_segments_snapshot", None)
        options.pop("_reuse_run_id", None)
        options.pop("_regenerate_index", None)
        if reuse_id:
            prior = self._run_row(reuse_id)
            if (not re.fullmatch(r"multi-[0-9a-f]{32}", reuse_id) or not prior or
                prior.get("analysis_id") != analysis_id or prior.get("status") not in {"COMPLETED", "FAILED", "CANCELLED"}):
                raise VoiceConfigurationError("Không thể dùng lại tác vụ này.")
            if redo is not None and (not isinstance(redo, int) or redo not in {x["index"] for x in row.get("segments", [])}):
                raise VoiceConfigurationError("Không tìm thấy đoạn cần tạo lại.")
            options["_reuse_run_id"] = reuse_id
            options["_regenerate_index"] = redo
        options["_segments_snapshot"] = row.get("segments") or []
        self.save_speaker_memory(str(row.get("project_id") or ""), normalized)
        run_id = f"multi-{uuid.uuid4().hex}"
        now = time.time()
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO voice_multi_runs(run_id,analysis_id,project_id,status,voice_map_json,settings_json,total_segments,completed_segments,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (run_id, analysis_id, str(row.get("project_id") or ""), "QUEUED", json.dumps(normalized, ensure_ascii=False), json.dumps(options, ensure_ascii=False), len(row.get("segments") or []), 0, now, now),
            )
        jid = self.app.jobs.enqueue(self.JOB_TYPE, {"run_id": run_id}, priority=76, max_attempts=1, timeout_seconds=None)
        self._update_run(run_id, job_id=jid)
        return self.run_status(run_id)

    def _run_row(self, run_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM voice_multi_runs WHERE run_id=?", (str(run_id),))
        if not row: return None
        data = dict(row)
        try: data["voice_map"] = json.loads(data.pop("voice_map_json") or "{}")
        except Exception: data["voice_map"] = {}
        try: data["settings"] = json.loads(data.pop("settings_json") or "{}")
        except Exception: data["settings"] = {}
        return data

    def _update_run(self, run_id: str, **changes: Any) -> None:
        allowed = {"status", "completed_segments", "output_relpath", "segments_relpath", "job_id", "last_error"}
        fields, params = [], []
        for key, value in changes.items():
            if key in allowed: fields.append(f"{key}=?"); params.append(value)
        if not fields: return
        fields.append("updated_at=?"); params.append(time.time()); params.append(run_id)
        self.db.execute(f"UPDATE voice_multi_runs SET {','.join(fields)} WHERE run_id=?", tuple(params))

    def run_status(self, run_id: str) -> dict[str, Any]:
        row = self._run_row(run_id)
        if not row: raise VoiceConfigurationError("Không tìm thấy Multi-Voice Run.")
        total = max(1, int(row.get("total_segments") or 0)); done = int(row.get("completed_segments") or 0)
        row["progress"] = 100 if row.get("status") == "COMPLETED" else min(99, round(done * 100 / total))
        current = self.quick.workspaces.current_workspace()
        if current and row.get("output_relpath"):
            path = Path(current["path"]) / str(row["output_relpath"])
            if path.is_file(): row["audio_uri"] = path.resolve().as_uri()
        if current:
            row = output_folder.result_fields(self.quick.app, str(current["workspace_id"]), Path(current["path"]), row)
        # The frozen script remains internal; avoid sending it back on each UI poll.
        row.get("settings", {}).pop("_segments_snapshot", None)
        return row

    @staticmethod
    def _read_pcm16_mono(path: Path, target_rate: int = 24000) -> array:
        with wave.open(str(path), "rb") as wf:
            if wf.getcomptype() != "NONE" or wf.getsampwidth() != 2:
                raise MultiVoiceError("Multi-Voice hiện cần PCM WAV 16-bit từ Voice engine.")
            channels, rate, frames = wf.getnchannels(), wf.getframerate(), wf.getnframes()
            raw = array("h"); raw.frombytes(wf.readframes(frames))
        if channels > 1:
            mono = array("h")
            for i in range(0, len(raw), channels):
                mono.append(int(sum(raw[i:i+channels]) / channels))
            raw = mono
        if rate == target_rate or not raw:
            return raw
        out_len = max(1, round(len(raw) * target_rate / rate))
        out = array("h")
        scale = (len(raw) - 1) / max(1, out_len - 1)
        for i in range(out_len):
            pos = i * scale; lo = int(pos); hi = min(len(raw) - 1, lo + 1); frac = pos - lo
            out.append(int(raw[lo] * (1.0 - frac) + raw[hi] * frac))
        return out

    @classmethod
    def _merge_flexible(cls, inputs: list[Path], output: Path, *, silence_ms: int = 90, target_rate: int = 24000) -> dict[str, Any]:
        if not inputs: raise MultiVoiceError("Không có đoạn Voice để ghép.")
        silence = array("h", [0]) * max(0, round(target_rate * silence_ms / 1000))
        output.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output), "wb") as out:
            out.setnchannels(1); out.setsampwidth(2); out.setframerate(target_rate); out.setcomptype("NONE", "not compressed")
            for i, path in enumerate(inputs):
                if i and silence: out.writeframes(silence.tobytes())
                out.writeframes(cls._read_pcm16_mono(path, target_rate).tobytes())
        check = inspect_audio(output, "wav")
        if not check.get("ok"): raise MultiVoiceError(check.get("error") or "Không ghép được Multi-Voice WAV.")
        return check

    def _job_generate(self, ctx, payload: dict[str, Any]) -> dict[str, Any]:
        run_id = str(payload.get("run_id") or "")
        try:
            return self._generate(ctx, payload)
        except JobCancelled:
            self._update_run(run_id, status="CANCELLED", last_error="Đã hủy tác vụ.")
            raise
        except (JobPaused, JobInterrupted):
            raise
        except Exception as exc:
            self._update_run(run_id, status="FAILED", last_error=safe_error(exc))
            raise

    def _generate(self, ctx, payload: dict[str, Any]) -> dict[str, Any]:
        run_id = str(payload.get("run_id") or "")
        run = self._run_row(run_id)
        if not run: raise MultiVoiceError("Multi-Voice Run không tồn tại.")
        analysis = self._analysis_row(str(run["analysis_id"]))
        if not analysis: raise MultiVoiceError("Speaker Analysis không còn tồn tại.")
        options = run.get("settings") or {}
        segments = options.get("_segments_snapshot", analysis.get("segments") or [])
        voice_map = run.get("voice_map") or {}
        _wid, workspace = self.quick._workspace()
        root = self.quick.audio_run_root(workspace, str(run.get("project_id") or ""), "multi", run_id)
        seg_dir = root / "segments"; seg_dir.mkdir(parents=True, exist_ok=True)
        self._update_run(run_id, status="RUNNING", last_error="")
        prior_root = None
        prior_id = options.get("_reuse_run_id")
        if prior_id:
            prior_root = self.quick.audio_run_root(workspace, str(run.get("project_id") or ""), "multi", prior_id) / "segments"
        files: list[Path] = []; final_items: list[tuple[Path, int]] = []; timing: list[dict[str, Any]] = []; cursor = 0.0
        for pos, seg in enumerate(segments, 1):
            ctx.raise_if_interrupted()
            speaker = str(seg.get("speaker") or "UNKNOWN")
            cfg = voice_map.get(speaker) or {}
            provider_id = str(cfg.get("provider_id") or ""); voice_id = str(cfg.get("voice_id") or "")
            provider, voice = self.studio._voice(provider_id, voice_id)
            caps = provider.capabilities()
            settings = self.studio.normalize_settings(caps, cfg.get("settings") or run.get("settings") or {})
            studio_cfg = normalize_studio_config(cfg.get("studio") or {}, str(cfg.get("performance_preset") or "storytelling"))
            out = seg_dir / f"segment_{pos:04d}_{re.sub(r'[^A-Za-z0-9_-]+','_',speaker)[:32] or 'speaker'}.wav"
            segment_text = str(seg.get("text") or "")
            signature = hashlib.sha256(json.dumps(["017",seg.get("index"), speaker, segment_text, cfg,voice.get("metadata",{})], sort_keys=True, ensure_ascii=False,default=str).encode("utf-8")).hexdigest()
            checkpoint = out.with_suffix(".checkpoint.json")
            reused = False
            candidates=[out]
            if prior_root and seg.get("index") != options.get("_regenerate_index"):
                candidates.append(prior_root / out.name)
            for old in candidates:
                try:
                    record = json.loads(old.with_suffix(".checkpoint.json").read_text(encoding="utf-8"))
                    if record.get("signature") == signature:
                        info = inspect_audio(old, "wav")
                        if info.get("ok") and info.get("sha256") == record.get("sha256"):
                            inspect_wav(old,min_duration=.05,max_duration=None)
                            if old != out:shutil.copyfile(old, out)
                            reused = True;break
                except (OSError, ValueError, TypeError, wave.Error, EOFError):
                    pass
            units = split_text_units(segment_text, studio_cfg) if studio_cfg.get("enabled") and not reused else []
            if not units and not reused:
                units = split_text_units(segment_text,{**studio_cfg,"enabled":True,"auto_punctuation":False})
            part_items: list[tuple[Path, int]] = []
            last_result = None
            for sub_pos, unit in enumerate(units, 1):
                target = out if len(units) == 1 else seg_dir / f"segment_{pos:04d}_part_{sub_pos:03d}.wav"
                req = VoiceSynthesisRequest(f"multi-seg-{uuid.uuid4().hex}", voice_id, str(voice.get("name") or voice_id), str(unit.text or ""), target, "wav", {**settings, "_luna_fresh_audio": True} if seg.get("index") == options.get("_regenerate_index") else settings, 600.0)
                try:
                    ctx.raise_if_interrupted()
                    last_result = provider.synthesize(req)
                    inspect_wav(Path(last_result.output_path),min_duration=.05,max_duration=None)
                except (JobPaused,JobCancelled,JobInterrupted):raise
                except Exception as exc:
                    message=f"Đoạn {pos}/{len(segments)} · phần {sub_pos} · {speaker} · {voice.get('name') or voice_id}: {safe_error(exc)}"
                    self._update_run(run_id, status="FAILED", last_error=message); raise MultiVoiceError(message) from exc
                check_part = inspect_audio(Path(last_result.output_path), "wav")
                if not check_part.get("ok"):
                    self._update_run(run_id, status="FAILED", last_error=str(check_part.get("error") or "Audio lỗi")); raise MultiVoiceError(str(check_part.get("error") or "Audio lỗi"))
                part_items.append((Path(last_result.output_path), int(unit.pause_after_ms or 0)))
            if len(part_items) > 1:
                check = merge_studio_wav(part_items, out, target_rate=24000, normalize_loudness=bool(studio_cfg.get("normalize_loudness", True)), fade_ms=int(studio_cfg.get("fade_ms", 8)))
            else:
                check = inspect_audio(out, "wav")
            if not check.get("ok"):
                self._update_run(run_id, status="FAILED", last_error=str(check.get("error") or "Audio lỗi")); raise MultiVoiceError(str(check.get("error") or "Audio lỗi"))
            # Save only completed, inspected WAVs. A corrupt or edited segment never matches.
            checked = check
            if not checked.get("ok"):
                raise MultiVoiceError("Đoạn audio không hợp lệ.")
            tmp=checkpoint.with_suffix('.tmp')
            tmp.write_text(json.dumps({"signature": signature, "sha256": checked.get("sha256")}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(checkpoint)
            duration = float(check.get("duration_seconds") or 0.0)
            segment_pause_ms = 0 if pos == len(segments) else max(self.SILENCE_MS, min(900, int(studio_cfg.get("sentence_pause_ms") or self.SILENCE_MS)))
            timing.append({"segment": pos, "speaker": speaker, "text": segment_text, "voice_id": voice_id, "voice_name": str(voice.get("name") or voice_id), "provider_id": provider_id, "performance_preset": cfg.get("performance_preset") or "storytelling", "studio": studio_cfg, "start_seconds": round(cursor,4), "end_seconds": round(cursor+duration,4), "duration_seconds": round(duration,4), "pause_after_ms": segment_pause_ms, "audio": out.relative_to(root).as_posix(), "reused": reused})
            cursor += duration + (segment_pause_ms / 1000.0)
            files.append(out); final_items.append((out, segment_pause_ms)); self._update_run(run_id, completed_segments=pos); ctx.set_progress(pos, len(segments), f"Studio Multi-Voice {pos}/{len(segments)} · {speaker}")
            self.studio.repo.touch_recent(provider_id, voice_id)
        self._update_run(run_id, status="MERGING")
        final = root / f"{self.quick._safe_name(str(analysis.get('source_label') or 'Story'),'Story')}_MULTI_VOICE.wav"
        try:
            merged = merge_studio_wav(final_items, final, target_rate=24000, normalize_loudness=True, fade_ms=8)
            meta = {"version": 2, "run_id": run_id, "analysis_id": analysis["analysis_id"], "project_id": str(run.get("project_id") or ""), "source_label": analysis.get("source_label") or "", "duration_seconds": merged.get("duration_seconds") or 0, "voice_map": voice_map, "segments": timing}
            meta_path = root / "segments.json"; meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            output_rel = final.resolve().relative_to(workspace).as_posix(); meta_rel = meta_path.resolve().relative_to(workspace).as_posix()
            published = output_folder.publish(self.quick.app, _wid, workspace, run_id, final)
        except Exception as exc:
            message = f"Không thể hoàn tất hoặc lưu audio: {safe_error(exc)}"
            self._update_run(run_id, status="FAILED", last_error=message)
            raise MultiVoiceError(message) from exc
        self._update_run(run_id, status="COMPLETED", completed_segments=len(segments), output_relpath=output_rel, segments_relpath=meta_rel, last_error="")
        self.events.publish("voice.multi.completed", {"run_id": run_id, "project_id": str(run.get("project_id") or ""), "output_relpath": output_rel})
        return {"run_id": run_id, "output_relpath": output_rel, "segments_relpath": meta_rel}
