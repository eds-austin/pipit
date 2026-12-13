"""The eBird hotspots offered for a new location: one offer at a time, shared in shape by the
Enter screen (on the new location's card) and the Locations screen (in the New location
dialog).

The offer asks ``app.hotspots`` about the region a new location is inside, when the user has
turned eBird on; keeps only the answer to the latest question, so typing on or picking
another place drops an answer still on its way; lists the matches with their county and
coordinates; and says where the location goes once one is picked (``place_for``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from pipit.ebird.hotspots import Hotspot, Placement, county_name, lookup_region, place_for

if TYPE_CHECKING:
    from pipit.ui.backend.app_controller import AppController

LOOKING = "Looking up eBird hotspots…"


class HotspotOffer:
    def __init__(
        self,
        app: AppController,
        changed: Callable[[], None],
        nothing: Callable[[str], None] | None = None,
    ) -> None:
        """``changed`` runs whenever the offer does. With ``nothing``, an answer with no
        matches goes to it instead, as a message (why eBird couldn't be asked, or that
        nothing matched); without, why not stays as ``status``."""
        self._app = app
        self._changed = changed
        self._nothing = nothing
        self._ask = 0  # which question an answer is for (later ones win)
        self._hotspots: list[Hotspot] = []
        self._status = ""
        self._name = ""

    @property
    def name(self) -> str:
        """The new location's name as asked about, or ""."""
        return self._name

    @property
    def status(self) -> str:
        """ "Looking up eBird hotspots…" until the answer, then why eBird couldn't be
        asked, or ""."""
        return self._status

    def ask(self, placement: Placement | None, name: str) -> bool:
        """Ask which hotspots in ``placement``'s region match ``name``, dropping any offer
        before. False, with nothing asked, when eBird is off, the name is empty or there's
        no region to ask about."""
        self._reset()
        self._name = " ".join(name.split())
        lookup = self._app.hotspots
        region = None if placement is None else lookup_region(placement)
        if not lookup.enabled or region is None or not self._name:
            self._name = ""
            self._changed()
            return False
        self._status = LOOKING
        self._changed()
        ask = self._ask
        asked = self._name

        def done(found: list[Hotspot] | None, problem: str) -> None:
            if ask != self._ask:
                return  # asked again, or cleared, since
            if not found and self._nothing is not None:
                self._nothing(problem or f"No eBird hotspot matches “{asked}”")
                return
            self._hotspots = found or []
            self._status = problem
            self._changed()

        lookup.find(region, self._name, done)
        return True

    def clear(self) -> None:
        """No offer, and no answer still on its way is taken."""
        self._reset()
        self._name = ""
        self._changed()

    def _reset(self) -> None:
        self._ask += 1
        self._hotspots = []
        self._status = ""

    def rows(self) -> list[dict[str, str]]:
        """{name, detail} for each match, the detail its county and coordinates."""
        context = self._app.context
        if context is None:
            return []
        rows = []
        for hotspot in self._hotspots:
            county = county_name(hotspot, context.predefined, context.by_code)
            where = f"{hotspot.latitude}, {hotspot.longitude}"
            rows.append(
                {"name": hotspot.name, "detail": f"{county} · {where}" if county else where}
            )
        return rows

    def pick(self, index: int, placement: Placement | None) -> tuple[Hotspot, Placement] | None:
        """Match ``index`` and where a location inside ``placement`` goes as that hotspot:
        into its county where that's a built-in location (``findPreferredParent``). None for
        no such match."""
        context = self._app.context
        if context is None or placement is None or not 0 <= index < len(self._hotspots):
            return None
        hotspot = self._hotspots[index]
        return hotspot, place_for(placement, hotspot, context.predefined, context.by_code)
