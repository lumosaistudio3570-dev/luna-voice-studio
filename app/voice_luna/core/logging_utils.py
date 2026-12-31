from __future__ import annotations
import logging
from .paths import LOGS

LOG_FILE = LOGS / 'luna_modular.log'

def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s | %(levelname)s | %(name)s | %(message)s',
        handlers=[logging.FileHandler(LOG_FILE, encoding='utf-8'), logging.StreamHandler()],
        force=True,
    )
    return logging.getLogger('luna')
