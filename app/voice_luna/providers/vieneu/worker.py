import json, os, sys, traceback, unicodedata, hashlib, shutil
from pathlib import Path

os.environ.setdefault('PYTHONUTF8', '1')
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')

_MODEL = None
_QUALITY = None


def norm(s):
    s = str(s or '').strip().casefold()
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))


def load_model(quality='natural'):
    global _MODEL, _QUALITY
    quality = str(quality or 'natural').lower()
    if _MODEL is not None and _QUALITY == quality:
        return _MODEL
    from vieneu import Vieneu
    if quality == 'studio':
        try:
            _MODEL = Vieneu(precision='fp32')
        except Exception:
            _MODEL = Vieneu()
    else:
        _MODEL = Vieneu()
    _QUALITY = quality
    return _MODEL


def base_voices(model):
    out = []
    for z in model.list_preset_voices() or []:
        try:
            if isinstance(z, dict):
                label = z.get('label') or z.get('name') or z.get('id')
                vid = z.get('id') or z.get('name') or label
            else:
                label, vid = z[0], z[1]
            if label and vid:
                out.append((str(label), str(vid)))
        except Exception:
            pass
    return out


def voice_profiles(model):
    # VieNeu v3 Turbo already ships curated preset voices. Do not fabricate aliases
    # or duplicate the same speaker under fake profiles; Voice Store should show
    # only real upstream voices.
    rows = []
    for label, vid in base_voices(model):
        row = {'label': label, 'id': vid, 'category': 'VieNeu v3 Turbo'}
        try:
            details = model.get_preset_voice(vid)
            if isinstance(details, dict):
                gender = str(details.get('gender') or '').lower()
                if gender in ('male', 'female'): row['gender'] = gender
                desc = str(details.get('description') or '')
                region = str(details.get('region') or '')
                if region not in ('Bắc', 'Trung', 'Nam'):
                    pieces = [x.strip() for x in desc.split('·')]
                    region = pieces[1] if len(pieces)>1 and pieces[1] in ('Bắc', 'Trung', 'Nam') else ''
                if region: row['region'] = region
                style = {'tu_nhien':'Tự nhiên','doc_truyen':'Kể chuyện','tin_tuc':'Tin tức','audiobook':'Sách nói'}.get(str(details.get('style') or ''))
                if style: row['character'] = style
        except Exception:
            pass
        rows.append(row)
    return rows

def resolve_voice(model, raw, style):
    raw = str(raw or '').strip()
    if raw.startswith('@luna|'):
        p = raw.split('|')
        raw = p[1]
        if len(p) > 2 and p[2]:
            style = p[2]
    if not raw or raw.lower() in ('auto', 'default', 'undefined', 'null'):
        raise RuntimeError('Bạn chưa chọn giọng đọc.')
    q = norm(raw)
    for label, vid in base_voices(model):
        if q in (norm(label), norm(vid)):
            return label, vid, style
    raise RuntimeError('Không tìm thấy giọng đã chọn trong VieNeu: ' + raw)


def clean_text(s):
    return ' '.join(str(s or '').replace('\u00a0', ' ').split()).strip()


def infer_one(model, text, label, vid, style):
    # SDK 3.2.5: reading character is baked into each preset; style is deprecated.
    # Prefer the canonical API, then keep legacy fallbacks for defensive compatibility.
    funcs = [
        lambda: model.infer(text, voice=label),
        lambda: model.infer(text, voice=label, style=style),
    ]
    if vid and norm(vid) != norm(label):
        funcs += [
            lambda: model.infer(text, voice=vid),
            lambda: model.infer(text, voice=vid, style=style),
        ]
    err = None
    for f in funcs:
        try:
            return f()
        except Exception as e:
            err = e
    raise err or RuntimeError('TTS lỗi')


def infer_many(model, texts, label, vid, style, batch_size=16):
    if len(texts) > 1 and hasattr(model, 'infer_batch'):
        attempts = (
            {'voice': label, 'batch_size': min(batch_size, max(2, len(texts)))},
            {'voice': label},
            {'voice': label, 'style': style, 'batch_size': min(batch_size, max(2, len(texts)))},
        )
        for kwargs in attempts:
            try:
                y = model.infer_batch(texts, **kwargs)
                if y is not None and len(y) == len(texts):
                    return list(y)
            except Exception:
                pass
    return [infer_one(model, t, label, vid, style) for t in texts]


def run(cfg):
    quality = cfg.get('quality') or 'natural'
    model = load_model(quality)
    if cfg.get('list_only'):
        return {'voices': voice_profiles(model), 'warm': True}
    if cfg.get('warm_only'):
        # Chỉ load model + xác minh voice, không tạo WAV.
        resolve_voice(model, cfg.get('voice'), cfg.get('style') or 'tu_nhien')
        return {'warm': True, 'quality': quality}

    label, vid, style = resolve_voice(model, cfg.get('voice'), cfg.get('style') or 'tu_nhien')
    items = [x for x in cfg.get('items') or [] if clean_text(x.get('text')) and x.get('out')]
    cache_dir = Path(cfg.get('cache_dir') or (Path.cwd() / 'voice_cache'))
    cache_dir.mkdir(parents=True, exist_ok=True)
    rate = str(cfg.get('rate') or '1')
    todo = []
    hits = 0

    for x in items:
        text = clean_text(x['text'])
        key = hashlib.sha256((text + '\0' + vid + '\0' + quality + '\0' + rate).encode('utf-8')).hexdigest()
        cached = cache_dir / (key + '.wav')
        out = Path(x['out'])
        if not cfg.get("quality_check") and cached.exists() and cached.stat().st_size > 256:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached, out)
            hits += 1
        else:
            todo.append((x, text, cached))

    if todo:
        audio = infer_many(model, [t[1] for t in todo], label, vid, style, int(cfg.get('batch_size') or 16))
        if len(audio) != len(todo):
            raise RuntimeError('VieNeu trả số lượng đoạn không khớp.')
        for (x, text, cached), data in zip(todo, audio):
            out = Path(x['out'])
            out.parent.mkdir(parents=True, exist_ok=True)
            model.save(data, str(out))
            if not out.exists() or out.stat().st_size < 256:
                raise RuntimeError('WAV lỗi: ' + str(out))
            try:
                if not cfg.get("quality_check"): shutil.copy2(out, cached)
            except Exception:
                pass

    return {
        'label': label,
        'id': vid,
        'hits': hits,
        'made': len(todo),
        'total': len(items),
        'warm': True,
    }


def emit_result(result):
    print('LUNA_RESULT=' + json.dumps(result, ensure_ascii=False), flush=True)


def emit_error(exc):
    print('LUNA_ERROR=' + str(exc), flush=True)


def server_loop():
    # Một process sống xuyên suốt phiên app: model chỉ load lần đầu và được giữ nóng.
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            cfg = json.loads(line)
            emit_result(run(cfg))
        except Exception as e:
            emit_error(e)
            traceback.print_exc(file=sys.stderr)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == '--server':
        server_loop()
        return
    if len(sys.argv) < 2:
        raise RuntimeError('Thiếu config JSON')
    p = Path(sys.argv[1])
    cfg = json.loads(p.read_text(encoding='utf-8'))
    emit_result(run(cfg))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        emit_error(e)
        traceback.print_exc()
        sys.exit(2)
