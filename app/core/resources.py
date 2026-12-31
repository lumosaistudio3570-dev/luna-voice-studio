from __future__ import annotations

import os
from dataclasses import dataclass
from threading import BoundedSemaphore


@dataclass(frozen=True)
class ResourceProfile:
    cpu_count: int
    default_workers: int
    network_workers: int
    ai_workers: int
    voice_workers: int


def _physical_memory_mb() -> int:
    try:
        if os.name == "nt":
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = MEMORYSTATUSEX(); status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys // (1024 * 1024))
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return int((pages * page_size) // (1024 * 1024))
    except Exception:
        return 0


class ResourceManager:
    """Central concurrency budget. Business modules acquire named slots instead of spawning freely.

    P023 sizes defaults conservatively from CPU/RAM so long Collector/AI/Voice sessions
    do not oversubscribe small client machines. The public ``slot`` contract is unchanged.
    """
    def __init__(self, profile: ResourceProfile | None = None) -> None:
        cpu = max(1, os.cpu_count() or 1)
        memory_mb = _physical_memory_mb()
        if profile is None:
            constrained = bool(memory_mb and memory_mb < 6 * 1024)
            default_workers = max(1, min(3 if constrained else 4, cpu))
            network_workers = max(2, min(4 if constrained else 8, cpu * 2))
            ai_workers = 1 if constrained else 2
            voice_workers = 1 if constrained else 2
            profile = ResourceProfile(cpu, default_workers, network_workers, ai_workers, voice_workers)
        self.profile = profile
        self.memory_mb = memory_mb
        self._limits = {
            "default": BoundedSemaphore(self.profile.default_workers),
            "network": BoundedSemaphore(self.profile.network_workers),
            "ai": BoundedSemaphore(self.profile.ai_workers),
            "voice": BoundedSemaphore(self.profile.voice_workers),
        }

    @property
    def constrained(self) -> bool:
        return bool(self.memory_mb and self.memory_mb < 6 * 1024)

    def snapshot(self) -> dict[str, int | bool]:
        return {
            "cpu_count": self.profile.cpu_count,
            "memory_mb": self.memory_mb,
            "default_workers": self.profile.default_workers,
            "network_workers": self.profile.network_workers,
            "ai_workers": self.profile.ai_workers,
            "voice_workers": self.profile.voice_workers,
            "constrained": self.constrained,
        }

    def slot(self, category: str = "default"):
        semaphore = self._limits.get(category, self._limits["default"])
        class _Slot:
            def __enter__(self):
                semaphore.acquire(); return self
            def __exit__(self, exc_type, exc, tb):
                semaphore.release()
        return _Slot()
