from __future__ import annotations

import json
import os
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path

from ...core.paths import DATA, MODELS, LEGACY_CANDIDATES, MODULAR_LOCAL

CATALOG_URL = 'https://raw.githubusercontent.com/rhasspy/piper/master/src/python_run/piper/voices.json'
MODEL_BASE = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/'
SNAPSHOT = DATA / 'piper_catalog.json'
PERSISTENT_SNAPSHOT = MODULAR_LOCAL / 'piper_catalog.json'
TARGET_INTERNATIONAL = 500
VIVOS_KEY = 'vi_VN-vivos-x_low'
CURATED_VN_HQ12 = Path(__file__).resolve().parents[2] / 'resources' / 'piper_vietnamese_hq12_catalog.json'
CURATED_NGHI_HQ12 = Path(__file__).resolve().parents[2] / 'resources' / 'piper_nghi_hq12_catalog.json'
CURATED_MHTOOLS_HQ10 = Path(__file__).resolve().parents[2] / 'resources' / 'piper_mhtools_hq10_catalog.json'
CURATED_SWEET_FEMALE_HQ = Path(__file__).resolve().parents[2] / 'resources' / 'piper_sweet_female_hq_catalog.json'
EXTERNAL_CURATED_KINDS = {'hf_repo_folder', 'hf_repo_file', 'online_url_file'}
DEPRECATED_CURATED_IDS = {
    '@piper|vi_VN-luna_hq_chi_nguyen-medium',
    '@piper|vi_VN-luna_hq_thanh_duy-medium',
    '@piper|vi_VN-acut_giong_nu_pho_thong-medium',
}

# Friendly display names. Internal provider/model IDs never change, so old projects
# remain compatible even when the user-facing label is improved.
PIPER_FRIENDLY_NAMES = {
    'zh_CN-huayan-medium': 'Huayan Thanh Nhã',
    'zh_CN-huayan-x_low': 'Huayan Dịu Nhẹ',
    'vi_VN-vais1000-medium': 'Việt Kể Chuyện',
    'vi_VN-25hours_single-low': 'Việt Thuyết Minh',
    'vi_VN-vivos-x_low': 'Kho Giọng Việt VIVOS',
}

# 65 local display aliases for the 65 real speaker indexes declared by the
# vi_VN-vivos model. These are LUNA display aliases, not claims about the
# speaker's real-world identity or gender.
VIVOS_DISPLAY_ALIASES = [
    'An Nhiên', 'Bình Minh', 'Châu Giang', 'Dương Lam', 'Gia An',
    'Hải An', 'Khánh An', 'Lâm An', 'Minh An', 'Nhật An',
    'Phương An', 'Quỳnh An', 'Thanh An', 'Trúc An', 'Tú An',
    'Vân An', 'Xuân An', 'Yên An', 'An Bình', 'An Khang',
    'Bảo Minh', 'Gia Minh', 'Hải Minh', 'Khánh Minh', 'Lâm Minh',
    'Nhật Minh', 'Phúc Minh', 'Quang Minh', 'Thanh Minh', 'Tuệ Minh',
    'Bảo Châu', 'Gia Hân', 'Hải Đăng', 'Khánh Duy', 'Lâm Phong',
    'Minh Khoa', 'Nhật Quang', 'Phương Linh', 'Quỳnh Chi', 'Thanh Hà',
    'Trúc Linh', 'Tú Anh', 'Vân Khánh', 'Xuân Mai', 'Yên Chi',
    'Bảo An', 'Gia Linh', 'Hải Yến', 'Khánh Linh', 'Lâm Anh',
    'Minh Châu', 'Nhật Hạ', 'Phương Anh', 'Quỳnh Anh', 'Thanh Vy',
    'Trúc Mai', 'Tú Linh', 'Vân Anh', 'Xuân Nhi', 'Yên Nhi',
    'An Vy', 'Bảo Nhi', 'Gia Nhi', 'Minh Vy', 'Thanh Nhi',
]

# These are preset suggestions only. They do not pretend that a speaker is a
# celebrity or a copied creator voice. Users can preview before choosing.
REVIEW_PRESET_HINTS = {
    0: 'Review phim · Điện ảnh',
    1: 'Review phim · Nhanh gọn',
    2: 'Review phim · Bí ẩn',
    3: 'Review phim · Kinh dị',
    4: 'Review phim · Hành động',
    5: 'Review phim · Cảm xúc',
    6: 'Review phim · Tài liệu',
    7: 'Review phim · Bình tĩnh',
    8: 'Tóm tắt phim · Nhanh',
    9: 'Review phim · Kể chuyện',
    10: 'Review phim · Điện ảnh',
    11: 'Review phim · Nhanh gọn',
}

