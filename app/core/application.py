from __future__ import annotations

from enum import Enum
from threading import RLock

from .crash_state import CrashStateManager
from .database import DatabaseEngine
from .events import EventBus
from .identity import AppIdentity
from .jobs import JobManager
from .module_registry import ModuleCatalog, RuntimeModuleRegistry
from .paths import AppPaths
from .processes import ProcessSupervisor
from .resources import ResourceManager
from .services import ServiceRegistry
from .settings import SettingsEngine
from .single_instance import SingleInstanceGuard


class LifecycleState(str, Enum):
    CREATED="created"; STARTING="starting"; READY="ready"; STOPPING="stopping"; STOPPED="stopped"; FAILED="failed"


class Application:
    def __init__(self, identity: AppIdentity, paths: AppPaths, modules: ModuleCatalog, *, database: DatabaseEngine, settings: SettingsEngine,
                 instance_guard: SingleInstanceGuard, crash_state: CrashStateManager, processes: ProcessSupervisor, resources: ResourceManager,
                 runtime_modules: RuntimeModuleRegistry, jobs: JobManager) -> None:
        self.identity=identity; self.paths=paths; self.modules=modules; self.database=database; self.settings=settings
        self.instance_guard=instance_guard; self.crash_state=crash_state; self.processes=processes; self.resources=resources
        self.runtime_modules=runtime_modules; self.jobs=jobs; self.events=jobs.events; self.services=ServiceRegistry()
        self._state=LifecycleState.CREATED; self._lock=RLock()

    @property
    def state(self):
        with self._lock: return self._state

    def start(self) -> None:
        with self._lock:
            if self._state not in (LifecycleState.CREATED, LifecycleState.STOPPED): return
            self._state=LifecycleState.STARTING
        try:
            self.paths.ensure_user_directories(); self.instance_guard.acquire(); self.crash_state.begin_run(self.identity.version)
            self.database.open(); self.settings.load()
            core_services = {
                "paths": self.paths, "events": self.events, "module_catalog": self.modules, "runtime_modules": self.runtime_modules,
                "database": self.database, "settings": self.settings, "jobs": self.jobs, "resources": self.resources,
                "processes": self.processes,
            }
            for name, service in core_services.items(): self.services.register(name, service, replace=True)
            self.runtime_modules.start_all(); self.jobs.start()
            with self._lock: self._state=LifecycleState.READY
            self.events.publish("app.ready", {"version": self.identity.version, "recovered_unclean": self.crash_state.previous_unclean_shutdown})
        except Exception:
            with self._lock: self._state=LifecycleState.FAILED
            try: self.shutdown()
            finally: raise

    def shutdown(self) -> None:
        with self._lock:
            if self._state == LifecycleState.STOPPED: return
            self._state=LifecycleState.STOPPING
        try:
            try: self.events.publish("app.stopping")
            except Exception: pass
            try: self.jobs.stop()
            except Exception: pass
            try: self.runtime_modules.stop_all()
            except Exception: pass
            try: self.processes.terminate_all()
            except Exception: pass
            try: self.settings.save()
            except Exception: pass
            try: self.database.close()
            except Exception: pass
            try: self.crash_state.mark_clean_shutdown()
            except Exception: pass
            try: self.instance_guard.release()
            except Exception: pass
        finally:
            with self._lock: self._state=LifecycleState.STOPPED
