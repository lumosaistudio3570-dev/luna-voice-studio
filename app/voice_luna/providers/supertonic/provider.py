from __future__ import annotations
import importlib.metadata, json, os, subprocess, uuid
from pathlib import Path

from .catalog import entries, MODEL_REPO, MODEL_REVISION, SDK_PIN, SAMPLE_RATE
from ...core.paths import MODELS, CACHE
from ...core.private_python import ensure_private_python312
from ...core.process_manager import JsonLineWorker, performance_worker_env
from ...core.runtime_discovery import find_supertonic_runtime

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
SDK_VERSION = "1.3.1"


class SupertonicProvider:
    id = "supertonic"

    def __init__(self, settings, registry):
        self.settings=settings; self.registry=registry; self.worker=None; self.runtime=""
        self.model_cache = MODELS/"supertonic3"
        self.marker_root = self.model_cache/"markers"
        self.audio_cache = CACHE/"supertonic3_audio"
        for p in (self.model_cache, self.marker_root, self.audio_cache): p.mkdir(parents=True, exist_ok=True)
        self._entries = entries()

    def _runtime_ok(self, exe):
        code=(
            "import importlib.metadata as m; import supertonic; "
            "v=m.version('supertonic'); assert v=='1.3.1',v; print('LUNA_SUPERTONIC_131')"
        )
        try:
            cp=subprocess.run(
                [str(exe), "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", timeout=25,
                creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0, shell=False,
            )
            return cp.returncode==0 and "LUNA_SUPERTONIC_131" in (cp.stdout or "")
        except Exception:
            return False

    def _marker(self, voice_key, lang="vi"):
        # Giữ tên marker cũ cho preset tiếng Việt để máy đã cài không phải kiểm định lại.
        prefix="" if str(lang or "vi")=="vi" else str(lang)+"_"
        return self.marker_root/(prefix+str(voice_key)+".ready.json")

    def _marker_ok(self, voice_key, lang="vi"):
        p=self._marker(voice_key, lang)
        if not p.is_file(): return False
        try:
            o=json.loads(p.read_text(encoding="utf-8"))
            return (
                bool(o.get("verifiedWav"))
                and o.get("revision")==MODEL_REVISION
                and o.get("sdk")==SDK_PIN
                and int(o.get("sampleRate") or 0)==SAMPLE_RATE
            )
        except Exception:
            return False

    def list_voices(self):
        out=[]
        for e in self._entries:
            row=dict(e); row["installed"]=self._marker_ok(row.get("voice_key"), row.get("lang","vi")); out.append(row)
        return out

    def get(self, voice_id):
        return next((dict(x) for x in self.list_voices() if x.get("id")==voice_id), None)

    def discover(self):
        if self.runtime and Path(self.runtime).is_file() and self._runtime_ok(Path(self.runtime)):
            return {"ready":True,"python":self.runtime}
        r=find_supertonic_runtime(self.settings.get("supertonic_runtime", ""))
        if r.get("ready"):
            self.runtime=r["python"]; self.settings.set("supertonic_runtime", self.runtime)
        return r

    def ensure_runtime(self, progress=None):
        r=self.discover()
        if r.get("ready"): return Path(r["python"])
        py=ensure_private_python312("supertonic", progress)
        if not self._runtime_ok(py):
            if progress: progress(1,3,"Cài Supertonic 3 ONNX (chỉ lần đầu)")
            cp=subprocess.run(
                [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "--upgrade", SDK_PIN],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace", timeout=2400,
                creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0, shell=False,
            )
            if cp.returncode!=0 or not self._runtime_ok(py):
                raise RuntimeError("Không cài được Supertonic 3 runtime: "+(cp.stdout or "")[-5000:])
        self.runtime=str(py); self.settings.set("supertonic_runtime", self.runtime)
        if progress: progress(3,3,"Supertonic 3 runtime READY")
        return py

    def _get_worker(self):
        if not self.runtime:
            r=self.discover()
            if not r.get("ready"): raise RuntimeError("Supertonic 3 runtime chưa có trên máy.")
        if not self.worker:
            env=performance_worker_env(self.settings.get("performance_mode", "auto"))
            env.update({
                "SUPERTONIC_CACHE_DIR": str(self.model_cache),
                "SUPERTONIC_MODEL_REVISION": MODEL_REVISION,
                "HF_HUB_DISABLE_TELEMETRY": "1",
            })
            self.worker=self.registry.add(JsonLineWorker(
                self.runtime, Path(__file__).with_name("worker.py"), "Supertonic 3", env
            ))
        return self.worker

    def _payload(self, voice_key, lang="vi", **extra):
        return {
            "voice_key": str(voice_key),
            "lang": str(lang or "vi"),
            "model_cache": str(self.model_cache),
            "audio_cache": str(self.audio_cache),
            "revision": MODEL_REVISION,
            **extra,
        }

    def install_voice(self, voice_id, progress=None):
        e=self.get(voice_id)
        if not e: raise RuntimeError("Không tìm thấy preset Supertonic 3.")
        self.ensure_runtime(progress)
        key=e["voice_key"]; lang=e.get("lang","vi")
        target=CACHE/"supertonic_verify"/("verify-"+uuid.uuid4().hex+".wav")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if progress: progress(1,3,"Tải model Supertonic 3 dùng chung (~415 MB nếu là lần đầu)")
            self._get_worker().call(self._payload(key, lang, warm_only=True, allow_download=True), timeout=7200)
            if progress: progress(2,3,"Tạo WAV kiểm tra thật bằng preset đã chọn")
            verify_text="This is LUNA checking a clear, natural and stable English voice." if lang=="en" else "LUNA đang kiểm tra một giọng kể tiếng Việt rõ ràng, tự nhiên và ổn định."
            self._get_worker().call(self._payload(
                key, lang,
                items=[{"text":verify_text,"out":str(target)}],
                allow_download=False,
                speed=1.0,
                total_steps=8,
            ), timeout=1800)
            if not target.is_file() or target.stat().st_size<=256:
                raise RuntimeError("Supertonic 3 không tạo được WAV kiểm tra hợp lệ.")
            import wave
            with wave.open(str(target), "rb") as wf:
                if wf.getframerate()!=SAMPLE_RATE or wf.getnchannels()!=1 or wf.getnframes()<=1000:
                    raise RuntimeError("WAV kiểm tra Supertonic 3 sai định dạng 44.1 kHz mono.")
            self.marker_root.mkdir(parents=True, exist_ok=True)  # SDK dọn thư mục model ở lần tải đầu
            self._marker(key, lang).write_text(json.dumps({
                "format":1,"provider":"supertonic","voice":key,"lang":lang,"verifiedWav":True,
                "revision":MODEL_REVISION,"sdk":SDK_PIN,"sampleRate":SAMPLE_RATE,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            if progress: progress(3,3,"Giọng Supertonic 3 đã sẵn sàng")
        except Exception:
            try:self._marker(key, lang).unlink(missing_ok=True)
            except Exception:pass
            raise
        finally:
            try:target.unlink(missing_ok=True)
            except Exception:pass
        return self.get(voice_id) or e

    def warm_voice(self, voice_id, **kwargs):
        e=self.get(voice_id)
        if not e or not e.get("installed"): raise RuntimeError("Giọng Supertonic 3 chưa được tải/kiểm tra.")
        return self._get_worker().call(self._payload(e["voice_key"], e.get("lang","vi"), warm_only=True, allow_download=False), timeout=900)

    def synthesize(self, items, voice_id, batch_size=1, speed=1.0, total_steps=10, **kwargs):
        e=self.get(voice_id)
        if not e or not e.get("installed"):
            raise RuntimeError("Giọng Supertonic 3 chưa được tải. Hãy bấm TẢI GIỌNG trước.")
        speed=max(0.82,min(1.18,float(speed or 1.0)))
        total_steps=max(5,min(12,int(total_steps or 10)))
        return self._get_worker().call(self._payload(
            e["voice_key"], e.get("lang","vi"), items=items, allow_download=False, speed=speed, total_steps=total_steps, quality_check=bool(kwargs.get("quality_check"))
        ), timeout=float(kwargs.get("timeout_seconds") or 7200))

    def delete_voice(self, voice_id):
        e=self.get(voice_id)
        if not e: raise RuntimeError("Không tìm thấy giọng Supertonic 3.")
        marker=self._marker(e["voice_key"], e.get("lang","vi")); removed=0
        if marker.is_file():
            try: removed=marker.stat().st_size
            except Exception: pass
            marker.unlink(missing_ok=True)
        # Keep the shared ~415 MB model because the other nine preset cards use it.
        return {"removedBytes":removed,"sharedModelKept":True,"sharedVoices":20}

    def shutdown(self):
        if self.worker:
            self.worker.stop(); self.worker=None
