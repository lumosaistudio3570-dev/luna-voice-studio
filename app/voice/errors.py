from __future__ import annotations


class VoiceError(RuntimeError):
    code = "voice_error"


class VoiceProviderUnavailable(VoiceError):
    code = "provider_unavailable"


class VoiceConfigurationError(VoiceError):
    code = "configuration_error"


class VoiceSynthesisError(VoiceError):
    code = "synthesis_error"
