"""Discovery shortlist only: no claim about age or subjective timbre."""
import unicodedata
import re


def _fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(text).casefold().replace('đ','d')) if not unicodedata.combining(c))


def is_candidate(row):
    if _fold(row.get('gender','')).strip() not in ('nu','female','woman'):
        return False
    if row.get('sweetCandidate'):
        return True
    raw=row.get('styles') or []
    if isinstance(raw,str):raw=[raw]
    text=' '.join(_fold(x) for x in [*raw,row.get('style',''),row.get('roleHint',''),row.get('character','')])
    return bool(re.search(r'\b(?:de thuong|diu|ngot|tre|hoat bat|trong treo|sweet|soft|young|bright|cute|kawaii|anime)\b',text))
