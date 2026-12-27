"""Wait for the Qt event loop to reach a state."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


def wait_until(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
    from PySide6.QtCore import QCoreApplication, QEventLoop

    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > end:
            raise AssertionError("timed out waiting for the UI")
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(0.005)


def wait_for_frame(window: Any, timeout: float = 10.0) -> None:
    """Wait until the window has laid out a new frame, asked for here: a settled window draws
    none by itself. Unlike a fixed wait, a long pause before the frame can't use it up (#160)."""
    frames: list[bool] = []

    def laid_out() -> None:
        frames.append(True)

    # Sent on this thread by every render loop, just after the frame's items are laid out
    window.afterAnimating.connect(laid_out)
    try:
        window.update()
        wait_until(lambda: bool(frames), timeout)
    finally:
        window.afterAnimating.disconnect(laid_out)
