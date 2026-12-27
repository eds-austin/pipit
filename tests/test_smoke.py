"""M0 smoke tests: packaging, layering rules and the UI launching cleanly."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import pipit
from pipit.navigation import SCREEN_KEYS

#: Modules that must stay Qt-free so they are testable headless and reusable.
CORE_MODULES = [
    "pipit.config",
    "pipit.config.paths",
    "pipit.config.settings",
    "pipit.navigation",
    "pipit.list_reader",
    "pipit.photo_links",
    "pipit.show_request",
    "pipit.imports.unplaced",
    "pipit.imports.location_search",
    "pipit.imports.location_headers",
    "pipit.imports.sheet_text",
    "pipit.imports.spreadsheet",
    "pipit.imports.columns",
    "pipit.imports.column_guesser",
    "pipit.imports.column_page",
    "pipit.imports.edit_distance",
    "pipit.imports.near_common_names",
    "pipit.imports.near_scientific_names",
    "pipit.desktop_install",
    "pipit_taxonomy.taxa.model",
    "pipit_taxonomy.taxa.mapped",
    "pipit_taxonomy.taxa.xml_reader",
    "pipit_taxonomy.taxa.shipped_regions",
    "pipit_taxonomy.taxa.avilist_names",
    "pipit_taxonomy.search.indexer",
    "pipit_taxonomy.search.taxon_index",
    "pipit_taxonomy.datapack.pack",
    "pipit_taxonomy.maps.projection",
    "pipit_taxonomy.maps.outlines",
    "pipit.special.ticks_map",
    "pipit.special.ticks_scope",
    "pipit.special.lifers_map",
    "pipit_taxonomy.upgrade.mapping",
    "pipit.upgrade.taxonomy",
    "pipit.upgrade.resolution",
    "pipit_taxonomy.packbuild.build",
    "pipit_taxonomy.packbuild.validate",
    "pipit_taxonomy.packbuild.cli",
    "pipit.domain.report",
    "pipit.bsxm.reader",
    "pipit.bsxm.writer",
    "pipit.bsxm.upgrades",
    "pipit.storage.database",
    "pipit.storage.lists",
    "pipit.storage.cli",
    "pipit.storage.drafts",
    "pipit.storage.list_preferences",
    "pipit.domain.locations",
    "pipit.domain.place_labels",
    "pipit.entry.session",
    "pipit.entry.commit",
    "pipit.entry.taxa",
    "pipit.entry.context",
    "pipit.browse.locations",
    "pipit.browse.species",
    "pipit.storage.sighting_ops",
    "pipit.browse.trips",
    "pipit.storage.trip_ops",
    "pipit.browse.checklists",
    "pipit.storage.checklist_ops",
    "pipit.domain.java_hash",
    "pipit.query.engine",
    "pipit.query.synthetic",
    "pipit.storage.location_ops",
    "pipit.storage.ebird2026_states",
    "pipit.storage.late_2026_places",
    "pipit.storage.place_steps",
    "pipit.storage.place_upgrades",
    "pipit.inference.settings",
    "pipit.inference.places",
    "pipit.inference.sighting_days",
    "pipit.inference.home_areas",
    "pipit.inference.home_area_rows",
    "pipit.inference.trip_names",
    "pipit.inference.trips",
]


def test_version_is_set() -> None:
    assert pipit.__version__
    assert pipit.__version__ != "0.0.0+unknown", "package is not installed"


@pytest.mark.parametrize("name", CORE_MODULES)
def test_core_modules_do_not_import_qt(name: str) -> None:
    code = (
        f"import sys, {name}; "
        "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('PySide6', 'shiboken6')); "
        "print(','.join(bad)); sys.exit(1 if bad else 0)"
    )
    process = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert process.returncode == 0, f"{name} imported Qt modules: {process.stdout.strip()}"


def test_cli_version() -> None:
    process = subprocess.run(
        [sys.executable, "-m", "pipit", "--version"], capture_output=True, text=True, check=False
    )
    assert process.returncode == 0
    assert pipit.__version__ in process.stdout


def _run(*arguments: str, style: str | None = None) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    environment.pop("QT_QUICK_CONTROLS_STYLE", None)
    if style is not None:
        environment["QT_QUICK_CONTROLS_STYLE"] = style
    return subprocess.run(
        [sys.executable, "-m", "pipit", *arguments],
        capture_output=True,
        text=True,
        env=environment,
        timeout=90,
        check=False,
    )


def _qml_warnings(process: subprocess.CompletedProcess[str]) -> list[str]:
    # QML warnings mean broken bindings or imports even when loading "succeeds".
    return [line for line in process.stderr.splitlines() if ".qml:" in line]


@pytest.mark.ui
def test_ui_launches_offscreen() -> None:
    pytest.importorskip("PySide6")
    process = _run("--smoke-test")
    assert process.returncode == 0, process.stderr
    assert "smoke-test ok" in process.stdout
    assert not _qml_warnings(process), "\n".join(_qml_warnings(process))


@pytest.mark.ui
def test_ui_uses_its_own_themed_style() -> None:
    """Pipit draws from its own tokens on the Basic style whatever the desktop uses."""
    pytest.importorskip("PySide6")
    process = _run("--smoke-test", style="Fusion")
    assert process.returncode == 0, process.stderr
    assert "style=Basic" in process.stdout


@pytest.mark.ui
@pytest.mark.parametrize("screen", SCREEN_KEYS)
def test_every_screen_renders_without_qml_warnings(screen: str, tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    shot = tmp_path / f"{screen}.png"
    process = _run("--screen", screen, "--size", "1600x900", "--screenshot", str(shot))
    assert process.returncode == 0, process.stderr
    assert not _qml_warnings(process), "\n".join(_qml_warnings(process))
    assert shot.stat().st_size > 10_000


@pytest.mark.ui
@pytest.mark.parametrize("overlay", ["palette", "keys"])
def test_overlays_render_without_qml_warnings(overlay: str, tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    shot = tmp_path / f"{overlay}.png"
    process = _run("--overlay", overlay, "--size", "1600x900", "--screenshot", str(shot))
    assert process.returncode == 0, process.stderr
    assert not _qml_warnings(process), "\n".join(_qml_warnings(process))
