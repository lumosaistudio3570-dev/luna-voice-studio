from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol, runtime_checkable


class ModuleState(str, Enum):
    PLANNED = "planned"
    READY = "ready"
    DEGRADED = "degraded"
    FAILED = "failed"
    STOPPED = "stopped"


@dataclass(frozen=True)
class ModuleDescriptor:
    module_id: str
    display_name: str
    version: str
    dependencies: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModuleHealth:
    state: ModuleState
    message: str = ""
    details: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class ModuleContract(Protocol):
    @property
    def descriptor(self) -> ModuleDescriptor: ...

    def start(self) -> None: ...

    def health(self) -> ModuleHealth: ...

    def stop(self) -> None: ...
