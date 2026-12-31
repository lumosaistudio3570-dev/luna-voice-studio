from __future__ import annotations

from typing import Any

# Friendly presets. Values are conservative and only map to controls a provider
# actually exposes. The Review Phim group is a delivery preset, not a cloned
# celebrity/creator voice.
PRESETS: dict[str, dict[str, Any]] = {
    "storytelling": {"label": "🎬 Kể chuyện", "speed": 0.94, "volume": 1.0, "pause": "natural", "emphasis": "medium", "breath": "light"},
    "cinematic": {"label": "🎥 Điện ảnh", "speed": 0.90, "volume": 1.02, "pause": "long", "emphasis": "strong", "breath": "natural"},
    "documentary": {"label": "📚 Tài liệu", "speed": 0.96, "volume": 1.0, "pause": "natural", "emphasis": "medium", "breath": "light"},
    "emotional": {"label": "❤️ Cảm xúc", "speed": 0.91, "volume": 0.98, "pause": "long", "emphasis": "strong", "breath": "natural"},
    "horror": {"label": "😨 Kinh dị", "speed": 0.86, "volume": 0.96, "pause": "long", "emphasis": "medium", "breath": "natural"},
    "mystery": {"label": "🕵 Bí ẩn", "speed": 0.89, "volume": 0.98, "pause": "long", "emphasis": "medium", "breath": "light"},
    "calm": {"label": "😌 Bình tĩnh", "speed": 0.88, "volume": 0.96, "pause": "natural", "emphasis": "light", "breath": "light"},
    "news": {"label": "📰 Tin tức", "speed": 1.02, "volume": 1.03, "pause": "short", "emphasis": "medium", "breath": "off"},
    "energetic": {"label": "⚡ Năng lượng", "speed": 1.07, "volume": 1.06, "pause": "short", "emphasis": "strong", "breath": "off"},
    "podcast": {"label": "🎙 Podcast", "speed": 0.97, "volume": 1.0, "pause": "natural", "emphasis": "light", "breath": "light"},
    "movie_review_cinematic": {"label": "🎞 Review phim · Điện ảnh", "speed": 0.93, "volume": 1.0, "pause": "natural", "emphasis": "strong", "breath": "light"},
    "movie_review_fast": {"label": "🎬 Review phim · Nhanh gọn", "speed": 1.06, "volume": 1.0, "pause": "short", "emphasis": "medium", "breath": "off"},
    "movie_review_mystery": {"label": "🌑 Review phim · Bí ẩn", "speed": 0.90, "volume": 0.98, "pause": "long", "emphasis": "medium", "breath": "light"},
    "movie_review_horror": {"label": "👻 Review phim · Kinh dị", "speed": 0.88, "volume": 0.98, "pause": "long", "emphasis": "medium", "breath": "natural"},
    "movie_review_action": {"label": "💥 Review phim · Hành động", "speed": 1.03, "volume": 1.03, "pause": "short", "emphasis": "strong", "breath": "off"},
    "movie_review_emotional": {"label": "💔 Review phim · Cảm xúc", "speed": 0.92, "volume": 0.98, "pause": "long", "emphasis": "strong", "breath": "natural"},
    "movie_review_documentary": {"label": "🎥 Review phim · Tài liệu", "speed": 0.97, "volume": 1.0, "pause": "natural", "emphasis": "medium", "breath": "light"},
    "movie_summary_fast": {"label": "⚡ Tóm tắt phim · Nhanh", "speed": 1.10, "volume": 1.01, "pause": "short", "emphasis": "medium", "breath": "off"},
    "us_warm_deep": {"label": "🇺🇸 US · Trầm ấm", "speed": 0.91, "volume": 1.0, "pause": "natural", "emphasis": "medium", "breath": "natural"},
    "us_movie_review": {"label": "🎬 US Movie Review", "speed": 0.96, "volume": 1.01, "pause": "natural", "emphasis": "strong", "breath": "light"},
    "us_podcast": {"label": "🎙 US Podcast", "speed": 0.94, "volume": 1.0, "pause": "natural", "emphasis": "light", "breath": "natural"},
    "us_documentary": {"label": "🎥 US Documentary", "speed": 0.90, "volume": 1.0, "pause": "long", "emphasis": "medium", "breath": "natural"},
}


def catalog() -> list[dict[str, Any]]:
    return [{"id": key, **value} for key, value in PRESETS.items()]


def provider_settings(preset_id: str, capability_settings: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    preset = PRESETS.get(str(preset_id or "").strip().lower(), PRESETS["storytelling"])
    source = dict(overrides or {})
    result: dict[str, Any] = {}
    if "speed" in capability_settings:
        rule = dict(capability_settings["speed"])
        if float(rule.get("min", 0)) < 0 and float(rule.get("max", 0)) >= 5:
            ratio = float(source.get("speed_ratio", preset["speed"]))
            result["speed"] = int(round((ratio - 1.0) * 10))
        else:
            result["speed"] = float(source.get("speed_ratio", preset["speed"]))
    if "volume" in capability_settings:
        rule = dict(capability_settings["volume"])
        high = float(rule.get("max", 1.0))
        ratio = float(source.get("volume_ratio", preset["volume"]))
        result["volume"] = int(round(ratio * 100)) if high > 2 else ratio
    for key in ("pitch", "emotion", "style", "stability"):
        if key in capability_settings and key in source:
            result[key] = source[key]
    return result
