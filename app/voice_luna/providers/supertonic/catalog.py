from __future__ import annotations

"""Curated Supertonic 3 Vietnamese voice styles for LUNA Story V28.2.

Supertonic 3 exposes ten built-in voice styles (M1-M5, F1-F5) over one
shared multilingual ONNX model. LUNA lists metadata at startup and downloads
nothing until the user explicitly presses Tải giọng.
"""

MODEL_REPO = "Supertone/supertonic-3"
MODEL_REVISION = "3cadd1ee6394adea1bd021217a0e650ede09a323"
SDK_PIN = "supertonic==1.3.1"
MODEL_BYTES_APPROX = 415 * 1024 * 1024
SAMPLE_RATE = 44100

# key, display, gender, official-character-inspired Vietnamese description, tags
VOICES = [
    ("M1", "Supertonic M1 · Nam năng động", "Nam",
     "Nam sáng, năng động, tự tin · thuyết minh phổ thông",
     ["Tiếng Việt", "Nam", "Năng động", "Thuyết minh", "CPU", "44.1 kHz"]),
    ("M2", "Supertonic M2 · Nam trầm", "Nam",
     "Nam trầm, chắc, điềm tĩnh · tài liệu và nội dung nghiêm túc",
     ["Tiếng Việt", "Nam trầm", "Tài liệu", "Điềm tĩnh", "CPU", "44.1 kHz"]),
    ("M3", "Supertonic M3 · Nam uy tín", "Nam",
     "Nam chỉn chu, có uy lực, đáng tin · trình bày và narration",
     ["Tiếng Việt", "Nam", "Uy tín", "Narration", "CPU", "44.1 kHz"]),
    ("M4", "Supertonic M4 · Nam trẻ nhẹ", "Nam",
     "Nam trẻ, mềm, thân thiện · giáo dục và giải thích",
     ["Tiếng Việt", "Nam trẻ", "Thân thiện", "Giáo dục", "CPU", "44.1 kHz"]),
    ("M5", "Supertonic M5 · Nam kể chuyện ấm", "Nam",
     "Nam ấm, nhẹ, thư thái · audiobook và kể chuyện cảm xúc",
     ["Tiếng Việt", "Nam ấm", "Audiobook", "Kể chuyện", "CPU", "44.1 kHz"]),
    ("F1", "Supertonic F1 · Nữ điềm tĩnh", "Nữ",
     "Nữ hơi trầm, ổn định, điềm tĩnh · hướng dẫn và narration chuyên nghiệp",
     ["Tiếng Việt", "Nữ", "Điềm tĩnh", "Hướng dẫn", "CPU", "44.1 kHz", "NỮ DỊU NGỌT · GỢI Ý"]),
    ("F2", "Supertonic F2 · Nữ trẻ tươi sáng", "Nữ",
     "Nữ trẻ, tươi sáng, vui và giàu năng lượng · nội dung trẻ",
     ["Tiếng Việt", "Nữ trẻ", "Tươi sáng", "Năng lượng", "CPU", "44.1 kHz", "NỮ DỊU NGỌT · GỢI Ý"]),
    ("F3", "Supertonic F3 · Nữ phát thanh", "Nữ",
     "Nữ rõ chữ, chuyên nghiệp kiểu phát thanh · tin tức và tài liệu",
     ["Tiếng Việt", "Nữ", "Phát thanh", "Tin tức", "CPU", "44.1 kHz"]),
    ("F4", "Supertonic F4 · Nữ tự tin", "Nữ",
     "Nữ sắc nét, tự tin, biểu đạt rõ · thuyết minh và giới thiệu",
     ["Tiếng Việt", "Nữ", "Tự tin", "Thuyết minh", "CPU", "44.1 kHz"]),
    ("F5", "Supertonic F5 · Nữ dịu ấm", "Nữ",
     "Nữ hiền, dịu, ấm và tự nhiên · audiobook, tâm sự, wellness",
     ["Tiếng Việt", "Nữ ấm", "Audiobook", "Tâm sự", "CPU", "44.1 kHz", "NỮ DỊU NGỌT · GỢI Ý"]),
]


