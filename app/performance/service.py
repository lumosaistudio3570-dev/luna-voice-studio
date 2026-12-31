from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any


class PerformanceService:
    """Lightweight performance/long-session guard using stdlib only.

    The service deliberately avoids a permanent sampler thread. Diagnostics are
    gathered on demand, while startup/stop perform bounded SQLite maintenance.
    """

    INDEXES: tuple[tuple[str, str], ...] = (
        ("jobs", "CREATE INDEX IF NOT EXISTS idx_jobs_scheduler_hot ON jobs(status,next_run_at,priority,created_at)"),
        ("collector_scan_items", "CREATE INDEX IF NOT EXISTS idx_collector_items_scan_status ON collector_scan_items(scan_id,status,created_at)"),
        ("collector_batch_items", "CREATE INDEX IF NOT EXISTS idx_collector_batch_status ON collector_batch_items(batch_id,status,updated_at)"),
        ("references_library", "CREATE INDEX IF NOT EXISTS idx_reference_workspace_filter ON references_library(workspace_id,archived,favorite,language,collected_at DESC)"),
        ("story_writer_parts", "CREATE INDEX IF NOT EXISTS idx_writer_parts_state ON story_writer_parts(project_id,state,part_number)"),
        ("story_memory_facts", "CREATE INDEX IF NOT EXISTS idx_memory_active_source ON story_memory_facts(project_id,active,fact_type,source_part)"),
        ("batch_story_items", "CREATE INDEX IF NOT EXISTS idx_batch_story_status ON batch_story_items(batch_id,status,sequence_no)"),
        ("voice_run_parts", "CREATE INDEX IF NOT EXISTS idx_voice_run_status ON voice_run_parts(run_id,status,part_number)"),
        ("automation_items", "CREATE INDEX IF NOT EXISTS idx_automation_items_status ON automation_items(run_id,status,sequence_no)"),
        ("safety_activity", "CREATE INDEX IF NOT EXISTS idx_safety_activity_workspace_created ON safety_activity(workspace_id,created_at DESC)"),
    )

    def __init__(self, app) -> None:
        self.app = app
        self.db = app.database
        self.started_at = 0.0
        self._last_maintenance: dict[str, Any] = {}
        self._started = False

    def _table_exists(self, table: str) -> bool:
        return bool(self.db.query_one("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)))

    def ensure_indexes(self) -> dict[str, Any]:
        created = 0
        skipped = 0
        for table, sql in self.INDEXES:
            if not self._table_exists(table):
                skipped += 1
                continue
            self.db.execute(sql)
            created += 1
        return {"checked": len(self.INDEXES), "created_or_present": created, "skipped_missing_table": skipped}

    @staticmethod
    def _rss_bytes() -> int:
        try:
            if os.name == "nt":
                import ctypes
                from ctypes import wintypes

                class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
                    _fields_ = [
                        ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                        ("PrivateUsage", ctypes.c_size_t),
                    ]

                counters = PROCESS_MEMORY_COUNTERS_EX(); counters.cb = ctypes.sizeof(counters)
                handle = ctypes.windll.kernel32.GetCurrentProcess()
                if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                    return int(counters.WorkingSetSize)
            statm = Path("/proc/self/statm")
            if statm.is_file():
                pages = int(statm.read_text().split()[1])
                return pages * int(os.sysconf("SC_PAGE_SIZE"))
        except Exception:
            pass
        try:
            import resource
            rss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            return rss * (1 if sys.platform == "darwin" else 1024)
        except Exception:
            return 0

    @staticmethod
    def _tree_bytes(root: Path, *, max_files: int = 20000) -> tuple[int, int, bool]:
        if not root.exists():
            return 0, 0, False
        total = 0; files = 0
        try:
            for base, _, names in os.walk(root):
                for name in names:
                    files += 1
                    if files > max_files:
                        return total, files - 1, True
                    try:
                        total += (Path(base) / name).stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
        return total, files, False

    def maintenance(self) -> dict[str, Any]:
        start = time.perf_counter()
        indexes = self.ensure_indexes()
        jobs = self.app.services.try_get("job_repository")
        pruned_jobs = jobs.prune_terminal(keep=10000, older_than_days=30) if jobs is not None else 0
        self.db.optimize()
        wal_path = Path(str(self.db.path) + "-wal")
        wal_before = wal_path.stat().st_size if wal_path.is_file() else 0
        checkpoint = None
        # Avoid aggressive checkpointing during normal operation. Only a large WAL
        # gets a PASSIVE checkpoint, which does not block active readers/writers.
        if wal_before >= 32 * 1024 * 1024:
            checkpoint = self.db.wal_checkpoint("PASSIVE")
        wal_after = wal_path.stat().st_size if wal_path.is_file() else 0
        self._last_maintenance = {
            "indexes": indexes,
            "pruned_terminal_jobs": pruned_jobs,
            "wal_before_bytes": wal_before,
            "wal_after_bytes": wal_after,
            "checkpoint": checkpoint,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
            "at": time.time(),
        }
        return dict(self._last_maintenance)

    def snapshot(self) -> dict[str, Any]:
        current = self.app.services.try_get("workspace_manager")
        workspace = current.current_workspace() if current is not None else None
        cache_bytes = cache_files = 0; cache_truncated = False
        if workspace and workspace.get("exists"):
            root = Path(workspace["path"])
            for name in ("Cache", "Temp"):
                b, f, t = self._tree_bytes(root / name, max_files=10000)
                cache_bytes += b; cache_files += f; cache_truncated = cache_truncated or t
        db_bytes = self.db.path.stat().st_size if self.db.path.is_file() else 0
        wal_path = Path(str(self.db.path) + "-wal")
        return {
            "uptime_seconds": round(max(0.0, time.monotonic() - self.started_at), 3) if self.started_at else 0.0,
            "rss_bytes": self._rss_bytes(),
            "threads": threading.active_count(),
            "child_processes": self.app.processes.tracked_count(),
            "event_subscribers": self.app.events.subscriber_count(),
            "database_bytes": db_bytes,
            "wal_bytes": wal_path.stat().st_size if wal_path.is_file() else 0,
            "cache_bytes": cache_bytes,
            "cache_files": cache_files,
            "cache_scan_truncated": cache_truncated,
            "resources": self.app.resources.snapshot(),
            "last_maintenance": dict(self._last_maintenance),
        }

    def start(self) -> None:
        self.started_at = time.monotonic()
        self.maintenance()
        self._started = True

    def stop(self) -> None:
        if self._started:
            try:
                self.db.optimize()
                self.db.wal_checkpoint("PASSIVE")
            except Exception:
                pass
        self._started = False

    def health_snapshot(self) -> dict[str, Any]:
        return {"ready": self._started, **self.snapshot()}
