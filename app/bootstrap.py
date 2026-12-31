from __future__ import annotations

from pathlib import Path

from app.core.application import Application
from app.core.crash_state import CrashStateManager
from app.core.database import DatabaseEngine
from app.core.db_checkpoints import DatabaseCheckpointStore
from app.core.events import EventBus
from app.core.identity import voice_identity
from app.core.jobs import JobManager
from app.core.module_registry import ModuleCatalog, RuntimeModuleRegistry
from app.core.paths import PathManager
from app.core.processes import ProcessSupervisor
from app.core.repositories import JobRepository
from app.core.resources import ResourceManager
from app.core.settings import SettingsEngine
from app.core.single_instance import SingleInstanceGuard
from app.story import StoryProjectService, StoryProjectsModule
from app.voice import VoiceStudioService, VoiceStudioModule
from app.voice.luna_voice_provider import LunaVoiceLibraryProvider
from app.voice.clone_provider import CloneHQProvider
from app.voice.windows_sapi_provider import WindowsSapiProvider
from app.safety import DataSafetyService, DataSafetyModule
from app.security import SecurityService, SecurityModule
from app.performance import PerformanceService, PerformanceModule
from app.release import ClientReleaseService, ClientReleaseModule, program_root as release_program_root
from app.ui import DesktopUIModule, NativeDesktopShell
from app.workspace import WorkspaceModule, WorkspaceService
from app.media import OnlineImageService


def bootstrap_application(*, data_override: Path | None = None, app_mode: str = "voice") -> Application:
    """LUNA Voice client: text-to-speech only.

    Story projects are kept only as the storage for Voice projects (create_project(voice_only=True)).
    Collector, Reference Library, Prompt Studio, AI/translation, Story Engine, Batch Story,
    Scene Planner, Production/Export and Automation are not part of the client build.
    """
    program_root = release_program_root()
    paths = PathManager.resolve(program_root, base_override=data_override)
    catalog = ModuleCatalog.from_json(program_root / "config" / "module_catalog.json")
    identity = voice_identity(program_root)
    db = DatabaseEngine(paths.database, paths.backups)
    events = EventBus()
    resources = ResourceManager()
    repository = JobRepository(db)
    checkpoint_store = DatabaseCheckpointStore(db)
    jobs = JobManager(repository, events, resources, checkpoint_store)
    runtime_modules = RuntimeModuleRegistry(catalog)
    settings = SettingsEngine(paths.user_data / "settings.json", program_root / "config" / "default_settings.json")
    app = Application(
        identity,
        paths,
        catalog,
        database=db,
        settings=settings,
        instance_guard=SingleInstanceGuard(paths.user_data / "runtime" / "instance.lock"),
        crash_state=CrashStateManager(paths.user_data / "runtime" / "run_state.json"),
        processes=ProcessSupervisor(),
        resources=resources,
        runtime_modules=runtime_modules,
        jobs=jobs,
    )

    workspace_service = WorkspaceService(paths, db, settings, events)
    runtime_modules.register(WorkspaceModule(workspace_service))

    story_service = StoryProjectService(app)
    runtime_modules.register(StoryProjectsModule(story_service))

    voice_service = VoiceStudioService(app, providers=(LunaVoiceLibraryProvider(app), CloneHQProvider(app), WindowsSapiProvider()))
    runtime_modules.register(VoiceStudioModule(voice_service))

    data_safety_service = DataSafetyService(app)
    runtime_modules.register(DataSafetyModule(data_safety_service))
    workspace_service.attach_safety_service(data_safety_service)

    security_service = SecurityService(app)
    runtime_modules.register(SecurityModule(security_service))
    workspace_service.attach_security_service(security_service)

    performance_service = PerformanceService(app)
    runtime_modules.register(PerformanceModule(performance_service))

    client_release_service = ClientReleaseService(app)
    runtime_modules.register(ClientReleaseModule(client_release_service))

    shell = NativeDesktopShell(app, program_root / "app" / "ui" / "assets" / "index.html", app_mode="voice")
    runtime_modules.register(DesktopUIModule(shell))

    app.services.register("checkpoint_store", checkpoint_store, replace=True)
    app.services.register("job_repository", repository, replace=True)
    app.services.register("workspace_manager", workspace_service, replace=True)
    app.services.register("story_projects", story_service, replace=True)
    app.services.register("voice_studio", voice_service, replace=True)
    app.services.register("data_safety", data_safety_service, replace=True)
    app.services.register("security", security_service, replace=True)
    app.services.register("performance", performance_service, replace=True)
    app.services.register("client_release", client_release_service, replace=True)
    app.services.register("desktop_shell", shell, replace=True)
    # Ảnh trực tuyến: chỉ kết nối khi giao diện yêu cầu và người dùng chưa tắt trong Cài đặt.
    app.services.register("online_images", OnlineImageService(app), replace=True)
    return app
