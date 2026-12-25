"""The list's own preferences (``report_prefs``): one JSON text shared by several parts of
Scythebill, each under its class name (``ReportPreferencesManager``)."""

from __future__ import annotations

import sqlite3
from typing import Any

from pipit.domain import gson


def parse_preferences(preferences_json: str | None) -> dict[str, Any]:
    """The preferences, numbers kept as written; none if there are none that can be read."""
    if not preferences_json:
        return {}
    try:
        parsed = gson.parse(preferences_json)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def with_preference(preferences_json: str | None, key: str, value: dict[str, Any]) -> str:
    """``ReportPreferencesManager.save`` for one preference: the others kept as they are,
    this one in its place (or added at the end), written by pretty Gson."""
    preferences = parse_preferences(preferences_json)
    preferences[key] = value
    return gson.dumps(preferences, pretty=True)


def preferences_text(connection: sqlite3.Connection) -> str | None:
    """The list's preferences as stored."""
    row = connection.execute("SELECT json FROM report_prefs WHERE id = 1").fetchone()
    return None if row is None else row[0]


def set_preference(connection: sqlite3.Connection, key: str, value: dict[str, Any]) -> None:
    """``with_preference``, stored in the list."""
    connection.execute(
        "INSERT INTO report_prefs (id, json) VALUES (1, ?) "
        "ON CONFLICT (id) DO UPDATE SET json = excluded.json",
        (with_preference(preferences_text(connection), key, value),),
    )
