from __future__ import annotations
import re

def split_text(text, max_chars=380):
    text=' '.join(str(text or '').replace('\u00a0',' ').split()).strip()
    if not text: return []
    sent=re.split(r'(?<=[.!?…])\s+',text)
    out=[]; cur=''
    for s in sent:
        if len(s)>max_chars:
            pieces=re.split(r'(?<=[,;:])\s+',s)
        else: pieces=[s]
        for piece in pieces:
            piece=piece.strip()
            if not piece: continue
            if cur and len(cur)+1+len(piece)<=max_chars: cur += ' '+piece
            else:
                if cur: out.append(cur)
                while len(piece)>max_chars:
                    cut=piece.rfind(' ',0,max_chars)
                    if cut<max_chars//2: cut=max_chars
                    out.append(piece[:cut].strip()); piece=piece[cut:].strip()
                cur=piece
    if cur: out.append(cur)
    return out
