from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event, RLock, Thread
from typing import Any, Callable, Mapping

from app.contracts.job import JobRecord, JobStatus, TERMINAL_JOB_STATUSES
from .events import EventBus
from .repositories import JobRepository
from .resources import ResourceManager


class JobCancelled(RuntimeError): pass
class JobPaused(RuntimeError): pass
class JobTimedOut(RuntimeError): pass
class JobInterrupted(RuntimeError): pass


@dataclass
class _RuntimeControl:
    cancel: Event
    pause: Event
    deadline: float | None


class JobContext:
    def __init__(self, manager: "JobManager", job: JobRecord, control: _RuntimeControl) -> None:
        self.manager = manager; self.job = job; self.control = control
        self._last_progress_write = 0.0
        self._last_progress = None

    def set_progress(self, current: int, total: int, message: str = "") -> None:
        self.raise_if_interrupted()
        current = max(0, int(current)); total = max(0, int(total)); message = str(message or "")
        now = time.monotonic(); signature = (current, total, message)
        terminal_edge = total > 0 and current >= total
        # Hot loops used to commit SQLite on every progress tick. Coalesce exact/rapid
        # updates while always persisting first/final progress and meaningful changes.
        if self._last_progress == signature and not terminal_edge:
            return
        if self._last_progress is not None and not terminal_edge and current > 0 and now - self._last_progress_write < 0.08:
            return
        self.manager.repository.set_progress(self.job.job_id, current, total, message)
        self.manager.events.publish("job.progress", {"job_id": self.job.job_id, "current": current, "total": total, "message": message})
        self._last_progress = signature; self._last_progress_write = now

    def checkpoint(self, step: str, payload: Mapping[str, Any] | None = None) -> None:
        store = self.manager.checkpoint_store
        if store is not None:
            from app.contracts.checkpoint import CheckpointRecord
            store.save(CheckpointRecord(self.job.job_id, self.job.job_type, step, payload or {}))

    def raise_if_interrupted(self) -> None:
        if self.manager._stop.is_set(): raise JobInterrupted()
        if self.control.cancel.is_set(): raise JobCancelled()
        if self.control.pause.is_set(): raise JobPaused()
        if self.control.deadline is not None and time.monotonic() >= self.control.deadline: raise JobTimedOut()


JobHandler = Callable[[JobContext, Mapping[str, Any]], Mapping[str, Any] | None]


