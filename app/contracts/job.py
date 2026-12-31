from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol


class JobStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    RETRYING = "RETRYING"


TERMINAL_JOB_STATUSES = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    job_type: str
    status: JobStatus
    payload: Mapping[str, Any] = field(default_factory=dict)
    result: Mapping[str, Any] = field(default_factory=dict)
    progress_current: int = 0
    progress_total: int = 0
    progress_message: str = ""
    priority: int = 100
    attempt: int = 0
    max_attempts: int = 3
    timeout_seconds: float | None = None
    next_run_at: float | None = None
    last_error: str = ""
    created_at: float = 0.0
    updated_at: float = 0.0

    @property
    def progress_ratio(self) -> float:
        if self.progress_total <= 0:
            return 0.0
        return max(0.0, min(1.0, self.progress_current / self.progress_total))

    @property
    def error(self) -> str:
        """Backward-compatible alias for UI/domain code.

        The persisted job schema calls this field ``last_error``. Older/newer
        feature modules occasionally used ``error`` while polling a JobRecord;
        exposing the read-only alias keeps the contract stable without changing
        the database schema.
        """
        return self.last_error


class JobStore(Protocol):
    def get(self, job_id: str) -> JobRecord | None: ...
    def enqueue(self, record: JobRecord, dependencies: tuple[str, ...] = ()) -> None: ...
    def set_status(self, job_id: str, status: JobStatus, *, error: str = "", next_run_at: float | None = None) -> None: ...
