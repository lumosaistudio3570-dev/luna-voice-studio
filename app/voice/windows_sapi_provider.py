from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from app.security.policy import minimal_subprocess_environment, redact_text

from .errors import VoiceProviderUnavailable, VoiceSynthesisError
from .models import VoiceCapabilities, VoiceDescriptor, VoiceSynthesisRequest, VoiceSynthesisResult


_LIST_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$rows = @()
foreach ($item in $s.GetInstalledVoices()) {
  if ($item.Enabled) {
    $v = $item.VoiceInfo
    $rows += [PSCustomObject]@{
      Id = [string]$v.Id
      Name = [string]$v.Name
      Culture = [string]$v.Culture.Name
      Gender = [string]$v.Gender
      Age = [string]$v.Age
      Description = [string]$v.Description
    }
  }
}
$s.Dispose()
$rows | ConvertTo-Json -Compress -Depth 4
'''

_SYNTH_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  $s.SelectVoice($env:LUNA_VOICE_NAME)
  $s.Rate = [int]$env:LUNA_VOICE_RATE
  $s.Volume = [int]$env:LUNA_VOICE_VOLUME
  $s.SetOutputToWaveFile($env:LUNA_VOICE_OUTPUT)
  $s.Speak($env:LUNA_VOICE_TEXT)
} finally {
  $s.Dispose()
}
'''


def _encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def _country(locale: str) -> str:
    parts = str(locale or "").replace("_", "-").split("-")
    return parts[1].upper() if len(parts) > 1 and len(parts[1]) in {2, 3} else ""


def _language(locale: str) -> str:
    return str(locale or "").replace("_", "-").split("-")[0].lower()


