from __future__ import annotations
import json,os,platform,subprocess,time,shutil,urllib.request,urllib.parse,zipfile,sys,socket
from pathlib import Path
from .catalog import entries,JP_CHARACTERS
from ...core.private_python import ensure_private_python312
from ...core.paths import DATA,CACHE,MODELS

CREATE_NO_WINDOW=0x08000000 if os.name=="nt" else 0
API_RELEASE="https://api.github.com/repos/VOICEVOX/voicevox_engine/releases/latest"

class VoiceVoxProvider:
    id="voicevox"

    def __init__(self,settings,registry):
        self.settings=settings;self.registry=registry
        self.root=DATA/"runtimes"/"voicevox"
        self.engine_dir=self.root/"engine"
        self.download_dir=self.root/"downloads"
        self.marker=self.root/"voicevox_v23.ready.json"
        self.mapping_file=self.root/"speakers_v23.json"
        self.meta_file=self.root/"download_meta.json"
        self.proc=None;self.port=None
        self.root.mkdir(parents=True,exist_ok=True)
        self.download_dir.mkdir(parents=True,exist_ok=True)

    def _mapping(self):
        try:return json.loads(self.mapping_file.read_text(encoding="utf-8")) if self.mapping_file.exists() else {}
        except Exception:return {}

    def _meta(self):
        try:return json.loads(self.meta_file.read_text(encoding="utf-8")) if self.meta_file.exists() else {}
        except Exception:return {}

    def _exe(self):
        names=("run.exe","voicevox_engine.exe","engine.exe") if os.name=="nt" else ("run",)
        for name in names:
            arr=[p for p in self.engine_dir.rglob(name) if p.is_file()] if self.engine_dir.exists() else []
            if arr:return arr[0]
        return None

    def _installed(self):
        if not self.marker.exists() or not self._exe():return False
        # Engine sẵn sàng khi có ít nhất một nhân vật đã kiểm định; từng thẻ giọng tự biết mình có dùng được không.
        mp=self._mapping()
        return any(mp.get(official,{}).get("style_id") is not None for _,official,*_ in JP_CHARACTERS)

    def list_voices(self):
        meta=self._meta()
        installed=self._installed()
        rows=entries(
            installed=installed,
            mapping=self._mapping(),
            download_bytes=meta.get("downloadBytes",0),
            download_label=meta.get("downloadLabel") or "Gói VOICEVOX CPU dùng chung"
        )
        for row in rows:
            row["modelTotalBytes"]=meta.get("downloadBytes") or None
            row["modelRemainingBytes"]=0 if installed else None
        return rows

    def get(self,voice_id):
        return next((x for x in self.list_voices() if x["id"]==voice_id),None)

    def discover(self):
        return {"ready":self._installed(),"engine":str(self._exe() or ""),"port":self.port}

    def _github_json(self,url):
        req=urllib.request.Request(url,headers={
            "User-Agent":"LUNA-Voice-Studio/2.3.0",
            "Accept":"application/vnd.github+json"
        })
        with urllib.request.urlopen(req,timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))

    @staticmethod
    def _asset_words():
        if sys.platform=="darwin":
            return ("macos","arm64" if platform.machine().lower() in ("arm64","aarch64") else "x64")
        return ("windows","cpu")

    def _select_assets(self):
        release=self._github_json(API_RELEASE)
        assets=release.get("assets") or []
        # Official engine releases expose multiple OS/device builds.
        cands=[]
        for a in assets:
            n=str(a.get("name") or "");low=n.lower()
            if any(x not in low for x in self._asset_words()) or "vvpp" in low:continue
            if any(x in low for x in (".7z",".zip")):
                cands.append(a)
        if not cands:
            raise RuntimeError("Không tìm thấy gói VOICEVOX Engine CPU cho máy này trong release chính thức.")

        # Prefer a multipart 7z group; otherwise direct zip/7z.
        def base_name(name):
            return name.rsplit(".",1)[0] if name.rsplit(".",1)[-1].isdigit() else name
        groups={}
        for a in cands:
            groups.setdefault(base_name(a["name"]),[]).append(a)
        group=max(groups.values(),key=lambda g:sum(int(x.get("size") or 0) for x in g))
        group=sorted(group,key=lambda a:a["name"])
        total=sum(int(a.get("size") or 0) for a in group)
        self.meta_file.write_text(json.dumps({
            "tag":release.get("tag_name"),
            "downloadBytes":total,
            "downloadLabel":self._fmt(total) if total else "Gói VOICEVOX CPU dùng chung",
            "assets":[a["name"] for a in group]
        },ensure_ascii=False,indent=2),encoding="utf-8")
        return group

    def _fmt(self,n):
        n=float(n)
        for u in ("B","KB","MB","GB"):
            if n<1024:return f"{n:.0f} {u}" if u!="GB" else f"{n:.1f} {u}"
            n/=1024
        return f"{n:.1f} TB"

    def _download(self,url,dest,progress=None,index=1,total=1):
        if dest.exists() and dest.stat().st_size>1024*1024:return
        req=urllib.request.Request(url,headers={"User-Agent":"LUNA-Voice-Studio/2.3.0"})
        with urllib.request.urlopen(req,timeout=120) as r:
            length=int(r.headers.get("Content-Length") or 0);done=0
            part=dest.with_suffix(dest.suffix+".part")
            with open(part,"wb") as f:
                while True:
                    chunk=r.read(1024*1024)
                    if not chunk:break
                    f.write(chunk);done+=len(chunk)
                    if progress:
                        pct=int(done/max(1,length)*100) if length else 0
                        progress(index,total,f"VOICEVOX {index}/{total} · {pct}%")
            if part.stat().st_size<1024*1024:raise RuntimeError("File VOICEVOX tải về không đầy đủ.")
            part.replace(dest)

    def _ensure_py7zr(self):
        # Use a Story Studio-owned private runtime. This works on a clean Windows
        # client even when the main app is a frozen EXE and Python is not installed.
        py=ensure_private_python312("voicevox_tools")
        test=subprocess.run([str(py),"-c","import py7zr"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0)
        if test.returncode!=0:
            cp=subprocess.run([str(py),"-m","pip","install","--disable-pip-version-check","--no-warn-script-location","py7zr"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0,timeout=1200)
            if cp.returncode!=0:raise RuntimeError("Không cài được bộ giải nén VOICEVOX: "+cp.stdout[-3500:])
        return py

    def _extract(self,files):
        if self.engine_dir.exists():shutil.rmtree(self.engine_dir,ignore_errors=True)
        self.engine_dir.mkdir(parents=True,exist_ok=True)
        if len(files)==1 and files[0].suffix.lower()==".zip":
            with zipfile.ZipFile(files[0]) as z:z.extractall(self.engine_dir)
            return
        # Split 7z volumes are concatenated into one valid 7z stream.
        archive=self.download_dir/"voicevox_cpu_combined.7z"
        with open(archive,"wb") as out:
            for f in files:
                with open(f,"rb") as src:shutil.copyfileobj(src,out,1024*1024)
        py=self._ensure_py7zr()
        script="import py7zr,sys;z=py7zr.SevenZipFile(sys.argv[1],'r');z.extractall(sys.argv[2]);z.close()"
        cp=subprocess.run([str(py),"-c",script,str(archive),str(self.engine_dir)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0,timeout=1800)
        if cp.returncode!=0:raise RuntimeError("Không giải nén được VOICEVOX Engine: "+cp.stdout[-4000:])
        if os.name!="nt" and self._exe():
            self._exe().chmod(0o755)

    def _free_port(self):
        s=socket.socket();s.bind(("127.0.0.1",0));p=s.getsockname()[1];s.close();return p

    def _request(self,path,method="GET",data=None,timeout=120):
        if not self.port:raise RuntimeError("VOICEVOX Engine chưa chạy.")
        url=f"http://127.0.0.1:{self.port}{path}"
        headers={}
        body=None
        if data is not None:
            body=data if isinstance(data,(bytes,bytearray)) else json.dumps(data,ensure_ascii=False).encode("utf-8")
            headers["Content-Type"]="application/json"
        req=urllib.request.Request(url,data=body,method=method,headers=headers)
        with urllib.request.urlopen(req,timeout=timeout) as r:
            raw=r.read()
            ct=r.headers.get("Content-Type") or ""
            return json.loads(raw.decode("utf-8")) if "json" in ct else raw

    def _start(self):
        if self.proc and self.proc.poll() is None:return
        exe=self._exe()
        if not exe:raise RuntimeError("VOICEVOX Engine chưa được cài.")
        self.port=self._free_port()
        self.proc=subprocess.Popen(
            [str(exe),"--host","127.0.0.1","--port",str(self.port)],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW if os.name=="nt" else 0,
            cwd=str(exe.parent)
        )
        deadline=time.time()+60
        while time.time()<deadline:
            if self.proc.poll() is not None:raise RuntimeError("VOICEVOX Engine vừa khởi động đã dừng.")
            try:
                self._request("/version",timeout=2);return
            except Exception:time.sleep(.35)
        self.shutdown()
        raise RuntimeError("VOICEVOX Engine không READY sau 60 giây.")

    def _resolve_mapping(self):
        self._start()
        speakers=self._request("/speakers")
        mapping={}
        byname={str(x.get("name")):x for x in speakers}
        missing=[]
        for _,official,*_ in JP_CHARACTERS:
            sp=byname.get(official)
            if not sp:
                missing.append(official);continue
            styles=[x for x in (sp.get("styles") or []) if str(x.get("type") or "talk") in ("talk","")]
            if not styles:styles=sp.get("styles") or []
            # Prefer normal/common style names, otherwise first talking style.
            preferred=None
            for st in styles:
                if str(st.get("name") or "") in ("ノーマル","ふつう","Normal"):
                    preferred=st;break
            st=preferred or (styles[0] if styles else None)
            if not st:
                missing.append(official);continue
            mapping[official]={
                "style_id":int(st["id"]),
                "style_name":str(st.get("name") or ""),
                "speaker_uuid":str(sp.get("speaker_uuid") or "")
            }
        # Bản engine mới có thể bỏ/đổi tên vài nhân vật: bỏ qua nhân vật thiếu, không làm hỏng các giọng còn lại.
        if not mapping:
            raise RuntimeError("VOICEVOX Engine không có nhân vật nào trong danh mục LUNA: "+", ".join(missing[:5]))
        self.mapping_file.write_text(json.dumps(mapping,ensure_ascii=False,indent=2),encoding="utf-8")
        return mapping

    def _synth(self,text,style_id,out):
        q="/audio_query?"+urllib.parse.urlencode({"text":text,"speaker":int(style_id)})
        query=self._request(q,method="POST",data=b"")
        s="/synthesis?"+urllib.parse.urlencode({"speaker":int(style_id)})
        wav=self._request(s,method="POST",data=query,timeout=180)
        out=Path(out);out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(wav)
        if out.stat().st_size<1200:raise RuntimeError("VOICEVOX trả về WAV không hợp lệ.")

    def install_voice(self,voice_id,progress=None):
        wanted=next((official for key,official,*_ in JP_CHARACTERS if f"@voicevox|{key}"==voice_id),None)
        if not wanted:raise RuntimeError("Không tìm thấy giọng Nhật này trong danh mục.")
        if self._installed() and self._mapping().get(wanted,{}).get("style_id") is not None:return self.get(voice_id)
        assets=self._select_assets()
        files=[]
        for i,a in enumerate(assets,1):
            dest=self.download_dir/a["name"]
            self._download(a["browser_download_url"],dest,progress,i,len(assets))
            files.append(dest)
        if not self._exe():
            if progress:progress(1,3,"Giải nén VOICEVOX Engine CPU")
            self._extract(files)
        if not self._exe():raise RuntimeError("Đã tải VOICEVOX nhưng không tìm thấy run.exe/engine.exe.")

        if progress:progress(2,3,"Đọc danh sách giọng Nhật từ engine chính thức")
        mapping=self._resolve_mapping()
        if wanted not in mapping:
            raise RuntimeError("Bản VOICEVOX hiện tại không còn nhân vật này. Hãy chọn một giọng Nhật khác.")

        # Kiểm định bằng WAV thật cho từng nhân vật; nhân vật lỗi chỉ bị loại riêng nó.
        verify=CACHE/"voicevox"/"verify_v23";verify.mkdir(parents=True,exist_ok=True)
        passed=[];names=[official for _,official,*_ in JP_CHARACTERS if official in mapping]
        for idx,official in enumerate(names,1):
            if progress:progress(idx,len(names),f"Kiểm tra giọng Nhật {idx}/{len(names)} · {official}")
            fp=verify/f"{idx:02d}.wav"
            try:fp.unlink(missing_ok=True)
            except Exception:pass
            try:
                self._synth("こんにちは、LUNAです。",mapping[official]["style_id"],fp)
                passed.append(official)
            except Exception:
                if official==wanted:raise
                mapping.pop(official,None)
        self.mapping_file.write_text(json.dumps(mapping,ensure_ascii=False,indent=2),encoding="utf-8")
        self.marker.write_text(json.dumps({
            "format":2,"engine":"VOICEVOX",
            "verifiedCount":len(passed),"verified":passed,
            "installed":time.time()
        },ensure_ascii=False,indent=2),encoding="utf-8")
        if progress:progress(len(names),len(names),f"Hoàn tất · {len(passed)} giọng Nhật READY")
        return self.get(voice_id)

    def warm_voice(self,voice_id,**kwargs):
        if not self._installed():raise RuntimeError("Gói VOICEVOX Nhật chưa được cài.")
        self._start();return {"warm":True,"engine":"VOICEVOX CPU","port":self.port}

    def synthesize(self,items,voice_id,batch_size=1,**kwargs):
        e=self.get(voice_id)
        if not e or not e.get("installed"):raise RuntimeError("Giọng Nhật này chưa được cài.")
        self._start();made=hits=0
        sid=e["styleId"]
        for item in items:
            text=str(item.get("text") or "").strip();out=Path(item["out"])
            key=f"{sid}\0{text}"
            import hashlib
            cache=CACHE/"voicevox"/(hashlib.sha256(key.encode("utf-8")).hexdigest()+".wav")
            cache.parent.mkdir(parents=True,exist_ok=True)
            if kwargs.get("quality_check"):
                self._synth(text,sid,out);made+=1;continue
            if cache.exists() and cache.stat().st_size>1200:
                shutil.copy2(cache,out);hits+=1;continue
            self._synth(text,sid,cache);out.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(cache,out);made+=1
        return {"made":made,"hits":hits}

    def delete_voice(self,voice_id):
        self.shutdown();removed=0
        for d in (self.engine_dir,self.download_dir,self.root/"extractor"):
            if d.exists():
                for f in d.rglob("*"):
                    if f.is_file():
                        try:removed+=f.stat().st_size
                        except Exception:pass
                shutil.rmtree(d,ignore_errors=True)
        for f in (self.marker,self.mapping_file,self.meta_file):
            try:f.unlink(missing_ok=True)
            except Exception:pass
        return {"removedBytes":removed,"sharedVoices":25,"pack":"ja"}

    def shutdown(self):
        p=self.proc;self.proc=None;self.port=None
        if not p:return
        try:
            if p.poll() is None:p.terminate();p.wait(4)
        except Exception:pass
        if p.poll() is None:
            try:p.kill()
            except Exception:pass
