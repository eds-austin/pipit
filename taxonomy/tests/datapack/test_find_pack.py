"""Which data pack an app uses: --pack, else the newest version among the user's packs folder,
the system's (where the pipit-datapack RPM installs one) and ./datapacks."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit_taxonomy.datapack.locate import find_pack, pack_version
from pipit_taxonomy.datapack.pack import PackError


def _pack(folder: Path, version: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"pipit-pack-{version}.sqlite"
    path.write_bytes(b"")
    return path


def test_newest_version_wherever_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_DIRS", f"{tmp_path / 'local'}:{tmp_path / 'usr'}")
    with pytest.raises(PackError):
        find_pack(None)
    system = _pack(tmp_path / "usr" / "pipit" / "packs", "2026.1")
    assert find_pack(None) == system
    _pack(tmp_path / "home" / "pipit" / "packs", "2025.9")
    assert find_pack(None) == system  # the newer one, though the user's folder comes first
    user = _pack(tmp_path / "home" / "pipit" / "packs", "2026.1")
    assert find_pack(None) == user  # a tie: the user's own
    newest = _pack(tmp_path / "datapacks", "2026.10")
    assert find_pack(None).resolve() == newest  # 2026.10 is newer than 2026.1
    assert find_pack(Path("x.sqlite")) == Path("x.sqlite")


def test_pack_version() -> None:
    assert pack_version(Path("pipit-pack-2026.1.sqlite")) == (2026, 1)
    assert pack_version(Path("pipit-pack-test.sqlite")) == ()
