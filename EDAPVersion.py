"""Single installed version from the updater-compatible GUI literal."""
import re
from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=1)
def version():
    source=Path(__file__).with_name('EDAPGui.py').read_text(encoding='utf-8')
    match=re.search(r'^EDAP_VERSION = "AFC (\d+\.\d+\.\d+) ',source,re.M)
    if not match:raise ValueError('Installed AFC version not found')
    return match.group(1)
