"""Model metadata only; runtime and transfer overhead are not claimed as exact."""
from __future__ import annotations
from pathlib import Path

def positive(value):
    try:
        n=int(value)
        return n if n>0 else None
    except (TypeError,ValueError,OverflowError):
        return None

def mb(n):
    if n is None: return "Chưa xác định"
    return f"{n/1_000_000:,.1f} MB" if n<1_000_000_000 else f"{n/1_000_000_000:,.2f} GB"

def describe(row):
    total=positive(row.get("modelTotalBytes")) or positive(row.get("downloadBytes"))
    remaining=row.get("modelRemainingBytes")
    if not isinstance(remaining,int) or remaining<0: remaining=None
    if row.get("provider") == "piper" and row.get("installed"):
        raw=row.get("resolvedModelPath") or row.get("legacyModelPath")
        if raw:
            try:
                p=Path(raw); config=Path(str(p)+".json")
                if p.is_file() and config.is_file():
                    total=p.stat().st_size+config.stat().st_size; remaining=0
            except OSError: pass
    # Catalog estimates for other providers may omit dependencies. Do not turn
    # absent metadata or zero placeholders into an exact 0 MB download.
    if row.get("provider")=="vieneu":
        total=positive(row.get("modelTotalBytes"))
    shared=bool((positive(row.get("sharedPackVoices")) or 1)>1 or row.get("provider") in {"vieneu","kokoro","voicevox","zerotts","supertonic"})
    label=("Model: "+mb(total)) if total is not None else "Dung lượng model chưa xác định"
    if total is not None and row.get("provider")!="vieneu" and remaining is None: label+=" (theo danh mục)"
    if shared: label+=" · dùng chung"
    if remaining is not None: label+=" · còn tải "+mb(remaining)
    elif not row.get("installed"): label+=" · chưa rõ tải thêm"
    return {"model_total_bytes":total,"model_remaining_bytes":remaining,"size_known":total is not None,"size_shared":shared,"size_label":label,"size_note":"Chưa gồm runtime, dữ liệu phụ và chi phí truyền lại; số liệu catalog có thể thay đổi."}
