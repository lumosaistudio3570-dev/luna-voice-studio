from __future__ import annotations

import os
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Iterator


def json_quote(value: str) -> str:
    import json
    return json.dumps(value, ensure_ascii=False)


SCHEMA_VERSION = 2


class DatabaseError(RuntimeError):
    pass


class DatabaseEngine:
    """Thread-safe SQLite core with migrations, integrity checks, backup and recovery."""

    def __init__(self, database_dir: Path, backups_dir: Path, filename: str = "luna_story_studio.db") -> None:
        self.database_dir = Path(database_dir)
        self.backups_dir = Path(backups_dir)
        self.path = self.database_dir / filename
        self._conn: sqlite3.Connection | None = None
        self._lock = RLock()
        self.recovery_status: dict[str, object] = {"status": "none"}

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise DatabaseError("database is not open")
        return self._conn

    def open(self) -> None:
        self.database_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self._connect()
        try:
            self._configure()
            healthy = self.integrity_ok()
        except sqlite3.DatabaseError:
            healthy = False
        if not healthy:
            self.close()
            self._recover_corrupt_database()
            self._connect()
            self._configure()
            if not self.integrity_ok():
                self.close()
                raise DatabaseError("SQLite recovery produced an unhealthy database")
        # Migration failures are not automatically classified as corruption. A
        # pre-migration backup protects user data and the original exception is
        # allowed to surface instead of moving a healthy DB into the corrupt vault.
        self._migrate()

    def _connect(self) -> None:
        self._conn = sqlite3.connect(self.path, timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    def _configure(self) -> None:
        with self._lock:
            c = self.connection
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA busy_timeout=5000")
            # P023: conservative long-session tuning. Keep durability at NORMAL/WAL
            # while bounding SQLite page cache and moving temp work out of disk.
            c.execute("PRAGMA temp_store=MEMORY")
            c.execute("PRAGMA cache_size=-32768")  # ~32 MiB upper page-cache target
            c.execute("PRAGMA wal_autocheckpoint=1000")
            try:
                c.execute("PRAGMA mmap_size=67108864")  # 64 MiB when supported
            except sqlite3.DatabaseError:
                pass
            c.commit()

    def integrity_ok(self) -> bool:
        with self._lock:
            row = self.connection.execute("PRAGMA quick_check").fetchone()
            return bool(row and row[0] == "ok")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            c = self.connection
            try:
                c.execute("BEGIN IMMEDIATE")
                yield c
                c.commit()
            except Exception:
                c.rollback()
                raise

    def execute(self, sql: str, parameters: tuple | list = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.connection.execute(sql, parameters)
            self.connection.commit()
            return cur

    def query_one(self, sql: str, parameters: tuple | list = ()) -> sqlite3.Row | None:
        with self._lock:
            return self.connection.execute(sql, parameters).fetchone()

    def query_all(self, sql: str, parameters: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self.connection.execute(sql, parameters).fetchall())

    def _migrate(self) -> None:
        # Discover the current version before entering the migration transaction so
        # an important migration can create a consistent SQLite backup first.
        with self._lock:
            c = self.connection
            c.execute("CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            c.commit()
            row = c.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
            version = int(row[0]) if row else 0
        if version > SCHEMA_VERSION:
            raise DatabaseError(f"database schema {version} is newer than supported {SCHEMA_VERSION}")
        if 0 < version < SCHEMA_VERSION and self.path.is_file():
            backup = self.backup(f"pre_migration_v{version}_to_v{SCHEMA_VERSION}")
            self.recovery_status = {"status": "pre_migration_backup", "path": str(backup), "from": version, "to": SCHEMA_VERSION}
        with self.transaction() as c:
            if version < 1:
                self._migration_001(c)
                version = 1
            if version < 2:
                self._migration_002(c)
                version = 2
            c.execute(
                "INSERT INTO schema_meta(key,value) VALUES('schema_version',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(version),),
            )

    @staticmethod
    def _migration_001(c: sqlite3.Connection) -> None:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS app_kv (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT NOT NULL DEFAULT '{}',
            progress_current INTEGER NOT NULL DEFAULT 0,
            progress_total INTEGER NOT NULL DEFAULT 0,
            progress_message TEXT NOT NULL DEFAULT '',
            priority INTEGER NOT NULL DEFAULT 100,
            attempt INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            timeout_seconds REAL,
            next_run_at REAL,
            last_error TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_status_priority ON jobs(status, priority, created_at);
        CREATE INDEX IF NOT EXISTS idx_jobs_next_run ON jobs(next_run_at);
        CREATE TABLE IF NOT EXISTS job_dependencies (
            job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
            depends_on_job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
            PRIMARY KEY(job_id, depends_on_job_id)
        );
        CREATE TABLE IF NOT EXISTS checkpoints (
            job_id TEXT PRIMARY KEY,
            job_type TEXT NOT NULL,
            step TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS app_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            event TEXT NOT NULL,
            detail_json TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_history_created ON app_history(created_at DESC);
        """)


    @staticmethod
    def _migration_002(c: sqlite3.Connection) -> None:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS safety_activity (
            activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL,
            event TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'INFO',
            summary TEXT NOT NULL DEFAULT '',
            detail_json TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_safety_activity_created ON safety_activity(created_at DESC);
        CREATE TABLE IF NOT EXISTS safety_actions (
            action_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL DEFAULT '',
            action_type TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            scope_json TEXT NOT NULL DEFAULT '{}',
            payload_json TEXT NOT NULL DEFAULT '{}',
            undo_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT NOT NULL DEFAULT '{}',
            confirmation_token TEXT NOT NULL,
            undoable INTEGER NOT NULL DEFAULT 0,
            expires_at REAL,
            created_at REAL NOT NULL,
            confirmed_at REAL,
            completed_at REAL,
            undone_at REAL
        );
        CREATE TABLE IF NOT EXISTS safety_file_watch (
            watch_key TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, kind TEXT NOT NULL, owner_id TEXT NOT NULL,
            expected_path TEXT NOT NULL, expected_sha256 TEXT NOT NULL DEFAULT '', actual_sha256 TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL, detail_json TEXT NOT NULL DEFAULT '{}', checked_at REAL NOT NULL
        );
        """)

    def backup(self, label: str = "manual") -> Path:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        safe_label = "".join(ch for ch in label if ch.isalnum() or ch in "-_")[:40] or "backup"
        target = self.backups_dir / f"luna_db_{stamp}_{safe_label}.sqlite3"
        with self._lock:
            destination = sqlite3.connect(target)
            try:
                self.connection.backup(destination)
            finally:
                destination.close()
        return target

    def _recover_corrupt_database(self) -> None:
        if not self.path.exists():
            return
        stamp = time.strftime("%Y%m%d_%H%M%S")
        damaged = self.backups_dir / f"corrupt_{stamp}_{self.path.name}"
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(self.path), str(damaged))
        for suffix in ("-wal", "-shm"):
            extra = Path(str(self.path) + suffix)
            if extra.exists():
                try:
                    shutil.move(str(extra), str(self.backups_dir / f"corrupt_{stamp}_{extra.name}"))
                except OSError:
                    extra.unlink(missing_ok=True)
        backups = sorted(self.backups_dir.glob("luna_db_*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)
        for backup in backups:
            try:
                test = sqlite3.connect(backup)
                ok = test.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                test.close()
                if ok:
                    shutil.copy2(backup, self.path)
                    self.recovery_status = {"status": "restored_backup", "damaged": str(damaged), "backup": str(backup)}
                    return
            except Exception:
                continue
        # Never silently replace a damaged user database with an empty one. Try
        # best-effort table salvage; if nothing can be recovered, fail loudly
        # while preserving the damaged database for manual/support recovery.
        salvaged_tables = self._best_effort_salvage(damaged, self.path)
        if salvaged_tables:
            self.recovery_status = {"status": "salvaged", "damaged": str(damaged), "tables": salvaged_tables}
            return
        marker = self.backups_dir / f"database_recovery_required_{stamp}.json"
        marker.write_text(
            '{"status":"recovery_required","damaged_database":' + json_quote(str(damaged)) + '}',
            encoding="utf-8",
        )
        self.recovery_status = {"status": "recovery_required", "damaged": str(damaged), "marker": str(marker)}
        raise DatabaseError(f"Database bị hỏng và chưa có backup lành mạnh. Bản hỏng đã được bảo toàn tại: {damaged}")

    @staticmethod
    def _best_effort_salvage(source_path: Path, target_path: Path) -> list[str]:
        copied: list[str] = []
        try:
            source = sqlite3.connect(source_path)
            source.row_factory = sqlite3.Row
            rows = source.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL AND name NOT LIKE 'sqlite_%'").fetchall()
        except Exception:
            try: source.close()
            except Exception: pass
            return []
        target_path.unlink(missing_ok=True)
        target = sqlite3.connect(target_path)
        try:
            for row in rows:
                name, create_sql = row["name"], row["sql"]
                if not name or not create_sql:
                    continue
                try:
                    target.execute(create_sql)
                    data = source.execute(f'SELECT * FROM "{name.replace(chr(34), chr(34)*2)}"').fetchall()
                    if data:
                        columns = len(data[0])
                        target.executemany(f'INSERT INTO "{name.replace(chr(34), chr(34)*2)}" VALUES({",".join("?" for _ in range(columns))})', [tuple(r) for r in data])
                    target.commit(); copied.append(str(name))
                except Exception:
                    target.rollback()
            for row in source.execute("SELECT sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL").fetchall():
                try: target.execute(row[0])
                except Exception: pass
            target.commit()
            ok = target.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            return copied if ok else []
        except Exception:
            return []
        finally:
            try: source.close()
            except Exception: pass
            try: target.close()
            except Exception: pass


    def prune_backups(self, keep: int = 10) -> None:
        backups = sorted(self.backups_dir.glob("luna_db_*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in backups[max(1, keep):]:
            old.unlink(missing_ok=True)

    def optimize(self) -> None:
        """Run lightweight SQLite maintenance suitable for long sessions."""
        with self._lock:
            if self._conn is None:
                return
            try:
                self.connection.execute("PRAGMA optimize")
                self.connection.commit()
            except sqlite3.DatabaseError:
                pass

    def wal_checkpoint(self, mode: str = "PASSIVE") -> tuple[int, int, int] | None:
        safe_mode = str(mode or "PASSIVE").upper()
        if safe_mode not in {"PASSIVE", "FULL", "RESTART", "TRUNCATE"}:
            safe_mode = "PASSIVE"
        with self._lock:
            if self._conn is None:
                return None
            try:
                row = self.connection.execute(f"PRAGMA wal_checkpoint({safe_mode})").fetchone()
                return tuple(int(x) for x in row[:3]) if row else None
            except sqlite3.DatabaseError:
                return None

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    try:
                        self.connection.execute("PRAGMA optimize")
                    except sqlite3.DatabaseError:
                        pass
                    self._conn.commit()
                finally:
                    self._conn.close()
                    self._conn = None
