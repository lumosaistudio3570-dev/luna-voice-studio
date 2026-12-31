import json, os, sys, traceback, hashlib, shutil, wave, audioop
from pathlib import Path
from collections import OrderedDict

os.environ.setdefault('PYTHONUTF8', '1')
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')

_MODELS = OrderedDict()
try:
    _MAX_MODELS = max(1,min(6,int(os.environ.get('LUNA_WARM_POOL_SIZE','2'))))
except Exception:
    _MAX_MODELS = 2


def clean_text(s):
    return ' '.join(str(s or '').replace('\u00a0', ' ').split()).strip()


def get_model(model_path, fresh=False):
    model_path = str(Path(model_path).resolve())
    if fresh: _MODELS.pop(model_path, None)
    if model_path in _MODELS:
        model = _MODELS.pop(model_path)
        _MODELS[model_path] = model
        return model
    from piper import PiperVoice
    from piper.phonemize_espeak import ESPEAK_DATA_DIR
    options = {}
    if not str(ESPEAK_DATA_DIR).isascii():
        # espeak-ng cannot open a folder whose path has accents (e.g. C:\\Users\\Triệu)
        # and then kills the process. A relative path avoids it; every other path is absolute.
        os.chdir(ESPEAK_DATA_DIR.parent)
        options['espeak_data_dir'] = ESPEAK_DATA_DIR.name
    model = PiperVoice.load(model_path, **options)
    _MODELS[model_path] = model
    while len(_MODELS) > _MAX_MODELS:
        _MODELS.popitem(last=False)
    return model


def synthesize_48k(model, text, out_path, speaker_id=None, speed=1.0):
    from piper import SynthesisConfig
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix('.piper_tmp.wav')
    speed = max(0.82, min(1.18, float(speed or 1.0)))
    base_length = float(getattr(getattr(model, 'config', None), 'length_scale', 1.0) or 1.0)
    length_scale = max(0.65, min(1.45, base_length / speed))
    cfg = SynthesisConfig(
        speaker_id=speaker_id if speaker_id is not None and speaker_id >= 0 else None,
        length_scale=length_scale,
    )
    # Piper may emit no chunks for unsupported or punctuation-only input.
    # Initialize the WAV header before synthesis so close() cannot mask the cause.
    tmp.unlink(missing_ok=True)
    final_tmp = out_path.with_suffix('.piper_final.tmp')
    try:
        with wave.open(str(tmp), 'wb') as wf:
            wf.setparams((1, 2, int(model.config.sample_rate), 0, 'NONE', 'not compressed'))
            model.synthesize_wav(text, wf, syn_config=cfg)
        with wave.open(str(tmp), 'rb') as rf:
            channels = rf.getnchannels()
            width = rf.getsampwidth()
            rate = rf.getframerate()
            frames = rf.readframes(rf.getnframes())
            if not frames or len(frames) != rf.getnframes() * channels * width:
                raise RuntimeError('Piper không tạo được mẫu âm thanh hợp lệ. Kiểm tra ngôn ngữ và nội dung đoạn đang đọc.')
        if width != 2:
            frames = audioop.lin2lin(frames, width, 2)
            width = 2
        if channels == 2:
            frames = audioop.tomono(frames, width, 0.5, 0.5)
            channels = 1
        elif channels != 1:
            raise RuntimeError(f'Piper WAV có {channels} kênh, chưa được hỗ trợ.')
        if rate != 48000:
            frames, _ = audioop.ratecv(frames, width, channels, rate, 48000, None)
        if not frames:
            raise RuntimeError('Piper không có mẫu âm thanh sau chuyển đổi.')
        with wave.open(str(final_tmp), 'wb') as wf:
            wf.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
            wf.writeframes(frames)
        os.replace(final_tmp, out_path)
    finally:
        tmp.unlink(missing_ok=True)
        final_tmp.unlink(missing_ok=True)


def run(cfg):
    model_path = str(cfg.get('model_path') or '').strip()
    if not model_path or not Path(model_path).exists():
        raise RuntimeError('Voice model Piper chưa được cài trên máy.')
    speaker_id = cfg.get('speaker_id')
    if speaker_id is not None:
        try:
            speaker_id = int(speaker_id)
        except Exception:
            speaker_id = None
    speed = max(0.82, min(1.18, float(cfg.get('speed') or 1.0)))
    items = [x for x in (cfg.get('items') or []) if clean_text(x.get('text')) and x.get('out')]
    cache_dir = Path(cfg.get('cache_dir') or (Path.cwd() / 'piper_cache'))
    cache_dir.mkdir(parents=True, exist_ok=True)
    model_key = str(cfg.get('model_key') or Path(model_path).stem)
    if cfg.get('warm_only'):
        get_model(model_path)
        return {'warm':True,'provider':'piper','model_key':model_key}

    quality_check = bool(cfg.get("quality_check"))
    hits = 0
    todo = []
    for x in items:
        text = clean_text(x['text'])
        key = hashlib.sha256((text + '\0' + model_key + '\0' + str(speaker_id) + '\0' + f'{speed:.3f}').encode('utf-8')).hexdigest()
        cached = cache_dir / (key + '.wav')
        out = Path(x['out'])
        if not quality_check and cached.exists() and cached.stat().st_size > 256:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached, out)
            hits += 1
        else:
            todo.append((x, text, cached))

    if todo:
        model = get_model(model_path, fresh=quality_check)
        for x, text, cached in todo:
            out = Path(x['out'])
            synthesize_48k(model, text, out, speaker_id=speaker_id, speed=speed)
            if not out.exists() or out.stat().st_size < 256:
                raise RuntimeError('Piper tạo WAV không hợp lệ: ' + str(out))
            try:
                if not quality_check: shutil.copy2(out, cached)
            except Exception:
                pass

    return {'hits': hits, 'made': len(todo), 'total': len(items), 'warm': True, 'provider': 'piper'}


def emit_result(result):
    print('LUNA_RESULT=' + json.dumps(result, ensure_ascii=False), flush=True)


def emit_error(exc):
    print('LUNA_ERROR=' + str(exc), flush=True)


def server_loop():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            emit_result(run(json.loads(line)))
        except Exception as exc:
            emit_error(exc)
            traceback.print_exc(file=sys.stderr)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == '--server':
        server_loop()
        return
    if len(sys.argv) < 2:
        raise RuntimeError('Thiếu config JSON')
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    emit_result(run(cfg))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        emit_error(exc)
        traceback.print_exc()
        sys.exit(2)
