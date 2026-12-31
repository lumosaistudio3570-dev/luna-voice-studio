"""Ảnh trực tuyến cho giao diện LUNA Voice.

- Tìm ảnh theo chủ đề qua Openverse (không cần API key), chỉ lấy ảnh Wikimedia Commons
  có giấy phép cho phép dùng thương mại; lưu tác giả/giấy phép để hiển thị ghi nguồn.
- Python sở hữu toàn bộ truy cập mạng; HTML vẫn giữ CSP connect-src 'none' và chỉ nhận
  file JPEG đã kiểm tra trong cache của USER DATA (file:// URI).
- Tải tuần tự, có giãn cách và thử lại khi bị giới hạn tần suất; cache 14 ngày, mất mạng
  thì vẫn dùng ảnh cũ, không có ảnh thì giao diện dùng nền tự vẽ.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

API_URL = "https://api.openverse.org/v1/images/"
USER_AGENT = "LUNA-Voice-Studio/3.0 (desktop app)"
SETTING_KEY = "appearance.online_images"
TTL_SECONDS = 14 * 24 * 3600
MAX_IMAGE_BYTES = 4 * 1024 * 1024
DOWNLOAD_GAP_SECONDS = 1.6
_WIKIMEDIA = re.compile(r"^https://upload\.wikimedia\.org/wikipedia/commons/([0-9a-f])/([0-9a-f]{2})/([^/?#]+)$")
_KEY = re.compile(r"^[a-z0-9][a-z0-9:_-]{0,40}$")

# Chủ đề cố định của giao diện: (truy vấn, số ảnh, bề rộng thumbnail Wikimedia)
TOPICS: dict[str, tuple[str, int, int]] = {
    "home": ("recording studio microphone", 4, 1920),
    "home-stage": ("concert stage lights", 2, 1920),
    "voice": ("podcast microphone", 2, 1280),
    "store": ("headphones music", 2, 1280),
}

# Ảnh theo quốc gia/ngôn ngữ cho Kho giọng (khóa: "place:<country>" hoặc "place:<language>")
PLACES: dict[str, str] = {
    "vn": "Ha Long Bay Vietnam", "vi": "Ha Long Bay Vietnam",
    "us": "New York City skyline", "gb": "London Thames skyline", "au": "Sydney Opera House",
    "in": "Taj Mahal India", "ca": "Banff Canada lake", "ie": "Cliffs of Moher Ireland", "en": "New York City skyline",
    "cn": "Guilin Li River landscape", "tw": "Taipei skyline", "hk": "Hong Kong Victoria Harbour", "zh": "Guilin Li River landscape",
    "jp": "Kyoto temple Japan", "ja": "Kyoto temple Japan",
    "kr": "Gyeongbokgung Seoul", "ko": "Gyeongbokgung Seoul",
    "fr": "Paris Eiffel Tower", "de": "Neuschwanstein Castle", "es": "Barcelona Sagrada Familia", "mx": "Mexico City Zocalo",
    "it": "Venice Grand Canal", "pt": "Lisbon Alfama", "br": "Rio de Janeiro Sugarloaf", "ru": "Moscow Kremlin",
    "th": "Bangkok Wat Arun", "id": "Bali rice terrace", "nl": "Amsterdam canal houses", "tr": "Istanbul Hagia Sophia",
    "pl": "Krakow old town", "ua": "Kyiv Pechersk Lavra", "se": "Stockholm Gamla stan", "no": "Norway fjord",
    "fi": "Helsinki cathedral", "dk": "Copenhagen Nyhavn", "gr": "Santorini Oia", "cz": "Prague Charles Bridge",
    "hu": "Budapest Parliament", "ro": "Bucharest Romanian Athenaeum", "ar": "Dubai skyline", "sa": "Riyadh skyline",
    "eg": "Giza pyramids", "il": "Jerusalem old city", "ir": "Isfahan Naqsh-e Jahan", "my": "Kuala Lumpur Petronas",
    "ph": "Palawan El Nido", "sg": "Singapore Marina Bay", "other": "mountain lake sunrise",
}


def _language_place(code: str) -> str:
    """'vi-VN' -> 'vn', 'en' -> 'en', unknown -> 'other'."""
    parts = re.split(r"[-_]", str(code or "").strip().lower())
    if len(parts) > 1 and parts[-1] in PLACES:
        return parts[-1]
    if parts and parts[0] in PLACES:
        return parts[0]
    return "other"


class OnlineImageService:
    def __init__(self, app) -> None:
        self.app = app
        self.root = Path(app.paths.cache) / "online_images"
        self.index_path = self.root / "index.json"
        self._lock = threading.RLock()
        self._queue: list[str] = []
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._index: dict[str, Any] | None = None
        self._last_error = ""

    # ---- settings ------------------------------------------------------
    def enabled(self) -> bool:
        return self.app.settings.get(SETTING_KEY, True) is not False

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        self.app.settings.set(SETTING_KEY, bool(enabled), persist=False)
        self.app.settings.save()
        if not enabled:
            with self._lock:
                self._queue.clear()
        return self.status()

    # ---- index ---------------------------------------------------------
    def _load_index(self) -> dict[str, Any]:
        if self._index is None:
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                self._index = data if isinstance(data, dict) and isinstance(data.get("keys"), dict) else {"keys": {}}
            except (OSError, ValueError):
                self._index = {"keys": {}}
        return self._index

    def _save_index(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._index, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.index_path)

    @staticmethod
    def normalize_key(key: str) -> str | None:
        key = str(key or "").strip().lower()
        if key.startswith("lang:"):
            key = "place:" + _language_place(key[5:])
        if not _KEY.match(key):
            return None
        if key in TOPICS or (key.startswith("place:") and key[6:] in PLACES):
            return key
        return None

    def _spec(self, key: str) -> tuple[str, int, int]:
        if key in TOPICS:
            return TOPICS[key]
        return (PLACES[key[6:]], 1, 1280)

    def _public_items(self, key: str) -> list[dict[str, Any]]:
        entry = self._load_index()["keys"].get(key) or {}
        items = []
        for item in entry.get("items") or []:
            path = self.root / str(item.get("file") or "")
            if path.parent.parent == self.root and path.is_file():
                items.append({**{k: item.get(k, "") for k in ("title", "creator", "license", "license_version", "license_url", "landing_url")}, "uri": path.as_uri()})
        return items

    # ---- public API ----------------------------------------------------
    def images(self, keys: list[str]) -> dict[str, Any]:
        result: dict[str, list[dict[str, Any]]] = {}
        aliases: dict[str, str] = {}
        with self._lock:
            index = self._load_index()["keys"]
            for raw in list(keys or [])[:80]:
                key = self.normalize_key(raw)
                if not key:
                    continue
                aliases[str(raw)] = key
                result[key] = self._public_items(key)
                entry = index.get(key) or {}
                stale = time.time() - float(entry.get("fetched_at") or 0) > TTL_SECONDS
                failed_recently = time.time() - float(entry.get("failed_at") or 0) < 3600
                if self.enabled() and (stale or not result[key]) and not failed_recently and key not in self._queue:
                    self._queue.append(key)
            self._ensure_worker()
            pending = list(self._queue)
        return {"ok": True, "enabled": self.enabled(), "items": result, "aliases": aliases, "pending": pending}

    def credits(self) -> dict[str, Any]:
        with self._lock:
            rows = []
            for key in sorted(self._load_index()["keys"]):
                for item in self._public_items(key):
                    rows.append({k: item[k] for k in ("title", "creator", "license", "license_version", "license_url", "landing_url")})
        return {"ok": True, "enabled": self.enabled(), "credits": rows}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"ok": True, "enabled": self.enabled(), "pending": list(self._queue), "last_error": self._last_error}

    def stop(self) -> None:
        self._stop.set()

    # ---- worker --------------------------------------------------------
    def _ensure_worker(self) -> None:
        if self._queue and self.enabled() and not (self._worker and self._worker.is_alive()):
            self._stop.clear()
            self._worker = threading.Thread(target=self._run, name="luna-online-images", daemon=True)
            self._worker.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                if not self._queue or not self.enabled():
                    return
                key = self._queue[0]
            try:
                self._fetch_key(key)
                self._last_error = ""
            except Exception as exc:  # mạng lỗi: giữ ảnh cũ, thử lại sau 1 giờ
                self._last_error = type(exc).__name__
                with self._lock:
                    entry = self._load_index()["keys"].setdefault(key, {})
                    entry["failed_at"] = time.time()
                    self._save_index()
            finally:
                with self._lock:
                    if self._queue and self._queue[0] == key:
                        self._queue.pop(0)

    def _http(self, url: str, *, limit: int, retries: int = 2) -> bytes:
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = resp.read(limit + 1)
                if len(data) > limit:
                    raise ValueError("response too large")
                return data
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt < retries and not self._stop.is_set():
                    self._stop.wait(8 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("unreachable")

    def _fetch_key(self, key: str) -> None:
        query, count, width = self._spec(key)
        params = {"q": query, "license_type": "commercial", "mature": "false", "source": "wikimedia",
                  "aspect_ratio": "wide", "extension": "jpg", "page_size": "20"}
        payload = json.loads(self._http(API_URL + "?" + urllib.parse.urlencode(params), limit=2 * 1024 * 1024).decode("utf-8"))
        items: list[dict[str, Any]] = []
        folder = self.root / re.sub(r"[^a-z0-9_-]", "_", key)
        folder.mkdir(parents=True, exist_ok=True)
        for result in payload.get("results") or []:
            if len(items) >= count or self._stop.is_set():
                break
            match = _WIKIMEDIA.match(str(result.get("url") or ""))
            if not match or int(result.get("width") or 0) < width:
                continue
            a, ab, name = match.groups()
            thumb = f"https://upload.wikimedia.org/wikipedia/commons/thumb/{a}/{ab}/{name}/{width}px-{name}"
            try:
                data = self._http(thumb, limit=MAX_IMAGE_BYTES)
            except Exception:
                continue
            finally:
                self._stop.wait(DOWNLOAD_GAP_SECONDS)
            if not data.startswith(b"\xff\xd8\xff"):
                continue  # chỉ nhận JPEG thật
            file_name = hashlib.sha1(thumb.encode("utf-8")).hexdigest()[:20] + ".jpg"
            (folder / file_name).write_bytes(data)
            items.append({
                "file": f"{folder.name}/{file_name}",
                "title": str(result.get("title") or "")[:160],
                "creator": str(result.get("creator") or "")[:120],
                "license": str(result.get("license") or ""),
                "license_version": str(result.get("license_version") or ""),
                "license_url": str(result.get("license_url") or ""),
                "landing_url": str(result.get("foreign_landing_url") or ""),
            })
        with self._lock:
            index = self._load_index()["keys"]
            old = index.setdefault(key, {})
            if not items:
                old["failed_at"] = time.time()  # giữ ảnh cũ (nếu có), thử lại sau
                self._save_index()
                return
            keep = {i["file"] for i in items}
            for previous in old.get("items") or []:
                if previous.get("file") not in keep:
                    try:
                        (self.root / previous["file"]).unlink(missing_ok=True)
                    except OSError:
                        pass
            index[key] = {"fetched_at": time.time(), "query": query, "items": items}
            self._save_index()
