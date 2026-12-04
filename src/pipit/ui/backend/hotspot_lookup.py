"""Asking eBird for the hotspots that match a new location's name, and for a place's species,
off the GUI thread.

Both the Enter screen and the Locations screen use one of these (``app.hotspots``). It asks
only when the user has turned eBird on (Settings) and has a key; each region's list is
kept for an hour, so typing more of a name doesn't ask again.
"""

from __future__ import annotations

from collections.abc import Callable

from pipit.ebird import api
from pipit.ebird.hotspots import Hotspot, HotspotCache, find_by_name, parse_hotspots
from pipit.ui.backend.dispatch import Dispatcher, run_in_thread

#: (matches, or None when eBird couldn't be asked; why not, or "")
Done = Callable[[list[Hotspot] | None, str], None]
NO_KEY = "Add your eBird API key in Settings to look up eBird hotspots."


def _stored_api() -> api.EBirdApi | None:
    key = api.stored_key()
    return api.EBirdApi(key) if key else None


class HotspotLookup:
    def __init__(
        self,
        dispatcher: Dispatcher,
        online: Callable[[], bool],
        make_api: Callable[[], api.EBirdApi | None] = _stored_api,
        run: Callable[[str, Callable[[], object]], object] = run_in_thread,
    ) -> None:
        self._dispatcher = dispatcher
        self._online = online
        self._make_api = make_api
        self._run = run
        self._cache = HotspotCache()

    @property
    def enabled(self) -> bool:
        """Whether the user has let Pipit ask eBird (Settings)."""
        return bool(self._online())

    def find(self, region: str, name: str, done: Done) -> None:
        """The hotspots in ``region`` matching ``name``; ``done`` runs on the GUI thread."""
        cached = self._cache.get(region)
        if cached is not None:
            done(find_by_name(cached, name), "")
            return

        def work() -> None:
            ebird = self._make_api()
            if ebird is None:
                self._dispatcher.post(lambda: done(None, NO_KEY))
                return
            try:
                hotspots = parse_hotspots(ebird.region_hotspots(region))
            except api.EBirdApiError as error:
                message = f"Couldn't look up eBird hotspots: {error}"
                self._dispatcher.post(lambda: done(None, message))
                return

            def finish() -> None:
                self._cache.put(region, hotspots)
                done(find_by_name(hotspots, name), "")

            self._dispatcher.post(finish)

        self._run("ebird-hotspots", work)

    def species_list(self, region: str, done: Callable[[list[str] | None, str], None]) -> None:
        """eBird's species codes for a region or hotspot (a location's checklist, as
        Scythebill's ``EBirdSpeciesListApi``); ``done`` runs on the GUI thread with them, or
        with None and why not."""

        def work() -> None:
            ebird = self._make_api()
            if ebird is None:
                message = "Add your eBird API key in Settings to use eBird's species lists."
                self._dispatcher.post(lambda: done(None, message))
                return
            try:
                codes = ebird.species_list(region)
            except api.EBirdApiError as error:
                failed = f"Couldn't get eBird's species list: {error}"
                self._dispatcher.post(lambda: done(None, failed))
                return
            self._dispatcher.post(lambda: done(codes, ""))

        self._run("ebird-species", work)
