"""Detect a partially applied cumulative upgrade before starting a build."""
from pathlib import Path
from build_center import BuildError, digest, read, version, safe_rel


def verify_upgrade(root, log=print):
    root=Path(root).resolve(); v,p=version(root)
    log(f'Project root: {root} | V{v} PATCH {p:03d}')
    manifest=root/f'docs/PATCH_{p:03d}_INVENTORY.json' if p>=31 else root/'docs/PATCH_031_INVENTORY.json'
    if not manifest.is_file():
        if p>=31:raise BuildError(f'PATCH {p:03d} incomplete: missing {manifest.name}. Reapply patch.')
        return
    data=read(manifest)
    if p>data['patch']:return  # future upgrade owns its own validation
    if (v,p)!=(data['version'],data['patch']):raise BuildError(f'Mixed patch version. Reapply PATCH {p:03d} to this project root.')
    errors=[]
    for rel,expected in data['files'].items():
        path=root/safe_rel(rel)
        if not path.is_file():errors.append('MISSING '+rel)
        elif digest(path)!=expected:errors.append('DIFFERENT '+rel)
    if errors:
        for item in errors:log(item)
        raise BuildError(f'PATCH {p:03d} incomplete or customized: {len(errors)} file(s) differ. See log; back up custom files before reapplying.')
    log(f'PATCH {p:03d} integrity OK: {len(data["files"])} files.')
