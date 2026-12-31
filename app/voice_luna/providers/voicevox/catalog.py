from __future__ import annotations

# 25 Japanese character voices from the official VOICEVOX character roster.
# Runtime resolves the real style id from /speakers after the official engine is installed.
JP_CHARACTERS = [
    ("metan","四国めたん","Metan","Nữ","Rõ · anime"),
    ("zundamon","ずんだもん","Zundamon","Nhân vật","Cao · dễ thương"),
    ("tsumugi","春日部つむぎ","Tsumugi","Nữ","Sáng · hoạt bát"),
    ("hau","雨晴はう","Hau","Nữ","Dịu · dễ thương"),
    ("ritsu","波音リツ","Ritsu","Nhân vật","Thấp · cool"),
    ("takehiro","玄野武宏","Takehiro","Nam","Nam trẻ · sáng"),
    ("kotaro","白上虎太郎","Kotaro","Nam","Thiếu niên"),
    ("ryusei","青山龍星","Ryusei","Nam","Trầm · mạnh"),
    ("himari","冥鳴ひまり","Himari","Nữ","Mềm · ấm"),
    ("sora","九州そら","Sora","Nữ","Anime · tự nhiên"),
    ("mochiko","もち子さん","Mochiko","Nữ","Nhân vật"),
    ("mesuo","剣崎雌雄","Mesuo","Nam","Nhân vật"),
    ("whitecul","WhiteCUL","WhiteCUL","Nữ","Anime"),
    ("goki","後鬼","Goki","Nhân vật","Nhân vật"),
    ("no7","No.7","No.7","Nữ","Sáng"),
    ("chibijii","ちび式じい","Chibi Jii","Nam","Lão niên"),
    ("miko","櫻歌ミコ","Miko","Nữ","Dễ thương · anime"),
    ("sayo","小夜/SAYO","Sayo","Nữ","Mềm · anime"),
    ("nurse_t","ナースロボ＿タイプＴ","Nurse Robot T","Nữ","Nhân vật"),
    ("benizakura","‡聖騎士 紅桜‡","Benizakura","Nam","Nhân vật"),
    ("akashi","雀松朱司","Akashi","Nam","Nam trẻ"),
    ("sorin","麒ヶ島宗麟","Sorin","Nam","Trưởng thành"),
    ("nana","春歌ナナ","Nana","Nữ","Ngọt · anime"),
    ("aru","猫使アル","Aru","Nữ","Dễ thương"),
    ("bii","猫使ビィ","Bii","Nữ","Dễ thương"),
]

def entries(installed=False, mapping=None, download_bytes=0, download_label="Gói VOICEVOX CPU dùng chung"):
    mapping=mapping or {}
    out=[]
    for key,official,friendly,gender,style in JP_CHARACTERS:
        m=mapping.get(official) or {}
        out.append({
            "id":f"@voicevox|{key}",
            "provider":"voicevox",
            "engine":"voicevox_local",
            "key":key,
            "officialName":official,
            "originalName":official,
            "label":friendly,
            "displayName":friendly,
            "language":"ja_JP",
            "languageName":"Tiếng Nhật",
            "country":"Japan",
            "gender":gender,
            "quality":"VOICEVOX Local",
            "style":style,
            "roleHint":"Anime · hội thoại · nhân vật",
            "styleId":m.get("style_id"),
            "styleName":m.get("style_name") or "",
            "speakerUuid":m.get("speaker_uuid") or "",
            "installed":bool(installed and m.get("style_id") is not None),
            "downloadBytes":int(download_bytes or 0),
            "downloadLabel":download_label,
            "sharedPackVoices":25,
            "packLabel":"VOICEVOX Official Local · Nhật Bản · 25 giọng",
            "licenseNote":"VOICEVOX: cần tuân thủ điều khoản sử dụng của từng nhân vật.",
        })
    return out
