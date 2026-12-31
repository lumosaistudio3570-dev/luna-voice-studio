from __future__ import annotations
import json, os, time
from pathlib import Path
from threading import RLock
from .paths import CONFIG

class SharedVoicePreferences:
    """Small cross-product preferences file; never contains story/private text."""
    def __init__(self):
        self.path = CONFIG / "voice_preferences.json"
        self.lock = RLock()

    def _load(self):
        try:
            data=json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
            return data if isinstance(data,dict) else {}
        except Exception:
            return {}

    def _save(self,data):
        with self.lock:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            os.replace(tmp,self.path)

    @staticmethod
    def _key(provider_id,voice_id): return f"{provider_id}::{voice_id}"

    def favorite_keys(self):
        data=self._load(); vals=data.get('favorites') or []
        out=set()
        for item in vals:
            if isinstance(item,str) and '::' in item:
                out.add(tuple(item.split('::',1)))
        return out

    def set_favorite(self,provider_id,voice_id,favorite):
        with self.lock:
            data=self._load(); vals=set(str(x) for x in (data.get('favorites') or []) if isinstance(x,str)); key=self._key(provider_id,voice_id)
            if favorite: vals.add(key)
            else: vals.discard(key)
            data['favorites']=sorted(vals); self._save(data)
        return bool(favorite)

    def touch_recent(self,provider_id,voice_id):
        with self.lock:
            data=self._load(); recent=dict(data.get('recent') or {}); key=self._key(provider_id,voice_id); old=dict(recent.get(key) or {})
            recent[key]={'last_used_at':time.time(),'use_count':int(old.get('use_count') or 0)+1}
            # Bound file growth while keeping the newest 100.
            ordered=sorted(recent.items(),key=lambda kv:float((kv[1] or {}).get('last_used_at') or 0),reverse=True)[:100]
            data['recent']=dict(ordered); self._save(data)

    def recent_map(self,limit=50):
        data=self._load(); recent=dict(data.get('recent') or {})
        rows=[]
        for key,meta in recent.items():
            if '::' not in key or not isinstance(meta,dict): continue
            provider,voice=key.split('::',1); rows.append(((provider,voice),{'last_used_at':float(meta.get('last_used_at') or 0),'use_count':int(meta.get('use_count') or 0)}))
        rows.sort(key=lambda x:x[1]['last_used_at'],reverse=True)
        return dict(rows[:max(1,min(100,int(limit)))])