PIPER_ENGLISH_FEATURED = {
    'en_US-lessac-high': {'featured': True, 'featuredRank': 110, 'gender': 'Nữ', 'style': 'Narration · Clear', 'styles': ['US English', 'Narration', 'Clear'], 'roleHint': 'YouTube narration · clean offline voice'},
    'en_US-ryan-high': {'featured': True, 'featuredRank': 111, 'gender': 'Nam', 'style': 'Storytelling · Warm male', 'styles': ['US English', 'Storytelling', 'Warm', 'Deep', 'US Warm & Deep'], 'roleHint': 'US English storytelling · warm/deep offline option'},
    'en_US-amy-medium': {'featured': True, 'featuredRank': 112, 'gender': 'Nữ', 'style': 'Natural · Female', 'styles': ['US English', 'Natural'], 'roleHint': 'Natural narration · offline'},
    'en_US-joe-medium': {'featured': True, 'featuredRank': 113, 'gender': 'Nam', 'style': 'Narration · Warm male', 'styles': ['US English', 'Narration', 'Warm', 'US Warm & Deep'], 'roleHint': 'US English narration · warm offline option'},
    'en_GB-alan-medium': {'featured': True, 'featuredRank': 114, 'gender': 'Nam', 'style': 'UK Narration', 'styles': ['UK English', 'Narration'], 'roleHint': 'British narration · offline'},
    'en_GB-northern_english_male-medium': {'featured': True, 'featuredRank': 115, 'style': 'UK Male · Natural', 'styles': ['UK English', 'Natural'], 'roleHint': 'British male narration · offline', 'gender': 'Nam'},
}

COUNTRY_NORMALIZE = {
    'Great Britain': 'United Kingdom',
    'Vietnam': 'Việt Nam',
    'Korea, Republic of': 'South Korea',
    'Republic of Korea': 'South Korea',
}


def _country(value):
    return COUNTRY_NORMALIZE.get(str(value or ''), str(value or ''))


def _base_id(key):
    return '@piper|' + str(key)


def _speaker_id(key, sid):
    return f'@piper|{key}|speaker|{int(sid)}'


def _friendly_label(key, label=''):
    return PIPER_FRIENDLY_NAMES.get(str(key), str(label or key).replace('_', ' ').title())


def _is_vietnamese(entry):
    key = str(entry.get('key') or '')
    language = str(entry.get('language') or '').replace('-', '_').lower()
    country = str(entry.get('country') or '').lower()
    return key.startswith('vi_VN-') or language.startswith('vi_') or country in {'việt nam', 'vietnam'}


def _apply_featured(entry):
    meta = PIPER_ENGLISH_FEATURED.get(str(entry.get('key') or ''))
    if meta:
        entry.update(meta)
    if bool(entry.get('onlineProvisional')) and not bool(entry.get('verifiedReady')):
        entry['downloadReady'] = False
    else:
        entry['downloadReady'] = bool((entry.get('files') or {}).get('onnx'))
    return entry


def _apply_vietnamese_metadata(entry):
    if not _is_vietnamese(entry):
        return entry
    entry['language'] = 'vi_VN'
    entry['languageName'] = 'Tiếng Việt'
    entry['country'] = 'Việt Nam'
    if str(entry.get('gender') or '').strip().lower() in {'không rõ', 'unknown', 'none'}:
        entry['gender'] = ''
    styles = [str(x).strip() for x in (entry.get('styles') or []) if str(x).strip()]
    for item in ('Tiếng Việt', 'Offline'):
        if item not in styles:
            styles.append(item)
    key = str(entry.get('key') or '')
    sid = entry.get('speaker_id')
    if key == VIVOS_KEY and sid is not None:
        sid = int(sid)
        alias = VIVOS_DISPLAY_ALIASES[sid] if 0 <= sid < len(VIVOS_DISPLAY_ALIASES) else f'Giọng Việt {sid + 1:02d}'
        entry['label'] = alias
        entry['displayName'] = alias
        entry['speaker_name'] = alias
        entry['displayAlias'] = True
        entry['aliasNote'] = 'Tên hiển thị LUNA; speaker ID thật được giữ nội bộ.'
        hint = REVIEW_PRESET_HINTS.get(sid)
        if hint:
            if 'Review phim' not in styles:
                styles.append('Review phim')
            entry['featured'] = True
            entry['featuredRank'] = sid + 1
            entry['roleHint'] = f'Gợi ý preset: {hint} · Tên hiển thị LUNA'
            entry['reviewPresetHint'] = hint
        else:
            entry.setdefault('roleHint', 'Tên hiển thị LUNA')
    else:
        friendly = PIPER_FRIENDLY_NAMES.get(key)
        if friendly:
            entry['label'] = friendly
            entry['displayName'] = friendly
        entry.setdefault('roleHint', 'Giọng Việt local')
    entry['styles'] = list(dict.fromkeys(styles))
    return entry


