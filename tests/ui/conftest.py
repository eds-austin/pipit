from __future__ import annotations

import gc
import os
from collections.abc import Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp() -> Iterator[object]:
    pytest.importorskip("PySide6")
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    from pipit.app import STYLE
    from pipit.config.settings import AppSettings
    from pipit.ui.backend.theme import apply_theme

    QQuickStyle.setStyle(STYLE)
    app = QApplication.instance() or QApplication([])
    # The app's own fonts, palette and default UI scale, as pipit.app applies them
    apply_theme(app, AppSettings().ui_scale)  # type: ignore[arg-type]
    yield app
    # A trip report copied in a test leaves Python's QMimeData on the clipboard. On the
    # offscreen platform Qt frees it at exit, after Python has shut down, and the run ends in
    # a segmentation fault (on a real display, the same exit is clean).
    app.clipboard().clear()  # type: ignore[attr-defined]


@pytest.fixture(autouse=True)
def _collect_qt_garbage(qapp: object) -> Iterator[None]:
    """Free each test's app (its backends refer to each other, so only the cyclic collector
    frees them) on the main thread once the test is done. Left to chance, the collector can
    run on a worker thread and destroy Qt objects there, which crashes later."""
    yield
    gc.collect()
