from __future__ import annotations
import json,os,subprocess,sys,time,hashlib,shutil,urllib.request,urllib.error,threading,queue,uuid,re
from ...core.process_manager import performance_worker_env
from ...core.private_python import ensure_private_python312, runtime_python

_RUNTIME_INSTALL_LOCK = threading.RLock()
from app.voice.quality_gate import inspect_wav, sample_for
from pathlib import Path
from .catalog import entries,pack_voice_keys,pack_meta
from ...core.paths import DATA,CACHE,MODELS

CREATE_NO_WINDOW=0x08000000 if os.name=="nt" else 0
VI_TORCH_PIN="torch==2.8.0"
VI_VIG2P_PIN="vig2p==0.1.2"

class _JsonWorker:
    """One serialized worker with a real read deadline and drained stderr."""
    def __init__(self,exe,script,env_extra=None):
        self.exe=str(exe);self.script=str(script);self.p=None
        self.lock=threading.RLock();self.responses=None;self.env_extra=dict(env_extra or {});self.job_object=None
    @staticmethod
    def _read(pipe, responses):
        try:
            for line in pipe:
                if responses is not None: responses.put(line)
        finally:
            if responses is not None: responses.put(None)
    def start(self):
        with self.lock:
            if self.p and self.p.poll() is None:return
            env=dict(os.environ, **self.env_extra)
            self.responses=queue.Queue()
            self.p=subprocess.Popen([self.exe,"-u",self.script], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace",
                creationflags=CREATE_NO_WINDOW,env=env,bufsize=1)
            if self.job_object:self.job_object.assign(self.p)
            threading.Thread(target=self._read,args=(self.p.stdout,self.responses),daemon=True).start()
            threading.Thread(target=self._read,args=(self.p.stderr,None),daemon=True).start()
            try:
                if not self.call({"cmd":"ping"},timeout=30).get("ok"):raise RuntimeError("Không khởi động được Kokoro.")
            except Exception:
                self.stop();raise
    def call(self,q,timeout=1800):
        with self.lock:
            if not self.p or self.p.poll() is not None:self.start()
            deadline=time.monotonic()+timeout
            try:
                self.p.stdin.write(json.dumps(q,ensure_ascii=False)+"\n");self.p.stdin.flush()
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise queue.Empty
                    line=self.responses.get(timeout=remaining)
                    if line is None:raise RuntimeError("Kokoro worker đã dừng.")
                    try:return json.loads(line)
                    except ValueError:continue
            except queue.Empty:
                self.stop();raise TimeoutError("Kokoro xử lý quá thời gian; hãy thử lại.")
            except Exception:
                self.stop();raise
    def stop(self):
        with self.lock:
            p=self.p;self.p=None
            if not p:return
            try:
                if p.poll() is None:p.terminate();p.wait(4)
            except Exception:pass
            if p.poll() is None:
                try:p.kill();p.wait(3)
                except Exception:pass
            for pipe in (p.stdin,p.stdout,p.stderr):
                try:pipe.close()
                except Exception:pass

