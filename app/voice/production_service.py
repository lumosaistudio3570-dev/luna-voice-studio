from __future__ import annotations

import hashlib
import math
import re
import time
import uuid
from pathlib import Path
from threading import RLock
from typing import Any

from app.core.jobs import JobCancelled, JobInterrupted, JobPaused
from app.security.policy import SecurityBoundaryError, is_within, safe_error, safe_resolve_under

from .audio import AudioIntegrityError, inspect_audio, merge_wav
from .errors import VoiceConfigurationError, VoiceSynthesisError
from .models import VoiceSynthesisRequest
from .production_repository import VoiceProductionRepository


class VoiceProductionFailure(RuntimeError):
    retryable = False


class VoiceProductionService:
    JOB_TYPE = "voice_production_run"

    def __init__(self, app, studio) -> None:
        self.app = app
        self.studio = studio
        self.db = app.database
        self.events = app.events
        self.repo = VoiceProductionRepository(self.db)
        self._active_requests: dict[str, tuple[str, str]] = {}
        self._lock = RLock()
        self._unsubscribe = None
        self._started = False

    @property
    def stories(self):
        return self.app.services.get("story_projects")

    # Sản xuất Voice từ Final Story cần Story Engine, không có trong bản LUNA Voice.
    @property
    def validator(self):
        service = self.app.services.try_get("story_validation")
        if service is None:
            raise VoiceConfigurationError("Bản LUNA Voice không hỗ trợ tạo audio từ Final Story. Hãy dán văn bản hoặc chọn file.")
        return service

    @property
    def writer(self):
        service = self.app.services.try_get("story_writer")
        if service is None:
            raise VoiceConfigurationError("Bản LUNA Voice không hỗ trợ tạo audio từ Final Story. Hãy dán văn bản hoặc chọn file.")
        return service

    @property
    def workspaces(self):
        return self.app.services.get("workspace_manager")

    def start(self) -> None:
        self.repo.ensure_schema()
        self.app.jobs.register_handler(self.JOB_TYPE, self._run_job, resource_category="default")
        self._unsubscribe = self.events.subscribe("app.stopping", lambda _e: self._cancel_all_active())
        self._recover_domain_state()
        self._started = True

    def stop(self) -> None:
        self._cancel_all_active()
        if self._unsubscribe:
            try: self._unsubscribe()
            except Exception: pass
        self._unsubscribe = None
        self._started = False

    def _cancel_all_active(self) -> None:
        with self._lock:
            active = list(self._active_requests.items())
        for _run_id, (provider_id, request_id) in active:
            try: self.studio.provider(provider_id).cancel(request_id)
            except Exception: pass

    def _recover_domain_state(self) -> None:
        rows = self.db.query_all("SELECT run_id,status FROM voice_production_runs WHERE status IN ('RUNNING','PAUSING')")
        for row in rows:
            self.repo.update_run(row["run_id"], status="QUEUED", last_error="Recovered after application restart")
        self.db.execute("UPDATE voice_run_parts SET status='QUEUED',last_error='' WHERE status='GENERATING'")

    @staticmethod
    def _digest(text: str) -> str:
        return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()

    @staticmethod
    def _safe_segment(value: str) -> str:
        value = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip("-.")
        return value[:80] or "story"

    def _workspace_root(self) -> tuple[str, Path]:
        current = self.workspaces.current_workspace()
        if not current or not current.get("exists"):
            raise VoiceConfigurationError("Hãy tạo hoặc Relink Workspace trước khi tạo Voice.")
        return str(current["workspace_id"]), Path(current["path"])

    def _final_story(self, project_id: str) -> dict[str, Any]:
        latest = self.validator.repo.latest_final(project_id)
        if not latest or latest.get("status") != "APPROVED":
            raise VoiceConfigurationError("Story phải có Final Story Version APPROVED trước khi tạo Voice.")
        if not str(latest.get("content") or "").strip():
            raise VoiceConfigurationError("Final Story đang rỗng.")
        return latest

    def _mapped_segments(self, project_id: str, final: dict[str, Any]) -> list[dict[str, Any]]:
        mapping = final.get("mapping") or []
        segments: list[dict[str, Any]] = []
        if mapping:
            for item in mapping:
                number = int(item.get("part_number") or 0)
                revision = int(item.get("part_revision") or 0)
                version = self.writer.repo.version_detail(project_id, number, revision) if revision else None
                text = str((version or {}).get("content") or "").strip()
                if not text:
                    current = self.writer.repo.get_part(project_id, number)
                    text = str((current or {}).get("content") or "").strip()
                    revision = int((current or {}).get("current_revision") or revision)
                if not text:
                    raise VoiceConfigurationError(f"Không tìm thấy nội dung Part {number} của Final Story Version này.")
                segments.append({"part_number": number, "title": item.get("title") or f"Part {number}", "source_revision": revision, "text": text, "source_digest": self._digest(text)})
            return segments
        return self._derive_segments_from_edited_final(project_id, final)

    def _derive_segments_from_edited_final(self, project_id: str, final: dict[str, Any]) -> list[dict[str, Any]]:
        parts = self.writer.repo.list_parts(project_id)
        total = max(1, len(parts))
        content = str(final.get("content") or "").strip()
        if total == 1:
            return [{"part_number": 1, "title": (parts[0].get("title") if parts else "Part 1"), "source_revision": 0, "text": content, "source_digest": self._digest(content)}]
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", content) if p.strip()]
        weights = [max(1, int(p.get("actual_words") or p.get("target_words") or 1)) for p in parts]
        total_weight = sum(weights)
        if len(paragraphs) >= total:
            chunks: list[list[str]] = [[] for _ in range(total)]
            words = [max(1, len(re.findall(r"\S+", p))) for p in paragraphs]
            target_cumulative = []
            acc = 0.0
            for weight in weights[:-1]:
                acc += weight / total_weight
                target_cumulative.append(acc * sum(words))
            current = 0; running = 0
            for para, count in zip(paragraphs, words):
                if current < total - 1 and chunks[current] and running >= target_cumulative[current]:
                    current += 1
                chunks[current].append(para); running += count
            texts = ["\n\n".join(chunk).strip() for chunk in chunks]
        else:
            tokens = content.split()
            texts = []
            cursor = 0
            for index, weight in enumerate(weights):
                remaining_parts = total - index
                if index == total - 1:
                    end = len(tokens)
                else:
                    ideal = round(len(tokens) * weight / total_weight)
                    min_remaining = remaining_parts - 1
                    end = min(len(tokens) - min_remaining, max(cursor + 1, cursor + ideal))
                texts.append(" ".join(tokens[cursor:end]).strip()); cursor = end
        result = []
        for index in range(total):
            text = texts[index] if index < len(texts) else ""
            if not text:
                raise VoiceConfigurationError("Không thể chia Final Story đã chỉnh sửa thành các Voice Part hợp lệ.")
            part = parts[index] if index < len(parts) else {}
            result.append({"part_number": index + 1, "title": part.get("title") or f"Part {index+1}", "source_revision": 0, "text": text, "source_digest": self._digest(text)})
        return result

    def _profile(self, profile_id: str) -> dict[str, Any]:
        profile = self.studio.repo.get(profile_id)
        if not profile:
            raise VoiceConfigurationError("Voice Profile không tồn tại.")
        provider, voice = self.studio._voice(profile["provider_id"], profile["voice_id"])
        caps = provider.capabilities()
        if not caps.synthesize:
            raise VoiceConfigurationError("Voice Provider này không hỗ trợ synthesis.")
        if profile["output_format"] not in caps.output_formats:
            raise VoiceConfigurationError("Voice Profile dùng output format provider không còn hỗ trợ.")
        return {**profile, "provider": provider, "voice": voice, "capabilities": caps}

    def start_generation(self, project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        self.stories.detail(project_id)
        final = self._final_story(project_id)
        profile_id = str(payload.get("profile_id") or "").strip()
        if not profile_id:
            preferred = self.studio.repo.preferred(project_id)
            profile_id = str((preferred or {}).get("profile_id") or "")
        profile = self._profile(profile_id)
        if profile["project_id"] != project_id:
            raise VoiceConfigurationError("Voice Profile không thuộc Story Project này.")
        silence_ms = max(0, min(5000, int(payload.get("silence_ms", 500) or 0)))
        segments = self._mapped_segments(project_id, final)
        workspace_id, _root = self._workspace_root()
        run = self.repo.create_run(
            workspace_id=workspace_id, project_id=project_id, profile_id=profile_id,
            final_version_id=final["final_version_id"], final_revision=final["revision"], output_format=profile["output_format"],
            silence_ms=silence_ms, parts=segments, metadata={"final_story_source_type": final.get("source_type"), "created_from": "final_story"},
        )
        job_id = self._enqueue(run["run_id"])
        run = self.repo.update_run(run["run_id"], job_id=job_id, status="QUEUED")
        self.events.publish("voice.production.queued", {"project_id": project_id, "run_id": run["run_id"], "parts": len(segments)})
        return self.snapshot(project_id, run_id=run["run_id"])

    def _enqueue(self, run_id: str) -> str:
        return self.app.jobs.enqueue(self.JOB_TYPE, {"run_id": run_id}, max_attempts=1, timeout_seconds=None, priority=80)

    def _run_folder(self, root: Path, project_id: str, run_id: str) -> Path:
        legacy = safe_resolve_under(root, Path("Voice") / self._safe_segment(project_id) / self._safe_segment(run_id))
        if legacy.is_dir():
            return legacy
        return safe_resolve_under(self.studio.quick.project_audio_root(root, project_id), Path("production") / self._safe_segment(run_id))

    def _part_output(self, root: Path, run: dict[str, Any], part_number: int, revision: int, fmt: str) -> Path:
        return self._run_folder(root, run["project_id"], run["run_id"]) / "parts" / f"part_{part_number:03d}_v{revision:03d}.{fmt}"

    def _final_output(self, root: Path, project_id: str, revision: int, fmt: str) -> Path:
        return safe_resolve_under(self.studio.quick.project_audio_root(root, project_id), Path("production") / "final" / f"final_voice_v{revision:03d}.{fmt}")

    @staticmethod
    def _is_voice_path(root: Path, path: Path) -> bool:
        if not is_within(root, path):
            return False
        if is_within(root / "Voice", path):
            return True
        try:
            parts = path.resolve(strict=False).relative_to(root.resolve(strict=False)).parts
            return len(parts) >= 4 and parts[0].casefold() == "projects" and parts[2].casefold() == "audio"
        except (ValueError, OSError):
            return False

    def _relative(self, root: Path, path: Path) -> str:
        resolved = path.resolve(strict=False)
        if not self._is_voice_path(root, resolved):
            raise VoiceProductionFailure("Voice output vượt ra ngoài vùng Voice của Workspace.")
        return resolved.relative_to(root.resolve(strict=False)).as_posix()

    @staticmethod
    def _stored_audio_path(root: Path, relative_path: str) -> Path:
        try:
            candidate = safe_resolve_under(root, str(relative_path or ""))
        except SecurityBoundaryError as exc:
            raise VoiceProductionFailure("Đường dẫn Voice asset không an toàn.") from exc
        if not VoiceProductionService._is_voice_path(root, candidate):
            raise VoiceProductionFailure("Voice asset nằm ngoài vùng Voice được bảo vệ.")
        return candidate

    def _active_set(self, run_id: str, provider_id: str, request_id: str) -> None:
        with self._lock: self._active_requests[run_id] = (provider_id, request_id)

    def _active_clear(self, run_id: str, request_id: str) -> None:
        with self._lock:
            current = self._active_requests.get(run_id)
            if current and current[1] == request_id:
                self._active_requests.pop(run_id, None)

    def _raise_if_interrupted(self, ctx, run_id: str, current_part: int = 0) -> None:
        if ctx.manager._stop.is_set():
            self.repo.update_run(run_id, status="QUEUED", current_part=current_part, last_error="Recovered after application shutdown")
            raise JobInterrupted()
        if ctx.control.cancel.is_set():
            self.repo.update_run(run_id, status="CANCELLED", current_part=current_part, last_error="Cancelled by user")
            raise JobCancelled()
        if ctx.control.pause.is_set():
            self.repo.update_run(run_id, status="PAUSED", current_part=current_part, last_error="")
            raise JobPaused()

    def _run_job(self, ctx, payload: dict[str, Any]) -> dict[str, Any]:
        run_id = str(payload.get("run_id") or "")
        run = self.repo.get_run(run_id)
        if not run:
            raise VoiceProductionFailure("Voice Production Run không tồn tại.")
        _workspace_id, root = self._workspace_root()
        self.repo.update_run(run_id, status="RUNNING", failed_part=None, last_error="")
        parts = self.repo.parts(run_id)
        for part in parts:
            current = self.repo.part(run_id, part["part_number"]) or part
            if current["status"] == "COMPLETED":
                asset = self.repo.current_asset(run_id, current["part_number"])
                check = self._check_asset(root, current, asset)
                if check["ok"]:
                    continue
                self.repo.update_part(run_id, current["part_number"], status="QUEUED", last_error=check["error"])
            self._raise_if_interrupted(ctx, run_id, int(current.get("part_number") or 0))
            part_number = current["part_number"]
            profile = self._profile(current["profile_id"])
            if profile["output_format"] != run["output_format"]:
                message = "Voice Profile của Part dùng format khác Run; hãy chọn Profile cùng output format để merge an toàn."
                self.repo.update_part(run_id, part_number, status="FAILED", last_error=message)
                self.repo.update_run(run_id, status="FAILED", failed_part=part_number, last_error=message)
                raise VoiceProductionFailure(message)
            settings = dict(profile["settings"])
            settings.update(current.get("settings_override") or {})
            settings = self.studio.normalize_settings(profile["capabilities"], settings)
            attempt = current["attempt"] + 1
            asset_revision = self.repo.next_asset_revision(run_id, part_number)
            output = self._part_output(root, run, part_number, asset_revision, run["output_format"])
            request_id = f"voice-part-{uuid.uuid4().hex}"
            self.repo.update_part(run_id, part_number, status="GENERATING", attempt=attempt, last_error="")
            self.repo.update_run(run_id, status="RUNNING", current_part=part_number, failed_part=None, last_error="")
            self._active_set(run_id, profile["provider_id"], request_id)
            started = time.time()
            try:
                result = profile["provider"].synthesize(VoiceSynthesisRequest(
                    request_id, profile["voice_id"], profile["voice_name"], current["source_text"], output,
                    run["output_format"], settings, 600.0,
                ))
            except Exception as exc:
                if ctx.manager._stop.is_set():
                    self.repo.update_part(run_id, part_number, status="QUEUED", last_error="Interrupted by shutdown")
                    self.repo.update_run(run_id, status="QUEUED", current_part=part_number, last_error="Recovered after shutdown")
                    raise JobInterrupted()
                if ctx.control.cancel.is_set():
                    self.repo.update_part(run_id, part_number, status="CANCELLED", last_error="Cancelled")
                    self.repo.update_run(run_id, status="CANCELLED", current_part=part_number, last_error="Cancelled")
                    raise JobCancelled()
                if ctx.control.pause.is_set():
                    self.repo.update_part(run_id, part_number, status="QUEUED", last_error="")
                    self.repo.update_run(run_id, status="PAUSED", current_part=part_number, last_error="")
                    raise JobPaused()
                message = safe_error(exc)
                self.repo.update_part(run_id, part_number, status="FAILED", last_error=message)
                self.repo.update_run(run_id, status="FAILED", current_part=part_number, failed_part=part_number, last_error=message)
                raise VoiceProductionFailure(message) from exc
            finally:
                self._active_clear(run_id, request_id)
            result_path = Path(result.output_path).resolve(strict=False)
            expected_path = output.resolve(strict=False)
            if result_path != expected_path or not self._is_voice_path(root, result_path):
                message = "Voice Provider trả output ngoài đường dẫn LUNA đã cấp."
                self.repo.update_part(run_id, part_number, status="FAILED", last_error=message)
                self.repo.update_run(run_id, status="FAILED", current_part=part_number, failed_part=part_number, last_error=message)
                raise VoiceProductionFailure(message)
            check = inspect_audio(result_path, result.output_format)
            if not check.get("ok"):
                message = check.get("error") or "Provider tạo file audio không hợp lệ."
                self.repo.update_part(run_id, part_number, status="FAILED", last_error=message)
                self.repo.update_run(run_id, status="FAILED", current_part=part_number, failed_part=part_number, last_error=message)
                raise VoiceProductionFailure(message)
            asset = self.repo.save_asset(
                run_id=run_id, project_id=run["project_id"], part_number=part_number, source_revision=current["source_revision"],
                profile_id=profile["profile_id"], provider_id=profile["provider_id"], voice_id=profile["voice_id"], output_format=run["output_format"],
                relative_path=self._relative(root, result_path), bytes_written=int(check["bytes"]), duration_seconds=float(check.get("duration_seconds") or result.duration_seconds or 0),
                sha256=str(check.get("sha256") or ""), source_digest=current["source_digest"], settings=settings, request_id=request_id,
            )
            completed = sum(1 for p in self.repo.parts(run_id) if p["status"] == "COMPLETED")
            self.repo.update_run(run_id, completed_parts=completed, current_part=part_number, metadata={**run.get("metadata", {}), "last_part_elapsed": round(time.time() - started, 3)})
            self.events.publish("voice.production.part.completed", {"run_id": run_id, "project_id": run["project_id"], "part_number": part_number, "asset_id": asset["asset_id"]})
            self._raise_if_interrupted(ctx, run_id, part_number)
            ctx.set_progress(completed, run["total_parts"], f"Voice Part {part_number}/{run['total_parts']}")
        self._raise_if_interrupted(ctx, run_id, run["total_parts"])
        final = self._merge_run(run_id, root)
        self.repo.update_run(run_id, status="COMPLETED", current_part=run["total_parts"], completed_parts=run["total_parts"], failed_part=None, last_error="")
        self.events.publish("voice.production.completed", {"run_id": run_id, "project_id": run["project_id"], "final_voice_id": final["final_voice_id"]})
        return {"run_id": run_id, "final_voice_id": final["final_voice_id"], "revision": final["revision"]}

    def _check_asset(self, root: Path, part: dict[str, Any], asset: dict[str, Any] | None) -> dict[str, Any]:
        if not asset:
            return {"ok": False, "status": "MISSING", "error": "Voice Part chưa có asset hiện tại."}
        if asset["source_digest"] != part["source_digest"] or int(asset.get("source_revision") or 0) != int(part.get("source_revision") or 0):
            return {"ok": False, "status": "WRONG_VERSION", "error": "Voice Part được tạo từ Story Part/Final source version khác."}
        _wid, root = self._workspace_root()
        try:
            path = self._stored_audio_path(root, asset["relative_path"])
        except VoiceProductionFailure as exc:
            return {"ok": False, "status": "INVALID_PATH", "error": safe_error(exc)}
        check = inspect_audio(path, asset["output_format"])
        if not check.get("ok"):
            return check
        if asset.get("sha256") and check.get("sha256") != asset["sha256"]:
            return {"ok": False, "status": "CORRUPT", "error": "Voice Part hash không còn khớp dữ liệu đã lưu."}
        return {"ok": True, **check, "path": str(path)}

    def _merge_run(self, run_id: str, root: Path) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if not run:
            raise VoiceProductionFailure("Voice Run không tồn tại khi merge.")
        parts = self.repo.parts(run_id)
        manifest = []
        paths: list[Path] = []
        for part in parts:
            asset = self.repo.current_asset(run_id, part["part_number"])
            check = self._check_asset(root, part, asset)
            if not check.get("ok"):
                raise VoiceProductionFailure(f"Part {part['part_number']}: {check.get('error') or check.get('status')}")
            assert asset is not None
            paths.append(self._stored_audio_path(root, asset["relative_path"]))
            manifest.append({"part_number": part["part_number"], "asset_id": asset["asset_id"], "asset_revision": asset["revision"], "source_revision": part["source_revision"], "profile_id": asset["profile_id"], "duration_seconds": asset["duration_seconds"]})
        next_revision = self.repo.next_final_revision(run["project_id"])
        output = self._final_output(root, run["project_id"], next_revision, run["output_format"])
        if run["output_format"] == "wav":
            merged = merge_wav(paths, output, silence_ms=run["silence_ms"])
        else:
            raise VoiceProductionFailure("Runtime hiện chưa có codec merger an toàn cho format này; hãy dùng WAV hoặc provider/runtime có merger tương thích.")
        final = self.repo.save_final(
            project_id=run["project_id"], run_id=run_id, final_story_version_id=run["final_version_id"], profile_id=run["profile_id"], output_format=run["output_format"],
            relative_path=self._relative(root, output), bytes_written=int(merged["bytes"]), duration_seconds=float(merged.get("duration_seconds") or 0), sha256=str(merged.get("sha256") or ""), part_manifest=manifest, preferred=True,
        )
        voice_doc = ((self.stories.detail(run["project_id"]).get("documents") or {}).get("voice") or {}).get("data") or {}
        self.stories.save_document(run["project_id"], "voice", {**voice_doc, "production_run_id": run_id, "preferred_final_voice_id": final["final_voice_id"], "final_voice_revision": final["revision"], "final_voice_format": final["output_format"], "final_voice_relpath": final["relative_path"], "generated_at": time.time()}, state="VOICE_READY")
        return final

    def pause(self, run_id: str) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if not run:
            raise VoiceConfigurationError("Voice Run không tồn tại.")
        if run["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
            return self.snapshot(run["project_id"], run_id=run_id)
        self.repo.update_run(run_id, status="PAUSED")
        if run.get("job_id"):
            self.app.jobs.pause(run["job_id"])
        return self.snapshot(run["project_id"], run_id=run_id)

    def resume(self, run_id: str) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if not run:
            raise VoiceConfigurationError("Voice Run không tồn tại.")
        if run["status"] == "COMPLETED":
            return self.snapshot(run["project_id"], run_id=run_id)
        job = self.app.jobs.repository.get(run.get("job_id") or "") if run.get("job_id") else None
        if job and str(job.status.value) in {"PAUSED", "RUNNING", "QUEUED", "RETRYING"}:
            self.repo.update_run(run_id, status="QUEUED", last_error="")
            self.app.jobs.resume(run["job_id"])
        elif not job or str(job.status.value) in {"FAILED", "CANCELLED", "COMPLETED"}:
            job_id = self._enqueue(run_id)
            self.repo.update_run(run_id, status="QUEUED", job_id=job_id, last_error="")
        else:
            self.repo.update_run(run_id, status="QUEUED", last_error="")
        return self.snapshot(run["project_id"], run_id=run_id)

    def cancel(self, run_id: str) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if not run:
            raise VoiceConfigurationError("Voice Run không tồn tại.")
        self.repo.update_run(run_id, status="CANCELLED", last_error="Cancelled by user")
        if run.get("job_id"):
            self.app.jobs.cancel(run["job_id"])
        with self._lock:
            active = self._active_requests.get(run_id)
        if active:
            try: self.studio.provider(active[0]).cancel(active[1])
            except Exception: pass
        return self.snapshot(run["project_id"], run_id=run_id)

    def retry_part(self, run_id: str, part_number: int) -> dict[str, Any]:
        run = self.repo.get_run(run_id); part = self.repo.part(run_id, part_number)
        if not run or not part:
            raise VoiceConfigurationError("Voice Run/Part không tồn tại.")
        self.repo.update_part(run_id, part_number, status="QUEUED", last_error="")
        for later in self.repo.parts(run_id):
            if later["part_number"] > int(part_number) and later["status"] in {"FAILED", "CANCELLED"}:
                self.repo.update_part(run_id, later["part_number"], status="QUEUED", last_error="")
        job_id = self._enqueue(run_id)
        self.repo.update_run(run_id, status="QUEUED", failed_part=None, job_id=job_id, last_error="")
        return self.snapshot(run["project_id"], run_id=run_id)

    def regenerate_part(self, run_id: str, part_number: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        run = self.repo.get_run(run_id); part = self.repo.part(run_id, part_number)
        if not run or not part:
            raise VoiceConfigurationError("Voice Run/Part không tồn tại.")
        profile_id = str(payload.get("profile_id") or part["profile_id"] or run["profile_id"])
        profile = self._profile(profile_id)
        if profile["project_id"] != run["project_id"]:
            raise VoiceConfigurationError("Voice Profile không thuộc Story này.")
        if profile["output_format"] != run["output_format"]:
            raise VoiceConfigurationError("Regenerate Part phải dùng Voice Profile cùng output format với Run hiện tại để Final Audio merge an toàn.")
        overrides = payload.get("settings") or {}
        normalized = self.studio.normalize_settings(profile["capabilities"], {**profile["settings"], **overrides})
        override_only = {key: value for key, value in normalized.items() if value != profile["settings"].get(key)}
        self.repo.update_part(run_id, part_number, profile_id=profile_id, settings_override=override_only, status="QUEUED", last_error="")
        job_id = self._enqueue(run_id)
        self.repo.update_run(run_id, status="QUEUED", failed_part=None, job_id=job_id, last_error="")
        return self.snapshot(run["project_id"], run_id=run_id)

    def integrity(self, run_id: str) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if not run:
            raise VoiceConfigurationError("Voice Run không tồn tại.")
        _wid, root = self._workspace_root()
        checks = []
        for part in self.repo.parts(run_id):
            asset = self.repo.current_asset(run_id, part["part_number"])
            check = self._check_asset(root, part, asset)
            checks.append({"part_number": part["part_number"], "asset_id": (asset or {}).get("asset_id", ""), **check})
        return {"run_id": run_id, "ok": all(item.get("ok") for item in checks), "checks": checks}

    def set_preferred_final(self, project_id: str, final_voice_id: str) -> dict[str, Any]:
        final = self.repo.set_preferred_final(project_id, final_voice_id)
        if not final:
            raise VoiceConfigurationError("Final Voice Version không tồn tại trong Story này.")
        doc = ((self.stories.detail(project_id).get("documents") or {}).get("voice") or {}).get("data") or {}
        self.stories.save_document(project_id, "voice", {**doc, "preferred_final_voice_id": final["final_voice_id"], "final_voice_revision": final["revision"], "final_voice_format": final["output_format"], "final_voice_relpath": final["relative_path"]}, state="VOICE_READY")
        return final

    def _decorate_asset(self, root: Path, part: dict[str, Any], asset: dict[str, Any] | None) -> dict[str, Any]:
        if not asset:
            return {"integrity": "MISSING", "audio_uri": "", "versions": self.repo.asset_versions(part["run_id"], part["part_number"])}
        check = self._check_asset(root, part, asset)
        path = self._stored_audio_path(root, asset["relative_path"])
        return {"asset": asset, "integrity": check.get("status", "OK") if not check.get("ok") else "OK", "integrity_error": "" if check.get("ok") else check.get("error", ""), "audio_uri": path.resolve().as_uri() if path.is_file() else "", "versions": self.repo.asset_versions(part["run_id"], part["part_number"])}

    def snapshot(self, project_id: str, *, run_id: str | None = None) -> dict[str, Any]:
        self.stories.detail(project_id)
        _wid, root = self._workspace_root()
        run = self.repo.get_run(run_id) if run_id else self.repo.latest_run(project_id)
        finals = self.repo.finals(project_id)
        preferred = next((item for item in finals if item.get("preferred")), None)
        for final in finals:
            try:
                path = self._stored_audio_path(root, final["relative_path"])
                final["audio_uri"] = path.resolve().as_uri() if path.is_file() else ""
                check = inspect_audio(path, final["output_format"])
                final["integrity"] = "OK" if check.get("ok") and (not final.get("sha256") or final["sha256"] == check.get("sha256")) else (check.get("status") or "CORRUPT")
            except VoiceProductionFailure:
                final["audio_uri"] = ""
                final["integrity"] = "INVALID_PATH"
        if not run:
            return {"project_id": project_id, "run": None, "parts": [], "final_versions": finals, "preferred_final": preferred, "can_start": bool(self.validator.repo.latest_final(project_id) and self.studio.repo.preferred(project_id))}
        parts = self.repo.parts(run["run_id"])
        decorated = []
        for part in parts:
            decorated.append({**part, **self._decorate_asset(root, part, self.repo.current_asset(run["run_id"], part["part_number"]))})
        current_final = self.validator.repo.latest_final(project_id)
        stale = bool(current_final and current_final.get("final_version_id") != run.get("final_version_id"))
        elapsed = max(0.0, time.time() - run["created_at"])
        eta = None
        if run["completed_parts"] > 0 and run["completed_parts"] < run["total_parts"]:
            eta = max(0.0, (elapsed / run["completed_parts"]) * (run["total_parts"] - run["completed_parts"]))
        return {"project_id": project_id, "run": {**run, "progress": round((run["completed_parts"] / max(1, run["total_parts"])) * 100, 1), "eta_seconds": round(eta, 1) if eta is not None else None, "stale_final_story": stale}, "parts": decorated, "final_versions": finals, "preferred_final": preferred, "can_start": True}

    def health_snapshot(self) -> dict[str, Any]:
        try:
            runs = self.db.query_one("SELECT COUNT(*) AS n FROM voice_production_runs")
            assets = self.db.query_one("SELECT COUNT(*) AS n FROM voice_part_assets")
            finals = self.db.query_one("SELECT COUNT(*) AS n FROM voice_final_versions")
            return {"ready": self._started, "runs": int(runs["n"] if runs else 0), "part_assets": int(assets["n"] if assets else 0), "final_versions": int(finals["n"] if finals else 0)}
        except Exception as exc:
            return {"ready": False, "error": safe_error(exc)}
