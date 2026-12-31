from dataclasses import dataclass


@dataclass(frozen=True)
class AppIdentity:
    name: str = "LUNA Story Studio"
    product_id: str = "luna-story-studio"
    version: str = "0.25.0"
    architecture_version: int = 2


def voice_identity(program_root):
    import json, re
    from pathlib import Path
    data=json.loads((Path(program_root)/'config/voice_build_version.json').read_text(encoding='utf-8-sig'))
    version=data.get('version','')
    if not isinstance(version,str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}(?:\.\d{1,5})?',version):
        raise ValueError('Invalid LUNA Voice Studio version metadata')
    return AppIdentity(name='LUNA Voice Studio', version=version)
