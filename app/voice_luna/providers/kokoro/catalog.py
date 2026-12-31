from __future__ import annotations

"""Curated portable Kokoro voice packs.

V15 adds a high-quality English pack backed by the public Kokoro ONNX v1.0
release. One model + one shared voice-embedding bundle unlocks every curated
English card, so users download once and can switch voices instantly offline.
The existing Chinese v1.1 pack is retained unchanged.
"""

# English v1.0 model files published by thewh1teagle/kokoro-onnx.
EN_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
EN_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
EN_MODEL_BYTES = 325_532_387
EN_VOICES_BYTES = 28_214_398
EN_PACK_BYTES = EN_MODEL_BYTES + EN_VOICES_BYTES

# Curated from Kokoro's published English voices. We intentionally expose the
# stronger/general-purpose voices instead of flooding Story Studio with every
# experimental voice. `grade` is only a catalog hint used for ranking/UI.
EN_VOICES = [
    ("af_heart", "Heart", "Nữ", "United States", "en_US", "Storytelling · Expressive", "A"),
    ("af_bella", "Bella", "Nữ", "United States", "en_US", "Storytelling · Expressive", "A-"),
    ("af_nicole", "Nicole", "Nữ", "United States", "en_US", "Narration · Warm", "B-"),
    ("af_nova", "Nova", "Nữ", "United States", "en_US", "Natural · Modern", "C"),
    ("af_aoede", "Aoede", "Nữ", "United States", "en_US", "Natural · Clear", "C+"),
    ("af_kore", "Kore", "Nữ", "United States", "en_US", "Calm · Storytelling", "C+"),
    ("af_sarah", "Sarah", "Nữ", "United States", "en_US", "Natural · Narration", "C+"),
    ("af_alloy", "Alloy", "Nữ", "United States", "en_US", "Ứng viên · nghe thử", "C"),
    ("af_jessica", "Jessica", "Nữ", "United States", "en_US", "Ứng viên · nghe thử", "D"),
    ("af_river", "River", "Nữ", "United States", "en_US", "Ứng viên · nghe thử", "D"),
    ("af_sky", "Sky", "Nữ", "United States", "en_US", "Ứng viên · nghe thử", "C-"),
    ("bf_alice", "Alice", "Nữ", "United Kingdom", "en_GB", "Ứng viên · nghe thử", "D"),
    ("bf_lily", "Lily", "Nữ", "United Kingdom", "en_GB", "Ứng viên · nghe thử", "D"),
    ("am_fenrir", "Fenrir", "Nam", "United States", "en_US", "Deep · Dramatic", "C+"),
    ("am_michael", "Michael", "Nam", "United States", "en_US", "Documentary · Natural", "C+"),
    ("am_puck", "Puck", "Nam", "United States", "en_US", "Energetic · Storytelling", "C+"),
    ("bf_emma", "Emma", "Nữ", "United Kingdom", "en_GB", "Documentary · Calm", "B-"),
    ("bf_isabella", "Isabella", "Nữ", "United Kingdom", "en_GB", "Natural · Storytelling", "C"),
    ("bm_fable", "Fable", "Nam", "United Kingdom", "en_GB", "Storytelling · Warm", "C"),
    # 2026-12: bổ sung đủ 28 giọng tiếng Anh chính thức của Kokoro v1.0 (cùng file voices-v1.0.bin, không tải thêm).
    ("am_adam", "Adam", "Nam", "United States", "en_US", "Narration · Clear male", "D+"),
    ("am_echo", "Echo", "Nam", "United States", "en_US", "Natural · Calm male", "D"),
    ("am_eric", "Eric", "Nam", "United States", "en_US", "Professional · Presenter", "D"),
    ("am_liam", "Liam", "Nam", "United States", "en_US", "Young · Friendly", "D"),
    ("am_onyx", "Onyx", "Nam", "United States", "en_US", "Deep · Authoritative", "D"),
    ("am_santa", "Santa", "Nam", "United States", "en_US", "Character · Jolly", "D-"),
    ("bm_daniel", "Daniel", "Nam", "United Kingdom", "en_GB", "UK Narration · Calm", "D"),
    ("bm_lewis", "Lewis", "Nam", "United Kingdom", "en_GB", "UK Storytelling · Warm", "D+"),
    ("bm_george", "George", "Nam", "United Kingdom", "en_GB", "Documentary · Mature", "C"),
]


