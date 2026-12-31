from __future__ import annotations

from threading import RLock
from typing import Any


class ServiceRegistry:
    def __init__(self) -> None:
        self._services: dict[str, Any] = {}; self._lock = RLock()

    def register(self, name: str, service: Any, *, replace: bool = False) -> None:
        if not name.strip(): raise ValueError("service name cannot be empty")
        with self._lock:
            if name in self._services and not replace: raise KeyError(f"service already registered: {name}")
            self._services[name] = service

    def get(self, name: str) -> Any:
        with self._lock:
            if name not in self._services: raise KeyError(f"service not registered: {name}")
            return self._services[name]

    def try_get(self, name: str) -> Any | None:
        with self._lock: return self._services.get(name)

    def unregister(self, name: str) -> Any | None:
        with self._lock: return self._services.pop(name, None)

    def snapshot(self) -> tuple[str, ...]:
        with self._lock: return tuple(sorted(self._services))
