from __future__ import annotations
import os, subprocess, ctypes, platform

CREATE_NO_WINDOW=0x08000000 if os.name=='nt' else 0

def memory_info_mb():
    if os.name=='nt':
        class MS(ctypes.Structure):
            _fields_=[('dwLength',ctypes.c_ulong),('dwMemoryLoad',ctypes.c_ulong),('ullTotalPhys',ctypes.c_ulonglong),('ullAvailPhys',ctypes.c_ulonglong),('ullTotalPageFile',ctypes.c_ulonglong),('ullAvailPageFile',ctypes.c_ulonglong),('ullTotalVirtual',ctypes.c_ulonglong),('ullAvailVirtual',ctypes.c_ulonglong),('sullAvailExtendedVirtual',ctypes.c_ulonglong)]
        m=MS(); m.dwLength=ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return int(m.ullTotalPhys/1024**2), int(m.ullAvailPhys/1024**2)
    try:
        total=int(os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES')/1024**2)
        avail=int(os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_AVPHYS_PAGES')/1024**2)
        return total,avail
    except Exception: return 0,0

def gpu_info():
    try:
        cp=subprocess.run(['nvidia-smi','--query-gpu=name,memory.total,memory.free,utilization.gpu','--format=csv,noheader,nounits'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=4,creationflags=CREATE_NO_WINDOW)
        if cp.returncode==0 and cp.stdout.strip():
            p=[x.strip() for x in cp.stdout.strip().splitlines()[0].split(',')]
            return {'nvidia':True,'name':p[0],'vram_total_mb':int(float(p[1])),'vram_free_mb':int(float(p[2])),'utilization':int(float(p[3]))}
    except Exception: pass
    return {'nvidia':False,'name':'CPU / hệ thống','vram_total_mb':0,'vram_free_mb':0,'utilization':0}

def profile(mode='auto'):
    mode=(mode or 'auto').lower()
    cores=os.cpu_count() or 4; total,free=memory_info_mb(); gpu=gpu_info()
    if mode=='eco': batch=2 if cores<=4 else 4
    elif mode=='max': batch=64 if gpu['nvidia'] and gpu['vram_free_mb']>=7000 else 32 if gpu['nvidia'] else max(4,min(32,cores*2))
    else:
        if gpu['nvidia']:
            v=gpu['vram_free_mb']; batch=64 if v>=10000 else 48 if v>=7000 else 32 if v>=4500 else 16 if v>=2500 else 8
        else:
            gb=free/1024 if free else total/1024
            batch=2 if gb and gb<3 else 4 if cores<=4 else 8 if cores<=8 else 16 if cores<=16 else 24
    return {'cpu':platform.processor() or 'CPU','cores':cores,'ram_total_mb':total,'ram_free_mb':free,'gpu':gpu,'batch_size':max(1,batch),'mode':mode}

def classic_hardware(mode='auto'):
    p=profile(mode); g=p['gpu']
    return {'cpuThreads':p['cores'],'ramTotalMB':p['ram_total_mb'],'ramFreeMB':p['ram_free_mb'],'nvidia':g['nvidia'],'gpuName':g['name'],'vramTotalMB':g['vram_total_mb'],'vramFreeMB':g['vram_free_mb'],'gpuUtil':g['utilization'],'batch':p['batch_size']}