# Vietnamese Kokoro fine-tune published by contextboxai/Kokoro-Vietnamese.
# The acoustic ONNX model is shared; each selected speaker uses a small .pt
# voicepack downloaded only when the user explicitly chooses that voice.
VI_MODEL_URL = "https://huggingface.co/contextboxai/Kokoro-Vietnamese/resolve/9f210d622209fcc216fe2ac6159fed2ff381cb8a/kokoro_vi.onnx?download=true"
VI_CONFIG_URL = "https://huggingface.co/contextboxai/Kokoro-Vietnamese/resolve/9f210d622209fcc216fe2ac6159fed2ff381cb8a/config.json?download=true"
VI_VOICE_URL = "https://huggingface.co/contextboxai/Kokoro-Vietnamese/resolve/9f210d622209fcc216fe2ac6159fed2ff381cb8a/voicepacks/{voice}.pt?download=true"
VI_MODEL_BYTES_APPROX = 326_000_000
VI_VOICE_BYTES_APPROX = 524_000

# V27.8 adds ten non-duplicate Vietnamese speaker names. Mai Linh and Ngọc
# Huyền are intentionally not repeated because LUNA already exposes those
# display names in the Piper VN pack.
VI_VOICES = [
    ("diem_trinh", "Diễm Trinh"),
    ("hung_thinh", "Hưng Thịnh"),
    ("mai_linh", "Mai Linh Kokoro · Nữ dịu"),
    ("mai_loan", "Mai Loan"),
    ("manh_dung", "Mạnh Dũng"),
    ("my_yen", "Mỹ Yến"),
    ("ngoc_huyen", "Ngọc Huyền Kokoro · Nữ ngọt"),
    ("phat_tai", "Phát Tài"),
    ("thanh_dat", "Thành Đạt"),
    ("thuc_trinh", "Thục Trinh"),
    ("tuan_ngoc", "Tuấn Ngọc"),
    ("duc_an", "Đức An"),
    # 2026-12: thêm 2 voicepack còn lại trong repo (cùng model, mỗi giọng ~0,5 MB).
    ("duc_duy", "Đức Duy"),
    ("storyvert", "StoryVert · Kể chuyện"),
]

# Existing Chinese pack.
ZH_MODEL_URL = "https://huggingface.co/xun/kokoro-v1.1-zh-onnx/resolve/main/onnx/kokoro-v1.1-zh-int8.onnx?download=true"
ZH_VOICES_URL = "https://huggingface.co/xun/kokoro-v1.1-zh-onnx/resolve/main/onnx/voices-v1.1-zh.bin?download=true"
ZH_CONFIG_URL = "https://huggingface.co/xun/kokoro-v1.1-zh-onnx/resolve/main/onnx/config.json?download=true"
ZH_MODEL_BYTES = 114_299_010
ZH_VOICES_BYTES = 53_815_880
ZH_CONFIG_BYTES = 3_230
ZH_PACK_BYTES = ZH_MODEL_BYTES + ZH_VOICES_BYTES + ZH_CONFIG_BYTES


# A curated US-English collection for the LUNA quick filter. This is a style
# collection over real Kokoro voice keys, not a claim about the real-world
# identity of any speaker. Internal Kokoro voice IDs remain unchanged.
US_WARM_DEEP_KEYS = {
    "af_heart",
    "af_nicole",
    "af_kore",
    "am_fenrir",
    "am_michael",
}

