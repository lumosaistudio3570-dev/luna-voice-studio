from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


APP_DIR_NAME = "LUNA Story Studio"


@dataclass(frozen=True)
class AppPaths:
    program_root: Path
    user_data: Path
    database: Path
    cache: Path
    logs: Path
    temp: Path
    backups: Path
    checkpoints: Path
    default_workspace: Path
    references: Path
    projects: Path
    voice: Path
    assets: Path
    exports: Path

    def ensure_user_directories(self) -> None:
        # Runtime/user-state directories are created at application startup.
        # Workspace directories are intentionally NOT created here: First Run /
        # WorkspaceService owns user production locations so opening LUNA never
        # creates a production workspace before the user chooses one.
        for path in (
            self.user_data, self.database, self.cache, self.logs, self.temp,
            self.backups, self.checkpoints,
        ):
            path.mkdir(parents=True, exist_ok=True)


class PathManager:
    @staticmethod
    def resolve(program_root: Path | None = None, *, base_override: Path | None = None) -> AppPaths:
        program_root = (program_root or Path(__file__).resolve().parents[2]).resolve()

        if base_override is not None:
            local_root = Path(base_override).expanduser().resolve()
            documents_root = local_root / "Documents"
        else:
            local_app_data = os.environ.get("LOCALAPPDATA")
            user_profile = Path(os.environ.get("USERPROFILE") or Path.home())
            local_root = Path(local_app_data) / APP_DIR_NAME if local_app_data else Path.home() / ".luna_story_studio"
            documents_root = user_profile / "Documents"

        user_data = local_root
        workspace = documents_root / APP_DIR_NAME
        return AppPaths(
            program_root=program_root,
            user_data=user_data,
            database=user_data / "database",
            cache=user_data / "cache",
            logs=user_data / "logs",
            temp=user_data / "temp",
            backups=user_data / "backups",
            checkpoints=user_data / "checkpoints",
            default_workspace=workspace,
            references=workspace / "References",
            projects=workspace / "Projects",
            voice=workspace / "Voice",
            assets=workspace / "Assets",
            exports=workspace / "Exports",
        )
