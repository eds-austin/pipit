"""The waits the UI tests use (``qt_wait``)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from qt_wait import wait_for_frame

pytestmark = pytest.mark.ui

ROW = b"""
import QtQuick
import QtQuick.Layouts
Window {
    width: 400; height: 100; visible: true
    RowLayout {
        anchors.fill: parent
        Item { objectName: "field"; Layout.fillWidth: true }
    }
}
"""


@pytest.fixture
def window(qapp: object) -> Iterator[Any]:
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    engine = QQmlEngine()
    component = QQmlComponent(engine)
    component.setData(ROW, QUrl())
    created: Any = component.create()
    assert created is not None, component.errorString()
    yield created
    created.close()
    created.deleteLater()


def test_a_late_frame_is_waited_for(window: Any) -> None:
    """The layout is done when the next frame is, however late that is (#178)."""
    from PySide6.QtCore import QEvent, QObject, QTimer

    wait_for_frame(window)
    field = window.findChild(QObject, "field")
    assert field.property("width") == 400

    class Hold(QObject):
        """Holds back the window's next frame for 300 ms."""

        held = False

        def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
            if self.held or event.type() != QEvent.Type.UpdateRequest:
                return False
            self.held = True
            QTimer.singleShot(300, window.requestUpdate)
            return True

    hold = Hold()
    window.installEventFilter(hold)
    window.resize(250, 100)
    wait_for_frame(window)
    assert hold.held
    assert field.property("width") == 250


def test_a_settled_window_still_draws_a_frame(window: Any) -> None:
    for _ in range(3):
        wait_for_frame(window, timeout=2)


def test_a_window_that_draws_nothing_times_out(window: Any) -> None:
    window.hide()
    with pytest.raises(AssertionError, match="timed out"):
        wait_for_frame(window, timeout=0.2)