ZH_VOICES = [
    ("zf_019","Tiểu Đào","Nữ","Nữ trẻ · hội thoại"),
    ("zf_021","Tiểu Mộng","Nữ","Nữ nhẹ nhàng"),
    ("zf_022","Tiểu Uyển","Nữ","Nữ trẻ"),
    ("zf_023","Tiểu Nhu","Nữ","Nữ mềm"),
    ("zf_024","Tiểu Hạ","Nữ","Nữ sáng"),
    ("zf_026","Tiểu Đường","Nữ","Nữ ngọt"),
    ("zf_027","Tiểu Tâm","Nữ","Nữ dịu"),
    ("zf_028","Tiểu Nhi","Nữ","Nữ trẻ"),
    ("zf_032","Tiểu Thanh","Nữ","Nữ tự nhiên"),
    ("zf_036","Tiểu Nguyệt","Nữ","Nữ kể chuyện"),
    ("zf_038","Tiểu Yên","Nữ","Nữ nhẹ"),
    ("zf_039","Tiểu Lạc","Nữ","Nữ hoạt bát"),
    ("zf_040","Tiểu Nhược","Nữ","Nữ mềm"),
    ("zf_042","Tiểu Khê","Nữ","Nữ trong"),
    ("zf_043","Tiểu Tinh","Nữ","Nữ trẻ"),
    ("zm_065","Lâm Dịch","Nam","Nam trẻ"),
    ("zm_066","Hạo Vũ","Nam","Nam tự nhiên"),
    ("zm_068","Tử Thần","Nam","Nam ấm"),
    ("zm_069","Lạc Phong","Nam","Nam trẻ"),
    ("zm_080","Trần Mặc","Nam","Nam trầm"),
    ("zm_081","Vân Khải","Nam","Nam rõ"),
    ("zm_082","Dương Thần","Nam","Nam kể chuyện"),
    ("zm_089","Hàn Phong","Nam","Nam trưởng thành"),
    ("zm_091","Tần Vũ","Nam","Nam ấm"),
    ("zm_095","Mặc Nhiên","Nam","Nam tự nhiên"),
]


# Additional documented v1.1-zh voice IDs (no invented names or style ratings).
# Source: hexgrad/Kokoro-82M-v1.1-zh/voices and ONNX community voice listing.
ZH_ADDITIONAL_KEYS = ([f"zf_{i:03d}" for i in (1,2,3,4,5,6,7,8,17,18)]
                      + [f"zm_{i:03d}" for i in (9,10,11,12,13)])
ZH_VOICES += [(key, f"Kokoro · {key.upper()}", "Nữ" if key.startswith("zf_") else "Nam", "Tiếng Trung phổ thông")
              for key in ZH_ADDITIONAL_KEYS]


SWEET_NEW_KEYS = frozenset({"af_alloy", "af_jessica", "af_river", "af_sky", "bf_alice", "bf_lily"})


def has_en_install_route(row):
    key = str(row.get("voice_key") or "")
    return (row.get("provider") == "kokoro" and row.get("pack") == "en"
            and row.get("id") == f"@kokoro23|en|{key}"
            and key in pack_voice_keys("en") and bool(row.get("downloadReady")))


def has_zh_install_route(row):
    # Fixed, provider-owned pack only. This is an install route, NOT a live
    # network verification or a technical/subjective quality PASS.
    key = str(row.get("voice_key") or "")
    return (row.get("provider") == "kokoro" and row.get("pack") == "zh"
            and row.get("id") == f"@kokoro23|zh|{key}"
            and key in pack_voice_keys("zh") and bool(row.get("downloadReady")))


def pack_voice_keys(pack="zh"):
    pack = str(pack or "zh").lower()
    if pack == "en":
        return [x[0] for x in EN_VOICES]
    if pack == "vi":
        return [x[0] for x in VI_VOICES]
    return [x[0] for x in ZH_VOICES]


