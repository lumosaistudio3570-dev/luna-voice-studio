from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Any

from app.contracts.job import JobRecord, JobStatus
from .database import DatabaseEngine


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: str) -> Any:
    return json.loads(value or "{}")


class KeyValueRepository:
    def __init__(self, db: DatabaseEngine) -> None:
        self.db = db

    def get(self, key: str, default: Any = None) -> Any:
        row = self.db.query_one("SELECT value_json FROM app_kv WHERE key=?", (key,))
        return default if row is None else _load(row["value_json"])

    def set(self, key: str, value: Any) -> None:
        self.db.execute(
            "INSERT INTO app_kv(key,value_json,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
            (key, _dump(value), time.time()),
        )


class JobRepository:
    def __init__(self, db: DatabaseEngine) -> None:
        self.db = db

    @staticmethod
    def _record(row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"], job_type=row["job_type"], status=JobStatus(row["status"]),
            payload=_load(row["payload_json"]), result=_load(row["result_json"]),
            progress_current=row["progress_current"], progress_total=row["progress_total"],
            progress_message=row["progress_message"], priority=row["priority"], attempt=row["attempt"],
            max_attempts=row["max_attempts"], timeout_seconds=row["timeout_seconds"],
            next_run_at=row["next_run_at"], last_error=row["last_error"],
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    def enqueue(self, record: JobRecord, dependencies: tuple[str, ...] = ()) -> None:
        now = time.time()
        created = record.created_at or now
        with self.db.transaction() as c:
            c.execute("""INSERT INTO jobs(job_id,job_type,status,payload_json,result_json,progress_current,progress_total,
                progress_message,priority,attempt,max_attempts,timeout_seconds,next_run_at,last_error,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (record.job_id, record.job_type, record.status.value, _dump(record.payload), _dump(record.result),
                 record.progress_current, record.progress_total, record.progress_message, record.priority, record.attempt,
                 record.max_attempts, record.timeout_seconds, record.next_run_at, record.last_error, created, now))
            for dependency in dependencies:
                c.execute("INSERT INTO job_dependencies(job_id,depends_on_job_id) VALUES(?,?)", (record.job_id, dependency))

    def get(self, job_id: str) -> JobRecord | None:
        row = self.db.query_one("SELECT * FROM jobs WHERE job_id=?", (job_id,))
        return None if row is None else self._record(row)

    def list(self, statuses: tuple[JobStatus, ...] | None = None, limit: int = 500) -> list[JobRecord]:
        if statuses:
            marks = ",".join("?" for _ in statuses)
            rows = self.db.query_all(f"SELECT * FROM jobs WHERE status IN ({marks}) ORDER BY priority,created_at LIMIT ?", tuple(s.value for s in statuses)+(limit,))
        else:
            rows = self.db.query_all("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [self._record(r) for r in rows]

    def dependencies(self, job_id: str) -> tuple[JobRecord, ...]:
        rows = self.db.query_all("""SELECT j.* FROM jobs j JOIN job_dependencies d ON d.depends_on_job_id=j.job_id
                                  WHERE d.job_id=? ORDER BY j.created_at""", (job_id,))
        return tuple(self._record(r) for r in rows)

    def next_ready(self, limit: int = 20) -> list[JobRecord]:
        now = time.time()
        rows = self.db.query_all("""
            SELECT j.* FROM jobs j
            WHERE j.status IN ('QUEUED','RETRYING')
              AND (j.next_run_at IS NULL OR j.next_run_at <= ?)
              AND NOT EXISTS (
                SELECT 1 FROM job_dependencies d JOIN jobs dep ON dep.job_id=d.depends_on_job_id
                WHERE d.job_id=j.job_id AND dep.status != 'COMPLETED'
              )
            ORDER BY j.priority ASC, j.created_at ASC LIMIT ?
        """, (now, limit))
        return [self._record(r) for r in rows]

    def set_status(self, job_id: str, status: JobStatus, *, error: str = "", next_run_at: float | None = None) -> None:
        self.db.execute("UPDATE jobs SET status=?,last_error=?,next_run_at=?,updated_at=? WHERE job_id=?",
                        (status.value, error, next_run_at, time.time(), job_id))

    def mark_running(self, job_id: str) -> None:
        self.db.execute("UPDATE jobs SET status='RUNNING',attempt=attempt+1,next_run_at=NULL,updated_at=? WHERE job_id=?", (time.time(), job_id))

    def set_progress(self, job_id: str, current: int, total: int, message: str = "") -> None:
        self.db.execute("UPDATE jobs SET progress_current=?,progress_total=?,progress_message=?,updated_at=? WHERE job_id=?",
                        (max(0,current), max(0,total), message[:1000], time.time(), job_id))

    def complete(self, job_id: str, result: dict[str, Any] | None = None) -> None:
        self.db.execute("UPDATE jobs SET status='COMPLETED',result_json=?,last_error='',next_run_at=NULL,updated_at=? WHERE job_id=?",
                        (_dump(result or {}), time.time(), job_id))

    def recover_interrupted(self) -> int:
        now = time.time()
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE jobs SET status='QUEUED',last_error=CASE WHEN last_error='' THEN 'Recovered after application restart' ELSE last_error END,
                             next_run_at=NULL,updated_at=? WHERE status IN ('RUNNING','RETRYING')""", (now,))
            return cur.rowcount

    def dependency_failure(self, job_id: str) -> str | None:
        row = self.db.query_one("""SELECT dep.job_id,dep.status,dep.last_error FROM job_dependencies d
            JOIN jobs dep ON dep.job_id=d.depends_on_job_id
            WHERE d.job_id=? AND dep.status IN ('FAILED','CANCELLED') LIMIT 1""", (job_id,))
        if row is None:
            return None
        return f"dependency {row['job_id']} is {row['status']}: {row['last_error']}"

    def fail_jobs_with_terminal_dependency(self) -> int:
        now = time.time()
        with self.db.transaction() as c:
            rows = c.execute("""SELECT DISTINCT child.job_id,dep.job_id AS dep_id,dep.status AS dep_status
                FROM jobs child
                JOIN job_dependencies d ON d.job_id=child.job_id
                JOIN jobs dep ON dep.job_id=d.depends_on_job_id
                WHERE child.status IN ('QUEUED','RETRYING') AND dep.status IN ('FAILED','CANCELLED')""").fetchall()
            for row in rows:
                c.execute("UPDATE jobs SET status='FAILED',last_error=?,next_run_at=NULL,updated_at=? WHERE job_id=?",
                          (f"dependency {row['dep_id']} is {row['dep_status']}", now, row['job_id']))
            return len(rows)
    def prune_terminal(self, *, keep: int = 10000, older_than_days: int = 30) -> int:
        """Bound runtime Job history without touching business outputs.

        Only terminal jobs older than the retention window are eligible and the
        newest ``keep`` terminal rows are always preserved. Domain outputs live in
        their own repositories/files and are not deleted here.
        """
        keep = max(1000, int(keep)); cutoff = time.time() - max(1, int(older_than_days)) * 86400
        with self.db.transaction() as c:
            rows = c.execute(
                "SELECT job_id FROM jobs WHERE status IN ('COMPLETED','FAILED','CANCELLED') ORDER BY updated_at DESC LIMIT -1 OFFSET ?",
                (keep,),
            ).fetchall()
            candidates = [row[0] for row in rows]
            if not candidates:
                return 0
            deleted = 0
            for start in range(0, len(candidates), 400):
                chunk = candidates[start:start + 400]; marks = ",".join("?" for _ in chunk)
                cur = c.execute(f"DELETE FROM jobs WHERE job_id IN ({marks}) AND updated_at<? AND status IN ('COMPLETED','FAILED','CANCELLED')", (*chunk, cutoff))
                deleted += max(0, int(cur.rowcount or 0))
            return deleted