class JobManager:
    def __init__(self, repository: JobRepository, events: EventBus, resources: ResourceManager, checkpoint_store=None, max_workers: int | None = None) -> None:
        self.repository = repository; self.events = events; self.resources = resources; self.checkpoint_store = checkpoint_store
        self._handlers: dict[str, tuple[JobHandler, str]] = {}
        self._controls: dict[str, _RuntimeControl] = {}
        self._lock = RLock(); self._stop = Event(); self._wake = Event(); self._scheduler: Thread | None = None
        self._max_workers = max_workers or resources.profile.default_workers
        self._executor: ThreadPoolExecutor | None = None
        self._error_sanitizer: Callable[[str], str] = lambda value: str(value)[:4000]

    def set_error_sanitizer(self, sanitizer: Callable[[str], str]) -> None:
        self._error_sanitizer = sanitizer

    def _safe_error(self, value: Any) -> str:
        try:
            return str(self._error_sanitizer(str(value)))[:4000]
        except Exception:
            return type(value).__name__

    def register_handler(self, job_type: str, handler: JobHandler, *, resource_category: str = "default") -> None:
        with self._lock:
            self._handlers[job_type] = (handler, resource_category)

    def enqueue(self, job_type: str, payload: Mapping[str, Any] | None = None, *, dependencies: tuple[str, ...] = (), priority: int = 100, max_attempts: int = 3, timeout_seconds: float | None = None, job_id: str | None = None) -> str:
        jid = job_id or f"{job_type}-{uuid.uuid4().hex}"
        self.repository.enqueue(JobRecord(job_id=jid, job_type=job_type, status=JobStatus.QUEUED, payload=payload or {}, priority=priority, max_attempts=max(1,max_attempts), timeout_seconds=timeout_seconds), dependencies)
        # FAST PATH: never wait for the scheduler idle polling window after new work arrives.
        # This is safe even before start(); Event remains set and the scheduler consumes it once alive.
        self._wake.set()
        self.events.publish("job.queued", {"job_id": jid, "job_type": job_type})
        return jid

    def start(self) -> None:
        self.repository.recover_interrupted()
        self._stop.clear()
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="luna-job")
        if self._scheduler is None or not self._scheduler.is_alive():
            self._scheduler = Thread(target=self._scheduler_loop, name="luna-job-scheduler", daemon=True); self._scheduler.start()

    def _scheduler_loop(self) -> None:
        idle_delay = 0.15
        while not self._stop.is_set():
            self._wake.wait(idle_delay); self._wake.clear()
            if self._stop.is_set():
                break
            self.repository.fail_jobs_with_terminal_dependency()
            ready = self.repository.next_ready(limit=self.resources.profile.default_workers * 2)
            submitted = 0
            for job in ready:
                with self._lock:
                    if job.job_id in self._controls or job.job_type not in self._handlers: continue
                    control = _RuntimeControl(Event(), Event(), None if not job.timeout_seconds else time.monotonic()+job.timeout_seconds)
                    self._controls[job.job_id] = control
                self.repository.mark_running(job.job_id)
                assert self._executor is not None
                self._executor.submit(self._execute, job, control); submitted += 1
            # Poll quickly while there is work; back off to 1 s when fully idle.
            idle_delay = 0.15 if submitted or ready else min(0.5, idle_delay * 1.6)

    def _execute(self, job: JobRecord, control: _RuntimeControl) -> None:
        handler, category = self._handlers[job.job_type]
        self.events.publish("job.started", {"job_id": job.job_id})
        try:
            with self.resources.slot(category):
                ctx = JobContext(self, job, control); ctx.raise_if_interrupted()
                result = handler(ctx, job.payload) or {}
                ctx.raise_if_interrupted()
            self.repository.complete(job.job_id, dict(result)); self.events.publish("job.completed", {"job_id": job.job_id})
        except JobPaused:
            self.repository.set_status(job.job_id, JobStatus.PAUSED); self.events.publish("job.paused", {"job_id": job.job_id})
        except JobInterrupted:
            self.repository.set_status(job.job_id, JobStatus.QUEUED, error="Interrupted by application shutdown")
            self.events.publish("job.interrupted", {"job_id": job.job_id})
        except JobCancelled:
            self.repository.set_status(job.job_id, JobStatus.CANCELLED); self.events.publish("job.cancelled", {"job_id": job.job_id})
        except JobTimedOut:
            self._retry_or_fail(job.job_id, "job timed out")
        except Exception as exc:
            message = self._safe_error(f"{type(exc).__name__}: {exc}")
            if getattr(exc, "retryable", True) is False:
                self.repository.set_status(job.job_id, JobStatus.FAILED, error=message)
                self.events.publish("job.failed", {"job_id": job.job_id, "error": message})
            else:
                self._retry_or_fail(job.job_id, message, retry_after=getattr(exc, "retry_after", None))
        finally:
            with self._lock: self._controls.pop(job.job_id, None)

    def _retry_or_fail(self, job_id: str, error: str, retry_after: float | None = None) -> None:
        error = self._safe_error(error)
        current = self.repository.get(job_id)
        if current is None: return
        if current.attempt < current.max_attempts:
            delay = max(0.25, min(300.0, float(retry_after))) if retry_after is not None else min(60.0, 2.0 ** max(0, current.attempt - 1))
            self.repository.set_status(job_id, JobStatus.RETRYING, error=error, next_run_at=time.time()+delay)
            self.events.publish("job.retrying", {"job_id": job_id, "delay": delay, "error": error})
        else:
            self.repository.set_status(job_id, JobStatus.FAILED, error=error)
            self.events.publish("job.failed", {"job_id": job_id, "error": error})

    def pause(self, job_id: str) -> None:
        job = self.repository.get(job_id)
        if job is None or job.status in TERMINAL_JOB_STATUSES: return
        with self._lock:
            control = self._controls.get(job_id)
            if control: control.pause.set()
            else: self.repository.set_status(job_id, JobStatus.PAUSED)

    def resume(self, job_id: str) -> None:
        job = self.repository.get(job_id)
        if job is None or job.status in TERMINAL_JOB_STATUSES:
            return
        with self._lock:
            control = self._controls.get(job_id)
            if control is not None and control.pause.is_set():
                control.pause.clear()
                self.events.publish("job.resumed", {"job_id": job_id})
                return
        if job.status == JobStatus.PAUSED:
            self.repository.set_status(job_id, JobStatus.QUEUED)
            self.events.publish("job.resumed", {"job_id": job_id})

    def cancel(self, job_id: str) -> None:
        job = self.repository.get(job_id)
        if job is None or job.status in TERMINAL_JOB_STATUSES: return
        with self._lock:
            control = self._controls.get(job_id)
            if control: control.cancel.set()
            else: self.repository.set_status(job_id, JobStatus.CANCELLED)

    def stop(self, wait_seconds: float = 5.0) -> None:
        self._stop.set(); self._wake.set()
        if self._scheduler is not None: self._scheduler.join(timeout=wait_seconds)
        with self._lock:
            for control in self._controls.values(): control.cancel.set()
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=False)
            self._executor = None
        self._scheduler = None
