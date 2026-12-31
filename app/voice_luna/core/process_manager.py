from __future__ import annotations
import os,subprocess,threading,json,time,ctypes,queue

CREATE_NO_WINDOW=0x08000000 if os.name=='nt' else 0

def performance_worker_env(mode='auto'):
    """Giữ TTS nhanh nhưng chừa tài nguyên cho Windows/UI trên CPU-only."""
    cores=max(1,os.cpu_count() or 4)
    mode=str(mode or 'auto').lower()
    if mode=='max':
        threads=cores
    elif mode=='eco':
        threads=max(1,cores//2)
    else:
        # AUTO: dùng khoảng 75% logical CPU, tối thiểu chừa 1 thread nếu có thể.
        threads=max(1,min(cores-1 if cores>2 else cores,int(round(cores*.75))))
    warm_pool=1 if mode=='eco' else (4 if mode=='max' and cores>=8 else 3 if mode=='max' else 2)
    return {
        'OMP_NUM_THREADS':str(threads),
        'MKL_NUM_THREADS':str(threads),
        'NUMEXPR_NUM_THREADS':str(threads),
        'OMP_WAIT_POLICY':'PASSIVE',
        'LUNA_CPU_THREADS':str(threads),
        'LUNA_PERFORMANCE_MODE':mode,
        'LUNA_WARM_POOL_SIZE':str(warm_pool),
    }

class _WindowsKillOnCloseJob:
    """Windows Job Object: app chính chết/crash thì toàn bộ worker con cũng bị OS dọn."""
    def __init__(self):
        self.handle=None
        if os.name!='nt': return
        try:
            from ctypes import wintypes
            kernel32=ctypes.WinDLL('kernel32',use_last_error=True)
            h=kernel32.CreateJobObjectW(None,None)
            if not h:return

            class IO_COUNTERS(ctypes.Structure):
                _fields_=[
                    ('ReadOperationCount',ctypes.c_ulonglong),('WriteOperationCount',ctypes.c_ulonglong),
                    ('OtherOperationCount',ctypes.c_ulonglong),('ReadTransferCount',ctypes.c_ulonglong),
                    ('WriteTransferCount',ctypes.c_ulonglong),('OtherTransferCount',ctypes.c_ulonglong)]
            class BASIC_LIMIT(ctypes.Structure):
                _fields_=[
                    ('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),
                    ('LimitFlags',wintypes.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),
                    ('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',wintypes.DWORD),
                    ('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),
                    ('SchedulingClass',wintypes.DWORD)]
            class EXTENDED_LIMIT(ctypes.Structure):
                _fields_=[
                    ('BasicLimitInformation',BASIC_LIMIT),('IoInfo',IO_COUNTERS),
                    ('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),
                    ('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
            info=EXTENDED_LIMIT()
            info.BasicLimitInformation.LimitFlags=0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            ok=kernel32.SetInformationJobObject(
                h,9,ctypes.byref(info),ctypes.sizeof(info)
            )
            if not ok:
                kernel32.CloseHandle(h);return
            self.handle=h
            self.kernel32=kernel32
        except Exception:
            self.handle=None
    def assign(self,proc):
        if os.name!='nt' or not self.handle:return
        try:self.kernel32.AssignProcessToJobObject(self.handle,int(proc._handle))
        except Exception:pass
    def close(self):
        if os.name=='nt' and self.handle:
            try:self.kernel32.CloseHandle(self.handle)
            except Exception:pass
            self.handle=None

class JsonLineWorker:
    def __init__(self,python_exe,script,name='worker',env_extra=None):
        self.python_exe=str(python_exe);self.script=str(script);self.name=name
        self.proc=None;self.lock=threading.RLock();self.stderr_lines=[]
        self.env_extra=dict(env_extra or {});self.job_object=None
    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:return
            env=os.environ.copy();env['PYTHONUTF8']='1';env['PYTHONIOENCODING']='utf-8'
            env.update(self.env_extra)
            self.proc=subprocess.Popen(
                [self.python_exe,self.script,'--server'],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                text=True,encoding='utf-8',errors='replace',bufsize=1,
                creationflags=CREATE_NO_WINDOW,env=env
            )
            if self.job_object:self.job_object.assign(self.proc)
            # A queue per process prevents late replies from a killed worker
            # being accepted as the next request's reply.
            p=self.proc; self.stderr_lines=[]; self._replies=queue.Queue()
            threading.Thread(target=self._drain_stderr,args=(p,self.stderr_lines),daemon=True).start()
            threading.Thread(target=self._drain_stdout,args=(p,self._replies),daemon=True).start()
    @staticmethod
    def _drain_stderr(p,lines):
        if not p.stderr:return
        try:
            for line in p.stderr:
                lines.append(line.rstrip())
                if len(lines)>300:del lines[:-200]
        finally:p.stderr.close()
    @staticmethod
    def _drain_stdout(p,replies):
        try:
            for line in p.stdout:
                line=line.strip()
                if line.startswith(('LUNA_RESULT=','LUNA_ERROR=')):replies.put(line)
        finally:
            p.stdout.close();replies.put(None)
    def call(self,payload,timeout=1800):
        with self.lock:
            self.start();p=self.proc;replies=self._replies
            if not p or not p.stdin or not p.stdout:raise RuntimeError(self.name+' không khởi động được')
            # stdin can also block if a child never reads its pipe.
            data=json.dumps(payload,ensure_ascii=False)+'\n'
            def send():
                try:p.stdin.write(data);p.stdin.flush()
                except Exception as exc:replies.put(exc)
            threading.Thread(target=send,daemon=True).start()
            try:
                try:line=replies.get(timeout=max(.01,float(timeout)))
                except queue.Empty:raise TimeoutError(f'{self.name} quá thời gian xử lý ({timeout:g}s)') from None
                if line is None:raise RuntimeError(f'{self.name} đã dừng: '+'\n'.join(self.stderr_lines[-10:]))
                if isinstance(line,Exception):raise RuntimeError(f'{self.name} không gửi được yêu cầu: {line}') from line
                if line.startswith('LUNA_ERROR='):raise RuntimeError(line[len('LUNA_ERROR='):] or self.name+' báo lỗi không có chi tiết')
                return json.loads(line[len('LUNA_RESULT='):])
            except Exception:
                self.stop();raise
    def stop(self):
        with self.lock:
            p=self.proc;self.proc=None
            if not p:return
            pid=p.pid
            try:
                if p.poll() is None:p.terminate();p.wait(timeout=3)
            except Exception:pass
            if p.poll() is None:
                try:
                    if os.name=='nt':
                        subprocess.run(
                            ['taskkill','/PID',str(pid),'/T','/F'],
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            creationflags=CREATE_NO_WINDOW,timeout=8
                        )
                    else:p.kill()
                except Exception:pass
            try:p.wait(timeout=2)
            except Exception:pass
            if p.poll() is not None:
                try:
                    if p.stdin:p.stdin.close()
                except Exception:pass

class ProcessRegistry:
    def __init__(self):
        self.workers=[];self.lock=threading.Lock();self.job=_WindowsKillOnCloseJob()
    def add(self,w):
        with self.lock:
            if w not in self.workers:self.workers.append(w)
            w.job_object=self.job
        return w
    def stop_all(self):
        with self.lock:arr=list(self.workers);self.workers=[]
        for w in arr:
            try:w.stop()
            except Exception:pass
        # Đóng Job Object sau khi đã stop mềm. Nếu còn process con bị kẹt, Windows kill toàn cây.
        try:self.job.close()
        except Exception:pass
