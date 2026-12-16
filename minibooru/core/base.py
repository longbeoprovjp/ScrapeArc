"""The archive folder: base_dir(data) is `data` if given, else core.DATA, read at call time (tests and the app
set core.DATA)."""

from pathlib import Path


def base_dir(data=None) -> Path:
    from . import DATA   # at call time: setting core.DATA (tests, the app) takes effect
    return Path(data) if data else DATA
