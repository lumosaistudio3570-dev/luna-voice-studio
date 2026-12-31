"""Opt-in, local speech preparation and conservative PCM mastering."""
from __future__ import annotations
import math
import re
from array import array

PROFILES = {'off', 'balanced', 'narration'}

def pronunciation_rules(raw):
    if not isinstance(raw, str) or len(raw) > 16000:
        raise ValueError('Từ điển phát âm tối đa 16.000 ký tự.')
    rules = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        left, sep, right = line.partition('=')
        left, right = left.strip(), right.strip()
        if not sep or not left or not right or len(left)>120 or len(right)>200:
            raise ValueError('Mỗi dòng từ điển phải có dạng từ=cách đọc (không để trống).')
        rules[left] = right
        if len(rules)>100:
            raise ValueError('Tối đa 100 mục từ điển phát âm.')
    return rules

def prepare_text(text, cfg):
    rules = pronunciation_rules(cfg.get('pronunciation', ''))
    if rules:
        # Single pass, longest match first. Latin tokens must not match inside words.
        def pattern(k):
            return re.escape(k) if re.search(r'[\u3400-\u9fff]', k) else r'(?<!\w)'+re.escape(k)+r'(?!\w)'
        rx = re.compile('|'.join(pattern(k) for k in sorted(rules, key=lambda k:-len(k))))
        size = len(text)
        def replacement(match):
            nonlocal size
            value = rules[match.group()]
            size += len(value)-len(match.group())
            if size>1_500_000:
                raise ValueError('Văn bản sau áp dụng từ điển quá dài.')
            return value
        text = rx.sub(replacement, text)
    if cfg.get('normalize_text'):
        lang = cfg.get('speech_language','')
        if lang == 'vi':
            text = re.sub(r'(?<![\w.,])([0-9]+(?:[.,][0-9]+)?)\s*%', r'\1 phần trăm', text)
            text = re.sub(r'(?<![\w.,])([0-9]+(?:[.,][0-9]+)?)\s*(?:₫|đ)(?!\w)', r'\1 đồng', text)
        elif lang == 'zh':
            digits = '零一二三四五六七八九'
            text = re.sub(r'(?<![0-9])([0-9]{4})年', lambda m: ''.join(digits[int(c)] for c in m[1])+'年', text)
            text = re.sub(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*%', r'百分之\1', text)
    return text

def master_pcm(samples: array, profile: str) -> array:
    """No trim, no pitch changes, bounded DC correction and segment RMS gain.
    A gentle static soft-knee controls high peaks; not a LUFS meter/compressor.
    """
    if profile not in ('balanced','narration') or not samples:
        return samples
    n = len(samples)
    dc = sum(samples)/n
    energy = sum((x-dc)**2 for x in samples)/n
    if energy < 32**2:
        return samples  # never amplify near-silence
    rms = math.sqrt(energy)
    target = 32768*10**((-21 if profile=='balanced' else -19)/20)
    gain = max(0.5, min(1.8, target/rms))
    knee = 32768*0.70
    ceiling = 32768*0.90
    for i,x in enumerate(samples):
        v=(x-dc)*gain
        a=abs(v)
        if a>knee:
            a=knee+(ceiling-knee)*math.tanh((a-knee)/(ceiling-knee))
        samples[i]=int(math.copysign(min(a,ceiling),v))
    return samples
