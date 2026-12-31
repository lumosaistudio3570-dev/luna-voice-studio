from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Iterable

from app.contracts.module import ModuleContract, ModuleState


@dataclass(frozen=True)
class PlannedModule:
    module_id: str
    display_name: str
    phase: str
    dependencies: tuple[str, ...]
    public_boundary: str


class ModuleCatalog:
    def __init__(self, modules: Iterable[PlannedModule]) -> None:
        materialized = tuple(modules)
        self._modules = {m.module_id: m for m in materialized}
        if len(self._modules) != len(materialized): raise ValueError("duplicate module id")
        self._validate_dependencies()

    @classmethod
    def from_json(cls, path: Path) -> "ModuleCatalog":
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(PlannedModule(item["id"], item["name"], item["phase"], tuple(item.get("dependencies", [])), item["public_boundary"]) for item in data["modules"])

    def _validate_dependencies(self) -> None:
        ids = set(self._modules)
        for module in self._modules.values():
            missing = [d for d in module.dependencies if d not in ids]
            if missing: raise ValueError(f"{module.module_id} has missing dependencies: {missing}")

    def get(self, module_id: str) -> PlannedModule: return self._modules[module_id]
    def all(self) -> tuple[PlannedModule, ...]: return tuple(self._modules[k] for k in sorted(self._modules))


class RuntimeModuleRegistry:
    """Starts/stops concrete modules in dependency order when they are added by later tasks."""
    def __init__(self, catalog: ModuleCatalog) -> None:
        self.catalog = catalog; self._modules: dict[str, ModuleContract] = {}; self._started: list[str] = []; self._lock = RLock()

    def register(self, module: ModuleContract) -> None:
        mid = module.descriptor.module_id
        self.catalog.get(mid)
        with self._lock:
            if mid in self._modules: raise KeyError(f"runtime module already registered: {mid}")
            self._modules[mid] = module

    def start_all(self) -> None:
        pending = set(self._modules)
        while pending:
            progress = False
            for mid in tuple(pending):
                descriptor = self._modules[mid].descriptor
                if all(d not in self._modules or d in self._started for d in descriptor.dependencies):
                    self._modules[mid].start(); self._started.append(mid); pending.remove(mid); progress = True
            if not progress: raise RuntimeError(f"runtime module dependency cycle/unresolved: {sorted(pending)}")

    def stop_all(self) -> None:
        for mid in reversed(self._started):
            try: self._modules[mid].stop()
            except Exception: pass
        self._started.clear()

    def health(self) -> dict[str, str]:
        return {mid: module.health().state.value for mid, module in self._modules.items()}
