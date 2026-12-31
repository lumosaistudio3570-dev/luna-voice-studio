from __future__ import annotations

from app.contracts.module import ModuleDescriptor, ModuleHealth, ModuleState


class VoiceStudioModule:
    descriptor = ModuleDescriptor(
        module_id="voice",
        display_name="Voice Studio",
        version="0.36.0",
        dependencies=("core", "story_projects"),
        capabilities=(
            "provider_interface",
            "real_provider_catalog",
            "luna_voice_library",
            "download_on_demand_voices",
            "vieneu_hq10_48khz",
            "vieneu_private_runtime_on_demand",
            "piper_vn_hq10_verified_on_demand",
            "piper_nghi_hq12_on_demand",
            "zerotts_vi_8_48khz_cpu",
            "supertonic3_vi_10_44khz_cpu",
            "piper_hf_resume_download",
            "voice_download_self_test_wav",
            "portable_private_voice_runtime",
            "dual_path_private_python_runtime",
            "voice_store_downloaded_not_downloaded_split",
            "strict_real_wav_ready_gate",
            "downloaded_voice_update_persistence",
            "windows_system_voices",
            "catalog_filters",
            "provider_capability_driven_ui",
            "voice_preview",
            "story_voice_profiles",
            "voice_profile_versions",
            "provider_failure_isolation",
            "sequential_voice_production",
            "part_audio_versions",
            "persistent_voice_recovery",
            "audio_integrity_check",
            "wav_audio_merger",
            "final_voice_versions",
            "voice_favorites",
            "voice_recent",
            "smart_speaker_analysis",
            "gpt_ambiguous_speaker_resolution",
            "multi_voice_generation",
            "speaker_voice_map",
            "shared_voice_core",
            "portable_global_voice_catalog",
            "portable_vietnamese_piper",
            "cross_app_favorites_recent",
            "standalone_voice_studio_launcher",
            "voice_storage_manager",
            "voice_performance_presets",
            "simple_voice_style_setup",
            "voice_clone_hq",
            "clone_consent_gate",
            "clone_sample_quality_check",
            "clone_trial_before_library",
            "private_cloned_voice_library",
            "clone_runtime_download_on_demand",
        ),
    )

    def __init__(self, service) -> None:
        self.service = service
        self._state = ModuleState.PLANNED
        self._message = "Voice Studio is not initialized"

    def start(self) -> None:
        self.service.start()
        self._state = ModuleState.READY
        self._message = "Voice Studio ready"

    def health(self) -> ModuleHealth:
        details = self.service.health_snapshot() if self._state == ModuleState.READY else {}
        return ModuleHealth(self._state, self._message, details)

    def stop(self) -> None:
        self.service.stop()
        self._state = ModuleState.STOPPED
        self._message = "Voice Studio stopped"