def pack_meta(pack="zh"):
    pack = str(pack or "zh").lower()
    if pack == "en":
        return {
            "pack":"en",
            "packLabel":f"Kokoro English · US/UK · {len(EN_VOICES)} giọng",
            "modelFile":"kokoro-v1.0.onnx",
            "voicesFile":"voices-v1.0.bin",
            "configFile":"",
            "modelUrl":EN_MODEL_URL,
            "voicesUrl":EN_VOICES_URL,
            "configUrl":"",
            "modelExpectedBytes":EN_MODEL_BYTES,
            "voicesExpectedBytes":EN_VOICES_BYTES,
            "configExpectedBytes":0,
            "downloadBytes":EN_PACK_BYTES,
            "downloadLabel":f"~{EN_PACK_BYTES/1_000_000:.1f} MB · model dùng chung",
            "sharedPackVoices":len(EN_VOICES),
            "runtimeVersion":"1.0-en-py312-v15",
            "markerEngine":"kokoro-onnx-py312-v15-en",
            "verifyText":"The story begins here. This is a LUNA voice quality check.",
        }
    if pack == "vi":
        return {
            "pack":"vi",
            "sourceRevision":"9f210d622209fcc216fe2ac6159fed2ff381cb8a",
            "packLabel":f"Kokoro Vietnamese HQ · ONNX Local · {len(VI_VOICES)} giọng",
            "modelFile":"kokoro_vi.onnx",
            "voicesFile":"voicepacks",
            "configFile":"config.json",
            "modelUrl":VI_MODEL_URL,
            "voicesUrl":"",
            "configUrl":VI_CONFIG_URL,
            "voiceUrlTemplate":VI_VOICE_URL,
            "modelExpectedBytes":0,
            "voicesExpectedBytes":0,
            "configExpectedBytes":0,
            "downloadBytes":VI_MODEL_BYTES_APPROX + VI_VOICE_BYTES_APPROX,
            "downloadLabel":"~327 MB lần đầu · ~0,6 MB mỗi giọng tiếp theo",
            "sharedPackVoices":len(VI_VOICES),
            "runtimeVersion":"kokoro-vi-onnx-py312-v28",
            "markerEngine":"kokoro-vietnamese-onnx-v28",
            "verifyText":"Giữa một buổi chiều yên tĩnh, LUNA đang kiểm tra chất lượng giọng kể tiếng Việt.",
            "sampleRate":24000,
        }
    return {
        "pack":"zh",
        "packLabel":f"Kokoro · Tiếng Trung · {len(ZH_VOICES)} giọng",
        "modelFile":"kokoro-v1.1-zh-int8.onnx",
        "voicesFile":"voices-v1.1-zh.bin",
        "configFile":"config.json",
        "modelUrl":ZH_MODEL_URL,
        "voicesUrl":ZH_VOICES_URL,
        "configUrl":ZH_CONFIG_URL,
        "modelExpectedBytes":ZH_MODEL_BYTES,
        "voicesExpectedBytes":ZH_VOICES_BYTES,
        "configExpectedBytes":0,  # file nhỏ, tác giả có thể sửa: chỉ kiểm tra tối thiểu + chạy thử WAV thật
        "downloadBytes":ZH_PACK_BYTES,
        "downloadLabel":f"{ZH_PACK_BYTES/1_000_000:.1f} MB · model dùng chung",
        "sharedPackVoices":len(ZH_VOICES),
        "runtimeVersion":"1.1-zh-py312-r5",
        "markerEngine":"kokoro-onnx-py312-v23",
        "verifyText":"你好，欢迎使用 LUNA。",
    }