class WindowsSapiProvider:
    """Real local Windows provider backed by installed System.Speech voices.

    No voice names are hard-coded: the catalog is read from the user's Windows
    installation at runtime. If Vietnamese or another locale is not installed,
    it simply will not appear in the catalog.
    """

    provider_id = "windows_sapi"

    def __init__(self) -> None:
        self._powershell = self._trusted_powershell()
        self._cache: list[VoiceDescriptor] | None = None
        self._cache_at = 0.0
        self._active: dict[str, subprocess.Popen] = {}
        self._lock = threading.RLock()

    @staticmethod
    def _trusted_powershell() -> str | None:
        if platform.system().lower() != "windows":
            return None
        windows_root = Path(os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows").resolve(strict=False)
        preferred = windows_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if preferred.is_file():
            return str(preferred)
        candidate = shutil.which("powershell.exe") or shutil.which("powershell")
        if not candidate:
            return None
        try:
            resolved = Path(candidate).resolve(strict=False)
            resolved.relative_to(windows_root)
            return str(resolved)
        except (OSError, ValueError):
            return None

    @staticmethod
    def _child_env(extra: dict[str, Any] | None = None) -> dict[str, str]:
        return minimal_subprocess_environment(extra or {})

    def _availability_error(self) -> str:
        if platform.system().lower() != "windows":
            return "Windows System Voices chỉ khả dụng trên Windows."
        if not self._powershell:
            return "Không tìm thấy Windows PowerShell để truy cập System.Speech."
        return ""

    def capabilities(self) -> VoiceCapabilities:
        error = self._availability_error()
        return VoiceCapabilities(
            self.provider_id,
            "Windows System Voices",
            not bool(error),
            preview=not bool(error),
            synthesize=not bool(error),
            cancel=not bool(error),
            output_formats=("wav",) if not error else (),
            settings={
                "speed": {"type": "range", "min": -10, "max": 10, "step": 1, "default": 0, "label": "Speed"},
                "volume": {"type": "range", "min": 0, "max": 100, "step": 1, "default": 100, "label": "Volume"},
            } if not error else {},
            error=error,
        )

    def _command(self, script: str) -> list[str]:
        if self._availability_error():
            raise VoiceProviderUnavailable(self._availability_error())
        return [str(self._powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", _encoded(script)]

    @staticmethod
    def _creationflags() -> int:
        return 0x08000000 if os.name == "nt" else 0

    def list_voices(self, *, force_refresh: bool = False) -> list[VoiceDescriptor]:
        if not force_refresh and self._cache is not None and time.time() - self._cache_at < 300:
            return list(self._cache)
        command = self._command(_LIST_SCRIPT)
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=20, creationflags=self._creationflags(), env=self._child_env(), shell=False)
        except Exception as exc:
            raise VoiceProviderUnavailable(f"Không đọc được Windows Voice Catalog: {exc}") from exc
        if completed.returncode != 0:
            message = redact_text((completed.stderr or completed.stdout or "System.Speech failed").strip(), limit=800)
            raise VoiceProviderUnavailable(f"Không đọc được Windows Voice Catalog: {message}")
        raw = (completed.stdout or "").strip()
        if not raw:
            rows: list[dict[str, Any]] = []
        else:
            try:
                parsed = json.loads(raw)
                rows = parsed if isinstance(parsed, list) else [parsed]
            except Exception as exc:
                raise VoiceProviderUnavailable("Windows Voice Catalog trả dữ liệu không hợp lệ.") from exc
        voices: list[VoiceDescriptor] = []
        for row in rows:
            locale = str(row.get("Culture") or "").replace("_", "-")
            name = str(row.get("Name") or "").strip()
            if not name:
                continue
            voices.append(VoiceDescriptor(
                voice_id=str(row.get("Id") or name),
                name=name,
                language=_language(locale),
                locale=locale,
                country=_country(locale),
                gender=str(row.get("Gender") or "").lower(),
                styles=(),
                description=str(row.get("Description") or name),
                provider_id=self.provider_id,
                metadata={"age": str(row.get("Age") or "")},
            ))
        voices.sort(key=lambda item: (item.locale.lower(), item.name.lower()))
        self._cache = voices
        self._cache_at = time.time()
        return list(voices)

    def test_connection(self) -> dict:
        caps = self.capabilities()
        if not caps.available:
            return {"ok": False, "provider_id": self.provider_id, "error": caps.error, "capabilities": caps.as_dict(), "voices": 0}
        voices = self.list_voices(force_refresh=True)
        return {"ok": True, "provider_id": self.provider_id, "capabilities": caps.as_dict(), "voices": len(voices)}

    def synthesize(self, request: VoiceSynthesisRequest) -> VoiceSynthesisResult:
        caps = self.capabilities()
        if not caps.available:
            raise VoiceProviderUnavailable(caps.error)
        if request.output_format.lower() != "wav":
            raise VoiceSynthesisError("Windows System Voices hiện chỉ xuất WAV trong LUNA.")
        request.output_path.parent.mkdir(parents=True, exist_ok=True)
        env = self._child_env({
            "LUNA_VOICE_NAME": request.voice_name,
            "LUNA_VOICE_TEXT": request.text,
            "LUNA_VOICE_OUTPUT": str(request.output_path),
            "LUNA_VOICE_RATE": str(max(-10, min(10, int(float(request.settings.get("speed", 0) or 0))))),
            "LUNA_VOICE_VOLUME": str(max(0, min(100, int(float(request.settings.get("volume", 100) or 100))))),
        })
        command = self._command(_SYNTH_SCRIPT)
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, creationflags=self._creationflags(), shell=False, close_fds=True)
        with self._lock:
            self._active[request.request_id] = proc
        started = time.time()
        try:
            try:
                stdout, stderr = proc.communicate(timeout=max(5.0, float(request.timeout_seconds)))
            except subprocess.TimeoutExpired:
                proc.kill(); proc.communicate()
                raise VoiceSynthesisError("Voice preview vượt quá thời gian chờ.")
            if proc.returncode != 0:
                raise VoiceSynthesisError(redact_text((stderr or stdout or "System.Speech synthesis failed").strip(), limit=1200))
            if not request.output_path.is_file() or request.output_path.stat().st_size <= 44:
                raise VoiceSynthesisError("Provider không tạo được tệp audio hợp lệ.")
            return VoiceSynthesisResult(
                request.request_id,
                request.output_path,
                "wav",
                request.output_path.stat().st_size,
                provider_metadata={"elapsed_seconds": round(time.time() - started, 3)},
            )
        finally:
            with self._lock:
                self._active.pop(request.request_id, None)

    def cancel(self, request_id: str) -> bool:
        with self._lock:
            proc = self._active.get(request_id)
        if proc is None or proc.poll() is not None:
            return False
        try:
            proc.kill()
            return True
        except Exception:
            return False
