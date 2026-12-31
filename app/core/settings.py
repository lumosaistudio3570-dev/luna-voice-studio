from __future__ import annotations

import json
import os
import shutil
import time
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any


class SettingsEngine:
    def __init__(self, path: Path, defaults_path: Path) -> None:
        self.path = Path(path)
        self.defaults_path = Path(defaults_path)
        self._lock = RLock()
        self._defaults = json.loads(self.defaults_path.read_text(encoding="utf-8"))
        self._data: dict[str, Any] = {}
        self.recovered_from_corruption = False
        self.recovery_source = "none"
        self.corrupt_backup_path = ""

    def load(self) -> dict[str, Any]:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                self._data = deepcopy(self._defaults)
                self.save()
                return deepcopy(self._data)
            try:
                incoming = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(incoming, dict):
                    raise ValueError("settings root must be an object")
                self._data = self._merge(deepcopy(self._defaults), incoming)
                self._data["schema_version"] = self._defaults.get("schema_version", 1)
                return deepcopy(self._data)
            except Exception:
                stamp = time.strftime("%Y%m%d_%H%M%S")
                damaged = self.path.with_name(f"settings.corrupt.{stamp}.json")
                shutil.move(str(self.path), str(damaged))
                self.recovered_from_corruption = True
                self.corrupt_backup_path = str(damaged)
                # Preserve the malformed file for support/recovery, then fall back
                # to a known-valid default configuration so startup is deterministic.
                # A .bak copy of the previous valid file may still exist for manual
                # recovery, but LUNA does not silently revive stale preferences.
                self._data = deepcopy(self._defaults)
                self.recovery_source = "defaults"
                self.save(create_backup=False)
                return deepcopy(self._data)

    @staticmethod
    def _merge(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
        for key, value in incoming.items():
            if isinstance(value, dict) and isinstance(base.get(key), dict):
                base[key] = SettingsEngine._merge(base[key], value)
            else:
                base[key] = value
        return base

    def get(self, dotted_key: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in dotted_key.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return deepcopy(node)

    def set(self, dotted_key: str, value: Any, *, persist: bool = True) -> None:
        with self._lock:
            parts = dotted_key.split(".")
            node = self._data
            for part in parts[:-1]:
                child = node.get(part)
                if not isinstance(child, dict):
                    child = {}
                    node[part] = child
                node = child
            node[parts[-1]] = value
            if persist:
                self.save()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return deepcopy(self._data)

    def save(self, *, create_backup: bool = True) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if create_backup and self.path.is_file():
                try:
                    # Keep a last-known-good copy; never replace it with malformed JSON.
                    current = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(current, dict):
                        shutil.copy2(self.path, self.path.with_suffix(self.path.suffix + ".bak"))
                except Exception:
                    pass
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, self.path)
