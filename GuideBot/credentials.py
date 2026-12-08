"""Host-wide credentials, with explicit overrides and a legacy fallback."""
import os
from pathlib import Path

API_KEYS_DIRECTORY = Path('/opt/api_keys')


def credential_file(name, override):
    explicit = os.environ.get(override)
    if explicit:
        return Path(explicit).expanduser()
    shared = API_KEYS_DIRECTORY / name
    if shared.is_file():
        return shared
    base = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
    return base / 'guidebot' / name
