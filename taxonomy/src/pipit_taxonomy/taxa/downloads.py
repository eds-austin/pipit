"""Scythebill's world taxonomies (mammals, butterflies, reptiles, amphibians, dragonflies),
downloaded from releases.scythebill.com only when you ask, as its Download world taxonomies
does (``ui/.../taxonomy/DownloadTaxonomiesDialog.java``).

Opening the dialog asks for ``taxonomy-versions.json`` (each taxonomy's ID and the name of
its current version), so each can say whether the list has it, has it up to date, or has an
older version. Downloading fetches each chosen ``.btxm`` file. Nothing is sent but the
requests themselves; nothing is asked at any other time.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

VERSIONS_URL = "https://releases.scythebill.com/taxonomies/taxonomy-versions.json"
VERSIONS_TIMEOUT_SECONDS = 10
DOWNLOAD_TIMEOUT_SECONDS = 60

#: Fetches an https URL within a timeout; returns the body, raises ``DownloadError``.
Transport = Callable[[str, float], bytes]


class DownloadError(RuntimeError):
    """The server couldn't be reached, or didn't answer usefully."""


@dataclass(frozen=True, slots=True)
class WorldTaxonomy:
    """``TaxonomyEntry``: one of Scythebill's world taxonomies."""

    id: str
    name: str
    url: str


#: ``TAXONOMIES``, in Scythebill's order, with its display names (``messages.properties``).
WORLD_TAXONOMIES = (
    WorldTaxonomy("mammal-watching", "Mammals of the World",
                  "https://releases.scythebill.com/taxonomies/mammal-watching.btxm"),
    WorldTaxonomy("WorldButterflies", "Butterflies of the World",
                  "https://releases.scythebill.com/taxonomies/WorldButterflies.btxm"),
    WorldTaxonomy("WorldReptiles", "Reptiles of the World",
                  "https://releases.scythebill.com/taxonomies/WorldReptiles.btxm"),
    WorldTaxonomy("WorldAmphibians", "Amphibians of the World",
                  "https://releases.scythebill.com/taxonomies/WorldAmphibians.btxm"),
    WorldTaxonomy("WorldOdonata", "Odonates of the World",
                  "https://releases.scythebill.com/taxonomies/WorldOdonata.btxm"),
)  # fmt: skip


def http_transport(url: str, timeout: float) -> bytes:
    if not url.startswith("https://releases.scythebill.com/"):
        raise DownloadError(f"refusing to fetch {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "Pipit"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body: bytes = response.read()
            return body
    except urllib.error.HTTPError as error:
        raise DownloadError(f"releases.scythebill.com answered {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise DownloadError(f"Could not reach releases.scythebill.com: {error}") from error


def fetch_versions(transport: Transport = http_transport) -> dict[str, str]:
    """``fetchVersions``: each taxonomy's ID and current version's name; empty when the
    server can't be asked (the dialog then offers them all, as Scythebill's does)."""
    try:
        found = json.loads(transport(VERSIONS_URL, VERSIONS_TIMEOUT_SECONDS))
    except (DownloadError, ValueError):
        return {}
    if not isinstance(found, dict):
        return {}
    return {str(key): str(value) for key, value in found.items() if isinstance(value, str)}


def download(taxonomy: WorldTaxonomy, transport: Transport = http_transport) -> bytes:
    """The taxonomy's ``.btxm`` file."""
    return transport(taxonomy.url, DOWNLOAD_TIMEOUT_SECONDS)


@dataclass(frozen=True, slots=True)
class Offer:
    """A row of the dialog (``applyVersions``): whether it can be chosen, and its status."""

    taxonomy: WorldTaxonomy
    enabled: bool
    status: str  # "", "Already up to date", "Updated version available: NAME", "Not installed"


def offers(versions: Mapping[str, str], installed: Mapping[str, str], *,
           checked: bool) -> list[Offer]:  # fmt: skip
    """``applyVersions``: ``installed`` is the list's own taxonomies (ID: name); ``checked``
    is whether the versions were asked for. A taxonomy whose name is the current version's
    is up to date and can't be chosen; an older one can be updated; one not in the list says
    so, once the versions were asked for."""
    found = []
    for taxonomy in WORLD_TAXONOMIES:
        current = versions.get(taxonomy.id)
        existing = installed.get(taxonomy.id)
        if existing is not None and current is not None and existing == current:
            found.append(Offer(taxonomy, False, "Already up to date"))
        elif existing is not None and current is not None:
            found.append(Offer(taxonomy, True, f"Updated version available: {current}"))
        else:
            status = "Not installed" if existing is None and checked else ""
            found.append(Offer(taxonomy, True, status))
    return found
