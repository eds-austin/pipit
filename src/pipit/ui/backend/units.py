"""The user's units, from their settings and the system's locale."""

from __future__ import annotations

from PySide6.QtCore import QLocale


def system_country() -> str:
    """The system locale's country ("US" for en_US)."""
    name = str(QLocale.system().name())
    return name.partition("_")[2].upper()
