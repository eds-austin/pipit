"""Errors shared by the list's edit operations."""

from __future__ import annotations


class EditRefusedError(ValueError):
    """An edit the list's rules don't allow (a duplicate name, a move into a location's own
    child): nothing was changed, and the message says why, in words for the user."""