# Cùng 10 preset, đọc tiếng Anh (model đa ngôn ngữ dùng chung, không tải thêm).
EN_VOICES = [
    ("M1", "Supertonic M1 · Energetic male", "Nam", "Bright, confident male · explainer & promo", ["English", "Male", "Energetic", "Explainer"]),
    ("M2", "Supertonic M2 · Deep male", "Nam", "Deep, steady male · documentary", ["English", "Male", "Deep", "Documentary"]),
    ("M3", "Supertonic M3 · Authoritative male", "Nam", "Polished, authoritative male · narration", ["English", "Male", "Authoritative", "Narration"]),
    ("M4", "Supertonic M4 · Young male", "Nam", "Soft, friendly young male · education", ["English", "Male", "Young", "Education"]),
    ("M5", "Supertonic M5 · Warm storyteller", "Nam", "Warm, relaxed male · audiobook", ["English", "Male", "Warm", "Audiobook"]),
    ("F1", "Supertonic F1 · Calm female", "Nữ", "Steady, calm female · tutorials", ["English", "Female", "Calm", "Tutorial"]),
    ("F2", "Supertonic F2 · Bright female", "Nữ", "Young, bright, upbeat female", ["English", "Female", "Bright", "Upbeat"]),
    ("F3", "Supertonic F3 · Broadcast female", "Nữ", "Crisp broadcast-style female · news", ["English", "Female", "Broadcast", "News"]),
    ("F4", "Supertonic F4 · Confident female", "Nữ", "Sharp, confident female · presenter", ["English", "Female", "Confident", "Presenter"]),
    ("F5", "Supertonic F5 · Gentle female", "Nữ", "Gentle, warm female · audiobook & wellness", ["English", "Female", "Gentle", "Audiobook"]),
]


def _entry(lang, rank, key, label, gender, description, tags):
    en = lang == "en"
    return {
        "id": f"@supertonic|en|{key}" if en else f"@supertonic|{key}",
        "provider": "supertonic",
        "engine": "Supertonic 3 ONNX",
        "voice_key": key,
        "lang": lang,
        "label": label,
        "displayName": label,
        "language": "en_US" if en else "vi_VN",
        "languageName": "Tiếng Anh" if en else "Tiếng Việt",
        "country": "United States" if en else "Việt Nam",
        "gender": gender,
        "quality": "Supertonic 3 HQ · 44.1 kHz · ONNX CPU",
        "qualityGrade": "HQ 44.1 kHz CPU",
        "style": description,
        "styles": list(tags) + ["CPU", "44.1 kHz"] if en else list(tags),
        "roleHint": description,
        "downloadBytes": MODEL_BYTES_APPROX,
        "downloadLabel": "~415 MB lần đầu · 20 preset Việt/Anh dùng chung model",
        "sharedPackVoices": len(VOICES) + len(EN_VOICES),
        "packLabel": "Supertonic 3 · 10 preset × Việt/Anh · ONNX CPU · 44.1 kHz",
        "runtimeVersion": "supertonic-1.3.1-py312-v282",
        "downloadReady": True,
        "featured": True,
        "featuredRank": (91 if en else 71) + rank,
        "licenseNote": "Python SDK MIT; model Supertonic 3 OpenRAIL-M.",
        "sourceRepo": MODEL_REPO,
        "sourceRevision": MODEL_REVISION,
        "nativeSampleRate": SAMPLE_RATE,
        # Repo công khai, không gated; tải ẩn danh không cần token (kiểm tra qua HF API).
        "publicDownloadVerified": True, "publicDownloadNoToken": True, "publicDownloadCheckedAt": "2026-12-17",
        "installed": False,
    }


def entries():
    out = [_entry("vi", rank, *v) for rank, v in enumerate(VOICES, 1)]
    out += [_entry("en", rank, *v) for rank, v in enumerate(EN_VOICES, 1)]
    return out
