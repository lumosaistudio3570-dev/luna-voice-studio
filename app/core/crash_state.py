from __future__ import annotations

import json
import os
import time
from pathlib import Path


class CrashStateManager:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.previous_unclean_shutdown = False
        self.previous_state: dict = {}

    def begin_run(self, version: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                previous = json.loads(self.path.read_text(encoding="utf-8"))
                self.previous_state = previous if isinstance(previous, dict) else {}
                self.previous_unclean_shutdown = self.previous_state.get("state") == "running"
            except Exception:
                self.previous_state = {"state": "unreadable"}
                self.previous_unclean_shutdown = True
        payload = {"state": "running", "pid": os.getpid(), "version": version, "started_at": time.time()}
        self._write(payload)

    def mark_clean_shutdown(self) -> None:
        self._write({"state": "clean", "pid": os.getpid(), "stopped_at": time.time()})

    def _write(self, payload: dict) -> None:
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)
