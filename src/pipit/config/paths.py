"""XDG Base Directory locations for settings, lists, backups and data packs.

- settings: ``$XDG_CONFIG_HOME/pipit`` (~/.config/pipit)
- lists, backups, data packs: ``$XDG_DATA_HOME/pipit`` (~/.local/share/pipit); where else
  data packs are looked for is ``pipit_taxonomy.datapack.locate``
- disposable caches: ``$XDG_CACHE_HOME/pipit``
- running Pipits' sockets: ``$XDG_RUNTIME_DIR/pipit`` (/run/user/1000/pipit)
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from pipit import APP_SLUG
from pipit_taxonomy.datapack import locate


def _xdg(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    # The spec says relative paths are invalid and must be ignored.
    base = Path(value) if value and os.path.isabs(value) else Path.home() / fallback
    return base / APP_SLUG


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def lists_dir() -> Path:
    return data_dir() / "lists"


def backups_dir() -> Path:
    return data_dir() / "backups"


def packs_dir() -> Path:
    """The user's own data packs (``pipit_taxonomy.datapack.locate`` has every folder)."""
    return locate.user_packs_dir()


def running_dir() -> Path:
    """Where the running Pipits with these settings and data listen (``pipit.show_request``).
    Others, such as a development run or a test with ``XDG_*`` folders of its own, have
    another folder, so neither ever reaches the other."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    base = Path(runtime) / APP_SLUG if os.path.isabs(runtime) else cache_dir() / "running"
    profile = f"{config_dir()}\n{data_dir()}".encode()
    return base / hashlib.sha256(profile).hexdigest()[:12]


def ensure_dirs() -> None:
    """Create all application directories (idempotent)."""
    for directory in (config_dir(), cache_dir(), lists_dir(), backups_dir(), packs_dir()):
        directory.mkdir(parents=True, exist_ok=True)
