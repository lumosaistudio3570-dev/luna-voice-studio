from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class VoiceCapabilities:
    provider_id: str
    display_name: str
    available: bool
    preview: bool
    synthesize: bool
    cancel: bool
    output_formats: tuple[str, ...] = ()
    settings: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "available": self.available,
            "preview": self.preview,
            "synthesize": self.synthesize,
            "cancel": self.cancel,
            "output_formats": list(self.output_formats),
            "settings": {key: dict(value) for key, value in self.settings.items()},
            "error": self.error,
        }


@dataclass(frozen=True)
class VoiceDescriptor:
    voice_id: str
    name: str
    language: str
    locale: str
    country: str = ""
    gender: str = ""
    styles: tuple[str, ...] = ()
    description: str = ""
    provider_id: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "voice_id": self.voice_id,
            "name": self.name,
            "language": self.language,
            "locale": self.locale,
            "country": self.country,
            "gender": self.gender,
            "styles": list(self.styles),
            "description": self.description,
            "provider_id": self.provider_id,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class VoiceSynthesisRequest:
    request_id: str
    voice_id: str
    voice_name: str
    text: str
    output_path: Path
    output_format: str
    settings: Mapping[str, Any] = field(default_factory=dict)
    timeout_seconds: float = 60.0


@dataclass(frozen=True)
class VoiceSynthesisResult:
    request_id: str
    output_path: Path
    output_format: str
    bytes_written: int
    duration_seconds: float | None = None
    provider_metadata: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "output_path": str(self.output_path),
            "output_format": self.output_format,
            "bytes_written": self.bytes_written,
            "duration_seconds": self.duration_seconds,
            "provider_metadata": dict(self.provider_metadata),
        }
