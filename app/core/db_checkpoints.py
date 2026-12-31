from __future__ import annotations

import json

from app.contracts.checkpoint import CheckpointRecord
from .database import DatabaseEngine


class DatabaseCheckpointStore:
    def __init__(self, db: DatabaseEngine) -> None:
        self.db = db

    def save(self, record: CheckpointRecord) -> None:
        self.db.execute("""INSERT INTO checkpoints(job_id,job_type,step,payload_json,updated_at) VALUES(?,?,?,?,?)
            ON CONFLICT(job_id) DO UPDATE SET job_type=excluded.job_type,step=excluded.step,payload_json=excluded.payload_json,updated_at=excluded.updated_at""",
            (record.job_id, record.job_type, record.step, json.dumps(dict(record.payload), ensure_ascii=False), record.updated_at))

    def load(self, job_id: str) -> CheckpointRecord | None:
        row = self.db.query_one("SELECT * FROM checkpoints WHERE job_id=?", (job_id,))
        if row is None: return None
        return CheckpointRecord(job_id=row["job_id"], job_type=row["job_type"], step=row["step"], payload=json.loads(row["payload_json"]), updated_at=row["updated_at"])

    def delete(self, job_id: str) -> None:
        self.db.execute("DELETE FROM checkpoints WHERE job_id=?", (job_id,))
