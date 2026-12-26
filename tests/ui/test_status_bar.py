"""The status bar in the real main window: everything fits, however narrow (#147)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until

from pipit.config.settings import AppSettings

pytestmark = pytest.mark.ui

LONG_NAME = "Birds of the Point Reyes to Mendocino coast, spring and autumn, with Alex"
LONG_MESSAGE = "Could not open the list: " + "a long reason that goes on and on, " * 8
WIDTHS = (1920, 1400, 1300, 1200, 1100, 1024)


def _items(item: Any) -> Iterator[Any]:
    """Every shown item inside ``item``."""
    for child in item.childItems():
        if child.isVisible():
            yield child
            yield from _items(child)


def _find(item: Any, name: str) -> Any:
    return next(i for i in _items(item) if i.objectName() == name)


def _texts(bar: Any) -> list[str]:
    return [str(i.property("text")) for i in _items(bar) if i.property("text")]


def _shoot(window: Any, name: str) -> None:
    """Save a screenshot into the folder ``PIPIT_SHOTS`` names, if it does."""
    if shots := os.environ.get("PIPIT_SHOTS"):
        window.grabWindow().save(f"{shots}/{name}.png")


def _assert_fits(window: Any, bar: Any, where: object) -> None:
    """Every item is in the window, whole unless it's the message, and none overlap."""
    message = _find(bar, "statusMessage")
    for item in _items(bar):
        left = item.mapToScene(item.boundingRect().topLeft()).x()
        right = left + item.width()
        assert left >= -0.5 and right <= window.width() + 0.5, (where, item.property("text"))
        if item is not message:
            assert not item.property("truncated"), (where, item.property("text"))
    row = message.parentItem()
    shown = sorted((i for i in row.childItems() if i.isVisible()), key=lambda i: i.x())
    for before, after in pairwise(shown):
        assert before.x() + before.width() <= after.x() + 0.5, where


@pytest.mark.parametrize("scale", [1.15, 1.6], ids=["default-text", "largest-text"])
@pytest.mark.parametrize("name", [None, "checklist_status", LONG_NAME],
                         ids=["no-list", "short", "long"])  # fmt: skip
def test_the_status_bar_fits_a_narrow_window(
    qapp: Any, tmp_path: Path, built_pack: Path, pack: Any,
    monkeypatch: pytest.MonkeyPatch, scale: float, name: str | None,
) -> None:  # fmt: skip
    from PySide6.QtTest import QTest
    from test_shell import _list, _sandbox

    from pipit.ui.assembly import build, load
    from pipit.ui.backend.theme import apply_theme

    apply_theme(qapp, scale)
    backends = build(replace(_sandbox(tmp_path, built_pack), settings=AppSettings(ui_scale=scale)))
    app = backends.app
    if name:
        assert app.open_path(_list(pack, tmp_path).rename(tmp_path / f"{name}.pipit"))
    ui = load(backends, version="0.0.0", maximized=False, size=(1920, 800))
    window = ui.window
    try:
        bar = _find(window.contentItem(), "statusMessage").parentItem().parentItem()

        def check(state: str) -> dict[int, tuple[str, list[str]]]:
            seen = {}
            for width in WIDTHS:
                window.resize(width, 800)
                wait_until(lambda width=width: window.contentItem().width() == width)
                QTest.qWait(30)  # the layout settles
                _shoot(window, f"{(name or 'none')[:9]}-{state}-x{scale}-w{width}")
                _assert_fits(window, bar, (state, width))
                texts = _texts(bar)
                assert "F1" in texts and "Pipit 0.0.0" in texts, (state, width)
                message = str(_find(bar, "statusMessage").property("text"))
                seen[width] = (message, texts)
                # The help words go before any of the message does
                if "…" in message or _find(bar, "statusMessage").property("truncated"):
                    assert "Report a bug" not in texts, (state, width)
                if "Keyboard shortcuts" in texts:
                    assert "Report a bug" in texts, (state, width)
            return seen

        plain = check("plain")
        assert {"Report a bug", "Keyboard shortcuts"} <= set(plain[1920][1])
        if name:
            for width, (message, _) in plain.items():
                assert message.endswith(" sightings · saved as you go"), width
                assert name.startswith(message.partition(" · ")[0].partition("…")[0].rstrip())
            assert plain[1920][0].startswith(f"{name} · ")

            ids = [row[0] for row in app.database.connection.execute("SELECT id FROM sightings")]
            for sighting in ids[:12]:
                backends.cut.add(sighting)
            app.message.emit("")  # the cut's own message, back to the list's line
            for _, texts in check("cut").values():
                assert any("sightings cut" in text for text in texts)
            monkeypatch.setattr(app.database, "undo_label", lambda: "Move 12 sightings to Alameda")
            app.dataChanged.emit()
            assert "Ctrl+Z undoes" in check("undo")[1920][0]
        app.message.emit(LONG_MESSAGE)
        assert check("message")[1024][0] == LONG_MESSAGE
    finally:
        ui.close()
        app.close_list()
        apply_theme(qapp, AppSettings().ui_scale)
    assert not ui.errors, "\n".join(ui.errors)