class KokoroProvider:
    # Keep provider id for project compatibility.
    id="kokoro"
    def __init__(self,settings,registry):
        self.settings=settings;self.registry=registry;self.worker=None;self._worker_lock=threading.RLock();self._vi_runtime_checked=False
        self.runtime_root=DATA/"runtimes"/"kokoro_onnx"
        self.model_root=MODELS/"kokoro_onnx"
        self.marker_root=self.model_root/"markers"
        for p in (self.runtime_root,self.model_root,self.marker_root):p.mkdir(parents=True,exist_ok=True)
        self._entries=entries()

    def _run(self,args,timeout=2400):
        return subprocess.run(
            args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding="utf-8",errors="replace",
            creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0,
            timeout=timeout
        )

    def _python_ok(self,exe):
        """Asian Voice runtime is intentionally pinned to Python 3.12."""
        try:
            cp=self._run([str(exe),"-c","import sys;assert sys.version_info[:2]==(3,12);print('PY312')"],20)
            return cp.returncode==0 and "PY312" in cp.stdout
        except Exception:return False

    def _private_python(self):
        return runtime_python(self.runtime_root / "python312")

    def _legacy_python(self):
        return self.runtime_root / "venv312" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def _runtime_ready(self,py):
        if not py.is_file() or not self._python_ok(py):return False
        try:
            cp=self._run([str(py),"-c",
                "from kokoro_onnx import Kokoro;from misaki import zh;"
                "import onnxruntime,soundfile;"
                "g=zh.ZHG2P(version='1.1');p,_=g('你好');assert p;"
                "print('LUNA_ASIAN_READY')"],120)
            return cp.returncode==0 and "LUNA_ASIAN_READY" in cp.stdout
        except Exception:return False

    def ensure_runtime(self,progress=None):
        # A Python 3.12 executable is not necessarily a venv-capable seed.
        # Never install into Piper, PATH Python, or a user/system interpreter.
        with _RUNTIME_INSTALL_LOCK:
            py=self._private_python()
            if self._runtime_ready(py):return py
            if os.environ.get("LUNA_OFFLINE_RELEASE")=="1":
                raise RuntimeError("Offline Kokoro runtime missing or incompatible; repair installer required.")
            legacy=self._legacy_python()
            if self._runtime_ready(legacy):return legacy
            if progress:progress(1,6,"Chuẩn bị Python 3.12 riêng cho Kokoro (không dùng venv của Piper)")
            # Existing shared installer supports a dedicated full runtime or a
            # dedicated embeddable runtime with pip. Neither needs -m venv.
            py=ensure_private_python312("kokoro_onnx",progress)
            if py.resolve()!=self._private_python().resolve():
                raise RuntimeError("Kokoro runtime không nằm trong thư mục riêng.")
            if not self._runtime_ready(py):
                if progress:progress(4,6,"Cài thư viện Kokoro ONNX vào runtime riêng")
                # Chỉ cần G2P tiếng Trung. Gói [ja] kéo pyopenjtalk (không có wheel Windows/Python 3.12 nên
                # build lỗi) và [en] kéo torch ~250 MB không dùng tới → cài đúng phần cần, nhẹ và chắc chắn.
                # --no-warn-script-location: không cho pip dò từng thư mục trong PATH. Máy cài Node.js bằng Scoop có thư mục
                # nối trong PATH; khi LUNA được mở từ bộ cài, Windows chặn đọc nó và pip báo lỗi WinError 448.
                base=[str(py),"-m","pip","install","--disable-pip-version-check","--no-warn-script-location",
                    "--retries","4","--timeout","60","--upgrade","--prefer-binary","--only-binary",":all:"]
                cp=self._run(base+["kokoro-onnx==0.4.9","misaki[zh]==0.9.4","soundfile"],3600)
                if cp.returncode!=0:
                    # Một vài gói thuần Python chỉ có sdist: cho phép build riêng các gói đó.
                    cp=self._run([x for x in base if x not in ("--only-binary",":all:")]+["kokoro-onnx==0.4.9","misaki[zh]==0.9.4","soundfile"],3600)
                if cp.returncode!=0:
                    raise RuntimeError("Không cài được Kokoro ONNX vào Python riêng: "+(cp.stdout or "")[-6000:])
            if not self._runtime_ready(py):
                cp=self._run([str(py),"-c","import sys;print(sys.version);"
                    "import kokoro_onnx,misaki,onnxruntime,soundfile;"
                    "from misaki import zh;g=zh.ZHG2P(version='1.1');print(g('你好')[0])"],180)
                raise RuntimeError("Kokoro runtime chưa READY: "+(cp.stdout or "")[-5000:])
            if progress:progress(6,6,"Kokoro runtime READY · Python 3.12 riêng")
            return py

    def _vi_runtime_ready(self,py):
        if not py.exists() or not self._python_ok(py):return False
        try:
            cp=self._run([
                str(py),"-c",
                "import torch,onnxruntime,soundfile;"
                "from vig2p import phonemize_text;"
                "p=phonemize_text('Xin chào Việt Nam.');assert p;"
                "print('LUNA_KOKORO_VI_READY')"
            ],120)
            return cp.returncode==0 and "LUNA_KOKORO_VI_READY" in cp.stdout
        except Exception:return False

    def ensure_vi_runtime(self,progress=None):
        # Reuse LUNA's private Python 3.12 Kokoro runtime. We add only the two
        # dependencies needed by the Vietnamese ONNX frontend: vig2p for G2P
        # and torch only to safely deserialize the small official .pt voicepack.
        py=self.ensure_runtime(progress)
        if self._vi_runtime_ready(py):return py
        if os.environ.get("LUNA_OFFLINE_RELEASE")=="1":raise RuntimeError("Offline Kokoro Vietnamese runtime missing")
        if progress:progress(1,3,"Cài bộ đọc tiếng Việt Kokoro")
        cp=self._run([
            str(py),"-m","pip","install","--disable-pip-version-check","--no-warn-script-location","--upgrade",
            VI_VIG2P_PIN,VI_TORCH_PIN
        ],3600)
        if cp.returncode!=0:
            raise RuntimeError("Không cài được runtime Kokoro Vietnamese:\n"+(cp.stdout or "")[-6000:])
        if progress:progress(2,3,"Kiểm tra G2P tiếng Việt")
        if not self._vi_runtime_ready(py):
            raise RuntimeError("Kokoro Vietnamese runtime chưa READY sau khi cài vig2p/torch.")
        if progress:progress(3,3,"Kokoro Vietnamese ONNX runtime READY")
        return py

    def _pack_dir(self,pack):return self.model_root/str(pack or "zh").lower()
    def _marker(self,pack):
        pack=str(pack or "zh").lower()
        if pack=="zh":return self.marker_root/"zh.v23.ready.json"
        if pack=="vi":return self.marker_root/"vi.shared.v28.ready.json"
        return self.marker_root/f"{pack}.v15.ready.json"

    def _vi_marker(self,voice_key):
        safe="".join(c for c in str(voice_key or "") if c.isalnum() or c in "-_")
        return self.marker_root/f"vi.{safe}.v28.ready.json"

    def _pack_paths(self,pack):
        m=pack_meta(pack);d=self._pack_dir(pack)
        config_name=str(m.get("configFile") or "").strip()
        if str(pack or "").lower()=="vi":
            return {
                "model":d/m["modelFile"],
                "voices":d/"voicepacks",
                "config":d/config_name if config_name else None,
            }
        return {
            "model":d/m["modelFile"],
            "voices":d/m["voicesFile"],
            "config":d/config_name if config_name else None,
        }

    def _entry_paths(self,e):
        p=self._pack_paths(e.get("pack"))
        if str(e.get("pack") or "").lower()=="vi":
            p=dict(p);voice_dir=Path(p["voices"]);key=str(e.get("voice_key") or "")
            p["voice_pt"]=voice_dir/(key+".pt")
            p["voices"]=voice_dir/(key+".npy")
        return p

    @staticmethod
    def _size_ok(path,expected,min_bytes):
        if path is None or not Path(path).exists():return False
        size=Path(path).stat().st_size
        if expected:return size>=min_bytes and abs(size-int(expected))<=4096
        return size>=int(min_bytes)

    def _vi_shared_complete(self):
        p=self._pack_paths("vi")
        return self._size_ok(p["model"],0,100_000_000) and self._size_ok(p["config"],0,500)

    def _vi_voice_complete(self,e):
        if str(e.get("pack") or "").lower()!="vi":return False
        p=self._entry_paths(e);marker=self._vi_marker(e.get("voice_key"))
        if not self._vi_shared_complete():return False
        if not self._size_ok(p["voices"],0,100_000):return False
        if not marker.exists():return False
        try:
            o=json.loads(marker.read_text(encoding="utf-8"))
            return (
                int(o.get("format") or 0)>=8 and
                o.get("engine")=="kokoro-vietnamese-onnx-v28" and
                str(o.get("voice") or "")==str(e.get("voice_key") or "") and
                bool(o.get("verifiedWav"))
            )
        except Exception:return False

    def _entry_complete(self,e):
        if str(e.get("pack") or "").lower()=="vi":return self._vi_voice_complete(e)
        return self._pack_complete(e.get("pack"))

    def _pack_complete(self,pack):
        if str(pack or "").lower()=="vi":return self._vi_shared_complete()
        m=pack_meta(pack);paths=self._pack_paths(pack);marker=self._marker(pack)
        if not marker.exists():return False
        if not self._size_ok(paths["model"],m.get("modelExpectedBytes"),20_000_000):return False
        if not self._size_ok(paths["voices"],m.get("voicesExpectedBytes"),5_000_000):return False
        if m.get("configFile") and not self._size_ok(paths["config"],m.get("configExpectedBytes"),500):return False
        try:
            o=json.loads(marker.read_text(encoding="utf-8"))
            fmt=int(o.get("format") or 0);engine=o.get("engine");opack=str(o.get("pack") or pack)
            if str(pack)=="zh" and fmt>=5 and engine=="kokoro-onnx-py312-v23":return True
            return fmt>=6 and engine==m.get("markerEngine") and opack==str(pack)
        except Exception:return False

    def refresh_entry(self,e,shared=None):
        e=dict(e);pack=e.get("pack")
        if pack=="vi":
            e["installed"]=self._entry_complete(e)
            e["packInstalled"]=self._vi_shared_complete()
            paths=self._entry_paths(e)
            e["sourceFilesFingerprint"]=self._asset_signature(paths)
        else:
            shared=shared if shared is not None else self._shared_metadata(pack)
            e.update(shared)
        return e

    def _shared_metadata(self,pack):
        installed=self._pack_complete(pack)
        row={"installed":installed,"packInstalled":installed}
        if pack in ("zh", "en"):
            m=pack_meta(pack);paths=self._pack_paths(pack)
            expected={"model":m["modelExpectedBytes"],"voices":m["voicesExpectedBytes"],"config":m["configExpectedBytes"]}
            signature=self._asset_signature(paths)
            row.update(modelTotalBytes=sum(expected.values()),
                       modelRemainingBytes=sum(n for k,n in expected.items() if signature[k] is None or signature[k][1]!=n),
                       resolvedModelPath=str(paths["model"]),sourceFilesFingerprint=signature)
        return row

    def list_voices(self):
        shared={p:self._shared_metadata(p) for p in ("zh","en")}
        return [self.refresh_entry(e,shared.get(e.get("pack"))) for e in self._entries]

    def get(self,voice_id):
        return next((x for x in self._entries if x["id"]==voice_id),None)

    def discover(self):
        return {
            "ready":self._python_ok(self._private_python()) or (os.environ.get("LUNA_OFFLINE_RELEASE")!="1" and self._python_ok(self._legacy_python())),
            "runtime":str(self.runtime_root),
            "installedPacks":[p.stem for p in self.marker_root.glob("*.ready.json")]
        }

    def _download(self,url,dest,label,progress=None,step=1,total_steps=3,expected=0,min_bytes=1024*1024):
        dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists():
            if expected and dest.stat().st_size==expected:return
            if not expected and dest.stat().st_size>=int(min_bytes):return
        part=dest.with_suffix(dest.suffix+".part")
        for attempt in range(3):
            try:
                offset=part.stat().st_size if part.exists() else 0
                if expected and offset>=expected:
                    part.unlink(missing_ok=True);offset=0
                headers={"User-Agent":"LUNA-Voice-Studio/2.2.0"}
                if offset:headers["Range"]=f"bytes={offset}-"
                req=urllib.request.Request(url,headers=headers)
                with urllib.request.urlopen(req,timeout=120) as r:
                    if offset and getattr(r,"status",200)!=206:
                        offset=0
                        try:part.unlink()
                        except Exception:pass
                    range_header=str(r.headers.get("Content-Range") or "")
                    match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",range_header)
                    if getattr(r,"status",200)==206 and (not match or int(match[1])!=offset or int(match[2])!=int(match[3])-1 or (expected and int(match[3])!=expected)):
                        part.unlink(missing_ok=True)
                        raise RuntimeError("Máy chủ trả sai vị trí tiếp tục tải.")
                    mode="ab" if offset else "wb"
                    length=int(r.headers.get("Content-Length") or 0)
                    total=offset+length if length else (int(match[3]) if match else expected)
                    done=offset
                    with open(part,mode) as f:
                        while True:
                            chunk=r.read(1024*1024)
                            if not chunk:break
                            f.write(chunk);done+=len(chunk)
                            pct=int(done/max(1,total)*100) if total else 0
                            if progress:progress(step,total_steps,f"{label} · {pct}%")
                if length and done!=offset+length:
                    raise RuntimeError(f"{label} tải chưa đầy đủ.")
                if total and done!=total:
                    raise RuntimeError(f"{label} tải chưa đầy đủ.")
                if expected and part.stat().st_size!=expected:
                    raise RuntimeError(f"Dung lượng {label} không đúng ({part.stat().st_size} bytes).")
                if part.stat().st_size<int(min_bytes):
                    raise RuntimeError(f"{label} tải về quá nhỏ ({part.stat().st_size} bytes).")
                part.replace(dest);return
            except urllib.error.HTTPError as exc:
                if exc.code == 416 and part.exists():
                    part.unlink()
                elif exc.code in (401,403,404,410):
                    raise RuntimeError(f"{label}: nguồn tải không khả dụng (HTTP {exc.code}).") from exc
                if attempt>=2:raise
                time.sleep(1.5*(attempt+1))
            except Exception:
                if attempt>=2:raise
                time.sleep(1.5*(attempt+1))

    def _download_pack(self,pack,py=None,progress=None):
        """Download one known-good portable pack with resume + exact byte checks."""
        m=pack_meta(pack);paths=self._pack_paths(pack)
        tasks=[
            ("model",m.get("modelUrl"),paths["model"],"Model Kokoro",m.get("modelExpectedBytes") or 0),
            ("voices",m.get("voicesUrl"),paths["voices"],"Dữ liệu giọng",m.get("voicesExpectedBytes") or 0),
        ]
        if m.get("configUrl") and paths.get("config") is not None:
            tasks.append(("config",m.get("configUrl"),paths["config"],"Cấu hình",m.get("configExpectedBytes") or 0))
        total=len(tasks)
        for idx,(_,url,dest,label,expected) in enumerate(tasks,1):
            if not url:raise RuntimeError(f"Gói {pack} thiếu URL {label}.")
            self._download(url,dest,label,progress,idx,total,expected,min_bytes=500 if dest==paths.get("config") else 1024*1024)
        return paths

    def _convert_vi_voicepack(self,py,source_pt,dest_npy):
        dest_npy.parent.mkdir(parents=True,exist_ok=True)
        if dest_npy.exists() and dest_npy.stat().st_size>=100_000:return
        code=(
            "import sys,torch,numpy as np;"
            "v=torch.load(sys.argv[1],map_location='cpu',weights_only=True);"
            "v=v.detach().cpu().numpy() if hasattr(v,'detach') else np.asarray(v);"
            "v=np.asarray(v,dtype=np.float32);"
            "assert v.ndim==3 and tuple(v.shape[1:])==(1,256),v.shape;"
            "np.save(sys.argv[2],v,allow_pickle=False);"
            "print(v.shape)"
        )
        cp=self._run([str(py),"-c",code,str(source_pt),str(dest_npy)],300)
        if cp.returncode!=0 or not dest_npy.exists() or dest_npy.stat().st_size<100_000:
            raise RuntimeError("Không chuyển được voicepack Kokoro Vietnamese sang định dạng local an toàn: "+(cp.stdout or "")[-3000:])

    def _install_vi_voice(self,e,progress=None):
        m=pack_meta("vi");py=self.ensure_vi_runtime(progress);p=self._entry_paths(e)
        shared=self._pack_paths("vi")
        total=3
        self._download(m["modelUrl"],shared["model"],"Kokoro Vietnamese ONNX",progress,1,total,0,100_000_000)
        self._download(m["configUrl"],shared["config"],"Cấu hình tiếng Việt",progress,2,total,0,500)
        url=str(m.get("voiceUrlTemplate") or "").format(voice=e["voice_key"])
        self._download(url,p["voice_pt"],f"Giọng {e['label']}",progress,3,total,0,100_000)
        self._convert_vi_voicepack(py,p["voice_pt"],p["voices"])

        # Quality gate: a downloaded file is never enough. The selected model
        # must create a real Vietnamese WAV on this machine before READY.
        w=_JsonWorker(py,Path(__file__).with_name("worker.py"))
        verify_dir=CACHE/"kokoro_onnx"/"verify_vi_v28"
        verify_dir.mkdir(parents=True,exist_ok=True)
        test=verify_dir/(str(e["voice_key"])+".wav")
        try:test.unlink(missing_ok=True)
        except Exception:pass
        if progress:progress(1,1,f"Kiểm tra WAV thật · {e['label']}")
        q={
            "cmd":"synthesize","pack":"vi",
            "model":str(shared["model"]),"voices":str(p["voices"]),
            "config":str(shared["config"]),"voice_key":e["voice_key"],
            "text":m["verifyText"],"out":str(test),"speed":1.0
        }
        r=w.call(q,timeout=1200);w.stop()
        if not r.get("ok") or not test.exists() or test.stat().st_size<1200:
            raise RuntimeError(
                f"Giọng {e['label']} chưa vượt kiểm tra WAV thật: "+
                str(r.get("error") or "không tạo được audio")
            )
        self._vi_marker(e["voice_key"]).write_text(json.dumps({
            "format":8,"engine":"kokoro-vietnamese-onnx-v28","python":"3.12",
            "pack":"vi","voice":e["voice_key"],"label":e["label"],
            "installed":time.time(),"verifiedWav":True,
            "sampleRate":int(r.get("sample_rate") or 24000),
            "model":str(shared["model"]),"voiceData":str(p["voices"]),
            "sourceVoicepack":str(p["voice_pt"]),"config":str(shared["config"])
        },ensure_ascii=False,indent=2),encoding="utf-8")
        if progress:progress(1,1,f"Hoàn tất · {e['label']} READY")
        return e

    def install_voice(self,voice_id,progress=None):
        e=self.get(voice_id)
        if not e:raise RuntimeError("Không tìm thấy giọng Kokoro trong thư viện.")
        pack=str(e.get("pack") or "zh").lower()
        if pack=="vi":return self._install_vi_voice(e,progress)
        m=pack_meta(pack)
        py=self.ensure_runtime(progress)

        if not self._pack_complete(pack):
            self._download_pack(pack,py,progress)

        paths=self._pack_paths(pack)
        w=self._ensure_worker(py)
        verify_dir=CACHE/"kokoro_onnx"/f"verify_{pack}_v15"
        verify_dir.mkdir(parents=True,exist_ok=True)

        # Validate selected voice only; the adapter applies the per-voice gate.
        # Other voices in the shared pack must pass their own gate.
        keys=[str(e.get("voice_key") or "")]
        passed=[]
        for idx,key in enumerate(keys,1):
            if not key:continue
            if progress:progress(idx,len(keys),f"Kiểm tra giọng {idx}/{len(keys)} · {key}")
            test=verify_dir/f"{key}.wav"
            try:test.unlink(missing_ok=True)
            except Exception:pass
            q={
                "cmd":"synthesize","pack":pack,
                "model":str(paths["model"]),"voices":str(paths["voices"]),
                "config":str(paths["config"]) if paths.get("config") is not None else "",
                "voice_key":key,"text":sample_for(e.get("language")),
                "out":str(test),"speed":1.0
            }
            r=w.call(q,timeout=900)
            if not r.get("ok"):
                raise RuntimeError(f"Giọng {key} chưa vượt kiểm tra WAV thật: "+str(r.get("error") or "không có audio"))
            inspect_wav(test)
            passed.append(key)
            test.unlink(missing_ok=True)

        self._marker(pack).write_text(json.dumps({
            "format":6,
            "engine":m.get("markerEngine"),
            "python":"3.12",
            "pack":pack,
            "installed":time.time(),
            "voices":pack_voice_keys(pack),
            "verified":passed,
            "verifiedCount":len(passed),
            "model":str(paths["model"]),
            "voiceData":str(paths["voices"])
        },ensure_ascii=False,indent=2),encoding="utf-8")
        if progress:progress(1,1,f"Hoàn tất · {m.get('packLabel') or pack} READY")
        return e

    @staticmethod
    def _asset_signature(paths):
        signature={}
        for k in ("model","voices","config"):
            p=paths.get(k)
            try:
                st=Path(p).stat();signature[k]=[str(p),st.st_size,st.st_mtime_ns]
            except (OSError,TypeError):signature[k]=None
        return signature

    def _ensure_worker(self,py=None):
        with self._worker_lock:
            if self.worker and py is not None and Path(self.worker.exe).resolve()!=Path(py).resolve():
                self.worker.stop();self.worker=None
            if self.worker and self.worker.p and self.worker.p.poll() is None:return self.worker
            if self.worker and py is None:
                self.worker.start();return self.worker
            py=py or self.ensure_runtime()
            self.worker=_JsonWorker(py,Path(__file__).with_name("worker.py"),performance_worker_env(self.settings.get("performance_mode","auto")))
            self.registry.add(self.worker)
            self.worker.start()
            return self.worker

    def warm_voice(self,voice_id,**kwargs):
        e=self.get(voice_id)
        if not e:raise RuntimeError("Không tìm thấy giọng Asian ONNX.")
        if not self._entry_complete(e):raise RuntimeError("Giọng chưa được cài.")
        p=self._entry_paths(e)
        if e.get("pack")=="vi" and not self._vi_runtime_checked:
            self.ensure_vi_runtime();self._vi_runtime_checked=True
        r=self._ensure_worker().call({
            "cmd":"load","pack":e["pack"],"model":str(p["model"]),
            "voices":str(p["voices"]),"config":str(p["config"]) if p.get("config") is not None else "",
            "voice_key":e.get("voice_key") or ""
        },timeout=600)
        if not r.get("ok"):raise RuntimeError(r.get("error") or "Không warm được Asian ONNX.")
        return r

    def synthesize(self,items,voice_id,batch_size=1,**kwargs):
        e=self.get(voice_id)
        if not e:raise RuntimeError("Không tìm thấy giọng Kokoro.")
        if not self._entry_complete(e):raise RuntimeError("Giọng chưa được cài.")
        if e.get("pack")=="vi" and not self._vi_runtime_checked:
            self.ensure_vi_runtime();self._vi_runtime_checked=True
        p=self._entry_paths(e);made=hits=0
        speed=max(.82,min(1.18,float(kwargs.get("speed") or 1.0)))
        signature=self._asset_signature(p)
        quality_check=bool(kwargs.get("quality_check"))
        for item in items:
            text=str(item.get("text") or "").strip()
            if not text:raise ValueError("Chưa có văn bản.")
            out=Path(item["out"]);out.parent.mkdir(parents=True,exist_ok=True)
            key=hashlib.sha256(json.dumps(["013",e["id"],text,speed,signature],sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest()
            cache=CACHE/"kokoro_onnx"/e["pack"]/(key+".wav");cache.parent.mkdir(parents=True,exist_ok=True)
            if not quality_check and cache.is_file():
                try:
                    inspect_wav(cache,min_duration=.05,max_duration=None)
                except Exception:
                    cache.unlink(missing_ok=True)
                else:
                    shutil.copy2(cache,out);hits+=1;continue
            tmp=out.with_name(out.stem+"."+uuid.uuid4().hex+".wav")
            try:
                r=self._ensure_worker().call({"cmd":"synthesize","pack":e["pack"],"model":str(p["model"]),"voices":str(p["voices"]),"config":str(p["config"]) if p.get("config") else "","voice_key":e["voice_key"],"text":text,"out":str(tmp),"speed":speed},timeout=float(kwargs.get("timeout_seconds") or 1800))
                if not r.get("ok"):raise RuntimeError(r.get("error") or "Kokoro TTS lỗi.")
                inspect_wav(tmp,min_duration=.05,max_duration=None)
                tmp.replace(out)
                if not quality_check:
                    cache_tmp=cache.with_name(cache.stem+"."+uuid.uuid4().hex+".wav")
                    try:shutil.copy2(out,cache_tmp);cache_tmp.replace(cache)
                    finally:cache_tmp.unlink(missing_ok=True)
                made+=1
            finally:tmp.unlink(missing_ok=True)
        return {"made":made,"hits":hits}

    def delete_voice(self,voice_id):
        e=self.get(voice_id)
        if not e:raise RuntimeError("Không tìm thấy giọng Asian ONNX.")
        pack=e["pack"]
        if self.worker:self.worker.stop();self.worker=None
        if pack=="vi":
            removed=0;p=self._entry_paths(e)
            for vf in (Path(p["voices"]),Path(p["voice_pt"])):
                if vf.exists():
                    try:removed+=vf.stat().st_size
                    except Exception:pass
                    try:vf.unlink()
                    except Exception:pass
            try:self._vi_marker(e.get("voice_key")).unlink(missing_ok=True)
            except Exception:pass
            cache=CACHE/"kokoro_onnx"/"vi"
            if cache.exists():shutil.rmtree(cache,ignore_errors=True)
            # Keep the 326 MB shared acoustic model/config so other installed
            # Vietnamese voices continue working and future voice downloads stay tiny.
            return {"removedBytes":removed,"sharedModelRetained":True,"sharedVoices":len(pack_voice_keys("vi")),"pack":"vi"}
        removed=0;d=self._pack_dir(pack)
        if d.exists():
            for f in d.rglob("*"):
                if f.is_file():
                    try:removed+=f.stat().st_size
                    except Exception:pass
            shutil.rmtree(d,ignore_errors=True)
        try:self._marker(pack).unlink(missing_ok=True)
        except Exception:pass
        cache=CACHE/"kokoro_onnx"/pack
        if cache.exists():shutil.rmtree(cache,ignore_errors=True)
        return {"removedBytes":removed,"sharedVoices":len(pack_voice_keys(pack)),"pack":pack}

    def shutdown(self):
        if self.worker:self.worker.stop();self.worker=None
