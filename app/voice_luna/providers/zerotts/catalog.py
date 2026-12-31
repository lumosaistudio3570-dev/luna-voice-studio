from __future__ import annotations

"""Curated ZeroTTS Vietnamese preset catalog for LUNA Story V27.9.

The public ZeroTTS weights bundle eight ready-to-use Vietnamese speaker-latent
presets. LUNA exposes metadata only at startup; model bytes are fetched only
after the user explicitly presses Tải giọng.
"""

MODEL_REPO = "zeroweight-ai/ZeroTTS"
MODEL_REVISION = "5b5ecf87184286c4d439370cfd9fcfaea5c84dad"
SDK_PIN = "zerotts==0.1.1"
SDK_FALLBACK_URL = "https://github.com/zeroweight-ai/ZeroTTS/archive/5b5ecf87184286c4d439370cfd9fcfaea5c84dad.zip"
MODEL_BYTES_APPROX = 911 * 1024 * 1024
SAMPLE_RATE = 48000

# name, display name, gender, description, tags
VOICES = [
    ("maichi", "Mai Chi", "Nữ", "Nữ trẻ · kể chuyện · nhẹ nhàng · thân thiện",
     ["Tiếng Việt", "Kể chuyện", "Nữ trẻ", "Nhẹ nhàng", "CPU", "48 kHz"]),
    ("baotrang", "Bảo Trang", "Nữ", "Nữ trưởng thành · tin tức · rõ ràng · trung tính",
     ["Tiếng Việt", "Tin tức", "Rõ ràng", "Nữ trưởng thành", "CPU", "48 kHz"]),
    ("kimoanh", "Kim Oanh", "Nữ", "Nữ trung niên · kể chuyện · ấm áp · truyền cảm",
     ["Tiếng Việt", "Kể chuyện", "Ấm áp", "Truyền cảm", "CPU", "48 kHz"]),
    ("giahuy", "Gia Huy", "Nam", "Nam trẻ · kể chuyện · trầm ấm · tâm tình",
     ["Tiếng Việt", "Kể chuyện", "Nam trẻ", "Trầm ấm", "Tâm tình", "CPU", "48 kHz"]),
    ("huuduc", "Hữu Đức", "Nam", "Nam lớn tuổi · kể chuyện · trầm · điềm đạm",
     ["Tiếng Việt", "Kể chuyện", "Nam trầm", "Điềm đạm", "CPU", "48 kHz"]),
    ("quangminh", "Quang Minh", "Nam", "Nam trẻ · tin tức · rõ ràng · dứt khoát",
     ["Tiếng Việt", "Tin tức", "Nam trẻ", "Rõ ràng", "Dứt khoát", "CPU", "48 kHz"]),
    ("tiendat", "Tiến Đạt", "Nam", "Nam trẻ · bình luận · sôi nổi · năng lượng cao",
     ["Tiếng Việt", "Bình luận", "Năng lượng", "Nam trẻ", "CPU", "48 kHz"]),
    ("hamy", "Hà My", "Nữ", "Nữ trẻ · hoạt hình · cao · biểu cảm",
     ["Tiếng Việt", "Biểu cảm", "Nữ trẻ", "Hoạt hình", "CPU", "48 kHz"]),
]


def entries():
    out=[]
    for rank,(key,label,gender,description,tags) in enumerate(VOICES, 1):
        out.append({
            "id": f"@zerotts|{key}",
            "provider": "zerotts",
            "engine": "ZeroTTS ONNX",
            "voice_key": key,
            "label": label,
            "displayName": label,
            "language": "vi_VN",
            "languageName": "Tiếng Việt",
            "country": "Việt Nam",
            "gender": gender,
            "quality": "ZeroTTS Vietnamese HQ · 48 kHz",
            "qualityGrade": "HQ CPU",
            "style": description,
            "styles": list(tags),
            "roleHint": description,
            "downloadBytes": MODEL_BYTES_APPROX,
            "downloadLabel": "~911 MB lần đầu · 8 preset dùng chung model",
            "sharedPackVoices": len(VOICES),
            "packLabel": "ZeroTTS Vietnamese · 8 preset · ONNX CPU",
            "runtimeVersion": "zerotts-0.1.1-py312-v279",
            "downloadReady": True,
            "featured": True,
            "featuredRank": 41 + rank,
            "licenseNote": "ZeroTTS code/weights MIT; bundled MOSS codec decoder Apache-2.0.",
            "sourceRepo": MODEL_REPO,
            "sourceRevision": MODEL_REVISION,
            "nativeSampleRate": SAMPLE_RATE,
            # Repo công khai, không gated, MIT; tải ẩn danh không cần token (kiểm tra qua HF API).
            "publicDownloadVerified": True, "publicDownloadNoToken": True, "publicDownloadCheckedAt": "2026-12-17",
            "installed": False,
        })
    return out
