from __future__ import annotations

import subprocess
from threading import RLock
from typing import Iterable


class ProcessSupervisor:
    def __init__(self) -> None:
        self._processes: set[subprocess.Popen] = set()
        self._lock = RLock()

    def track(self, process: subprocess.Popen) -> subprocess.Popen:
        with self._lock:
            self._processes.add(process)
        return process

    def untrack(self, process: subprocess.Popen) -> None:
        with self._lock:
            self._processes.discard(process)

    def alive(self) -> tuple[subprocess.Popen, ...]:
        with self._lock:
            alive = tuple(p for p in self._processes if p.poll() is None)
            # Long sessions may create many short-lived helper processes. Reap
            # completed handles here so the supervisor set cannot grow forever.
            self._processes.intersection_update(alive)
            return alive

    def tracked_count(self) -> int:
        self.alive()
        with self._lock:
            return len(self._processes)

    def terminate_all(self, grace_seconds: float = 2.0) -> None:
        processes = self.alive()
        for p in processes:
            try: p.terminate()
            except Exception: pass
        for p in processes:
            try: p.wait(timeout=grace_seconds)
            except Exception:
                try: p.kill()
                except Exception: pass
        with self._lock:
            self._processes.clear()
