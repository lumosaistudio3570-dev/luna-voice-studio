from __future__ import annotations
import json, os, shutil, subprocess, uuid
from pathlib import Path

from .catalog import entries, MODEL_REPO, MODEL_REVISION, SDK_PIN, SDK_FALLBACK_URL
from ...core.paths import MODELS, CACHE, RUNTIMES
from ...core.private_python import ensure_private_python312
from ...core.process_manager import JsonLineWorker, performance_worker_env
from ...core.runtime_discovery import find_zerotts_runtime, test_import

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class ZeroTTSProvider:
    id = "zerotts"

    def __init__(self, settings, registry):
        self.settings=settings; self.registry=registry; self.worker=None; self.runtime=""
        self.model_cache = MODELS/"zerotts"/"hf_cache"
        self.marker_root = MODELS/"zerotts"/"markers"
        self.audio_cache = CACHE/"zerotts"
        for p in (self.model_cache, self.marker_root, self.audio_cache): p.mkdir(parents=True, exist_ok=True)
        self._entries = entries()

    def _runtime_ok(self, exe):
        try:
            cp=subprocess.run(
                [str(exe), "-c", "import zerotts;v=str(getattr(zerotts,'__version__',''));assert v=='0.1.1',v;from tokenizers import Tokenizer;assert hasattr(Tokenizer,'get_vocab');print('LUNA_ZEROTTS_011')"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                timeout=20, creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0, shell=False,
            )
            return cp.returncode==0 and "LUNA_ZEROTTS_011" in (cp.stdout or "")
        except Exception:
            return False

    def _marker(self, voice_key):
        return self.marker_root/(str(voice_key)+".ready.json")

    def _marker_ok(self, voice_key):
        p=self._marker(voice_key)
        if not p.is_file(): return False
        try:
            o=json.loads(p.read_text(encoding="utf-8"))
            return bool(o.get("verifiedWav")) and o.get("revision")==MODEL_REVISION and o.get("sdk")==SDK_PIN
        except Exception: return False

    def list_voices(self):
        out=[]
        for e in self._entries:
            row=dict(e); row["installed"]=self._marker_ok(row.get("voice_key")); out.append(row)
        return out

    def get(self, voice_id):
        return next((dict(x) for x in self.list_voices() if x.get("id")==voice_id), None)

    def discover(self):
        if self.runtime and Path(self.runtime).is_file():
            if self._runtime_ok(Path(self.runtime)): return {"ready":True,"python":self.runtime}
        r=find_zerotts_runtime(self.settings.get("zerotts_runtime", ""))
        if r.get("ready"):
            self.runtime=r["python"]; self.settings.set("zerotts_runtime", self.runtime)
        return r

    def ensure_runtime(self, progress=None):
        r=self.discover()
        if r.get("ready"): return Path(r["python"])
        py=ensure_private_python312("zerotts", progress)
        ok=self._runtime_ok(py)
        if not ok:
            if progress: progress(1, 3, "Cài ZeroTTS ONNX (chỉ lần đầu)")
            logs=[]
            for spec in (SDK_PIN, SDK_FALLBACK_URL):
                cp=subprocess.run(
                    [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "--upgrade", spec, "tokenizers>=0.20,<1"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", timeout=2400,
                    creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0, shell=False,
                )
                logs.append((cp.stdout or "")[-3000:])
                if cp.returncode==0 and self._runtime_ok(py):
                    break
            if not self._runtime_ok(py):
                raise RuntimeError("Không cài được ZeroTTS runtime 0.1.1: "+"\n".join(logs)[-5000:])
        self.runtime=str(py); self.settings.set("zerotts_runtime", self.runtime)
        if progress: progress(3,3,"ZeroTTS runtime READY")
        return py

    def _get_worker(self):
        if not self.runtime:
            r=self.discover()
            if not r.get("ready"): raise RuntimeError("ZeroTTS runtime chưa có trên máy.")
        if not self.worker:
            self.worker=self.registry.add(JsonLineWorker(
                self.runtime, Path(__file__).with_name("worker.py"), "ZeroTTS Vietnamese",
                performance_worker_env(self.settings.get("performance_mode", "auto"))
            ))
        return self.worker

    def _payload(self, voice_key, **extra):
        return {
            "repo_id": MODEL_REPO,
            "revision": MODEL_REVISION,
            "model_cache": str(self.model_cache),
            "audio_cache": str(self.audio_cache),
            "voice_key": str(voice_key),
            **extra,
        }

    def install_voice(self, voice_id, progress=None):
        e=self.get(voice_id)
        if not e: raise RuntimeError("Không tìm thấy preset ZeroTTS.")
        self.ensure_runtime(progress)
        key=e["voice_key"]
        target=CACHE/"zerotts_verify"/("verify-"+uuid.uuid4().hex+".wav")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if progress: progress(1,3,"Tải model ZeroTTS dùng chung (~911 MB nếu là lần đầu)")
            # warm_only resolves/pins the upstream snapshot and validates the selected voice.
            self._get_worker().call(self._payload(key, warm_only=True, local_files_only=False), timeout=7200)
            if progress: progress(2,3,"Tạo WAV kiểm tra thật bằng preset đã chọn")
            self._get_worker().call(self._payload(
                key,
                items=[{"text":"Giữa một buổi chiều yên tĩnh, LUNA đang kiểm tra chất lượng giọng kể tiếng Việt.","out":str(target)}],
                local_files_only=True,
            ), timeout=1800)
            if not target.is_file() or target.stat().st_size<=256:
                raise RuntimeError("ZeroTTS không tạo được WAV kiểm tra hợp lệ.")
            self._marker(key).write_text(json.dumps({
                "format":1,"provider":"zerotts","voice":key,"verifiedWav":True,
                "revision":MODEL_REVISION,"sdk":SDK_PIN,"sampleRate":48000,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            if progress: progress(3,3,"Giọng ZeroTTS đã sẵn sàng")
        except Exception:
            try:self._marker(key).unlink(missing_ok=True)
            except Exception:pass
            raise
        finally:
            try:target.unlink(missing_ok=True)
            except Exception:pass
        return self.get(voice_id) or e

    def warm_voice(self, voice_id, **kwargs):
        e=self.get(voice_id)
        if not e or not e.get("installed"): raise RuntimeError("Giọng ZeroTTS chưa được tải/kiểm tra.")
        return self._get_worker().call(self._payload(e["voice_key"], warm_only=True, local_files_only=True), timeout=900)

    def synthesize(self, items, voice_id, batch_size=1, **kwargs):
        e=self.get(voice_id)
        if not e or not e.get("installed"): raise RuntimeError("Giọng ZeroTTS chưa được tải. Hãy bấm TẢI GIỌNG trước.")
        return self._get_worker().call(self._payload(
            e["voice_key"], items=items, local_files_only=True, quality_check=bool(kwargs.get("quality_check"))
        ), timeout=float(kwargs.get("timeout_seconds") or 7200))

    def delete_voice(self, voice_id):
        e=self.get(voice_id)
        if not e: raise RuntimeError("Không tìm thấy giọng ZeroTTS.")
        marker=self._marker(e["voice_key"]); removed=0
        if marker.is_file():
            try:removed=marker.stat().st_size
            except Exception:pass
            marker.unlink(missing_ok=True)
        # The ~900 MB acoustic pack is intentionally kept because all 8 presets share it.
        # Removing one activation must never break another downloaded ZeroTTS voice.
        return {"removedBytes":removed,"sharedModelKept":True,"sharedVoices":8}

    def shutdown(self):
        if self.worker:
            self.worker.stop(); self.worker=None
