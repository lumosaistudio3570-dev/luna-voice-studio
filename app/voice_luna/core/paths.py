from __future__ import annotations
from pathlib import Path
import os, sys

VOICE_CORE_VENDOR = "LUNA"
VOICE_CORE_NAME = "VoiceCore"


def _resource_root() -> Path:
    root = getattr(sys, "_MEIPASS", None)
    if root:
        return Path(root).resolve()
    return Path(__file__).resolve().parents[3]


def _local_app_data() -> Path:
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local).expanduser().resolve(strict=False)
    return (Path.home() / ".local" / "share").resolve(strict=False)


def _voice_core_root() -> Path:
    """One shared model/runtime store for Story Studio + standalone Voice Studio.

    Tests/dev may set LUNA_VOICE_CORE_ROOT. Production Windows always uses
    %LOCALAPPDATA%\\LUNA\\VoiceCore so a model downloaded in either app is reused.
    """
    override = os.environ.get("LUNA_VOICE_CORE_ROOT", "").strip()
    if override:
        return Path(override).expanduser().resolve(strict=False)
    return (_local_app_data() / VOICE_CORE_VENDOR / VOICE_CORE_NAME).resolve(strict=False)

PROGRAM_ROOT = _resource_root()
ROOT = _voice_core_root()
DATA = ROOT
CACHE = ROOT / "cache"
OUTPUT = ROOT / "output"
LOGS = ROOT / "logs"
PREVIEWS = ROOT / "previews"
MODELS = ROOT / "models"
CONFIG = ROOT / "config"
RUNTIMES = ROOT / "runtimes"
RESOURCES = Path(__file__).resolve().parents[1] / "resources"
MODULAR_LOCAL = ROOT / "library"

for p in (ROOT, CACHE, OUTPUT, LOGS, PREVIEWS, MODELS, CONFIG, RUNTIMES, MODULAR_LOCAL):
    p.mkdir(parents=True, exist_ok=True)

LOCALAPPDATA = _local_app_data()
# Read-only compatibility locations. New downloads never go here.
LEGACY_ROOT = LOCALAPPDATA / "LUNAVoiceStudio"
LEGACY_CANDIDATES = [
    LOCALAPPDATA / "LUNA Story Studio" / "voice_engine",
    LOCALAPPDATA / "LUNA Story Studio" / "voice_core_shared",
    LEGACY_ROOT,
    LOCALAPPDATA / "LUNA Voice Studio",
    Path.home() / "LUNA_Voice_Studio",
]

# Frozen on-demand candidates never adopt external legacy stores.
if os.environ.get("LUNA_ON_DEMAND_RELEASE")=="1":
    LEGACY_CANDIDATES=[]
