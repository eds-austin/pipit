"""The hotspot offer both new-location flows share: it asks only when eBird is on and there's
a region, takes only the answer to its latest question, and reports an empty answer either as
its status or to the screen's own handler."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pipit.domain.report import Location
from pipit.ebird.hotspots import Hotspot, Placement
from pipit.ui.backend.hotspot_offer import LOOKING, HotspotOffer

Done = Callable[[list[Hotspot] | None, str], None]
CA = Placement(Location("_ct_US-CA", "California", "state", ebird_code="US-CA"))
MERRITT = Hotspot("L1", "US", "US-CA", "US-CA-001", "37.8", "-122.2", "Lake Merritt")


@dataclass
class _Lookup:
    enabled: bool = True
    asked: list[tuple[str, str, Done]] = field(default_factory=list)

    def find(self, region: str, name: str, done: Done) -> None:
        self.asked.append((region, name, done))


@dataclass
class _App:
    hotspots: _Lookup = field(default_factory=_Lookup)
    context: Any = None


def _offer(
    app: _App, nothing: Callable[[str], None] | None = None
) -> tuple[HotspotOffer, list[int]]:
    changes: list[int] = []
    return HotspotOffer(app, lambda: changes.append(1), nothing), changes  # type: ignore[arg-type]


def test_asks_the_region_and_waits_for_the_answer() -> None:
    app = _App()
    offer, changes = _offer(app)
    assert offer.ask(CA, "  Lake   Merritt ")
    assert [(r, n) for r, n, _ in app.hotspots.asked] == [("US-CA", "Lake Merritt")]
    assert (offer.name, offer.status, len(changes)) == ("Lake Merritt", LOOKING, 1)
    app.hotspots.asked[0][2]([MERRITT], "")
    assert offer.status == ""
    assert offer.pick(0, None) is None  # no list open, nowhere to put it
    assert len(changes) == 2


def test_asks_nothing_without_ebird_a_region_or_a_name() -> None:
    off = _App(hotspots=_Lookup(enabled=False))
    assert not _offer(off)[0].ask(CA, "Lake Merritt")
    app = _App()
    offer, _ = _offer(app)
    assert not offer.ask(None, "Lake Merritt")
    assert not offer.ask(Placement(Location("x", "Mine", None)), "Lake Merritt")
    assert not offer.ask(CA, "   ")
    assert app.hotspots.asked == off.hotspots.asked == []
    assert (offer.name, offer.status) == ("", "")


def test_only_the_latest_answer_counts() -> None:
    app = _App()
    offer, _ = _offer(app)
    offer.ask(CA, "Lake")
    offer.ask(CA, "Lake Merritt")
    app.hotspots.asked[0][2](None, "too late")
    assert (offer.name, offer.status) == ("Lake Merritt", LOOKING)
    offer.clear()
    app.hotspots.asked[1][2](None, "too late")
    assert (offer.name, offer.status) == ("", "")


def test_an_empty_answer_is_the_status_or_goes_to_the_screen() -> None:
    app = _App()
    offer, _ = _offer(app)
    offer.ask(CA, "Lake Merritt")
    app.hotspots.asked[-1][2](None, "Couldn't look up eBird hotspots: offline")
    assert offer.status == "Couldn't look up eBird hotspots: offline"

    told: list[str] = []
    offer, _ = _offer(app, told.append)
    offer.ask(CA, "Lake Merritt")
    app.hotspots.asked[-1][2]([], "")
    offer.ask(CA, "Lake Merritt")
    app.hotspots.asked[-1][2](None, "no key")
    assert told == ["No eBird hotspot matches “Lake Merritt”", "no key"]
