"""Local per-voice technical acceptance, not a subjective speech quality rating."""
from __future__ import annotations
import hashlib
import json
import math
import os
import struct
import threading
import time
import uuid
import wave
from pathlib import Path

VERSION = 1
SAMPLES = {
 'vi':'Xin chào. Hôm nay trời rất đẹp. Chúng ta cùng nghe câu chuyện này nhé.',
 'zh':'你好，今天天气很好。我们一起听一个有趣的故事吧。',
 'en':'Hello. Today is a beautiful day. Let us listen to a short story.',
 'ja':'こんにちは。今日はいい天気ですね。短いお話を聞きましょう。',
 'ko':'안녕하세요. 오늘은 날씨가 좋습니다. 짧은 이야기를 들어 보세요.',
 'de':'Guten Tag. Heute ist ein schöner Tag. Hören wir eine kurze Geschichte.',
 'fr':'Bonjour. Il fait beau aujourd’hui. Écoutons une petite histoire.',
 'es':'Hola. Hoy hace buen tiempo. Escuchemos una historia corta.',
 'pt':'Olá. Hoje está um belo dia. Vamos ouvir uma pequena história.',
 'it':'Buongiorno. Oggi è una bella giornata. Ascoltiamo una breve storia.',
 'ru':'Здравствуйте. Сегодня прекрасный день. Послушаем короткую историю.',
 'uk':'Вітаю. Сьогодні гарний день. Послухаймо коротку історію.',
 'nl':'Hallo. Vandaag is het mooi weer. Luister naar een kort verhaal.',
 'pl':'Dzień dobry. Dziś jest piękny dzień. Posłuchajmy krótkiej historii.',
 'tr':'Merhaba. Bugün hava çok güzel. Kısa bir hikaye dinleyelim.',
 'ar':'مرحبًا. الجو جميل اليوم. لنستمع إلى قصة قصيرة.',
 'hi':'नमस्ते। आज मौसम अच्छा है। आइए एक छोटी कहानी सुनें।',
 'ne':'नमस्कार। आज मौसम राम्रो छ। एउटा छोटो कथा सुनौँ।',
 'kk':'Сәлеметсіз бе. Бүгін ауа райы жақсы. Қысқа әңгіме тыңдайық.',
 'is':'Halló. Í dag er gott veður. Við skulum hlusta á stutta sögu.',
 'ca':'Hola. Avui fa bon temps. Escoltem una història curta.',
 'sr':'Здраво. Данас је леп дан. Послушајмо кратку причу.',
 'fi':'Hei. Tänään on kaunis päivä. Kuunnellaan lyhyt tarina.',
 'hu':'Üdvözlöm. Ma szép az idő. Hallgassunk meg egy rövid történetet.',
 'cs':'Dobrý den. Dnes je krásný den. Poslechněme si krátký příběh.',
 'da':'Hej. I dag er vejret dejligt. Lad os høre en kort historie.',
 'el':'Γεια σας. Σήμερα είναι μια όμορφη μέρα. Ας ακούσουμε μια μικρή ιστορία.',
 'ka':'გამარჯობა. დღეს კარგი ამინდია. მოვუსმინოთ პატარა ამბავს.',
 'lb':'Moien. Haut ass schéint Wieder. Lauschtere mir eng kuerz Geschicht.',
 'no':'Hei. I dag er det fint vær. La oss høre en kort historie.',
 'ro':'Bună ziua. Astăzi este o zi frumoasă. Să ascultăm o poveste scurtă.',
 'sk':'Dobrý deň. Dnes je krásny deň. Vypočujme si krátky príbeh.',
 'sv':'Hej. I dag är det fint väder. Vi lyssnar på en kort berättelse.',
 'sw':'Habari. Leo ni siku nzuri. Tusikilize hadithi fupi.',
 'fa':'سلام. امروز هوا خوب است. بیایید یک داستان کوتاه گوش کنیم.',
 'id':'Halo. Hari ini cuacanya bagus. Mari dengarkan sebuah cerita pendek.',
 'th':'สวัสดี วันนี้อากาศดี มาฟังเรื่องสั้นกันเถอะ',
 'yue':'你好，今日天氣好好。我哋一齊聽個短故事。',
 'nb':'Hei. I dag er det fint vær. La oss høre en kort historie.',
 'bn':'নমস্কার। আজ আবহাওয়া সুন্দর। আসুন একটি ছোট গল্প শুনি।',
 'hy':'Բարև։ Այսօր գեղեցիկ օր է։ Լսենք մի փոքր պատմություն։',
 'te':'నమస్కారం. ఈరోజు వాతావరణం బాగుంది. ఒక చిన్న కథ విందాం.',
 'ml':'നമസ്കാരം. ഇന്ന് നല്ല കാലാവസ്ഥയാണ്. ഒരു ചെറിയ കഥ കേൾക്കാം.',
 'ta':'வணக்கம். இன்று வானிலை நன்றாக உள்ளது. ஒரு சிறுகதை கேட்போம்.',
 'ur':'سلام۔ آج موسم اچھا ہے۔ آئیے ایک مختصر کہانی سنیں۔',
}

