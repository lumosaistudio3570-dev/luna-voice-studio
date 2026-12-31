from __future__ import annotations
import json
from pathlib import Path
from ...core.paths import MODULAR_LOCAL

MASTER = MODULAR_LOCAL/'voice_library_master.json'

class VoiceLibraryStore:
    """Persistent metadata only. Never stores audio/model bytes."""
    def load(self):
        if not MASTER.exists(): return []
        try:
            obj=json.loads(MASTER.read_text(encoding='utf-8'))
            arr=obj.get('voices',[]) if isinstance(obj,dict) else obj
            return [dict(x) for x in arr if isinstance(x,dict) and x.get('id')]
        except Exception:
            return []

    def save(self, voices):
        try:
            MASTER.parent.mkdir(parents=True,exist_ok=True)
            payload={
                'format':1,
                'voices':[dict(x) for x in voices if isinstance(x,dict) and x.get('id')],
            }
            tmp=MASTER.with_suffix('.tmp')
            tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            tmp.replace(MASTER)
        except Exception:
            pass

    def by_provider(self, provider):
        return [x for x in self.load() if x.get('provider')==provider]
