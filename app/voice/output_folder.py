"""User-facing final audio exports; internal run data remains backwards compatible."""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import uuid
import wave
from pathlib import Path

SETTING = 'voice.final_audio_folder'


def folder(app, workspace: Path) -> Path:
    raw = str(app.settings.get(SETTING, '') or '').strip()
    return (Path(raw).expanduser() if raw else workspace / 'Audio').resolve()


def ensure_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS voice_output_exports (
        run_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, folder TEXT NOT NULL,
        path TEXT NOT NULL, created_at REAL NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_voice_output_folder ON voice_output_exports(workspace_id, folder, created_at DESC)')


def validate_wav(path: Path):
    # Bounded-memory header and last-frame check (also detects truncated data).
    with wave.open(str(path), 'rb') as wav:
        n = wav.getnframes()
        if n <= 0 or wav.getframerate() <= 0:
            raise ValueError('File WAV không có dữ liệu âm thanh.')
        wav.setpos(n - 1)
        if len(wav.readframes(1)) != wav.getnchannels() * wav.getsampwidth():
            raise ValueError('File WAV chưa hoàn chỉnh.')


def check_folder(target: Path):
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target, prefix='.luna-check-'):
        pass


def publish(app, workspace_id: str, workspace: Path, run_id: str, source: Path) -> Path:
    """Copy final WAV in worker; never expose partial WAV or overwrite another file."""
    validate_wav(source)
    ensure_schema(app.database)
    previous = app.database.query_one('SELECT path FROM voice_output_exports WHERE run_id=? AND workspace_id=?', (run_id, workspace_id))
    if previous:
        existing = Path(previous['path'])
        if existing.is_file() and existing.stat().st_size == source.stat().st_size:
            validate_wav(existing)
            return existing
    target = folder(app, workspace)
    target.mkdir(parents=True, exist_ok=True)
    stem = source.stem[:75].rstrip(' .') or 'Audio'
    stamp = time.strftime('%Y%m%d_%H%M%S')
    # Use a random suffix and exclusive reservation; no overwrite of user data.
    temp = None
    dest = None
    try:
        with tempfile.NamedTemporaryFile(dir=target, prefix='.luna-', suffix='.part', delete=False) as out:
            temp = Path(out.name)
            with source.open('rb') as inp:
                shutil.copyfileobj(inp, out, length=1024*1024)
            out.flush()
            os.fsync(out.fileno())
        validate_wav(temp)
        if temp.stat().st_size != source.stat().st_size:
            raise OSError('Kích thước file xuất không khớp.')
        # NT rename fails if destination exists; on POSIX hard-link is atomic and exclusive.
        while True:
            dest = target / f'{stem}_{stamp}_{uuid.uuid4().hex[:10]}.wav'
            try:
                if os.name == 'nt':
                    os.rename(temp, dest)
                else:
                    try:
                        os.link(temp, dest)
                    except FileExistsError:
                        raise
                    except OSError:
                        # exFAT/network volumes have no hard links; the name is random, so just move.
                        if dest.exists():
                            continue
                        os.rename(temp, dest)
                break
            except FileExistsError:
                continue
        app.database.execute('INSERT OR REPLACE INTO voice_output_exports(run_id,workspace_id,folder,path,created_at) VALUES(?,?,?,?,?)',
                             (run_id, workspace_id, str(target), str(dest), time.time()))
        return dest
    except Exception:
        # If the file was published but indexing failed, preserve the customer's audio.
        raise
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def status_fields(app, workspace_id: str, run_id: str) -> dict:
    row = app.database.query_one('SELECT path FROM voice_output_exports WHERE run_id=? AND workspace_id=?', (run_id, workspace_id))
    if not row:
        return {}
    path = Path(row['path'])
    try:
        if path.is_file() and path.stat().st_size > 0:
            return {'audio_uri': path.as_uri(), 'output_path': str(path), 'bytes': path.stat().st_size}
    except OSError:
        pass
    return {'output_path': str(path), 'output_missing': True}


def list_outputs(app, workspace_id: str, workspace: Path, page: int) -> dict:
    target = folder(app, workspace)
    # Index rather than recursively scan or decode media on the UI path.
    rows = app.database.query_all('SELECT run_id,path,folder FROM voice_output_exports WHERE workspace_id=? ORDER BY created_at DESC,run_id LIMIT 31 OFFSET ?', (workspace_id, page*30))
    items = []
    for row in rows[:30]:
        p = Path(row['path'])
        try:
            if p.is_file() and p.stat().st_size > 0:
                items.append({'run_id':row['run_id'], 'name':p.name, 'audio_uri':p.as_uri(), 'bytes':p.stat().st_size, 'folder':str(p.parent)})
        except OSError:
            continue
    return {'items':items, 'page':page, 'has_next':len(rows)>30, 'folder':str(target)}


def result_fields(app, workspace_id: str, workspace: Path, run: dict) -> dict:
    """Expose only verified final audio; never reuse another run's output."""
    result = dict(run)
    for key in ('audio_uri', 'output_path', 'output_missing', 'bytes', 'duration_seconds'):
        result.pop(key, None)
    if result.get('status') != 'COMPLETED':
        return result
    row = app.database.query_one('SELECT path FROM voice_output_exports WHERE run_id=? AND workspace_id=?', (result['run_id'], workspace_id))
    try:
        if row:
            path = Path(row['path']).resolve()
            legacy = False
        else:
            rel = str(result.get('output_relpath') or '')
            if not rel:
                raise ValueError('Không có đường dẫn audio.')
            path = (workspace / rel).resolve()
            if not path.is_relative_to(workspace.resolve()):
                raise ValueError('Đường dẫn audio không hợp lệ.')
            legacy = True
        if path.suffix.lower() != '.wav' or not path.is_file():
            raise ValueError('Không tìm thấy WAV.')
        validate_wav(path)
        with wave.open(str(path), 'rb') as wav:
            duration = wav.getnframes() / wav.getframerate()
        result.update(audio_uri=path.as_uri(), output_path=str(path), bytes=path.stat().st_size,
                      duration_seconds=duration, legacy_audio=legacy)
    except (OSError, ValueError, EOFError, wave.Error):
        result.update(status='FAILED', output_missing=True, progress=0,
                      last_error='Không tìm thấy file WAV hoàn chỉnh của tác vụ này. Hãy tạo lại audio.')
    return result
