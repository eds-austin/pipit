"""The eBird hotspot lookup both new-location flows use: off for anyone who hasn't turned eBird
on, a clear message with no key or no answer, and one request per region an hour."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qt_wait import wait_until

from pipit.ebird.api import EBirdApi, EBirdApiError
from pipit.ebird.hotspots import Hotspot
from pipit.ui.backend.dispatch import Dispatcher
from pipit.ui.backend.hotspot_lookup import NO_KEY, HotspotLookup

CSV = (Path(__file__).parents[1] / "fixtures" / "ebird" / "hotspots.csv").read_bytes()
#: Every Dispatcher made here lives for the session: a QObject freed mid-session can make
#: QML mistake a later test's object for it (see test_special_runner.py).
_KEPT: list[Any] = []


def _lookup(online: bool = True, api: EBirdApi | None = None) -> HotspotLookup:
    dispatcher = Dispatcher()
    _KEPT.append(dispatcher)
    return HotspotLookup(dispatcher, lambda: online, make_api=lambda: api,
                         run=lambda _name, fn: fn())  # fmt: skip


def _find(lookup: HotspotLookup, region: str, name: str) -> tuple[list[Hotspot] | None, str]:
    answers: list[tuple[list[Hotspot] | None, str]] = []
    lookup.find(region, name, lambda found, problem: answers.append((found, problem)))
    wait_until(lambda: bool(answers))
    return answers[0]


def test_off_unless_turned_on(qapp: object) -> None:
    assert not _lookup(online=False).enabled
    assert _lookup().enabled


def test_no_key_says_where_to_add_one(qapp: object) -> None:
    assert _find(_lookup(api=None), "US-CA", "Lake Merritt") == (None, NO_KEY)


def test_an_unreachable_ebird_says_so(qapp: object) -> None:
    def transport(_url: str, _headers: dict[str, str]) -> bytes:
        raise EBirdApiError("Could not reach eBird: offline")

    found, problem = _find(_lookup(api=EBirdApi("key", transport=transport)), "US-CA", "x")
    assert found is None
    assert problem == "Couldn't look up eBird hotspots: Could not reach eBird: offline"


def test_one_request_per_region(qapp: object) -> None:
    asked: list[str] = []

    def transport(url: str, _headers: dict[str, str]) -> bytes:
        asked.append(url)
        return CSV

    lookup = _lookup(api=EBirdApi("key", transport=transport))
    found, _ = _find(lookup, "US-CA", "Merritt")
    assert [h.location_id for h in found or []] == ["L124", "L125"]
    found, _ = _find(lookup, "US-CA", "Pergola")  # from the cache
    assert [h.location_id for h in found or []] == ["L123"]
    _find(lookup, "US-WA", "Johnston Ridge")
    assert asked == ["https://api.ebird.org/v2/ref/hotspot/US-CA?fmt=csv",
                     "https://api.ebird.org/v2/ref/hotspot/US-WA?fmt=csv"]  # fmt: skip