def sample_for(locale):
    lang = str(locale or '').lower().replace('_','-').split('-')[0]
    if lang not in SAMPLES:
        raise ValueError('Chưa có câu kiểm thử cho ngôn ngữ: ' + (lang or 'không rõ'))
    return SAMPLES[lang]

def inspect_wav(path, *, min_duration=0.65, max_duration=60):
    """Bounded streaming check of PCM, actual frames, signal level and clipping."""
    path = Path(path)
    with wave.open(str(path), 'rb') as wav:
        rate, channels, width, frames = wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()
        if not 8000 <= rate <= 192000 or channels not in (1,2) or width not in (1,2,3,4) or wav.getcomptype() != 'NONE':
            raise ValueError('WAV có định dạng PCM không được hỗ trợ.')
        duration = frames / rate
        if duration < min_duration or (max_duration is not None and duration > max_duration):
            raise ValueError('WAV kiểm thử quá ngắn hoặc quá dài.')
        scale = 1 << (width*8-1)
        n = total = energy = peak = clipped = active = 0
        left = frames
        while left:
            count = min(left, 8192)
            data = wav.readframes(count)
            if len(data) != count*channels*width:
                raise ValueError('WAV bị cắt cụt hoặc thiếu dữ liệu PCM.')
            if width == 1: values = (b-128 for b in data)
            elif width == 2: values = (v[0] for v in struct.iter_unpack('<h', data))
            elif width == 4: values = (v[0] for v in struct.iter_unpack('<i', data))
            else: values = (int.from_bytes(data[i:i+3], 'little', signed=True) for i in range(0,len(data),3))
            for v in values:
                a=abs(v); n+=1; total+=v; energy+=v*v; peak=max(peak,a)
                clipped+=a >= scale-2; active+=a >= scale*0.003
            left-=count
        rms=math.sqrt(energy/n)/scale
        dc=abs(total/n)/scale
        if rms < 0.001 or peak/scale < 0.008 or active/n < 0.04:
            raise ValueError('Âm thanh im lặng hoặc tín hiệu quá yếu.')
        if dc > max(0.015, rms*0.4):
            raise ValueError('Âm thanh có lệch DC bất thường.')
        if clipped/n > 0.015:
            raise ValueError('Âm thanh có quá nhiều mẫu clipping.')
        return {'duration_seconds':round(duration,3),'sample_rate':rate,'channels':channels,'sample_width':width,'rms_dbfs':round(20*math.log10(rms),2),'peak_dbfs':round(20*math.log10(peak/scale),2),'clipped_ratio':round(clipped/n,6),'active_ratio':round(active/n,4)}

def fingerprint(row):
    keys=('id','provider','language','key','speaker_id','voice_key','styleId','runtimeVersion','sourceRepo','sourceRevision','sourceFile','sourceConfigFile','files','modelUrl','configUrl')
    identity={k:row.get(k) for k in keys}
    if row.get("sweetCandidate"):
        identity["sweet_gate"] = 2
    if row.get("sourceFilesFingerprint") is not None:
        identity["sourceFilesFingerprint"]=row["sourceFilesFingerprint"]
    raw=row.get('resolvedModelPath') or row.get('legacyModelPath')
    if raw:
        p=Path(raw)
        for candidate in (p,Path(str(p)+'.json'),p.with_suffix('.json')):
            try:
                st=candidate.stat();identity[str(candidate)]=[st.st_size,st.st_mtime_ns]
            except OSError: identity[str(candidate)]=None
    return hashlib.sha256(json.dumps(identity,sort_keys=True,default=str).encode()).hexdigest()

class QualityGate:
    def __init__(self,path):
        self.path=Path(path);self.lock=threading.RLock()
        try: self.rows=json.loads(self.path.read_text(encoding='utf-8')); assert isinstance(self.rows,dict)
        except Exception: self.rows={}
    def result(self,row):
        with self.lock:
            r=self.rows.get(str(row.get('id')), {})
            if not isinstance(r,dict): return {}
            if r.get('version') != VERSION or r.get('fingerprint') != fingerprint(row): return {}
            return dict(r)
    def ready(self,row):
        return bool(row.get('installed') and self.result(row).get('status')=='PASS')
    def record(self,row,status,**details):
        result={'version':VERSION,'fingerprint':fingerprint(row),'status':status,'tested_at':time.time(),**details}
        with self.lock:
            updated=dict(self.rows);updated[str(row['id'])]=result
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_name(self.path.name+'.'+uuid.uuid4().hex+'.tmp')
            try:
                tmp.write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,self.path)
            finally: tmp.unlink(missing_ok=True)
            self.rows=updated
        return result
    def invalidate(self,voice_id):
        with self.lock:
            if str(voice_id) not in self.rows: return
            updated=dict(self.rows); updated.pop(str(voice_id))
            tmp=self.path.with_name(self.path.name+'.'+uuid.uuid4().hex+'.tmp')
            try:
                tmp.write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,self.path)
            finally: tmp.unlink(missing_ok=True)
            self.rows=updated
