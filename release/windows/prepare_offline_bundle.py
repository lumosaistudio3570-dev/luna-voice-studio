"""Create manifest ONLY for a manually staged clean bundle. Never copy local VoiceCore."""
from pathlib import Path
import argparse
from build_center import files,digest,read,write,validate_bundle

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bundle',required=True);p.add_argument('--review',required=True,help='Reviewed voice IDs, source, license, engine_settings JSON; must be outside bundle');a=p.parse_args();root=Path(a.bundle).resolve();review=Path(a.review).resolve()
    if review.is_relative_to(root):p.error('Review file must be outside bundle')
    r=read(review);r['schema']=1;r['files']={f.relative_to(root).as_posix():digest(f) for f in files(root) if f!=root/'bundle.json'}
    target=root/'bundle.json';old=target.read_bytes() if target.is_file() else None
    try:write(target,r);validate_bundle(root)
    except Exception:
        if old is None:target.unlink(missing_ok=True)
        else:target.write_bytes(old)
        raise
    print('Bundle manifest ready for candidate build; no live voice or rights certification.')
if __name__=='__main__':main()
