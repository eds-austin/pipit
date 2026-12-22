"""Where data packs are kept, and which one an app uses.

Every app that reads the pack looks in the same folders and picks the same file, so two apps
on one machine never run on different taxonomies:

- the user's own: ``$XDG_DATA_HOME/pipit/packs`` (``~/.local/share/pipit/packs``);
- the system's: ``<dir>/pipit/packs`` for each of ``$XDG_DATA_DIRS`` (default
  ``/usr/local/share:/usr/share``), e.g. ``/usr/share/pipit/packs`` from the pipit-datapack RPM;
- ``./datapacks``, where a checkout builds one.

The folders are named after Pipit whichever app reads them.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from pipit_taxonomy.datapack.pack import DataPack, PackError

PACK_GLOB = "pipit-pack-*.sqlite"
_FOLDER = "pipit"


def user_packs_dir() -> Path:
    """``$XDG_DATA_HOME/pipit/packs``; a relative ``$XDG_DATA_HOME`` is ignored, as the XDG
    spec says."""
    value = os.environ.get("XDG_DATA_HOME", "")
    base = Path(value) if value and os.path.isabs(value) else Path.home() / ".local/share"
    return base / _FOLDER / "packs"


def system_packs_dirs() -> list[Path]:
    """Where an installed package puts data packs: ``<dir>/pipit/packs`` for each of
    ``$XDG_DATA_DIRS`` (default ``/usr/local/share:/usr/share``)."""
    value = os.environ.get("XDG_DATA_DIRS", "") or "/usr/local/share:/usr/share"
    return [Path(part) / _FOLDER / "packs" for part in value.split(":") if os.path.isabs(part)]


def search_dirs() -> list[Path]:
    """The folders ``find_pack`` looks in, in order of preference on a tie."""
    return [user_packs_dir(), *system_packs_dirs(), Path("datapacks")]


def find_pack(explicit: Path | None = None) -> Path:
    """The pack to use: ``explicit``, else the newest version in ``search_dirs()``; on a tie,
    the one in the earlier folder. PackError if there is none."""
    if explicit is not None:
        return explicit
    candidates = [(pack_version(path), -rank, path)
                  for rank, folder in enumerate(search_dirs())
                  for path in sorted(folder.glob(PACK_GLOB))]  # fmt: skip
    if not candidates:
        raise PackError("no data pack found; build one with pipit-build-pack or pass --pack")
    return max(candidates)[2]


def install_pack(source: Path) -> Path:
    """Copy the pack at ``source`` into ``user_packs_dir()`` as ``pipit-pack-<id>.sqlite``,
    where ``find_pack`` looks, replacing a pack with the same id; the installed path.
    PackError, and nothing copied, if it isn't a pack this version reads."""
    with DataPack(source) as pack:
        pack_id = pack.meta.get("pack_id", "")
    if not re.fullmatch(r"\d+(\.\d+)*", pack_id):
        raise PackError(f"{source.name} has pack id {pack_id!r}, not a version like 2026.1")
    folder = user_packs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"pipit-pack-{pack_id}.sqlite"
    # Copied beside the target, then renamed: a copy cut short never looks like a pack.
    partial = folder / f".{target.name}.copying"
    try:
        shutil.copyfile(source, partial)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def pack_version(path: Path) -> tuple[int, ...]:
    """``pipit-pack-2026.1.sqlite`` -> (2026, 1); unreadable versions sort first."""
    text = path.name.removeprefix("pipit-pack-").removesuffix(".sqlite")
    try:
        return tuple(int(part) for part in text.split("."))
    except ValueError:
        return ()
