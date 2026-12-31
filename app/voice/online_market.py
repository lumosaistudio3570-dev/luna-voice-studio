from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import unicodedata
from .quality_gate import sample_for
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath
from threading import RLock
from typing import Any


from .market_live import LiveVoiceMarket, badge_for

class VoiceMarketError(RuntimeError):
    pass


class VoiceMarketRateLimit(VoiceMarketError):
    def __init__(self, source: str, message: str, reset_at: int = 0) -> None:
        super().__init__(message)
        self.source = source
        self.reset_at = int(reset_at or 0)


class OnlineVoiceMarket:
    """Public Internet discovery layer for LUNA Voice Store.

    Discovery results are NOT automatically promoted into the normal Voice Store.
    Online results are mapped to a safe LUNA install recipe. Existing LUNA engines
    (Piper, Kokoro, VieNeu, ZeroTTS, Supertonic, VoiceVox) reuse their own private
    runtime installers. Generic public Piper ONNX pairs are staged dynamically.
    Arbitrary repository scripts are never executed. Every install still ends at
    the normal real-WAV gate before the voice becomes usable.
    """

    USER_AGENT = 'LUNA-Online-Voice-Market/28.9 (+public-no-token)'
    HF_HOSTS = {'huggingface.co', 'www.huggingface.co'}
    GH_HOSTS = {'github.com', 'www.github.com'}
    CACHE_TTL = 7 * 24 * 3600
    MAX_TREE_FILES = 4000
    MAX_VARIANTS_PER_REPO = 60
    MAX_CONFIG_BYTES = 2 * 1024 * 1024

    CATEGORY_TERMS = {
        'all': '',
        'vietnam': 'vietnamese',
        'international': '',
        'female': 'female voice',
        'male': 'male voice',
        'sweet': 'female soft sweet voice',
        'story': 'storytelling narration voice',
        'review': 'narration voice',
        'children': 'child voice',
        'warm': 'warm deep voice',
        'young': 'young voice',
        'offline': 'piper',
        'hq': 'high quality tts',
    }

    def __init__(self, app, service) -> None:
        self.app = app
        self.service = service
        root = Path(app.paths.user_data) / 'voice_market'
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.index_path = root / 'online_voice_index.json'
        self._lock = RLock()
        self._candidates: dict[str, dict[str, Any]] = {}
        self._variants: dict[str, dict[str, Any]] = {}
        self._jobs: dict[str, dict[str, Any]] = {}
        self._load_index()
        # Cập nhật thời gian thực: luồng model mới + phát hiện bản cập nhật giọng đã cài.
        self.live = LiveVoiceMarket(self)

    # ------------------------------ small helpers ------------------------------
    @staticmethod
    def _now() -> int:
        return int(time.time())

    @staticmethod
    def _host(url: str) -> str:
        return urllib.parse.urlparse(str(url or '')).hostname or ''

    @staticmethod
    def _human_bytes(size: int) -> str:
        value = float(max(0, int(size or 0)))
        if value <= 0:
            return ''
        for unit in ('B', 'KB', 'MB', 'GB'):
            if value < 1024 or unit == 'GB':
                if unit in {'MB', 'GB'}:
                    return f'{value:.1f} {unit}'
                return f'{value:.0f} {unit}'
            value /= 1024
        return ''

    @staticmethod
    def _token(value: dict[str, Any]) -> str:
        raw = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')

    @staticmethod
    def _untoken(value: str) -> dict[str, Any]:
        try:
            raw = str(value or '')
            raw += '=' * ((4 - len(raw) % 4) % 4)
            obj = json.loads(base64.urlsafe_b64decode(raw.encode('ascii')).decode('utf-8'))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    @staticmethod
    def _candidate_id(source: str, repo_id: str) -> str:
        digest = hashlib.sha1(f'{source}|{repo_id}'.encode('utf-8')).hexdigest()[:20]
        return f'online-repo-{digest}'

    @staticmethod
    def _variant_id(source: str, repo_id: str, model_path: str) -> str:
        digest = hashlib.sha1(f'{source}|{repo_id}|{model_path}'.encode('utf-8')).hexdigest()[:24]
        return f'online-voice-{digest}'

    @staticmethod
    def _safe_name(repo_id: str, model_path: str) -> str:
        stem = PurePosixPath(model_path).name
        stem = re.sub(r'\.onnx$', '', stem, flags=re.I)
        stem = re.sub(r'[_\-]+', ' ', stem).strip()
        if stem.lower() in {'model', 'voice', 'tts', 'piper'} or len(stem) < 3:
            stem = repo_id.split('/')[-1].replace('_', ' ').replace('-', ' ').strip()
        return ' '.join(x.capitalize() if x.islower() else x for x in stem.split())[:90] or repo_id[:90]

    @staticmethod
    def _normalize_license(value: Any) -> str:
        if isinstance(value, dict):
            value = value.get('spdx_id') or value.get('name') or value.get('key') or ''
        text = str(value or '').strip()
        if text.upper() in {'NOASSERTION', 'OTHER', 'NONE'}:
            return ''
        return text[:120]

    def _load_index(self) -> None:
        try:
            obj = json.loads(self.index_path.read_text(encoding='utf-8'))
        except Exception:
            obj = {}
        rows = obj.get('candidates') if isinstance(obj, dict) else {}
        if isinstance(rows, dict):
            self._candidates = {str(k): dict(v) for k, v in rows.items() if isinstance(v, dict)}

    def _save_index(self) -> None:
        with self._lock:
            rows = dict(sorted(self._candidates.items(), key=lambda kv: int(kv[1].get('last_seen') or 0), reverse=True)[:5000])
            payload = {'version': 1, 'updated_at': self._now(), 'candidates': rows}
            tmp = self.index_path.with_suffix('.json.part')
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
            tmp.replace(self.index_path)

    def _cache_candidate(self, row: dict[str, Any]) -> dict[str, Any]:
        cid = str(row.get('candidate_id') or '')
        if not cid:
            return row
        row = dict(row)
        row['last_seen'] = self._now()
        with self._lock:
            old = dict(self._candidates.get(cid) or {})
            old.update(row)
            self._candidates[cid] = old
        return old

    def _request(self, url: str, *, headers: dict[str, str] | None = None, timeout: int = 30):
        merged = {'User-Agent': self.USER_AGENT, 'Accept': 'application/json, */*'}
        merged.update(headers or {})
        return urllib.request.Request(url, headers=merged)

    def _json_get(self, url: str, *, source: str, timeout: int = 30, max_bytes: int = 8 * 1024 * 1024):
        req = self._request(url, timeout=timeout)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise VoiceMarketError('Phản hồi nguồn quá lớn; LUNA đã dừng để bảo vệ bộ nhớ.')
                return json.loads(data.decode('utf-8', errors='replace')), dict(response.headers.items())
        except urllib.error.HTTPError as exc:
            code = int(getattr(exc, 'code', 0) or 0)
            reset = int((getattr(exc, 'headers', {}) or {}).get('x-ratelimit-reset') or 0)
            if code in (403, 429):
                raise VoiceMarketRateLimit(source, f'{source} đang giới hạn lượt tìm kiếm. LUNA sẽ dùng cache và thử lại sau.', reset) from exc
            if code in (401,):
                raise VoiceMarketError(f'{source} yêu cầu đăng nhập/token cho tài nguyên này (HTTP {code}).') from exc
            raise VoiceMarketError(f'{source} trả HTTP {code}.') from exc
        except urllib.error.URLError as exc:
            raise VoiceMarketError(f'Không kết nối được {source}: {getattr(exc, "reason", exc)}') from exc

    # ------------------------------ discovery ------------------------------
    @staticmethod
    def _link_next(headers: dict[str, Any]) -> str:
        raw = str(headers.get('Link') or headers.get('link') or '')
        for part in raw.split(','):
            if 'rel="next"' not in part and "rel='next'" not in part:
                continue
            m = re.search(r'<([^>]+)>', part)
            if m:
                return m.group(1)
        return ''

    @staticmethod
    def _fold(text):
        return ''.join(c for c in unicodedata.normalize('NFKD', str(text).casefold().replace('đ','d')) if not unicodedata.combining(c))

    def _search_terms(self, query: str, category: str) -> str:
        text = self._fold(query).strip()[:160]
        aliases = {'tieng trung':'chinese','trung quoc':'chinese','viet nam':'vietnamese','tieng viet':'vietnamese','tieng anh':'english','nhat ban':'japanese','tieng nhat':'japanese','han quoc':'korean','tieng han':'korean','tieng phap':'french','tieng duc':'german','nu':'female','nam':'male','tram am':'deep','diu ngot':'soft','ke chuyen':'storytelling'}
        for alias, value in aliases.items():
            text = re.sub(r'(?<!\w)'+re.escape(alias)+r'(?!\w)',value,text)
        return re.sub(r'\s+', ' ', ' '.join(x for x in (text,self.CATEGORY_TERMS.get(category,'')) if x)).strip()

    @staticmethod
    def _supported_hint(row):
        # Require real TTS/provider evidence. A README mention or generic ONNX is not sufficient.
        repo = str(row.get('repo_id') or '').casefold()
        tags = {str(t).casefold() for t in row.get('tags', [])}
        desc = str(row.get('description') or '').casefold()
        text = repo+' '+desc+' '+' '.join(tags)
        engines = ('piper','kokoro','vieneu','zerotts','zero-tts','supertonic','voicevox')
        return any(x in text for x in engines) and (any(x in repo for x in engines) or row.get('pipeline') == 'text-to-speech' or bool(tags & {'text-to-speech','tts','piper'}))

    def _hf_search(self, query: str, category: str, cursor_url: str = '', limit: int = 20):
        if cursor_url:
            parsed = urllib.parse.urlparse(cursor_url)
            if parsed.scheme != 'https' or parsed.hostname not in self.HF_HOSTS or not parsed.path.startswith('/api/models'):
                cursor_url = ''
        if cursor_url:
            url = cursor_url
        else:
            params = {
                'pipeline_tag': 'text-to-speech',
                'limit': str(max(10, min(50, int(limit or 20)))),
                'full': 'true',
                'sort': 'downloads',
                'direction': '-1',
            }
            terms = self._search_terms(query, category)
            if terms:
                params['search'] = terms
            url = 'https://huggingface.co/api/models?' + urllib.parse.urlencode(params)
        obj, headers = self._json_get(url, source='Hugging Face', timeout=35)
        results = []
        for model in obj if isinstance(obj, list) else []:
            candidate = self._hf_candidate(model) if isinstance(model, dict) else None
            if candidate and self._supported_hint(candidate):
                results.append(self._cache_candidate(candidate))
        return results, self._link_next(headers)

    def _hf_candidate(self, model: dict[str, Any]) -> dict[str, Any] | None:
        """Chuẩn hóa một model Hugging Face công khai thành candidate (dùng chung cho tìm kiếm và luồng mới)."""
        repo_id = str(model.get('id') or model.get('modelId') or '').strip()
        if '/' not in repo_id:
            return None
        gated = model.get('gated')
        if model.get('private') or gated not in (False, None, 'false', 'False'):
            return None
        card = model.get('cardData') if isinstance(model.get('cardData'), dict) else {}
        license_name = self._normalize_license(card.get('license') or model.get('license'))
        tags = [str(x) for x in (model.get('tags') or []) if str(x).strip()][:18]
        candidate = {
            'candidate_id': self._candidate_id('huggingface', repo_id),
            'source': 'huggingface',
            'source_label': 'Hugging Face',
            'repo_id': repo_id,
            'name': repo_id.split('/')[-1].replace('-', ' ').replace('_', ' ').strip(),
            'description': str(card.get('language') or '')[:180],
            'url': f'https://huggingface.co/{repo_id}',
            'pipeline': str(model.get('pipeline_tag') or ''),
            'revision': str(model.get('sha') or ''),
            'license': license_name,
            'commercial_status': 'license_declared' if license_name else 'unknown',
            'downloads': int(model.get('downloads') or 0),
            'likes': int(model.get('likes') or 0),
            'last_modified': str(model.get('lastModified') or ''),
            'tags': tags,
            'gated': False,
            'status': 'DISCOVERED',
            'installable_hint': any('piper' in x.lower() or 'onnx' in x.lower() for x in tags + [repo_id]),
            'created_at': str(model.get('createdAt') or ''),
        }
        return candidate

    def _github_search(self, query: str, category: str, page: int = 1, limit: int = 20):
        terms = self._search_terms(query, category)
        # Repository search is intentionally broad. Tree inspection happens only
        # when a user opens a result, keeping GitHub's anonymous search quota low.
        q = (terms + ' tts').strip() if terms else 'tts voice'
        q += ' in:name,description archived:false'
        params = {'q': q, 'sort': 'stars', 'order': 'desc', 'per_page': str(max(10, min(30, int(limit or 20)))), 'page': str(max(1, int(page or 1)))}
        url = 'https://api.github.com/search/repositories?' + urllib.parse.urlencode(params)
        obj, headers = self._json_get(url, source='GitHub', timeout=35)
        results = []
        for repo in (obj.get('items') or []) if isinstance(obj, dict) else []:
            if not isinstance(repo, dict) or bool(repo.get('private')):
                continue
            repo_id = str(repo.get('full_name') or '').strip()
            if '/' not in repo_id:
                continue
            lic = self._normalize_license(repo.get('license'))
            description = str(repo.get('description') or '')[:260]
            candidate = {
                'candidate_id': self._candidate_id('github', repo_id),
                'source': 'github',
                'source_label': 'GitHub',
                'repo_id': repo_id,
                'name': str(repo.get('name') or repo_id.split('/')[-1]).replace('-', ' ').replace('_', ' ').strip(),
                'description': description,
                'url': str(repo.get('html_url') or f'https://github.com/{repo_id}'),
                'pipeline': 'TTS repository',
                'license': lic,
                'commercial_status': 'license_declared' if lic else 'unknown',
                'downloads': 0,
                'likes': int(repo.get('stargazers_count') or 0),
                'last_modified': str(repo.get('updated_at') or ''),
                'tags': [x for x in ['GitHub', 'TTS', 'ONNX' if 'onnx' in description.lower() else '', 'Piper' if 'piper' in description.lower() else ''] if x],
                'gated': False,
                'default_branch': str(repo.get('default_branch') or 'main'),
                'status': 'DISCOVERED',
                'installable_hint': any(x in (repo_id + ' ' + description).lower() for x in ('piper', 'onnx')),
            }
            if self._supported_hint(candidate):
                results.append(self._cache_candidate(candidate))
        total = int(obj.get('total_count') or 0) if isinstance(obj, dict) else 0
        next_page = page + 1 if page * max(10, min(30, int(limit or 20))) < min(total, 1000) else 0
        return results, next_page

    def _cached_fallback(self, query: str, source: str, category: str, limit: int):
        terms = [x for x in re.split(r'\s+', self._search_terms(query, category).lower()) if x]
        rows = []
        with self._lock:
            vals = list(self._candidates.values())
        for row in vals:
            if not self._supported_hint(row) or source not in {'all', '', str(row.get('source') or '')}:
                continue
            hay = ' '.join([str(row.get('repo_id') or ''), str(row.get('name') or ''), str(row.get('description') or ''), ' '.join(row.get('tags') or [])]).lower()
            if terms and not all(t in hay for t in terms[:4]):
                continue
            rows.append(dict(row))
        rows.sort(key=lambda r: (int(r.get('downloads') or 0) + int(r.get('likes') or 0) * 20, int(r.get('last_seen') or 0)), reverse=True)
        return rows[:limit]

    def search(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        query = str(payload.get('query') or '').strip()
        source = str(payload.get('source') or 'all').strip().lower()
        category = str(payload.get('category') or 'all').strip().lower()
        limit = max(10, min(30, int(payload.get('limit') or 20)))
        cursor = self._untoken(str(payload.get('cursor') or ''))

        if query.startswith('http://') or query.startswith('https://'):
            return self.inspect_url(query)

        results: list[dict[str, Any]] = []
        source_errors: list[dict[str, Any]] = []
        next_state: dict[str, Any] = {}

        if source in {'all', 'huggingface'} and (not cursor or cursor.get('hf_next')):
            try:
                hf, hf_next = self._hf_search(query, category, str(cursor.get('hf_next') or ''), max(10, limit if source == 'huggingface' else max(10, limit // 2)))
                results.extend(hf)
                if hf_next:
                    next_state['hf_next'] = hf_next
            except VoiceMarketRateLimit as exc:
                source_errors.append({'source': 'huggingface', 'message': str(exc), 'reset_at': exc.reset_at})
            except Exception as exc:
                source_errors.append({'source': 'huggingface', 'message': str(exc)})

        if source in {'all', 'github'} and (not cursor or cursor.get('github_page')):
            try:
                page = int(cursor.get('github_page') or 1)
                gh, gh_next = self._github_search(query, category, page, max(10, limit if source == 'github' else max(10, limit // 2)))
                results.extend(gh)
                if gh_next:
                    next_state['github_page'] = gh_next
            except VoiceMarketRateLimit as exc:
                source_errors.append({'source': 'github', 'message': str(exc), 'reset_at': exc.reset_at})
            except Exception as exc:
                source_errors.append({'source': 'github', 'message': str(exc)})

        # Deduplicate source/repository pairs and keep popular results first.
        by = {}
        for row in results:
            key = (str(row.get('source')), str(row.get('repo_id')))
            by[key] = row
        results = list(by.values())
        results.sort(key=lambda r: (bool(r.get('installable_hint')), int(r.get('downloads') or 0) + int(r.get('likes') or 0) * 20), reverse=True)
        
        if not results and source_errors:
            results = self._cached_fallback(query, source, category, limit)

        try:
            self._save_index()
        except Exception:
            pass
        for row in results:
            row['badge'] = badge_for(row)
        return {
            'results': results,
            'next_cursor': self._token(next_state) if next_state else '',
            'source_errors': source_errors,
            'query': query,
            'source': source,
            'category': category,
            'cached_fallback': bool(results and source_errors),
            'index_size': sum(self._supported_hint(row) for row in self._candidates.values()),
        }

    # ------------------------------ repo inspection ------------------------------
    @staticmethod
    def _pair_onnx_configs(files: list[dict[str, Any]]):
        file_map = {str(x.get('path') or ''): x for x in files if str(x.get('path') or '')}
        configs = {p for p in file_map if p.lower().endswith('.json')}
        out = []
        for path, row in file_map.items():
            low = path.lower()
            if not low.endswith('.onnx') or low.endswith('.onnx.json'):
                continue
            p = PurePosixPath(path)
            if p.is_absolute() or '..' in p.parts or '\\' in path:
                continue
            candidates = [path + '.json', str(p.with_suffix('.json'))]
            config = next((c for c in candidates if c in configs), '')
            if not config:
                continue
            out.append((path, config, int(row.get('size') or 0)))
        out.sort(key=lambda x: (x[2] <= 0, x[2] if x[2] > 0 else 10**18, x[0].casefold()))
        return out[:OnlineVoiceMarket.MAX_VARIANTS_PER_REPO]

    def _hf_tree(self, candidate: dict[str, Any]):
        repo_id = str(candidate.get('repo_id') or '')
        repo_q = urllib.parse.quote(repo_id, safe='/')
        revision = str(candidate.get('revision') or '')
        if not re.fullmatch(r'[a-fA-F0-9]{40}',revision):
            meta,_ = self._json_get(f'https://huggingface.co/api/models/{repo_q}',source='Hugging Face')
            revision = str(meta.get('sha') or '')
        if not re.fullmatch(r'[a-fA-F0-9]{40}',revision):
            raise VoiceMarketError('Không xác định được phiên bản model cố định.')
        rev_q = urllib.parse.quote(revision, safe='')
        url = f'https://huggingface.co/api/models/{repo_q}/tree/{rev_q}?recursive=true&expand=false'
        obj, _headers = self._json_get(url, source='Hugging Face', timeout=45, max_bytes=12 * 1024 * 1024)
        files = []
        for row in obj if isinstance(obj, list) else []:
            if not isinstance(row, dict) or str(row.get('type') or '') not in {'file', ''}:
                continue
            path = str(row.get('path') or '')
            if not path:
                continue
            files.append({'path': path, 'size': int(row.get('size') or 0)})
            if len(files) >= self.MAX_TREE_FILES:
                break
        return files, revision

    def _github_tree(self, candidate: dict[str, Any]):
        repo_id = str(candidate.get('repo_id') or '')
        branch = str(candidate.get('default_branch') or 'main') or 'main'
        repo_q = urllib.parse.quote(repo_id, safe='/')
        branch_q = urllib.parse.quote(branch, safe='')
        meta,_ = self._json_get(f'https://api.github.com/repos/{repo_q}/commits/{branch_q}', source='GitHub')
        revision = str(meta.get('sha') or '')
        if not re.fullmatch(r'[a-fA-F0-9]{40}',revision):
            raise VoiceMarketError('Không xác định được phiên bản model cố định.')
        url = f'https://api.github.com/repos/{repo_q}/git/trees/{revision}?recursive=1'
        obj, _headers = self._json_get(url, source='GitHub', timeout=45, max_bytes=14 * 1024 * 1024)
        files = []
        for row in (obj.get('tree') or []) if isinstance(obj, dict) else []:
            if not isinstance(row, dict) or str(row.get('type') or '') != 'blob':
                continue
            path = str(row.get('path') or '')
            if not path:
                continue
            files.append({'path': path, 'size': int(row.get('size') or 0)})
            if len(files) >= self.MAX_TREE_FILES:
                break
        return files, revision

    def _luna_manager(self):
        luna_provider = self.service.provider('luna_voice')
        return getattr(luna_provider, '_manager', None)

    @staticmethod
    def _repo_equal(a: str, b: str) -> bool:
        return str(a or '').strip().rstrip('/').casefold() == str(b or '').strip().rstrip('/').casefold()

    def _known_catalog_variants(self, candidate: dict[str, Any]) -> list[dict[str, Any]]:
        """Expose voices already supported by a LUNA engine for this repo.

        This is the safest form of "universal" install: provider-specific runtime,
        dependencies, model layout and WAV verification are already implemented by
        LUNA. The user still sees one Cài vào LUNA button.
        """
        manager = self._luna_manager()
        if manager is None:
            return []
        repo_id = str(candidate.get('repo_id') or '').strip()
        if not repo_id:
            return []
        try:
            rows = list(manager.voices() or [])
        except Exception:
            rows = []
        out = []
        seen = set()
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            source_repo = str(entry.get('sourceRepo') or entry.get('catalogSource') or '').strip()
            # Canonical repo URLs and explicit English Kokoro family routes.
            # ONNX Community is a discovery alias to our existing curated pack,
            # not a promise to load arbitrary ONNX files from that repository.
            source_url = urllib.parse.urlsplit(source_repo)
            if source_url.hostname in self.HF_HOSTS:
                bits = source_url.path.strip('/').split('/')
                if len(bits) >= 2: source_repo = '/'.join(bits[:2])
            curated_alias = (candidate.get('source') == 'huggingface'
                and repo_id.casefold() == 'onnx-community/kokoro-82m-v1.0-onnx'
                and entry.get('provider') == 'kokoro' and entry.get('pack') == 'en'
                and source_repo.casefold() == 'hexgrad/kokoro-82m')
            if not (self._repo_equal(source_repo, repo_id) or curated_alias):
                continue
            voice_id = str(entry.get('id') or '').strip()
            if not voice_id or voice_id in seen:
                continue
            # Do not advertise dead/unverified external cards as one-click online installs.
            if not bool(entry.get('downloadReady')) and not bool(entry.get('installed')):
                continue
            adapter = self.service.provider("luna_voice")
            if not adapter._is_downloadable_entry(entry):
                continue
            verified = adapter._quality.ready(entry)
            seen.add(voice_id)
            provider = voice_id.split('|', 1)[0].lstrip('@') if voice_id.startswith('@') else str(entry.get('provider') or 'vieneu')
            vid = self._variant_id('luna-catalog', repo_id, voice_id)
            size = int(entry.get('downloadBytes') or 0)
            row = {
                'variant_id': vid,
                'candidate_id': candidate.get('candidate_id'),
                'source': str(candidate.get('source') or ''),
                'source_label': str(candidate.get('source_label') or ''),
                'repo_id': repo_id,
                'revision': str(entry.get('sourceRevision') or candidate.get('revision') or ''),
                'name': str(entry.get('label') or entry.get('displayName') or voice_id),
                'voice_id': voice_id,
                'provider': provider,
                'engine': str(entry.get('engine') or provider or 'LUNA Voice'),
                'install_mode': 'catalog_voice',
                'installer': 'LUNA Kokoro English (gói tuyển chọn, không tải repo này)' if curated_alias else 'LUNA Auto Runtime',
                'catalog_repo': source_repo,
                'compatibility': 'READY_TO_INSTALL',
                'installed': verified,
                'download_bytes': size,
                'download_label': str(entry.get('downloadLabel') or self._human_bytes(size)),
                'license': str(entry.get('licenseNote') or candidate.get('license') or ''),
                'commercial_status': 'verified' if bool(entry.get('commercialUseVerified')) else str(candidate.get('commercial_status') or 'unknown'),
                'language': str(entry.get('languageName') or entry.get('language') or ''),
                'gender': str(entry.get('gender') or ''),
                'quality': str(entry.get('qualityGrade') or entry.get('quality') or ''),
                'status': 'INSTALLED' if verified else 'ENGINE_SUPPORTED',
                'install_steps': [
                    'Nhận diện engine', 'Tạo/kiểm tra runtime riêng', 'Cài dependency engine',
                    'Tải model/voicepack', 'Load model', 'Tạo WAV thật', 'Đưa vào Thư viện'
                ],
            }
            with self._lock:
                self._variants[vid] = row
            out.append(row)
        return out

    def _detected_engine_hints(self, files: list[dict[str, Any]], candidate: dict[str, Any]) -> list[str]:
        paths = [str(x.get('path') or '').casefold() for x in files if isinstance(x, dict)]
        hay = ' '.join(paths[:1200]) + ' ' + ' '.join(str(x).casefold() for x in (candidate.get('tags') or [])) + ' ' + str(candidate.get('repo_id') or '').casefold()
        hints = []
        if any(p.endswith('.onnx') for p in paths): hints.append('ONNX')
        if 'piper' in hay or any(p.endswith('.onnx.json') for p in paths): hints.append('Piper')
        if 'kokoro' in hay or any('voicepack' in p for p in paths): hints.append('Kokoro')
        if 'supertonic' in hay: hints.append('Supertonic')
        if 'vieneu' in hay: hints.append('VieNeu')
        if 'zerotts' in hay or 'zero-tts' in hay: hints.append('ZeroTTS')
        if 'voicevox' in hay: hints.append('VoiceVox')
        if 'xtts' in hay: hints.append('XTTS')
        if 'styletts' in hay: hints.append('StyleTTS')
        if 'vits' in hay and 'vieneu' not in hay: hints.append('VITS')
        if 'melo' in hay and 'tts' in hay: hints.append('MeloTTS')
        return list(dict.fromkeys(hints))[:8]

    def inspect(self, candidate_id: str) -> dict[str, Any]:
        with self._lock:
            candidate = dict(self._candidates.get(str(candidate_id or '')) or {})
        if not candidate:
            raise VoiceMarketError('Không còn thông tin nguồn này. Hãy tìm lại một lần.')
        source = str(candidate.get('source') or '')
        if source == 'huggingface':
            files, revision = self._hf_tree(candidate)
        elif source == 'github':
            files, revision = self._github_tree(candidate)
        else:
            raise VoiceMarketError('Nguồn này chưa có connector LUNA.')

        # Tier 1: known LUNA engine/provider. This can self-install its private
        # runtime and dependencies without the user touching Python/CMD.
        variants = self._known_catalog_variants(candidate)
        known_voice_ids = {str(v.get('voice_id') or '') for v in variants}

        # Tier 2: generic public Piper ONNX + config pairs. These can be staged
        # safely without executing repository code.
        pairs = self._pair_onnx_configs(files) if ("piper" in " ".join(self._detected_engine_hints(files, candidate)).lower()) else []
        for model_path, config_path, size in pairs:
            # If a curated/provider voice already points at this file, avoid duplicate product cards.
            duplicate = False
            manager = self._luna_manager()
            if manager is not None:
                try:
                    for entry in manager.voices() or []:
                        if str(entry.get('id') or '') not in known_voice_ids:
                            continue
                        if str(entry.get('sourceFile') or '').strip() == model_path:
                            duplicate = True
                            break
                except Exception:
                    pass
            if duplicate:
                continue

            vid = self._variant_id(source, str(candidate.get('repo_id') or ''), revision + ':' + model_path)
            if source == 'huggingface':
                repo_q = urllib.parse.quote(str(candidate['repo_id']), safe='/')
                rev_q = urllib.parse.quote(revision, safe='')
                model_q = urllib.parse.quote(model_path, safe='/')
                config_q = urllib.parse.quote(config_path, safe='/')
                model_url = f'https://huggingface.co/{repo_q}/resolve/{rev_q}/{model_q}?download=true'
                config_url = f'https://huggingface.co/{repo_q}/resolve/{rev_q}/{config_q}?download=true'
            else:
                repo_q = urllib.parse.quote(str(candidate['repo_id']), safe='/')
                rev_q = urllib.parse.quote(revision, safe='')
                model_q = urllib.parse.quote(model_path, safe='/')
                config_q = urllib.parse.quote(config_path, safe='/')
                model_url = f'https://raw.githubusercontent.com/{repo_q}/{rev_q}/{model_q}'
                config_url = f'https://raw.githubusercontent.com/{repo_q}/{rev_q}/{config_q}'
            row = {
                'variant_id': vid,
                'candidate_id': candidate['candidate_id'],
                'source': source,
                'source_label': candidate.get('source_label') or source,
                'repo_id': candidate['repo_id'],
                'revision': revision,
                'name': self._safe_name(str(candidate['repo_id']), model_path),
                'model_path': model_path,
                'config_path': config_path,
                'model_url': model_url,
                'config_url': config_url,
                'download_bytes': size,
                'download_label': self._human_bytes(size),
                'license': str(candidate.get('license') or ''),
                'commercial_status': 'unknown',
                'status': 'ENGINE_SUPPORTED',
                'engine': 'Piper ONNX',
                'provider': 'piper',
                'install_mode': 'dynamic_piper',
                'installer': 'LUNA Piper Auto Runtime',
                'compatibility': 'NEEDS_PREFLIGHT',
                'installed': False,
                'install_steps': [
                    'Kiểm tra public/no-token', 'Tự cài Piper runtime', 'Tải ONNX + config',
                    'Load model', 'Tạo WAV thật', 'Đưa vào Thư viện'
                ],
            }
            with self._lock:
                self._variants[vid] = row
            variants.append(row)

        # De-duplicate exact variant ids while preserving provider-supported voices first.
        dedup = []
        seen = set()
        for row in variants:
            key = str(row.get('variant_id') or '')
            if not key or key in seen:
                continue
            seen.add(key)
            dedup.append(row)
        variants = dedup[:self.MAX_VARIANTS_PER_REPO]

        hints = self._detected_engine_hints(files, candidate)
        candidate['inspected_at'] = self._now()
        candidate['compatible_variants'] = len(variants)
        candidate['engine_hints'] = hints
        candidate['status'] = 'ENGINE_SUPPORTED' if variants else 'ADAPTER_REQUIRED'
        self._cache_candidate(candidate)
        try: self._save_index()
        except Exception: pass
        if variants:
            unsupported = ''
        elif hints:
            unsupported = (
                'LUNA nhận ra dấu hiệu engine: ' + ', '.join(hints) + '. '
                'Engine này chưa có adapter cài tự động an toàn. LUNA không chạy script/requirements tùy ý từ Internet.'
            )
        else:
            unsupported = 'Chưa nhận diện được engine/model layout đủ an toàn để tự cài.'
        return {
            'candidate': candidate,
            'voices': variants,
            'files_scanned': len(files),
            'compatible': len(variants),
            'engine_hints': hints,
            'auto_install': bool(variants),
            'unsupported_reason': unsupported,
        }

    def inspect_url(self, url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(str(url or '').strip())
        if parsed.scheme != 'https':
            raise VoiceMarketError('LUNA chỉ nhận link HTTPS công khai.')
        host = (parsed.hostname or '').lower()
        parts = [urllib.parse.unquote(x) for x in parsed.path.split('/') if x]
        if host in self.HF_HOSTS and len(parts) >= 2:
            repo_id = '/'.join(parts[:2])
            repo_q = urllib.parse.quote(repo_id, safe='/')
            meta, _headers = self._json_get(f'https://huggingface.co/api/models/{repo_q}', source='Hugging Face', timeout=30)
            if not isinstance(meta, dict):
                raise VoiceMarketError('Hugging Face không trả metadata model hợp lệ.')
            gated = meta.get('gated')
            if gated not in (False, None, 'false', 'False'):
                raise VoiceMarketError('Model Hugging Face này đang gated/yêu cầu quyền truy cập.')
            card = meta.get('cardData') if isinstance(meta.get('cardData'), dict) else {}
            lic = self._normalize_license(card.get('license') or meta.get('license'))
            candidate = {
                'candidate_id': self._candidate_id('huggingface', repo_id),
                'source': 'huggingface', 'source_label': 'Hugging Face', 'repo_id': repo_id,
                'name': parts[1].replace('-', ' ').replace('_', ' '), 'description': 'Link người dùng cung cấp',
                'url': f'https://huggingface.co/{repo_id}', 'pipeline': str(meta.get('pipeline_tag') or ''), 'revision':str(meta.get('sha') or ''), 'license': lic,
                'commercial_status': 'license_declared' if lic else 'unknown', 'downloads': int(meta.get('downloads') or 0), 'likes': int(meta.get('likes') or 0), 'tags': ['Imported URL'] + [str(x) for x in (meta.get('tags') or [])[:8]],
                'gated': False, 'status': 'DISCOVERED', 'installable_hint': True,
            }
        elif host in self.GH_HOSTS and len(parts) >= 2:
            repo_id = '/'.join(parts[:2])
            repo_q = urllib.parse.quote(repo_id, safe='/')
            meta, _headers = self._json_get(f'https://api.github.com/repos/{repo_q}', source='GitHub', timeout=30)
            if not isinstance(meta, dict) or bool(meta.get('private')):
                raise VoiceMarketError('GitHub repo không công khai hoặc metadata không hợp lệ.')
            lic = self._normalize_license(meta.get('license'))
            candidate = {
                'candidate_id': self._candidate_id('github', repo_id),
                'source': 'github', 'source_label': 'GitHub', 'repo_id': repo_id,
                'name': str(meta.get('name') or parts[1]).replace('-', ' ').replace('_', ' '), 'description': str(meta.get('description') or 'Link người dùng cung cấp')[:260],
                'url': str(meta.get('html_url') or f'https://github.com/{repo_id}'), 'pipeline': 'TTS repository', 'license': lic,
                'commercial_status': 'license_declared' if lic else 'unknown', 'downloads': 0, 'likes': int(meta.get('stargazers_count') or 0), 'tags': ['Imported URL'],
                'gated': False, 'default_branch': str(meta.get('default_branch') or 'main'), 'status': 'DISCOVERED', 'installable_hint': True,
            }
        else:
            raise VoiceMarketError('Hiện LUNA hỗ trợ dán link Hugging Face hoặc GitHub.')
        self._cache_candidate(candidate)
        return {'results': [candidate], 'next_cursor': '', 'source_errors': [], 'query': url, 'source': candidate['source'], 'category': 'url', 'inspect': self.inspect(candidate['candidate_id'])}

    # ------------------------------ technical verification + install ------------------------------
    def _preflight_public(self, url: str):
        parsed = urllib.parse.urlparse(url)
        allowed = self.HF_HOSTS | {'raw.githubusercontent.com'}
        if parsed.scheme != 'https' or (parsed.hostname or '').lower() not in allowed:
            raise VoiceMarketError('Nguồn file không thuộc connector HTTPS đã được LUNA cho phép.')
        req = self._request(url, headers={'Range': 'bytes=0-0', 'Accept': '*/*'})
        try:
            with urllib.request.urlopen(req, timeout=45) as response:
                status = int(getattr(response, 'status', 200) or 200)
                if status not in (200, 206):
                    raise VoiceMarketError(f'Nguồn file trả HTTP {status}.')
                response.read(1)
                headers = dict(response.headers.items())
                size = 0
                cr = str(headers.get('Content-Range') or headers.get('content-range') or '')
                m = re.search(r'/([0-9]+)$', cr)
                if m: size = int(m.group(1))
                elif status == 200 and str(headers.get('Content-Length') or '').isdigit(): size = int(headers.get('Content-Length'))
                return size
        except urllib.error.HTTPError as exc:
            code = int(getattr(exc, 'code', 0) or 0)
            if code in (401, 403):
                raise VoiceMarketError(f'Nguồn yêu cầu đăng nhập/token (HTTP {code}). LUNA không cho cài nguồn này.') from exc
            raise VoiceMarketError(f'Không truy cập được file công khai (HTTP {code}).') from exc
        except urllib.error.URLError as exc:
            raise VoiceMarketError(f'Không kết nối được nguồn file: {getattr(exc, "reason", exc)}') from exc

    def _read_config(self, url: str):
        req = self._request(url, headers={'Accept': 'application/json, text/plain, */*'})
        try:
            with urllib.request.urlopen(req, timeout=45) as response:
                data = response.read(self.MAX_CONFIG_BYTES + 1)
        except urllib.error.HTTPError as exc:
            code = int(getattr(exc, 'code', 0) or 0)
            if code in (401, 403):
                raise VoiceMarketError(f'Cấu hình yêu cầu đăng nhập/token (HTTP {code}).') from exc
            raise VoiceMarketError(f'Không tải được cấu hình Piper (HTTP {code}).') from exc
        if len(data) > self.MAX_CONFIG_BYTES:
            raise VoiceMarketError('File cấu hình quá lớn, không giống Piper config hợp lệ.')
        try:
            obj = json.loads(data.decode('utf-8'))
        except Exception as exc:
            raise VoiceMarketError('File JSON đi cùng model không đọc được.') from exc
        if not isinstance(obj, dict):
            raise VoiceMarketError('Cấu hình model không phải JSON object.')
        audio = obj.get('audio') if isinstance(obj.get('audio'), dict) else {}
        has_audio = int(audio.get('sample_rate') or 0) >= 8000
        has_piper_shape = isinstance(obj.get('phoneme_id_map'),dict) and bool(obj['phoneme_id_map']) and isinstance(obj.get('inference'),dict) and isinstance(obj.get('num_symbols'),int) and obj['num_symbols'] > 0
        if not (has_audio and has_piper_shape):
            raise VoiceMarketError('Cặp ONNX/JSON này chưa được nhận diện là Piper config tương thích.')
        return obj

    @staticmethod
    def _config_metadata(config):
        lang = config.get('language') or {}
        if isinstance(lang,str): lang={'code':lang}
        if not isinstance(lang,dict): lang={}
        espeak = config.get('espeak') or {}
        code = str(lang.get('code') or (espeak.get('voice') if isinstance(espeak,dict) else '') or '').strip().replace('-','_')
        if code.casefold() in ('cmn','cmn_cn','zh'): code='zh_CN'
        sample_for(code)  # unknown locale must never bypass PATCH 006
        if int(config.get('num_speakers') or 1) != 1:
            raise VoiceMarketError('Model nhiều speaker cần adapter riêng; chưa tự cài từ nguồn này.')
        return {'language':code,'language_name':str(lang.get('name_english') or lang.get('name_native') or code),'country':str(lang.get('country_english') or '')}

    def _stage_piper(self, variant: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        luna_provider = self.service.provider('luna_voice')
        manager = getattr(luna_provider, '_manager', None)
        piper = getattr(manager, 'piper', None)
        catalog = getattr(piper, 'catalog', None)
        if catalog is None:
            raise VoiceMarketError('LUNA Piper provider chưa sẵn sàng để nhận giọng Online.')
        key_hash = hashlib.sha1(str(variant['variant_id']).encode('utf-8')).hexdigest()[:18]
        key = f'online_{key_hash}'
        voice_id = '@piper|' + key
        existing = catalog.get(voice_id)
        if existing:
            return voice_id, existing
        license_note = str(variant.get('license') or '').strip()
        entry = {
            'id': voice_id,
            'key': key,
            'label': str(variant.get('name') or key),
            'displayName': str(variant.get('name') or key),
            'provider': 'piper',
            'language': variant['language'],
            'languageName': variant['language_name'],
            'country': variant.get('country',''),
            'quality': 'Online',
            'gender': '',
            'styles': ['Online', 'Internet', 'Piper'],
            'roleHint': 'Giọng được tìm từ Online Voice Market',
            'files': {'onnx': str(variant.get('model_path') or ''), 'config': str(variant.get('config_path') or '')},
            'sourceKind': 'online_url_file',
            'modelUrl': str(variant.get('model_url') or ''),
            'configUrl': str(variant.get('config_url') or ''),
            'sourceRepo': str(variant.get('repo_id') or ''),
            'sourceRevision': str(variant.get('revision') or ''),
            'sourceFile': str(variant.get('model_path') or ''),
            'sourceConfigFile': str(variant.get('config_path') or ''),
            'sourceMarket': str(variant.get('source') or ''),
            'downloadBytes': int(variant.get('download_bytes') or 0),
            'downloadLabel': str(variant.get('download_label') or ''),
            'licenseNote': license_note or 'Nguồn không khai báo license rõ ràng; quyền thương mại chưa xác minh.',
            'commercialUseVerified': False,
            'publicDownloadVerified': True,
            'publicDownloadNoToken': True,
            'downloadReady': False,
            'verifiedReady': False,
            'onlineProvisional': True,
            'installed': False,
        }
        with self._lock:
            if catalog.get(voice_id):
                return voice_id, catalog.get(voice_id)
            catalog.entries = catalog._normalize_entries([*catalog.entries, entry])
            if not catalog.get(voice_id):
                raise VoiceMarketError('Không thêm được giọng vào catalog.')
            catalog._save()
        return voice_id, catalog.get(voice_id) or entry

    def install(self, variant_id: str) -> dict[str, Any]:
        with self._lock:
            variant = dict(self._variants.get(str(variant_id or '')) or {})
        if not variant:
            raise VoiceMarketError('Giọng Online này chưa được kiểm tra. Hãy mở lại nguồn một lần.')

        mode = str(variant.get('install_mode') or 'dynamic_piper')
        if mode == 'catalog_voice':
            voice_id = str(variant.get('voice_id') or '').strip()
            if not voice_id:
                raise VoiceMarketError('Adapter engine không trả Voice ID hợp lệ.')
            # Provider itself owns runtime/dependency/model/WAV verification.
            job = self.service.install_voice('luna_voice', voice_id)
        elif mode == 'dynamic_piper':
            # Public/no-token check happens BEFORE the candidate is staged into Piper.
            model_size = self._preflight_public(str(variant.get('model_url') or ''))
            config_size = self._preflight_public(str(variant.get('config_url') or ''))
            if config_size > self.MAX_CONFIG_BYTES:
                raise VoiceMarketError('Cấu hình model quá lớn.')
            config = self._read_config(str(variant.get('config_url') or ''))
            variant.update(self._config_metadata(config))
            if model_size <= 102400:
                raise VoiceMarketError('Nguồn không xác nhận được kích thước model hợp lệ.')
            if model_size > 4 * 1024**3:
                raise VoiceMarketError('Model quá 4 GB; cần adapter cài riêng.')
            variant['download_bytes'] = model_size
            variant['download_label'] = self._human_bytes(model_size)
            with self._lock:
                self._variants[variant_id] = dict(variant)
            voice_id, _entry = self._stage_piper(variant)
            job = self.service.install_voice('luna_voice', voice_id)
        else:
            raise VoiceMarketError('Engine này chưa có adapter tự cài an toàn trong LUNA.')

        job_id = str(job.get('job_id') or '')
        if job_id:
            with self._lock:
                self._jobs[job_id] = {
                    'variant_id': variant_id,
                    'voice_id': voice_id,
                    'engine': variant.get('engine'),
                    'install_mode': mode,
                    'started_at': self._now(),
                }
        immediate = str(job.get('status') or '').upper() == 'COMPLETED' and not job_id
        if immediate:
            adapter = self.service.provider('luna_voice')
            entry = adapter._entry(voice_id)
            if not entry or not adapter._quality.ready(entry):
                raise VoiceMarketError('Giọng chưa có kết quả kiểm định hợp lệ.')
        return {
            **job,
            'market_verified': immediate,
            'variant_id': variant_id,
            'voice_id': voice_id,
            'engine': variant.get('engine'),
            'installer': variant.get('installer') or 'LUNA Auto Installer',
            'install_steps': variant.get('install_steps') or [],
            'stage': 'WAV_VERIFIED' if immediate else 'INSTALLING',
            'message': str(job.get('message') or 'LUNA đang tự cài runtime, dependency, model và tạo WAV kiểm tra.'),
        }

    def install_status(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            info = dict(self._jobs.get(str(job_id or '')) or {})
        if not info:
            raise VoiceMarketError('Không tìm thấy tiến trình cài giọng Online.')
        result = self.service.install_status('luna_voice', job_id)
        status = str(result.get('status') or '').upper()
        if status == 'COMPLETED':
            adapter = self.service.provider('luna_voice')
            entry = adapter._entry(info['voice_id'])
            if not entry or not adapter._quality.ready(entry):
                return {**result,'status':'FAILED','market_verified':False,'stage':'FAILED','message':'Giọng chưa có kết quả kiểm định hợp lệ.','voice_id':info['voice_id']}
            result['market_verified'] = True
            result['stage'] = 'WAV_VERIFIED'
            result['message'] = '✓ Model đã tải, runtime load được và WAV thật đã PASS. Giọng đã vào Thư viện của tôi.'
        elif status in {'FAILED','UNKNOWN','CANCELLED'}:
            result['status'] = 'FAILED'
            result['market_verified'] = False
            result['stage'] = 'FAILED'
            result['message'] = str(result.get('message') or result.get('error') or 'Giọng không vượt qua kiểm tra LUNA.')
        else:
            result['stage'] = 'VERIFYING'
        result.update({'variant_id': info.get('variant_id'), 'voice_id': info.get('voice_id')})
        return result

    def sources(self) -> dict[str, Any]:
        return {
            'sources': [
                {'id': 'all', 'label': 'Tất cả Internet', 'enabled': True},
                {'id': 'huggingface', 'label': 'Hugging Face', 'enabled': True, 'mode': 'public_api'},
                {'id': 'github', 'label': 'GitHub', 'enabled': True, 'mode': 'public_api'},
            ],
            'categories': [
                {'id':'all','label':'Nổi bật'}, {'id':'vietnam','label':'🇻🇳 Việt Nam'},
                {'id':'international','label':'🌎 Quốc tế'}, {'id':'female','label':'👩 Nữ'},
                {'id':'male','label':'👨 Nam'}, {'id':'sweet','label':'🍯 Dịu ngọt'},
                {'id':'story','label':'🎙 Kể chuyện'}, {'id':'review','label':'🎬 Review'},
                {'id':'children','label':'👧 Trẻ em'}, {'id':'warm','label':'🌙 Trầm ấm'},
                {'id':'young','label':'✨ Trẻ trung'}, {'id':'offline','label':'💻 Offline'},
                {'id':'hq','label':'💎 Chất lượng cao'},
            ],
            'index_size': sum(self._supported_hint(row) for row in self._candidates.values()),
            'install_engine': 'Universal Auto Installer · engine recipes + Piper ONNX',
            'discovery_note': 'LUNA tự cài runtime/dependency cho các engine đã có adapter; generic Piper ONNX được hỗ trợ trực tiếp. Repo lạ không được phép chạy script tùy ý.',
        }
