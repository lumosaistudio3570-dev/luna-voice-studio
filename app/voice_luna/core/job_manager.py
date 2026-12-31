from __future__ import annotations
import threading, uuid, time

class Job:
    def __init__(self,kind):
        self.id=uuid.uuid4().hex[:12]; self.kind=kind; self.status='queued'; self.progress=0; self.message='Đang chờ'; self.output=''; self.error=''; self.created=time.time(); self.started=0.0; self.updated=self.created
        self.pause_event=threading.Event(); self.pause_event.set(); self.cancel_event=threading.Event(); self.stats={}
    def as_dict(self):
        now=time.time(); elapsed=max(0,(self.updated if self.status in ('done','failed','canceled') else now)-(self.started or self.created))
        done=self.status in ('done','failed','canceled')
        st=self.stats or {}; total=max(0,int(st.get('segments') or 0)); completed=max(0,int(st.get('completed') or 0)); rate=(completed/elapsed) if elapsed>0 and completed else float(st.get('throughput') or 0)
        eta=int(max(0,(total-completed)/rate)) if rate>0 and total>completed else 0
        dev=st.get('device') or {}; gpu=(dev.get('gpu') or {}) if isinstance(dev,dict) else {}
        return {'id':self.id,'kind':self.kind,'status':self.message or self.status,'state':self.status,'progress':int(self.progress),'output':self.output,'error':self.error,'done':done,'elapsedMs':int(elapsed*1000),'cacheHits':int(st.get('cache_hits') or 0),'made':int(st.get('generated') or 0),'batch':int(st.get('batch_size') or 0),'throughput':rate,'etaSeconds':eta,'perfMode':st.get('perf_mode') or 'auto','device':('NVIDIA CUDA' if gpu.get('nvidia') else 'CPU'),'gpuUtil':int(gpu.get('utilization') or 0),'vramFreeMB':int(gpu.get('vram_free_mb') or 0),'stats':st}

class JobManager:
    def __init__(self): self.jobs={}; self.lock=threading.RLock()
    def create(self,kind,fn):
        job=Job(kind)
        with self.lock: self.jobs[job.id]=job
        def runner():
            job.status='running'; job.message='Đang xử lý'; job.started=time.time(); job.updated=job.started
            try:
                fn(job)
                if job.cancel_event.is_set(): job.status='canceled'; job.message='Đã hủy'
                elif job.status not in ('failed','canceled'): job.status='done'; job.message='Hoàn tất'; job.progress=100
            except Exception as e:
                job.status='failed'; job.error=str(e); job.message=str(e)
            finally: job.updated=time.time()
        threading.Thread(target=runner,daemon=True,name=f'luna-{kind}-{job.id}').start(); return job
    def get(self,jid):
        with self.lock: return self.jobs.get(jid)
    def control(self,jid,action):
        job=self.get(jid)
        if not job: raise KeyError(jid)
        if action=='pause': job.pause_event.clear(); job.status='paused'; job.message='Đã tạm dừng'
        elif action=='resume': job.pause_event.set(); job.status='running'; job.message='Đang tiếp tục'
        elif action=='cancel': job.cancel_event.set(); job.pause_event.set(); job.status='canceling'; job.message='Đang hủy an toàn'
        job.updated=time.time(); return job
    def cancel_all(self):
        with self.lock: jobs=list(self.jobs.values())
        for j in jobs:
            if j.status in ('queued','running','paused','canceling'):
                j.cancel_event.set(); j.pause_event.set(); j.status='canceling'; j.message='Đang đóng LUNA'
