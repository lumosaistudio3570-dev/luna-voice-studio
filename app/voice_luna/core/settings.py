from __future__ import annotations
import json
from threading import RLock
from .paths import CONFIG

DEFAULTS = {
    "vieneu_runtime": "",
    "vieneu_activated_voices": [],
    "piper_runtime": "",
    "zerotts_runtime": "",
    "supertonic_runtime": "",
    "performance_mode": "auto",
    "parallel_workers": "auto",
    "output_dir": "",
    "heartbeat_timeout_sec": 12,
    "auto_sync_piper_catalog": False,
    "piper_catalog_limit": 150,
}

class Settings:
    def __init__(self):
        self.path = CONFIG / "settings.json"
        self.lock = RLock()
        self.data = dict(DEFAULTS)
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.data.update(data)
        except Exception:
            pass
        # Never trust stale absolute runtime paths from another computer.
        for key in ("vieneu_runtime", "piper_runtime", "zerotts_runtime", "supertonic_runtime"):
            value = str(self.data.get(key) or "")
            if value:
                from pathlib import Path
                if not Path(value).exists():
                    self.data[key] = ""

    def save(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        self.save()
