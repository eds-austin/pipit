"""Shared fixtures for pipit-taxonomy's tests, which need nothing of Pipit's. Tests marked
``scythebill`` need a Scythebill checkout: set ``PIPIT_SCYTHEBILL`` or keep one at
~/Projects/scythebill-birdlist; otherwise they skip.

Pipit's own ``tests/conftest.py`` has the same fixtures: a conftest applies only below its
folder, and each distribution's tests must run without the other's."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest


def scythebill_root() -> Path | None:
    configured = os.environ.get("PIPIT_SCYTHEBILL")
    root = Path(configured) if configured else Path.home() / "Projects" / "scythebill-birdlist"
    return root if (root / "model").is_dir() else None


# The markers an RPM's %check deselects (packaging/*.spec).
_NOT_IN_RPM_CHECK = ("scythebill",)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """A test that uses the checkout (``scythebill``, or ``pack`` built from it) must carry the
    ``scythebill`` marker, which %check deselects: building a pack there fails (no shapely)."""
    here = Path(__file__).parent
    unmarked = [
        item.nodeid
        for item in items
        if item.path.is_relative_to(here)
        and "scythebill" in getattr(item, "fixturenames", ())
        and not any(item.get_closest_marker(name) for name in _NOT_IN_RPM_CHECK)
    ]
    if unmarked:
        raise pytest.UsageError(
            "uses the Scythebill checkout but isn't marked @pytest.mark.scythebill:\n  "
            + "\n  ".join(unmarked)
        )


@pytest.fixture(scope="session")
def scythebill() -> Path:
    root = scythebill_root()
    if root is None:
        pytest.skip("no Scythebill checkout (set PIPIT_SCYTHEBILL)")
    return root


@pytest.fixture(scope="session")
def built_pack(scythebill: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    from pipit_taxonomy.packbuild.build import build_pack
    from pipit_taxonomy.packbuild.sources import ScythebillSources

    return build_pack(ScythebillSources(scythebill), tmp_path_factory.mktemp("pack"))


@pytest.fixture(scope="session")
def pack(built_pack: Path) -> Iterator[object]:
    from pipit_taxonomy.datapack.pack import DataPack

    with DataPack(built_pack) as opened:
        yield opened
