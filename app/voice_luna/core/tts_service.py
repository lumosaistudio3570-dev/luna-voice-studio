from __future__ import annotations
import time, shutil, os, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from .paths import OUTPUT, CACHE
from .audio_utils import concat_wavs, convert_audio
from ..modules.multivoice.text_splitter import split_text
from ..modules.adaptive_turbo.device_profiler import profile

def apply_speed(src:Path,dst:Path,speed:float):
    """Giữ pitch tốt hơn bằng FFmpeg atempo. 0.5x–2.0x nằm trong một filter."""
    speed=max(.5,min(2.0,float(speed or 1.0)))
    if abs(speed-1.0)<0.001:
        shutil.copy2(src,dst);return
    from .audio_utils import ffmpeg_exe
    import subprocess
    exe=ffmpeg_exe()
    cp=subprocess.run(
        [str(exe),'-y','-hide_banner','-loglevel','error','-i',str(src),
         '-filter:a',f'atempo={speed:.4f}',str(dst)],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        creationflags=(0x08000000 if os.name=='nt' else 0)
    )
    if cp.returncode!=0:raise RuntimeError('Không điều chỉnh được tốc độ giọng: '+cp.stderr.decode('utf-8','replace')[-1200:])

class TTSService:
    def __init__(self,providers,settings): self.providers=providers; self.settings=settings
    def _units(self,payload):
        segs=payload.get('segments') or []
        strict=bool(payload.get('strictVoiceMap'))
        units=[]
        if segs:
            for index,seg in enumerate(segs,1):
                voice=str(seg.get('voice') or '').strip()
                text=str(seg.get('text') or '').strip()
                language=str(seg.get('language') or '').strip()
                if not text:continue
                if not voice:raise RuntimeError(f'Đoạn {index} chưa được gán giọng.')
                if strict:
                    self.providers.assert_voice_ready(voice,language)
                provider=self.providers.provider_for(voice)
                mx=360 if provider.id=='vieneu' else 280
                for part in split_text(text,max_chars=mx):
                    # Keep the exact voice ID attached to every chunk.
                    units.append((voice,part))
        else:
            voice=str(payload.get('voice') or '').strip()
            text=str(payload.get('text') or '').strip()
            if not text:raise RuntimeError('Chưa có văn bản để tạo giọng.')
            if not voice:raise RuntimeError('Chưa chọn giọng đọc.')
            if strict:self.providers.assert_voice_ready(voice,str(payload.get('language') or ''))
            provider=self.providers.provider_for(voice)
            mx=360 if provider.id=='vieneu' else 280
            units=[(voice,part) for part in split_text(text,max_chars=mx)]
        if not units:raise RuntimeError('Không có nội dung hợp lệ để tạo giọng.')
        return units

    def _parallel_lanes(self,requested,perf,unique_voices):
        cores=max(1,int(perf.get('cores') or os.cpu_count() or 4))
        free=int(perf.get('ram_free_mb') or 0)
        mode=str(perf.get('mode') or 'auto')
        if requested=='max':
            lanes=max(1,min(unique_voices,8 if perf.get('gpu',{}).get('nvidia') else max(2,cores//2)))
        elif requested=='auto':
            if mode=='eco': lanes=1
            elif free and free<2500: lanes=1
            elif perf.get('gpu',{}).get('nvidia'): lanes=min(unique_voices,4)
            else: lanes=min(unique_voices,max(1,min(4,cores//4 or 1)))
        else:
            try: lanes=max(1,int(requested))
            except Exception: lanes=1
            lanes=min(lanes,unique_voices)
        # A lane is a voice queue, not a duplicate copy of one model.
        return max(1,lanes)

    def generate_job(self,job,payload):
        started=time.perf_counter()
        units=self._units(payload)
        style=payload.get('style') or 'tu_nhien'
        quality=payload.get('quality') or 'natural'
        fmt=(payload.get('format') or 'wav').lower()
        speed=max(.5,min(2.0,float(payload.get('speed') or 1.0)))
        perf_mode=self.settings.get('performance_mode','auto')
        perf=profile(perf_mode)
        batch=max(1,int(perf['batch_size']))
        requested_workers=str(self.settings.get('parallel_workers','auto') or 'auto').lower()
        stamp=time.strftime('%Y%m%d_%H%M%S')
        work=CACHE/'jobs'/job.id;work.mkdir(parents=True,exist_ok=True)
        total=len(units)
        parts=[work/f'seg_{idx:05d}.wav' for idx in range(total)]

        groups={};order=[]
        for idx,(voice,text) in enumerate(units):
            if voice not in groups:groups[voice]=[];order.append(voice)
            groups[voice].append((idx,text))

        lanes=self._parallel_lanes(requested_workers,perf,len(order))
        stat_lock=threading.Lock()
        counters={'hits':0,'made':0,'completed':0,'inference':0.0}
        job.stats={
            'segments':total,'completed':0,'cache_hits':0,'generated':0,
            'batch_size':batch,'device':perf,'perf_mode':perf_mode,
            'inference_seconds':0.0,'merge_seconds':0.0,'total_seconds':0.0,
            'unique_voices':len(order),'scheduler':'parallel-voice-queues',
            'parallel_workers':lanes,'parallel_requested':requested_workers
        }

        def render_voice(voice_no,voice):
            provider=self.providers.provider_for(voice)
            entries=groups[voice]
            # One voice/model is reused for its whole queue. We do not create a model per segment.
            if provider.id=='vieneu':chunk_size=max(1,batch)
            elif provider.id=='piper':chunk_size=max(4,min(32,batch))
            else:chunk_size=max(2,min(16,batch))
            local_hits=local_made=local_done=0;local_inference=0.0
            for st in range(0,len(entries),chunk_size):
                if job.cancel_event.is_set(): return
                job.pause_event.wait()
                if job.cancel_event.is_set(): return
                chunk=entries[st:st+chunk_size]
                items=[{'text':text,'out':str(parts[idx])} for idx,text in chunk]
                with stat_lock:
                    before=counters['completed']
                    job.message=f'⚡ {lanes} luồng · Voice {voice_no}/{len(order)} · {before}/{total} đoạn'
                    job.progress=min(92,int(3+87*(before/max(1,total))))
                t0=time.perf_counter()
                if provider.id=='vieneu':
                    r=provider.synthesize(items,voice,style=style,quality=quality,batch_size=chunk_size)
                else:
                    r=provider.synthesize(items,voice,batch_size=chunk_size)
                dt=time.perf_counter()-t0
                local_hits+=int(r.get('hits') or 0);local_made+=int(r.get('made') or 0)
                local_done+=len(chunk);local_inference+=dt
                with stat_lock:
                    counters['hits']+=int(r.get('hits') or 0)
                    counters['made']+=int(r.get('made') or 0)
                    counters['completed']+=len(chunk)
                    counters['inference']+=dt
                    job.stats.update({
                        'completed':counters['completed'],'cache_hits':counters['hits'],
                        'generated':counters['made'],'inference_seconds':round(counters['inference'],3)
                    })
                    job.updated=time.time()
            return {'voice':voice,'hits':local_hits,'made':local_made,'completed':local_done,'seconds':local_inference}

        # Different voice queues may run concurrently. Provider worker locks still protect providers
        # that cannot safely accept concurrent IPC, so speed is gained without corrupting models.
        if lanes<=1 or len(order)<=1:
            for n,v in enumerate(order,1):
                render_voice(n,v)
        else:
            with ThreadPoolExecutor(max_workers=lanes,thread_name_prefix='LUNA-VoiceLane') as pool:
                futures=[pool.submit(render_voice,n,v) for n,v in enumerate(order,1)]
                for f in as_completed(futures):
                    if job.cancel_event.is_set(): break
                    f.result()

        if job.cancel_event.is_set():return
        missing=[str(p) for p in parts if not p.exists() or p.stat().st_size<256]
        if missing:raise RuntimeError(f'Thiếu {len(missing)} đoạn âm thanh sau khi render. LUNA dừng ghép để tránh mất lời thoại.')

        job.message='Ghép đúng thứ tự kịch bản';job.progress=94
        outdir=Path(self.settings.get('output_dir') or OUTPUT);outdir.mkdir(parents=True,exist_ok=True)
        target=outdir/f'LUNA_Voice_{stamp}_{job.id}.{fmt}'
        merge_started=time.perf_counter()
        if len(parts)==1 and fmt=='wav':shutil.copy2(parts[0],target)
        else:
            wav=work/'merged.wav';concat_wavs(parts,wav)
            if fmt=='wav':shutil.copy2(wav,target)
            else:convert_audio(wav,target,fmt)
        if abs(speed-1.0)>=0.001:
            speed_tmp=work/f'speed_{speed:.2f}.{fmt}';apply_speed(target,speed_tmp,speed);shutil.copy2(speed_tmp,target)
        merge_seconds=time.perf_counter()-merge_started;total_seconds=time.perf_counter()-started
        job.output=str(target)
        job.stats.update({
            'completed':total,'cache_hits':counters['hits'],'generated':counters['made'],
            'inference_seconds':round(counters['inference'],3),'merge_seconds':round(merge_seconds,3),
            'total_seconds':round(total_seconds,3),
            'fast_path':bool(len(parts)==1 and fmt=='wav' and abs(speed-1.0)<0.001),'speed':speed
        })
        job.progress=100;job.message='Hoàn tất';job.updated=time.time()
    def preview_job(self,job,payload):
        voice=str(payload.get('voice') or '').strip()
        if not voice: raise RuntimeError('Chưa chọn giọng.')
        text=str(payload.get('text') or 'Xin chào, đây là LUNA Voice Studio.').strip()[:360]; provider=self.providers.provider_for(voice); p=CACHE/'previews'/(self._safe(voice)+'.wav'); p.parent.mkdir(parents=True,exist_ok=True)
        job.stats={'segments':1,'completed':0,'cache_hits':0,'generated':0,'batch_size':1,'device':profile(self.settings.get('performance_mode','auto')),'perf_mode':self.settings.get('performance_mode','auto')}
        item={'text':text,'out':str(p)}
        if provider.id=='vieneu': r=provider.synthesize([item],voice,style=payload.get('style') or 'tu_nhien',quality=payload.get('quality') or 'natural',batch_size=1)
        else: r=provider.synthesize([item],voice,batch_size=1)
        job.stats.update({'completed':1,'cache_hits':int(r.get('hits') or 0),'generated':int(r.get('made') or 0)}); job.output=str(p); job.progress=100; job.message='Preview sẵn sàng'
    def preview_cached(self,voice):
        p=CACHE/'previews'/(self._safe(voice)+'.wav'); return str(p) if p.exists() and p.stat().st_size>256 else ''
    def _safe(self,s):
        import hashlib
        return hashlib.sha256(str(s).encode('utf-8')).hexdigest()[:24]
