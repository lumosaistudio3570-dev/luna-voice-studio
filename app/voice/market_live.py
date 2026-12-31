"""Kho giọng Online — cập nhật thời gian thực.

- Quét nền luồng model text-to-speech mới đăng/mới sửa trên Hugging Face (mỗi 6 giờ khi app mở,
  hoặc ngay khi người dùng bấm "Quét ngay"). Nhãn "Mới" dựa vào ngày tạo thật trên Hugging Face.
- Phát hiện bản cập nhật cho giọng Piper đã cài từ Hugging Face: so mã (oid) của file model/config
  ở revision đã cài với revision mới nhất. Chỉ báo khi file thật sự thay đổi.
- Cập nhật tại chỗ: kiểm tra URL mới trước, rồi tải lại và bắt buộc qua kiểm tra WAV thật như lúc cài.
Không chạy script nào từ Internet.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

FEED_INTERVAL = 6 * 3600
NEW_WINDOW_DAYS = 14
UPDATED_WINDOW_DAYS = 7
UPDATABLE_KINDS = {"online_url_file", "hf_repo_file"}
MAX_UPDATE_CHECKS = 60


def _age_days(iso: str) -> float | None:
    try:
        when = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - when).total_seconds() / 86400
    except (TypeError, ValueError):
        return None


def badge_for(row: dict[str, Any]) -> str:
    created = _age_days(str(row.get("created_at") or ""))
    modified = _age_days(str(row.get("last_modified") or ""))
    if created is not None and created <= NEW_WINDOW_DAYS:
        return "new"
    if modified is not None and modified <= UPDATED_WINDOW_DAYS:
        return "updated"
    return ""


class LiveVoiceMarket:
    def __init__(self, market) -> None:
        self.m = market
        self.path = market.root / "live_state.json"
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._busy = ""
        self.state: dict[str, Any] = self._load()

    # ---------------- state ----------------
    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("updates", {}); data.setdefault("oids", {}); data.setdefault("feed_ids", [])
                return data
        except (OSError, ValueError):
            pass
        return {"updates": {}, "oids": {}, "feed_ids": []}

    def _save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".json.part")
            tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    # ---------------- background loop ----------------
    def ensure_running(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="luna-voice-market-live", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set(); self._wake.set()

    def check_now(self) -> dict[str, Any]:
        self.ensure_running()
        self._wake.set()
        return self.feed()

    def _loop(self) -> None:
        while not self._stop.is_set():
            due = self.m._now() - int(self.state.get("feed_scanned_at") or 0) >= FEED_INTERVAL
            if due or self._wake.is_set():
                self._wake.clear()
                for name, job in (("feed", self.scan_feed), ("updates", self.check_updates)):
                    self._busy = name
                    try:
                        job()
                        self.state.pop(f"{name}_error", None)
                    except Exception as exc:  # mạng lỗi/giới hạn: giữ dữ liệu cũ, thử lại lần sau
                        self.state[f"{name}_error"] = str(exc)[:240]
                    self._busy = ""
                    self._save()
            self._wake.wait(timeout=300)

    # ---------------- feed: model mới / mới sửa ----------------
    def scan_feed(self) -> None:
        params = {"pipeline_tag": "text-to-speech", "sort": "lastModified", "direction": "-1", "limit": "80", "full": "true"}
        obj, _headers = self.m._json_get("https://huggingface.co/api/models?" + urllib.parse.urlencode(params), source="Hugging Face", timeout=35)
        ids: list[str] = []
        for model in obj if isinstance(obj, list) else []:
            candidate = self.m._hf_candidate(model) if isinstance(model, dict) else None
            if candidate and self.m._supported_hint(candidate):
                ids.append(self.m._cache_candidate(candidate)["candidate_id"])
        with self._lock:
            self.state["feed_ids"] = ids[:60]
            self.state["feed_scanned_at"] = self.m._now()
        try:
            self.m._save_index()
        except Exception:
            pass

    # ---------------- updates for installed voices ----------------
    def _piper_catalog(self):
        manager = self.m._luna_manager()
        piper = getattr(manager, "piper", None)
        return getattr(piper, "catalog", None)

    def _installed_updatable(self) -> list[dict[str, Any]]:
        catalog = self._piper_catalog()
        if catalog is None:
            return []
        rows = []
        for entry in list(getattr(catalog, "entries", []) or []):
            if str(entry.get("sourceKind") or "") not in UPDATABLE_KINDS:
                continue
            if not (entry.get("installed") or entry.get("verifiedReady")):
                continue
            if str(entry.get("sourceMarket") or "huggingface") not in {"huggingface", ""}:
                continue
            if not entry.get("sourceRepo") or not entry.get("sourceFile") or not entry.get("sourceConfigFile"):
                continue
            rows.append(entry)
        return rows[:MAX_UPDATE_CHECKS]

    def _paths_info(self, repo: str, revision: str, paths: list[str]) -> dict[str, dict[str, Any]]:
        url = f"https://huggingface.co/api/models/{urllib.parse.quote(repo, safe='/')}/paths-info/{urllib.parse.quote(revision, safe='')}"
        req = urllib.request.Request(url, data=json.dumps({"paths": paths, "expand": False}).encode("utf-8"), method="POST",
                                     headers={"User-Agent": self.m.USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.loads(response.read(2 * 1024 * 1024).decode("utf-8"))
        out = {}
        for row in data if isinstance(data, list) else []:
            if isinstance(row, dict) and row.get("path"):
                lfs = row.get("lfs") if isinstance(row.get("lfs"), dict) else {}
                out[str(row["path"])] = {"oid": str(lfs.get("oid") or row.get("oid") or ""), "size": int(lfs.get("size") or row.get("size") or 0)}
        return out

    def check_updates(self) -> None:
        latest_sha: dict[str, str] = {}
        found: dict[str, dict[str, Any]] = {}
        for entry in self._installed_updatable():
            if self._stop.is_set():
                break
            repo = str(entry["sourceRepo"]); voice_id = str(entry.get("id") or "")
            files = [str(entry["sourceFile"]), str(entry["sourceConfigFile"])]
            if repo not in latest_sha:
                meta, _ = self.m._json_get(f"https://huggingface.co/api/models/{urllib.parse.quote(repo, safe='/')}?expand[]=sha", source="Hugging Face", timeout=30)
                latest_sha[repo] = str((meta or {}).get("sha") or "")
                time.sleep(0.4)
            new_rev = latest_sha[repo]
            if not new_rev:
                continue
            installed_rev = str(entry.get("sourceRevision") or "main")
            if installed_rev == new_rev:
                continue
            new_info = self._paths_info(repo, new_rev, files)
            if installed_rev == "main" or len(installed_rev) < 7:
                # Revision cũ không cố định: lần đầu ghi nhận mốc, các lần sau so với mốc này.
                baseline = self.state["oids"].get(voice_id)
                if not baseline:
                    self.state["oids"][voice_id] = {p: v["oid"] for p, v in new_info.items()}
                    continue
                old = baseline
            else:
                old = {p: v["oid"] for p, v in self._paths_info(repo, installed_rev, files).items()}
            changed = [p for p in files if new_info.get(p, {}).get("oid") and new_info[p]["oid"] != old.get(p)]
            if changed:
                found[voice_id] = {
                    "voice_id": voice_id, "name": str(entry.get("displayName") or entry.get("label") or voice_id),
                    "repo": repo, "from_revision": installed_rev, "to_revision": new_rev,
                    "changed_files": changed, "download_bytes": int(new_info.get(files[0], {}).get("size") or 0),
                    "oids": {p: v["oid"] for p, v in new_info.items()}, "found_at": self.m._now(),
                }
            time.sleep(0.4)
        with self._lock:
            self.state["updates"] = found
            self.state["updates_checked_at"] = self.m._now()

    def apply_update(self, voice_id: str) -> dict[str, Any]:
        from .online_market import VoiceMarketError
        with self._lock:
            update = dict((self.state.get("updates") or {}).get(str(voice_id or "")) or {})
        if not update:
            raise VoiceMarketError("Giọng này không có bản cập nhật đang chờ. Hãy bấm Quét ngay.")
        catalog = self._piper_catalog()
        entry = catalog.get(voice_id) if catalog is not None else None
        if not entry:
            raise VoiceMarketError("Không tìm thấy giọng trong Thư viện.")
        repo_q = urllib.parse.quote(update["repo"], safe="/")
        rev_q = urllib.parse.quote(update["to_revision"], safe="")
        model_url = f"https://huggingface.co/{repo_q}/resolve/{rev_q}/{urllib.parse.quote(str(entry['sourceFile']), safe='/')}?download=true"
        config_url = f"https://huggingface.co/{repo_q}/resolve/{rev_q}/{urllib.parse.quote(str(entry['sourceConfigFile']), safe='/')}?download=true"
        # Kiểm tra nguồn mới TRƯỚC khi gỡ file cũ để không làm hỏng giọng đang dùng tốt.
        model_size = self.m._preflight_public(model_url)
        self.m._preflight_public(config_url)
        if model_size <= 102400 or model_size > 4 * 1024 ** 3:
            raise VoiceMarketError("Bản cập nhật có kích thước model không hợp lệ; LUNA giữ nguyên bản cũ.")
        self.m.service.delete_voice("luna_voice", voice_id)
        with self.m._lock:
            for item in catalog.entries:
                if item.get("id") == voice_id:
                    item["sourceRevision"] = update["to_revision"]
                    if str(item.get("sourceKind") or "") == "online_url_file":
                        item["modelUrl"], item["configUrl"] = model_url, config_url
                        item["onlineProvisional"] = True
                    item["downloadBytes"] = model_size
                    item["verifiedReady"] = False
                    item["installed"] = False
            catalog._save()
        job = self.m.service.install_voice("luna_voice", voice_id)
        job_id = str(job.get("job_id") or "")
        with self._lock:
            self.state["updates"].pop(voice_id, None)
            self.state["oids"][voice_id] = update.get("oids") or {}
        self._save()
        if job_id:
            with self.m._lock:
                self.m._jobs[job_id] = {"variant_id": "", "voice_id": voice_id, "engine": "Piper ONNX", "install_mode": "update", "started_at": self.m._now()}
        return {**job, "voice_id": voice_id, "market_verified": False, "stage": "UPDATING",
                "message": "Đang tải bản mới và kiểm tra WAV thật."}

    # ---------------- snapshot for UI ----------------
    def feed(self) -> dict[str, Any]:
        self.ensure_running()
        with self._lock:
            state = json.loads(json.dumps(self.state))
        with self.m._lock:
            rows = [dict(self.m._candidates[c]) for c in state.get("feed_ids", []) if c in self.m._candidates]
        for row in rows:
            row["badge"] = badge_for(row)
        fresh = [r for r in rows if r["badge"]]
        scanned = int(state.get("feed_scanned_at") or 0)
        return {
            "scanning": self._busy or "",
            "feed_scanned_at": scanned,
            "next_scan_at": scanned + FEED_INTERVAL if scanned else 0,
            "updates_checked_at": int(state.get("updates_checked_at") or 0),
            "fresh": fresh[:24],
            "fresh_count": len(fresh),
            "new_count": sum(1 for r in fresh if r["badge"] == "new"),
            "updates": list((state.get("updates") or {}).values()),
            "errors": {k: v for k, v in state.items() if k.endswith("_error")},
        }
