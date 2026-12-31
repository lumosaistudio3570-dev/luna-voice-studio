from __future__ import annotations
from .vieneu.provider import VieNeuProvider
from .vieneu.expansion import ExpansionProvider, PREFIX
from .piper.provider import PiperProvider
from .kokoro.provider import KokoroProvider
from .zerotts.provider import ZeroTTSProvider
from .supertonic.provider import SupertonicProvider
from .voicevox.provider import VoiceVoxProvider
from ..modules.voice_library.store import VoiceLibraryStore

class ProviderManager:
    def __init__(self,settings,registry):
        self.vieneu=VieNeuProvider(settings,registry)
        self.vieneu_expansion=ExpansionProvider(settings,registry)
        self.piper=PiperProvider(settings,registry)
        self.kokoro=KokoroProvider(settings,registry)
        self.zerotts=ZeroTTSProvider(settings,registry)
        self.supertonic=SupertonicProvider(settings,registry)
        self.voicevox=VoiceVoxProvider(settings,registry)
        self.library=VoiceLibraryStore()

    def provider_for(self,voice_id):
        s=str(voice_id)
        if s.startswith(PREFIX): return self.vieneu_expansion
        if s.startswith('@piper|'): return self.piper
        if s.startswith('@kokoro23|'): return self.kokoro
        if s.startswith('@zerotts|'): return self.zerotts
        if s.startswith('@supertonic|'): return self.supertonic
        if s.startswith('@voicevox|'): return self.voicevox
        return self.vieneu

    def voices(self):
        # Piper/Kokoro catalogs are local and cheap to read.
        try: pv=self.piper.list_voices()
        except Exception: pv=[]
        try: kv=self.kokoro.list_voices()
        except Exception: kv=[]
        try: zv=self.zerotts.list_voices()
        except Exception: zv=[]
        try: sv=self.supertonic.list_voices()
        except Exception: sv=[]
        try: jv=self.voicevox.list_voices()
        except Exception: jv=[]

        # VieNeu HQ cards are a bundled metadata catalog. They appear on every
        # machine without loading a model; model/runtime work begins only after
        # the user explicitly presses TẢI GIỌNG.
        try: vv=self.vieneu.list_voices()
        except Exception: vv=[]

        try: ev=self.vieneu_expansion.list_voices()
        except Exception: ev=[]
        allv=vv+ev+pv+kv+zv+sv+jv
        if allv:self.library.save(allv)
        return allv

    @staticmethod
    def _lang_code(value):
        s=str(value or '').strip().lower()
        if not s:return ''
        return s.split('_',1)[0].split('-',1)[0]

    def voice_entry(self,voice_id):
        voice_id=str(voice_id or '').strip()
        if not voice_id:return None
        for v in self.voices():
            if str(v.get('id') or '').strip()==voice_id:
                return v
        return None

    def assert_voice_ready(self,voice_id,expected_language=''):
        voice_id=str(voice_id or '').strip()
        if not voice_id:
            raise RuntimeError('Có đoạn chưa được gán Voice ID.')
        entry=self.voice_entry(voice_id)
        if not entry:
            raise RuntimeError('Voice ID không tồn tại trong thư viện hiện tại: '+voice_id)
        if not bool(entry.get('installed')):
            raise RuntimeError('Giọng đã gán chưa được cài trên máy: '+str(entry.get('label') or voice_id))
        expected=self._lang_code(expected_language)
        actual=self._lang_code(entry.get('language'))
        if expected and actual and expected!=actual:
            # VieNeu entries are always Vietnamese even if old cached metadata is incomplete.
            if not (getattr(self.provider_for(voice_id),'id','')=='vieneu' and expected=='vi'):
                raise RuntimeError(
                    'Sai giọng/ngôn ngữ: đoạn '+expected.upper()+
                    ' đang trỏ tới '+str(entry.get('label') or voice_id)+
                    ' ('+actual.upper()+').'
                )
        return entry

    def synthesis_entry(self, voice_id):
        # No full-catalog disk writes for every sentence. Refresh only the
        # selected provider; preserve installed/model fingerprint checks.
        provider = self.provider_for(voice_id)
        if provider is self.piper:
            row = provider.catalog.get(voice_id)
            # Do not silently substitute a different speaker for a legacy alias.
            if row and str(row.get('id')) == str(voice_id):
                return dict(provider.catalog.refresh_entry(row))
            return None
        if provider is self.kokoro:
            row=provider.get(voice_id)
            return provider.refresh_entry(row) if row else None
        return next((v for v in provider.list_voices() if str(v.get('id')) == str(voice_id)), None)

    def warm_voice(self,voice_id,**kwargs):
        p=self.provider_for(voice_id)
        if hasattr(p,'warm_voice'): return p.warm_voice(voice_id,**kwargs)
        return {'warm':False}
    def delete_voice(self,voice_id):
        provider=self.provider_for(voice_id)
        if not provider:raise RuntimeError("Không tìm thấy provider của giọng.")
        fn=getattr(provider,"delete_voice",None)
        if not callable(fn):raise RuntimeError("Provider này chưa hỗ trợ xóa dữ liệu giọng.")
        result=fn(voice_id) or {}
        result["provider"]=getattr(provider,"id","")
        result["voiceId"]=voice_id
        return result

    def shutdown(self):
        for p in (self.vieneu,self.vieneu_expansion,self.piper,self.kokoro,self.zerotts,self.supertonic,self.voicevox):
            try:p.shutdown()
            except Exception:pass
