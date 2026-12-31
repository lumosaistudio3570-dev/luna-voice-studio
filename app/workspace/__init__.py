"""First-run, workspace registry, storage and safe-cleanup boundary."""

from .service import WorkspaceError, WorkspaceMissingError, WorkspaceService
from .workspace_module import WorkspaceModule

__all__ = ["WorkspaceService", "WorkspaceModule", "WorkspaceError", "WorkspaceMissingError"]
