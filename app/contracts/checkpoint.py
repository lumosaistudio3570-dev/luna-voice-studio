from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol


@dataclass(frozen=True)
class CheckpointRecord:
    job_id: str
    job_type: str
    step: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class CheckpointStore(Protocol):
    def save(self, record: CheckpointRecord) -> None: ...
    def load(self, job_id: str) -> CheckpointRecord | None: ...
    def delete(self, job_id: str) -> None: ...