class PiperCatalog:
    def __init__(self, limit=150):
        self.limit = max(TARGET_INTERNATIONAL, int(limit or TARGET_INTERNATIONAL))
        self.entries = []
        self._legacy_models = None
        self.load_snapshot()

    def _curated_vn_hq12_entries(self):
        """Return the small curated Vietnamese Piper pack shipped with LUNA.

        Metadata is local-only. Model bytes are resolved/downloaded only when the
        user explicitly presses TẢI GIỌNG.
        """
        if not CURATED_VN_HQ12.is_file():
            return []
        try:
            obj = json.loads(CURATED_VN_HQ12.read_text(encoding='utf-8'))
        except Exception:
            return []
        out = []
        for value in obj if isinstance(obj, list) else []:
            if not isinstance(value, dict) or not value.get('id') or not value.get('key'):
                continue
            out.append(_apply_vietnamese_metadata(_apply_featured(dict(value))))
        return out

    def _curated_nghi_hq12_entries(self):
        if not CURATED_NGHI_HQ12.is_file():
            return []
        try:
            obj = json.loads(CURATED_NGHI_HQ12.read_text(encoding='utf-8'))
        except Exception:
            return []
        out = []
        for value in obj if isinstance(obj, list) else []:
            if not isinstance(value, dict) or not value.get('id') or not value.get('key'):
                continue
            out.append(_apply_vietnamese_metadata(_apply_featured(dict(value))))
        return out

    def _curated_mhtools_hq10_entries(self):
        if not CURATED_MHTOOLS_HQ10.is_file():
            return []
        try:
            obj = json.loads(CURATED_MHTOOLS_HQ10.read_text(encoding='utf-8'))
        except Exception:
            return []
        out = []
        for value in obj if isinstance(obj, list) else []:
            if not isinstance(value, dict) or not value.get('id') or not value.get('key'):
                continue
            out.append(_apply_vietnamese_metadata(_apply_featured(dict(value))))
        return out

    def _curated_sweet_female_hq_entries(self):
        if not CURATED_SWEET_FEMALE_HQ.is_file():
            return []
        try:
            obj = json.loads(CURATED_SWEET_FEMALE_HQ.read_text(encoding='utf-8'))
        except Exception:
            return []
        out = []
        for value in obj if isinstance(obj, list) else []:
            if not isinstance(value, dict) or not value.get('id') or not value.get('key'):
                continue
            out.append(_apply_vietnamese_metadata(_apply_featured(dict(value))))
        return out

    @staticmethod
    def _merge_entries(base_entries, extra_entries):
        by_id = {str(e.get('id')): dict(e) for e in base_entries if isinstance(e, dict) and e.get('id')}
        for extra in extra_entries:
            if not isinstance(extra, dict) or not extra.get('id'):
                continue
            rid = str(extra['id'])
            current = by_id.get(rid, {})
            keep = {k: current.get(k) for k in ('legacyModelPath', 'resolvedModelPath', 'installed') if k in current}
            current.update(extra)
            current.update({k: v for k, v in keep.items() if v not in (None, '')})
            by_id[rid] = current
        return list(by_id.values())

    def _legacy_index_entries(self):
        if os.environ.get("LUNA_OFFLINE_RELEASE")=="1":return []
        files = []
        for root in LEGACY_CANDIDATES:
            if root.exists():
                files += [root / n for n in ('voice_index.json', 'voice_index_v103.json', 'voice_index_v110.json', 'piper_catalog.json') if (root / n).exists()]
        out = []
        for path in files:
            try:
                obj = json.loads(path.read_text(encoding='utf-8'))
            except Exception:
                continue
            vals = obj if isinstance(obj, list) else obj.get('voices', []) if isinstance(obj, dict) and isinstance(obj.get('voices'), list) else list(obj.values()) if isinstance(obj, dict) else []
            for value in vals:
                if not isinstance(value, dict):
                    continue
                provider = str(value.get('provider') or '').lower()
                voice_id = str(value.get('id') or value.get('voice_id') or '')
                if provider != 'piper' and not voice_id.startswith('@piper|'):
                    continue
                key = str(value.get('key') or value.get('model_key') or (voice_id.split('|', 1)[1].split('|speaker|', 1)[0] if voice_id.startswith('@piper|') else '')).strip()
                if not key:
                    continue
                language = str(value.get('language') or value.get('languageCode') or '')
                sid = value.get('speaker_id')
                entry = {
                    'id': _speaker_id(key, sid) if sid is not None else _base_id(key),
                    'key': key,
                    'label': _friendly_label(key, value.get('label') or value.get('name') or key),
                    'provider': 'piper',
                    'language': language,
                    'languageName': value.get('languageName') or value.get('language_name') or '',
                    'country': _country(value.get('country') or ''),
                    'quality': value.get('quality') or '',
                    'gender': value.get('gender') or '',
                    'num_speakers': value.get('num_speakers') or 1,
                    'speaker_id_map': value.get('speaker_id_map') or {},
                    'speaker_id': sid,
                    'speaker_name': value.get('speaker_name') or '',
                    'files': value.get('files') or {},
                    'downloadBytes': int(value.get('downloadBytes') or value.get('download_bytes') or 0),
                    'installed': False,
                }
                model_path = value.get('model_path') or value.get('path') or ''
                if model_path and Path(model_path).exists():
                    entry['legacyModelPath'] = str(Path(model_path))
                out.append(_apply_vietnamese_metadata(_apply_featured(entry)))
            if out:
                break
        return out

    def _vivos_variants(self, base):
        if not base:
            return []
        count = max(0, int(base.get('num_speakers') or 0))
        if count <= 1:
            return []
        # The VIVOS model declares 65 speaker indexes. If a future snapshot ships
        # an explicit speaker map, use it; otherwise the valid indexes are 0..N-1.
        speaker_map = base.get('speaker_id_map') or {}
        by_sid = {}
        for name, sid in speaker_map.items():
            try:
                by_sid[int(sid)] = str(name)
            except Exception:
                continue
        variants = []
        for sid in range(count):
            entry = dict(base)
            entry['id'] = _speaker_id(VIVOS_KEY, sid)
            entry['speaker_id'] = sid
            entry['speaker_name'] = by_sid.get(sid, '')
            variants.append(_apply_vietnamese_metadata(_apply_featured(entry)))
        return variants

    def _normalize_entries(self, entries):
        rows = [dict(e) for e in entries if isinstance(e, dict) and e.get('id') and str(e.get('id')) not in DEPRECATED_CURATED_IDS]
        by_id = {str(e.get('id')): e for e in rows}
        vivos_base = next((e for e in rows if str(e.get('key') or '') == VIVOS_KEY and e.get('speaker_id') is None), None)
        if vivos_base:
            for variant in self._vivos_variants(vivos_base):
                current = by_id.get(variant['id'])
                if current:
                    keep = {k: current.get(k) for k in ('legacyModelPath', 'resolvedModelPath', 'installed') if k in current}
                    current.update(variant)
                    current.update({k: v for k, v in keep.items() if v not in (None, '')})
                else:
                    by_id[variant['id']] = variant
        normalized = []
        for entry in by_id.values():
            # Do not show the VIVOS base card because it resolves to speaker 0 and
            # would duplicate a real speaker card. Legacy base IDs still resolve in get().
            if str(entry.get('key') or '') == VIVOS_KEY and entry.get('speaker_id') is None:
                continue
            friendly = PIPER_FRIENDLY_NAMES.get(str(entry.get('key') or ''))
            if friendly and entry.get('speaker_id') is None:
                entry['label'] = friendly
                entry['displayName'] = friendly
            normalized.append(_apply_vietnamese_metadata(_apply_featured(entry)))
        vietnamese = [e for e in normalized if _is_vietnamese(e)]
        other = [e for e in normalized if not _is_vietnamese(e)]
        vietnamese.sort(key=lambda e: (
            0 if e.get('featured') else 1,
            int(e.get('featuredRank') or 9999),
            0 if e.get('speaker_id') is None else 1,
            str(e.get('label') or '').casefold(),
        ))
        # Online voices are user additions, not part of the curated catalogue cap.
        ordered = vietnamese + other
        online = [e for e in ordered if e.get('sourceKind') == 'online_url_file']
        base = [e for e in ordered if e.get('sourceKind') != 'online_url_file']
        return base + online

    def load_snapshot(self):
        arr = []
        # Persistent mirror survives patches/reinstall of the modular folder.
        for source in (PERSISTENT_SNAPSHOT, SNAPSHOT):
            if not source.exists():
                continue
            try:
                obj = json.loads(source.read_text(encoding='utf-8'))
                got = obj if isinstance(obj, list) else []
                if got:
                    if not arr:
                        arr = got
                    else:
                        known = {e.get('id') for e in arr if isinstance(e, dict) and e.get('id')}
                        for entry in got:
                            if isinstance(entry, dict) and entry.get('id') not in known:
                                arr.append(entry)
            except Exception:
                pass
        arr = [e for e in arr if isinstance(e, dict)]
        legacy = self._legacy_index_entries()
        by_id = {e.get('id'): e for e in arr if e.get('id')}
        for entry in legacy:
            if entry['id'] in by_id:
                by_id[entry['id']].update({k: v for k, v in entry.items() if v not in ('', None, {})})
            else:
                by_id[entry['id']] = entry
        merged = self._merge_entries(list(by_id.values()), self._curated_vn_hq12_entries())
        merged = self._merge_entries(merged, self._curated_nghi_hq12_entries())
        merged = self._merge_entries(merged, self._curated_mhtools_hq10_entries())
        merged = self._merge_entries(merged, self._curated_sweet_female_hq_entries())
        self.entries = self._normalize_entries(merged)
        self.refresh_installed()
        if self.entries:
            self._save()
        return self.entries

    def _entry_from_model(self, value):
        language = value.get('language') or {}
        files = value.get('files') or {}
        onnx = config = card = ''
        for file_path, meta in files.items():
            if file_path.endswith('.onnx'):
                onnx = file_path
            elif file_path.endswith('.onnx.json'):
                config = file_path
            elif file_path.endswith('MODEL_CARD'):
                card = file_path
        if not onnx:
            return None
        key = value.get('key') or Path(onnx).stem
        entry = {
            'id': _base_id(key),
            'key': key,
            'label': _friendly_label(key, value.get('name') or key),
            'provider': 'piper',
            'language': language.get('code', ''),
            'languageName': language.get('name_english') or language.get('name_native') or '',
            'country': _country(language.get('country_english') or ''),
            'quality': value.get('quality', ''),
            'gender': '',
            'num_speakers': value.get('num_speakers', 1),
            'speaker_id_map': value.get('speaker_id_map') or {},
            'speaker_id': None,
            'speaker_name': '',
            'files': {'onnx': onnx, 'config': config, 'model_card': card},
            'installed': False,
            'downloadBytes': sum(int((meta or {}).get('size_bytes') or 0) for meta in files.values()),
        }
        return _apply_vietnamese_metadata(_apply_featured(entry))

    def _expand_to_target(self, bases):
        # Keep every base model first, then add explicit multi-speaker variants.
        out = list(bases)
        multis = [entry for entry in bases if (entry.get('speaker_id_map') or {})]
        positions = {entry['key']: 0 for entry in multis}
        speaker_lists = {entry['key']: list((entry.get('speaker_id_map') or {}).items()) for entry in multis}
        while multis:
            progressed = False
            for base in multis:
                key = base['key']
                values = speaker_lists[key]
                pos = positions[key]
                if pos >= len(values):
                    continue
                name, sid = values[pos]
                positions[key] = pos + 1
                progressed = True
                entry = dict(base)
                entry['id'] = _speaker_id(key, sid)
                entry['speaker_id'] = int(sid)
                entry['speaker_name'] = str(name)
                entry['label'] = f"{base['label']} · {name}"
                out.append(entry)
            if not progressed:
                break
        # _normalize_entries injects all declared VIVOS speaker indexes before
        # returning every declared speaker without a display cap.
        return self._normalize_entries(out)

    def sync(self):
        request = urllib.request.Request(CATALOG_URL, headers={'User-Agent': 'LUNA-Voice-Studio-Classic-Modular/2.1.2'})
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = json.load(response)
        rank = {'high': 0, 'medium': 1, 'low': 2, 'x_low': 3}
        values = list(raw.values())
        values.sort(key=lambda value: (
            rank.get(value.get('quality'), 9),
            _country((value.get('language') or {}).get('country_english', '')),
            (value.get('language') or {}).get('name_english', ''),
            value.get('name', ''),
        ))
        chosen = []
        seen = set()
        for value in values:
            language = value.get('language') or {}
            signature = (_country(language.get('country_english')), language.get('name_english'))
            if signature not in seen:
                chosen.append(value)
                seen.add(signature)
        for value in values:
            if value not in chosen:
                chosen.append(value)
        bases = [entry for entry in (self._entry_from_model(value) for value in chosen) if entry]
        out = self._expand_to_target(bases)
        out = self._merge_entries(out, self._curated_vn_hq12_entries())
        out = self._merge_entries(out, self._curated_nghi_hq12_entries())
        out = self._merge_entries(out, self._curated_mhtools_hq10_entries())
        out = self._merge_entries(out, self._curated_sweet_female_hq_entries())
        old = {entry.get('id'): entry for entry in self.entries}
        for entry in out:
            old_entry = old.get(entry['id']) or old.get(_base_id(entry['key']))
            if old_entry and old_entry.get('legacyModelPath'):
                entry['legacyModelPath'] = old_entry['legacyModelPath']
        new_ids={e.get('id') for e in out}
        self.entries = self._normalize_entries(out + [e for e in self.entries if e.get('id') not in new_ids])
        self._save()
        self.refresh_installed()
        return self.entries

    def refresh_entry(self, entry):
        path = self.model_path(entry.get('key', ''), entry)
        has_model = bool(path and path.exists() and path.stat().st_size > 1024 * 100)
        if str(entry.get('sourceKind') or '') in EXTERNAL_CURATED_KINDS:
            entry['installed'] = bool(has_model and entry.get('verifiedReady'))
        else:
            entry['installed'] = has_model
        if has_model:
            entry['resolvedModelPath'] = str(path)
        return entry

    def refresh_installed(self):
        for entry in self.entries:
            self.refresh_entry(entry)
        return self.entries

    def get(self, voice_id):
        voice_id = str(voice_id or '')
        for entry in self.entries:
            if entry.get('id') == voice_id:
                return entry
        # Legacy model-base IDs still resolve after the VIVOS base card is hidden.
        if voice_id.startswith('@piper|') and '|speaker|' not in voice_id:
            key = voice_id.split('|', 1)[1]
            candidates = [entry for entry in self.entries if entry.get('key') == key]
            if candidates:
                return next((entry for entry in candidates if int(entry.get('speaker_id') or 0) == 0), candidates[0])
        for entry in self.entries:
            if entry.get('key') == voice_id or entry.get('id') == _base_id(voice_id):
                return entry
        return None

    def model_dir(self, key):
        return MODELS / 'piper' / key

    def model_path(self, key, entry=None):
        entry = entry or self.get(key) or {}
        if os.environ.get('LUNA_OFFLINE_RELEASE')=='1':
            return self.model_dir(key) / (key + '.onnx')
        if os.environ.get('LUNA_ON_DEMAND_RELEASE')=='1':
            directory=self.model_dir(key)
            direct=directory/(key+'.onnx')
            if direct.is_file():return direct
            # Official catalog files can have a different basename; accept only
            # the exact declared filename inside the selected model directory.
            name=Path(str((entry.get('files') or {}).get('onnx') or '')).name
            return directory/name if name and (directory/name).is_file() else direct
        for field in ('resolvedModelPath', 'legacyModelPath'):
            path = entry.get(field)
            if path and Path(path).exists():
                return Path(path)
        directory = self.model_dir(key)
        direct = directory / (key + '.onnx')
        if direct.exists():
            return direct
        try:
            hits = list(directory.glob('*.onnx'))
            if hits:
                return hits[0]
        except Exception:
            pass
        index = self._build_legacy_model_index()
        low = str(key).lower()
        if low in index:
            return index[low]
        normalize = lambda value: ''.join(char for char in value.lower() if char.isalnum())
        normalized_key = normalize(key)
        for stem, path in index.items():
            if normalized_key and (normalize(stem) == normalized_key or normalize(stem).endswith(normalized_key) or normalized_key.endswith(normalize(stem))):
                return path
        return direct

    def _build_legacy_model_index(self):
        if self._legacy_models is not None:
            return self._legacy_models
        index = {}
        for root in LEGACY_CANDIDATES:
            if not root.exists():
                continue
            try:
                for path in root.rglob('*.onnx'):
                    index.setdefault(path.stem.lower(), path)
                    index.setdefault(path.name.lower(), path)
            except Exception:
                pass
        self._legacy_models = index
        return index

    @staticmethod
    def _preflight_public_url(url):
        """Fail fast before a large download if a source asks for auth.

        Uses no token/cookie. A source is considered acceptable for LUNA Store
        only when anonymous HTTP access returns 200/206.
        """
        headers = {
            'User-Agent': 'LUNA-Voice-Verified-Store/28.6',
            'Range': 'bytes=0-0',
            'Accept': '*/*',
        }
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                status = int(getattr(response, 'status', 200) or 200)
                if status not in (200, 206):
                    raise RuntimeError(f'Nguồn model trả HTTP {status}.')
                # Read at most one byte so preflight never downloads the model.
                response.read(1)
                return True
        except urllib.error.HTTPError as exc:
            if int(getattr(exc, 'code', 0) or 0) in (401, 403):
                raise RuntimeError(
                    'Nguồn giọng yêu cầu đăng nhập/token (HTTP '
                    + str(exc.code)
                    + '). LUNA đã chặn nguồn này khỏi kho tải.'
                ) from exc
            raise RuntimeError(
                'Không truy cập được nguồn giọng công khai (HTTP '
                + str(getattr(exc, 'code', '?')) + ').'
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError('Không kết nối được nguồn tải giọng công khai: ' + str(exc.reason)) from exc

    @staticmethod
    def _download_to(url, destination, expected_size=0, strict=False):
        """Download with a .part file and HTTP Range resume when supported."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + '.part')
        existing = temporary.stat().st_size if temporary.exists() else 0
        headers = {'User-Agent': 'LUNA-Voice-Studio-V27.7/1.0'}
        if strict and expected_size and existing >= expected_size:
            temporary.unlink(missing_ok=True); existing = 0
        if existing:
            headers['Range'] = f'bytes={existing}-'
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                status = int(getattr(response, 'status', 200) or 200)
                append = bool(existing and status == 206)
                if status == 206:
                    import re
                    match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', str(response.headers.get('Content-Range') or ''))
                    if not match or int(match[1]) != existing or (int(match[2]) != int(match[3])-1) or (strict and expected_size and int(match[3]) != expected_size):
                        temporary.unlink(missing_ok=True)
                        raise RuntimeError('Máy chủ trả phạm vi tải không hợp lệ.')
                if existing and not append:
                    existing = 0
                length = int(response.headers.get('Content-Length') or 0)
                received = 0
                with open(temporary, 'ab' if append else 'wb') as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        received += len(chunk)
                if (length and received != length) or (status == 206 and existing + received != int(match[3])):
                    raise RuntimeError("Model tải chưa đủ; có thể tiếp tục tải.")
        except urllib.error.HTTPError as exc:
            if exc.code == 416:
                temporary.unlink(missing_ok=True)
                raise RuntimeError('Phần tải cũ không còn hợp lệ; nhấn tải lại để bắt đầu mới.') from exc
            if int(getattr(exc, 'code', 0) or 0) in (401, 403):
                raise RuntimeError(
                    'Nguồn giọng yêu cầu đăng nhập/token (HTTP '
                    + str(exc.code)
                    + '). Giọng này không được phép nằm trong Kho chưa tải.'
                ) from exc
            raise
        if expected_size and temporary.stat().st_size != int(expected_size):
            if strict:
                raise RuntimeError('Model tải chưa đủ hoặc sai kích thước; có thể thử lại.')
            # HF may return a size that changes between revisions. A larger-than-
            # minimal file is still allowed; the mandatory WAV self-test is the
            # final authority for model validity.
            if temporary.stat().st_size < 1024 * 100:
                raise RuntimeError('Model tải về không đủ dữ liệu.')
        if temporary.stat().st_size < (128 if strict and destination.suffix == ".json" else 1024):
            raise RuntimeError('File tải về không hợp lệ: ' + destination.name)
        temporary.replace(destination)
        return destination

    @staticmethod
    def _hf_folder_onnx(repo_id, folder):
        repo_path = urllib.parse.quote(str(repo_id), safe='/')
        folder_path = urllib.parse.quote(str(folder), safe='/')
        api = f'https://huggingface.co/api/models/{repo_path}/tree/main/{folder_path}?recursive=false&expand=false'
        request = urllib.request.Request(api, headers={'User-Agent': 'LUNA-Voice-Studio-V27.7/1.0'})
        with urllib.request.urlopen(request, timeout=30) as response:
            rows = json.load(response)
        candidates = []
        configs = []
        for row in rows if isinstance(rows, list) else []:
            path = str((row or {}).get('path') or '')
            low = path.lower()
            if low.endswith('.onnx') and not low.endswith('.onnx.json'):
                candidates.append((path, int((row or {}).get('size') or 0)))
            elif low.endswith('.onnx.json'):
                configs.append(path)
        if not candidates:
            raise RuntimeError('Kho giọng không còn file ONNX cho preset này.')
        candidates.sort(key=lambda x: (x[1] <= 0, x[1] if x[1] > 0 else 10**18, x[0].casefold()))
        model_path, model_size = candidates[0]
        exact = model_path + '.json'
        config_path = next((x for x in configs if x == exact), None)
        if not config_path and configs:
            config_path = sorted(configs, key=str.casefold)[0]
        return model_path, model_size, config_path

    def _install_curated_vn_hq(self, entry, progress=None):
        repo = str(entry.get('sourceRepo') or '').strip()
        folder = str(entry.get('sourceFolder') or '').strip()
        config_url = str(entry.get('baseConfigUrl') or '').strip()
        if not repo or not folder or not config_url:
            raise RuntimeError('Preset Piper VN thiếu thông tin nguồn tải.')
        directory = self.model_dir(entry['key'])
        directory.mkdir(parents=True, exist_ok=True)
        model = directory / (entry['key'] + '.onnx')
        config = directory / (entry['key'] + '.onnx.json')
        if progress:
            progress(1, 4, 'Đang kiểm tra nguồn model')
        if not model.exists() or model.stat().st_size <= 1024 * 100:
            remote_path, remote_size, remote_config = self._hf_folder_onnx(repo, folder)
            encoded = urllib.parse.quote(remote_path, safe='/')
            repo_path = urllib.parse.quote(repo, safe='/')
            model_url = f'https://huggingface.co/{repo_path}/resolve/main/{encoded}'
            if progress:
                progress(2, 4, 'Đang tải model ' + str(entry.get('label') or folder))
            self._download_to(model_url, model, remote_size)
            entry['resolvedRemoteModel'] = remote_path
            if remote_config:
                entry['resolvedRemoteConfig'] = remote_config
        else:
            remote_config = str(entry.get('resolvedRemoteConfig') or '').strip() or None
        if not config.exists() or config.stat().st_size <= 128:
            if progress:
                progress(3, 4, 'Đang tải cấu hình tiếng Việt')
            if remote_config:
                repo_path = urllib.parse.quote(repo, safe='/')
                encoded_config = urllib.parse.quote(remote_config, safe='/')
                self._download_to(f'https://huggingface.co/{repo_path}/resolve/main/{encoded_config}', config)
            else:
                self._download_to(config_url, config)
        if progress:
            progress(4, 4, 'Model đã tải · đang kiểm tra WAV')
        self._mark_model_installed(entry['key'], model)
        self._save()
        return entry

    def _install_curated_hf_file(self, entry, progress=None):
        repo = str(entry.get('sourceRepo') or '').strip()
        revision = str(entry.get('sourceRevision') or 'main').strip() or 'main'
        remote_model = str(entry.get('sourceFile') or '').strip()
        remote_config = str(entry.get('sourceConfigFile') or '').strip()
        if not repo or not remote_model or not remote_config:
            raise RuntimeError('Preset Piper ngoài thiếu thông tin nguồn tải.')
        directory = self.model_dir(entry['key'])
        directory.mkdir(parents=True, exist_ok=True)
        model = directory / (entry['key'] + '.onnx')
        config = directory / (entry['key'] + '.onnx.json')
        repo_path = urllib.parse.quote(repo, safe='/')
        rev_path = urllib.parse.quote(revision, safe='')
        model_path = urllib.parse.quote(remote_model, safe='/')
        config_path = urllib.parse.quote(remote_config, safe='/')
        model_url = f'https://huggingface.co/{repo_path}/resolve/{rev_path}/{model_path}?download=true'
        config_url = f'https://huggingface.co/{repo_path}/resolve/{rev_path}/{config_path}?download=true'
        if progress:
            progress(1, 4, 'Kiểm tra nguồn public · không token')
        self._preflight_public_url(model_url)
        self._preflight_public_url(config_url)
        if progress:
            progress(2, 4, 'Đang tải model ' + str(entry.get('label') or entry['key']))
        if not model.exists() or model.stat().st_size <= 1024 * 100:
            self._download_to(model_url, model)
        if progress:
            progress(3, 4, 'Đang tải cấu hình Piper')
        if not config.exists() or config.stat().st_size <= 128:
            self._download_to(config_url, config)
        if progress:
            progress(4, 4, 'Model đã tải · đang kiểm tra WAV')
        entry['resolvedRemoteModel'] = remote_model
        entry['resolvedRemoteConfig'] = remote_config
        self._mark_model_installed(entry['key'], model)
        self._save()
        return entry

    def _install_online_url_file(self, entry, progress=None):
        model_url = str(entry.get('modelUrl') or '').strip()
        config_url = str(entry.get('configUrl') or '').strip()
        if not model_url or not config_url:
            raise RuntimeError('Giọng Online thiếu URL model/config đã xác minh.')
        directory = self.model_dir(entry['key'])
        directory.mkdir(parents=True, exist_ok=True)
        model = directory / (entry['key'] + '.onnx')
        config = directory / (entry['key'] + '.onnx.json')
        if progress: progress(1, 4, 'Kiểm tra lại nguồn public · không token')
        self._preflight_public_url(model_url)
        self._preflight_public_url(config_url)
        if progress: progress(2, 4, 'Tải model Online')
        if not model.exists() or model.stat().st_size <= 1024 * 100:
            self._download_to(model_url, model, int(entry.get('downloadBytes') or 0), strict=True)
        if progress: progress(3, 4, 'Tải cấu hình Piper')
        if not config.exists() or config.stat().st_size <= 128:
            self._download_to(config_url, config, strict=True)
        if progress: progress(4, 4, 'Model đã tải · chuẩn bị WAV test')
        self._mark_model_installed(entry['key'], model)
        self._save()
        return entry

    def install(self, voice_id, progress=None):
        entry = self.get(voice_id)
        if not entry:
            raise RuntimeError('Không tìm thấy giọng Piper trong catalog.')
        current = self.model_path(entry['key'], entry)
        if current.exists() and current.stat().st_size > 1024 * 100 and Path(str(current)+'.json').is_file():
            self._mark_model_installed(entry['key'], current)
            self._save()
            return entry
        if str(entry.get('sourceKind') or '') == 'hf_repo_folder':
            return self._install_curated_vn_hq(entry, progress)
        if str(entry.get('sourceKind') or '') == 'hf_repo_file':
            return self._install_curated_hf_file(entry, progress)
        if str(entry.get('sourceKind') or '') == 'online_url_file':
            return self._install_online_url_file(entry, progress)
        directory = self.model_dir(entry['key'])
        directory.mkdir(parents=True, exist_ok=True)
        paths = []
        for kind, relative in (entry.get('files') or {}).items():
            if relative:
                paths.append((kind, relative, directory / Path(relative).name))
        if not paths:
            raise RuntimeError('Catalog chưa có URL model. Bấm ĐỒNG BỘ một lần rồi cài lại giọng.')
        total = len(paths)
        for index, (kind, relative, destination) in enumerate(paths, 1):
            if destination.exists() and destination.stat().st_size > 1024:
                continue
            request = urllib.request.Request(MODEL_BASE + relative, headers={'User-Agent': 'LUNA-Voice-Studio-Classic-Modular/2.1.2'})
            temporary = destination.with_suffix(destination.suffix + '.part')
            with urllib.request.urlopen(request, timeout=90) as response, open(temporary, 'wb') as handle:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    handle.write(chunk)
            temporary.replace(destination)
            if progress:
                progress(index, total, kind)
        model = self.model_path(entry['key'], entry)
        self._mark_model_installed(entry['key'], model)
        self._save()
        return entry

    def _mark_model_installed(self, key, path):
        # One multi-speaker model is downloaded once; all speaker cards sharing
        # that model become ready immediately. Curated external packs require a
        # real WAV verification before they are exposed as Ready.
        for entry in self.entries:
            if entry.get('key') == key:
                entry['resolvedModelPath'] = str(path)
                if str(entry.get('sourceKind') or '') in EXTERNAL_CURATED_KINDS:
                    entry['installed'] = bool(entry.get('verifiedReady'))
                else:
                    entry['installed'] = True

    def mark_verified(self, key, ready=True, error=''):
        for entry in self.entries:
            if entry.get('key') == key:
                entry['verifiedReady'] = bool(ready)
                entry['installed'] = bool(ready)
                if str(entry.get('sourceKind') or '') == 'online_url_file':
                    entry['downloadReady'] = bool(ready)
                    entry['publicDownloadVerified'] = bool(ready)
                    entry['publicDownloadNoToken'] = bool(ready)
                    entry['onlineProvisional'] = not bool(ready)
                if error:
                    entry['verificationError'] = str(error)[:1000]
                else:
                    entry.pop('verificationError', None)
        self._save()

    def _save(self):
        payload = json.dumps(self.entries, ensure_ascii=False, indent=2)
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(payload, encoding='utf-8')
        try:
            PERSISTENT_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
            PERSISTENT_SNAPSHOT.write_text(payload, encoding='utf-8')
        except Exception:
            pass
