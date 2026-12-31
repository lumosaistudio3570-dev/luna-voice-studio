from __future__ import annotations
import re, unicodedata

VI_STOP=set('và là của có cho một những được trong không với người này đó khi từ như để các sẽ đã đang tôi bạn chúng ta hôm nay mình rồi nhưng về trên dưới rất hơn vào ra cũng lại'.split())
EN_STOP=set('the a an and is are was were of to in on for with this that these those we you i they he she it today will can have has do not from as by be our your hello everyone going go welcome thanks thank please good morning evening world review test testing this here now what how why where when'.split())
VI_DIAC=set('ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ')
CJK=re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
LATIN_WORD=re.compile(r"[A-Za-zÀ-ỹĐđ']+")

LANG_NAMES={'vi':'Tiếng Việt','en':'English','zh':'中文'}

def _latin_lang(text, previous='vi'):
    low=text.lower(); words=[w.lower() for w in LATIN_WORD.findall(low)]
    if any(c in VI_DIAC for c in low):return 'vi'
    vi=sum(w in VI_STOP for w in words); en=sum(w in EN_STOP for w in words)
    if vi>en:return 'vi'
    if en>vi:return 'en'
    # Các tên riêng / brand trung tính kế thừa ngôn ngữ xung quanh, tránh iPhone/YouTube làm đổi giọng.
    return previous if previous in ('vi','en') else 'vi'

def detect_language(text, previous='vi'):
    if CJK.search(text):
        # nếu phần lớn ký tự có nghĩa là CJK thì Trung; mixed sẽ được split ở route_text.
        cjk=len(CJK.findall(text)); latin=len(LATIN_WORD.findall(text))
        if cjk>=max(1,latin):return 'zh'
    return _latin_lang(text,previous)

def _split_script_runs(text):
    # Tách biên chữ Hán <-> Latin, nhưng giữ dấu câu/khoảng trắng gần đoạn trước.
    if not text:return []
    runs=[];cur='';kind=None
    for ch in text:
        if CJK.match(ch):k='zh'
        elif ch.isalpha() or ch in "'’-":k='latin'
        else:k='neutral'
        if k=='neutral':cur+=ch;continue
        if kind is None:kind=k;cur+=ch;continue
        if k!=kind and kind in ('zh','latin'):
            if cur.strip():runs.append((kind,cur))
            cur=ch;kind=k
        else:cur+=ch;kind=k
    if cur.strip():runs.append((kind or 'latin',cur))
    return runs

def route_text(text, default_language='vi'):
    text=str(text or '').replace('\r\n','\n').replace('\r','\n')
    if not text.strip():return []
    # Clause split cho switching vi/en; sau đó script split bắt Chinese ngay cả khi cùng một câu.
    clauses=re.split(r'(?<=[,;:!?。！？])\s*|\n+',text)
    out=[];prev=default_language
    for clause in clauses:
        if not clause.strip():continue
        for kind,run in _split_script_runs(clause):
            if not run.strip():continue
            lang='zh' if kind=='zh' else detect_language(run,prev)
            prev=lang
            if out and out[-1]['language']==lang:
                out[-1]['text']=(out[-1]['text'].rstrip()+' '+run.lstrip()).strip()
            else:out.append({'text':run.strip(),'language':lang,'languageName':LANG_NAMES.get(lang,lang),'confidence':'script' if lang=='zh' else 'context'})
    return out
