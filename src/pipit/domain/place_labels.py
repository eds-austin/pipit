"""How a place is labelled: its name and the places it is in ("Point Reyes · Marin,
California, United States"), kept apart so no one has to take the text to pieces again.

The path is up to three places it is in, innermost first, with world regions left out.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from pipit.domain.report import Location

#: How many places it is in a label names.
PATH_LENGTH = 3
_REGION = "region"


@dataclass(frozen=True, slots=True)
class PlaceLabel:
    name: str
    #: The places it is in, innermost first ("Marin", "California", "United States").
    path: tuple[str, ...] = ()

    @property
    def where(self) -> str:
        """The path as shown: "Marin, California, United States" ("" at the top)."""
        return ", ".join(self.path)

    @property
    def text(self) -> str:
        """The label as shown: "Point Reyes · Marin, California, United States"."""
        return f"{self.name} · {self.where}" if self.path else self.name

    def inside(self, name: str) -> PlaceLabel:
        """A place called ``name`` being added directly in this one: this one's whole label
        is its path."""
        return PlaceLabel(name, (self.name, *self.path))


def place_label(name: str, parents: Iterable[tuple[str, str | None]]) -> PlaceLabel:
    """The label of ``name`` inside ``parents``: each as (name, type), innermost first."""
    path: list[str] = []
    for parent_name, parent_type in parents:
        if len(path) == PATH_LENGTH:
            break
        if parent_type != _REGION:
            path.append(parent_name)
    return PlaceLabel(name, tuple(path))


def location_label(location: Location) -> PlaceLabel:
    """``location``'s label, from its parents in the tree."""

    def parents() -> Iterable[tuple[str, str | None]]:
        parent = location.parent
        while parent is not None:
            yield parent.name, parent.type
            parent = parent.parent

    return place_label(location.name, parents())
