from __future__ import annotations
import wave, shutil, subprocess, os
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

def concat_wavs(parts, out_path):
    parts=[Path(p) for p in parts if Path(p).exists()]
    if not parts: raise RuntimeError('Không có audio để ghép.')
    out_path=Path(out_path); out_path.parent.mkdir(parents=True,exist_ok=True)
    if len(parts)==1:
        shutil.copy2(parts[0],out_path); return out_path
    with wave.open(str(parts[0]),'rb') as first:
        params=first.getparams(); frames=[first.readframes(first.getnframes())]
    for p in parts[1:]:
        with wave.open(str(p),'rb') as rf:
            if (rf.getnchannels(),rf.getsampwidth(),rf.getframerate()) != (params.nchannels,params.sampwidth,params.framerate):
                raise RuntimeError('Các đoạn WAV không cùng định dạng; hãy dùng WAV 48 kHz hoặc cài FFmpeg.')
            frames.append(rf.readframes(rf.getnframes()))
    with wave.open(str(out_path),'wb') as wf:
        wf.setparams(params)
        for fr in frames: wf.writeframes(fr)
    return out_path

def ffmpeg_path():
    import shutil as _s
    return _s.which('ffmpeg')

def convert_audio(src, dst, fmt):
    fmt=fmt.lower(); src=Path(src); dst=Path(dst)
    if fmt=='wav':
        if src.resolve()!=dst.resolve(): shutil.copy2(src,dst)
        return dst
    ff=ffmpeg_path()
    if not ff: raise RuntimeError('Muốn xuất MP3/FLAC cần FFmpeg. WAV vẫn dùng bình thường.')
    args=[ff,'-y','-hide_banner','-loglevel','error','-i',str(src)]
    if fmt=='mp3': args += ['-b:a','192k']
    args += [str(dst)]
    cp=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=CREATE_NO_WINDOW)
    if cp.returncode!=0: raise RuntimeError(cp.stderr[-1200:])
    return dst
