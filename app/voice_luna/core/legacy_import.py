from __future__ import annotations
from pathlib import Path
import shutil,json,os
from .paths import DATA,CONFIG,LEGACY_CANDIDATES
SMALL_NAMES=('voice_index.json','voice_index_v103.json','voice_index_v110.json','settings.json','settings_v103.json','settings_v110.json','settings_v111.json','settings_v112.json','performance_v111.json')
def discover():return [str(p) for p in LEGACY_CANDIDATES if p.exists()]
def import_small():
    copied=[]
    legacy=DATA/'legacy_import';legacy.mkdir(parents=True,exist_ok=True)
    for root in LEGACY_CANDIDATES:
        if not root.exists():continue
        for n in SMALL_NAMES:
            p=root/n
            if p.exists():
                d=legacy/n
                if not d.exists():shutil.copy2(p,d);copied.append(str(d))
    return copied