def entries():
    out=[]
    en_meta=pack_meta("en")
    for key,label,gender,country,locale,style,grade in EN_VOICES:
        accent="US English" if country=="United States" else "UK English"
        out.append({
            "id":f"@kokoro23|en|{key}",
            "provider":"kokoro",
            "engine":"kokoro_onnx",
            "pack":"en",
            "voice_key":key,
            "label":label,
            "displayName":label,
            "originalName":key,
            "language":locale,
            "languageName":"English",
            "country":country,
            "gender":gender,
            "quality":f"Kokoro · mức nguồn {grade}",
            "sweetCandidate":key in SWEET_NEW_KEYS,
            "catalogSource":"https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md",
            "qualityGrade":grade,
            "style":style,
            "styles":[accent, *[x.strip() for x in style.split("·") if x.strip()], *(["US Warm & Deep"] if key in US_WARM_DEEP_KEYS else [])],
            "roleHint":"YouTube Storytelling · Documentary · Narration",
            "downloadBytes":en_meta["downloadBytes"],
            "downloadLabel":en_meta["downloadLabel"],
            "sharedPackVoices":en_meta["sharedPackVoices"],
            "packLabel":en_meta["packLabel"],
            "runtimeVersion":en_meta["runtimeVersion"],
            "downloadReady":True,
            "featured":True,
            "featuredRank":0,
            "licenseNote":"Kokoro model Apache-2.0; kokoro-onnx runtime MIT.",
            "installed":False,
        })

    zh_meta=pack_meta("zh")
    for original,friendly,gender,style in ZH_VOICES:
        out.append({
            "id":f"@kokoro23|zh|{original}",
            "provider":"kokoro",
            "engine":"kokoro_onnx",
            "pack":"zh",
            "voice_key":original,
            "label":friendly,
            "displayName":friendly,
            "originalName":original,
            "language":"zh_CN",
            "languageName":"Tiếng Trung phổ thông",
            "country":"China",
            "gender":gender,
            "quality":"ONNX Local",
            "style":style,
            "styles":[x.strip() for x in style.split("·") if x.strip()],
            "roleHint":"Hội thoại · nhân vật · kể chuyện",
            "downloadBytes":zh_meta["downloadBytes"],
            "downloadLabel":zh_meta["downloadLabel"],
            "sharedPackVoices":len(ZH_VOICES),
            "packLabel":zh_meta["packLabel"],
            "licenseNote":"Kokoro v1.1-zh: Apache-2.0 (model gốc); kiểm tra quyền phân phối gói ONNX trước phát hành.",
            "runtimeVersion":zh_meta["runtimeVersion"],
            "downloadReady":True,
            "installed":False,
        })

    vi_meta=pack_meta("vi")
    vi_female = {"diem_trinh","mai_linh","mai_loan","my_yen","ngoc_huyen","thuc_trinh"}
    vi_male = {"hung_thinh","manh_dung","phat_tai","thanh_dat","tuan_ngoc","duc_an","duc_duy"}
    vi_sweet = {"diem_trinh","mai_linh","mai_loan","my_yen","ngoc_huyen","thuc_trinh"}
    for rank,(key,label) in enumerate(VI_VOICES,1):
        is_female = key in vi_female
        sweet = key in vi_sweet
        out.append({
            "id":f"@kokoro23|vi|{key}",
            "provider":"kokoro",
            "engine":"kokoro_vi_onnx",
            "pack":"vi",
            "voice_key":key,
            "label":label,
            "displayName":label,
            "originalName":key,
            "language":"vi_VN",
            "languageName":"Tiếng Việt",
            "country":"Vietnam",
            "gender":"Nữ" if is_female else ("Nam" if key in vi_male else ""),
            "quality":"Kokoro Vietnamese HQ · ONNX",
            "style":("Nữ dịu/ấm · Kể chuyện tiếng Việt · Local" if sweet else "Kể chuyện tiếng Việt · Tự nhiên · Local"),
            "styles":["Vietnamese", "Storytelling", "Local ONNX", *(["NỮ DỊU NGỌT · GỢI Ý"] if sweet else [])],
            "roleHint":("Nữ dịu/ấm · tâm sự · storytelling · nghe thử để chọn" if sweet else "YouTube Storytelling · Narration · Long-form"),
            "downloadBytes":vi_meta["downloadBytes"],
            "downloadLabel":vi_meta["downloadLabel"],
            "sharedPackVoices":vi_meta["sharedPackVoices"],
            "packLabel":vi_meta["packLabel"],
            "runtimeVersion":vi_meta["runtimeVersion"],
            "downloadReady":True,
            "featured":True,
            "featuredRank":rank,
            "licenseNote":"Kokoro-Vietnamese model/repository: Apache-2.0.",
            "sourceRepo":"contextboxai/Kokoro-Vietnamese",
            # Repo công khai, không gated, tải ẩn danh không cần token (kiểm tra qua HF API).
            "publicDownloadVerified":True, "publicDownloadNoToken":True, "publicDownloadCheckedAt":"2026-12-17",
            "installed":False,
        })
    return out
