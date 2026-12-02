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

    QQuickStyle.setStyle("Basic")
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _collect_qt_garbage(qapp: object) -> Iterator[None]:
    """Free each test's app (its backends refer to each other, so only the cyclic collector
    frees them) on the main thread once the test is done. Left to chance, the collector can
    run on a worker thread and destroy Qt objects there, which crashes later."""
    yield
    gc.collect()
