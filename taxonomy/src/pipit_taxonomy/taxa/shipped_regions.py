"""The regions of the regional taxonomies Scythebill ships, for copies saved before
taxonomies had a ``regions`` attribute (eBird codes; ``-US-HI`` leaves a place out).

Ported from Scythebill ``model/src/commonMain/kotlin/com/scythebill/birdlist/model/xml/``
``ShippedTaxonomyRegions.kt``.
"""

from __future__ import annotations

_BRITISH_ISLES = frozenset({"GB", "IE", "IM", "JE", "GG"})
_US_AND_CANADA = frozenset({"US", "CA", "-US-HI"})
_NORTH_AND_CENTRAL_AMERICA = frozenset({
    "US", "CA", "MX", "BM", "PM",
    "BZ", "CR", "GT", "HN", "NI", "PA", "SV",
    "AG", "AI", "AW", "BB", "BL", "BQ", "BS", "CO-SAP", "CU", "DM", "DO", "GD", "GP",
    "HT", "JM", "KN", "KY", "LC", "MF", "MQ", "MS", "PR", "TC", "TT", "VC", "VG", "VI",
})  # fmt: skip
_EUROPE = frozenset({
    "AD", "AL", "AT", "BA", "BE", "BG", "BY", "CH", "CY", "CZ", "DE", "DK", "EE", "ES",
    "FI", "FO", "FR", "GB", "GG", "GI", "GR", "HR", "HU", "IE", "IM", "IS", "IT", "JE",
    "LI", "LT", "LU", "LV", "MC", "MD", "ME", "MK", "MT", "NL", "NO", "PL", "PT", "RO",
    "RS", "RU", "SE", "SI", "SJ", "SK", "SM", "TR", "UA", "VA", "XK",
})  # fmt: skip
_SOUTHEAST_ASIA = frozenset({"BN", "ID", "KH", "LA", "MM", "MY", "PH", "SG", "TH", "TL", "VN"})

SHIPPED_REGIONS: dict[str, frozenset[str]] = {
    "AustFrogs": frozenset({"AU"}),
    "AustReptiles": frozenset({"AU"}),
    "moths-British-Isles": _BRITISH_ISLES,
    "United Kingdom Arachnids": _BRITISH_ISLES,
    "United Kingdom Bees": _BRITISH_ISLES,
    "United Kingdom Hoverflies": _BRITISH_ISLES,
    "United Kingdom Plants": _BRITISH_ISLES,
    "UK Dragonflies and Damselflies": _BRITISH_ISLES,
    "butterfliesofamerica": _NORTH_AND_CENTRAL_AMERICA,
    "namoths": _NORTH_AND_CENTRAL_AMERICA | {"-US-HI"},
    "HerpsOfUSandCanada": _US_AND_CANADA,
    "OdonataNA": _US_AND_CANADA,
    "European odonata": _EUROPE,
    "Southeast Asian Butterflies": _SOUTHEAST_ASIA,
    "Southeast Asia Reptiles": _SOUTHEAST_ASIA,
}


def shipped_regions(taxonomy_id: str) -> frozenset[str]:
    """``forTaxonomyId``: a shipped taxonomy's regions, or none for any other."""
    return SHIPPED_REGIONS.get(taxonomy_id, frozenset())
