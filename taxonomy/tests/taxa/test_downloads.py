"""Scythebill's world taxonomies, as its Download world taxonomies dialog offers them
(``applyVersions``), against a fake server: nothing here touches the network."""

from __future__ import annotations

import json

import pytest

from pipit_taxonomy.taxa.downloads import (
    VERSIONS_URL,
    WORLD_TAXONOMIES,
    DownloadError,
    download,
    fetch_versions,
    http_transport,
    offers,
)


def test_versions_are_asked_for_and_bad_answers_are_empty() -> None:
    asked: list[tuple[str, float]] = []

    def transport(url: str, timeout: float) -> bytes:
        asked.append((url, timeout))
        return json.dumps({"mammal-watching": "Mammal Watching Sep. 2025", "x": 1}).encode()

    assert fetch_versions(transport) == {"mammal-watching": "Mammal Watching Sep. 2025"}
    assert asked == [(VERSIONS_URL, 10)]

    def failing(url: str, timeout: float) -> bytes:
        raise DownloadError("no network")

    assert fetch_versions(failing) == {}
    assert fetch_versions(lambda url, timeout: b"not json") == {}
    assert fetch_versions(lambda url, timeout: b"[1, 2]") == {}


def test_offers_say_what_the_list_has() -> None:
    """Up to date (not offered), an older version (offered, with the new name), not in the
    list; without versions (the server didn't answer) every one is offered, unlabelled."""
    versions = {"mammal-watching": "Mammals 2025", "WorldButterflies": "Butterflies 2025"}
    installed = {"mammal-watching": "Mammals 2025", "WorldButterflies": "Butterflies 2020"}
    found = {offer.taxonomy.id: offer for offer in offers(versions, installed, checked=True)}
    assert [offer.taxonomy.id for offer in found.values()] == [t.id for t in WORLD_TAXONOMIES]
    assert (found["mammal-watching"].enabled, found["mammal-watching"].status) == (
        False, "Already up to date")  # fmt: skip
    assert found["WorldButterflies"].enabled
    assert found["WorldButterflies"].status == "Updated version available: Butterflies 2025"
    assert (found["WorldReptiles"].enabled, found["WorldReptiles"].status) == (
        True, "Not installed")  # fmt: skip
    unknown = offers({}, installed, checked=False)
    assert all(offer.enabled and offer.status == "" for offer in unknown)


def test_downloads_are_from_releases_only() -> None:
    fetched: list[str] = []
    assert download(WORLD_TAXONOMIES[0], lambda url, timeout: fetched.append(url) or b"x") == b"x"
    assert fetched == ["https://releases.scythebill.com/taxonomies/mammal-watching.btxm"]
    with pytest.raises(DownloadError):
        http_transport("https://example.com/other.btxm", 1)
