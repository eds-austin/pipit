"""Scythebill's three one-time upgrades for eBird's late-2026 places, on a stored list.

- ``CountryNames2026`` (``FixMultipleCountryNames2026``): new names for states in Spain, Poland
  and Venezuela.
- ``EBirdLate2026States``: Phatthaya (TH-S) is no longer a Thai state, so it becomes a city of
  the user's inside Chon Buri (TH-20). Denmark's five regions (DK-81 to DK-85) were replaced by
  thirteen that don't nest in them, so the old ones become places of the user's, without a code,
  keeping their names, places and sightings.
- ``EBird2026UkAndIrelandCounties``: four Irish counties take new codes, six English and Northern
  Irish ones new names, and six that each straddle two of eBird's counties lose their code. A
  place of the user's anywhere inside Cornwall that's named for the whole Isles of Scilly becomes
  the new built-in county.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata

from pipit.domain.locations import PredefinedLocations
from pipit.storage import location_ops as ops
from pipit.storage.place_steps import (
    by_code,
    ensure,
    possibly_creating,
    recode,
    remove_codes,
    rename,
    replace,
    without_code,
)

COUNTRY_NAMES_2026 = "CountryNames2026"
EBIRD_LATE_2026_STATES = "EBirdLate2026States"
UK_AND_IRELAND_COUNTIES = "EBird2026UkAndIrelandCounties"

#: eBird code -> new name.
STATE_RENAMES = {
    "ES-IB": "Illes Balears", "ES-VC": "Comunitat Valenciana", "PL-DS": "Dolnośląskie",
    "PL-LD": "Łódzkie", "PL-MA": "Małopolskie", "PL-SK": "Świętokrzyskie", "PL-SL": "Śląskie",
    "PL-WN": "Warmińsko-mazurskie", "VE-X": "La Guaira",
}  # fmt: skip
PHATTHAYA_CODE = "TH-S"
CHON_BURI_CODE = "TH-20"
FORMER_DENMARK_REGION_CODES = ("DK-81", "DK-82", "DK-83", "DK-84", "DK-85")
#: Galway, Dublin, Cork and Tipperary: old code -> new code.
IRELAND_RECODES = {"IE-C-G": "IE-C-GY", "IE-L-D": "IE-L-DN", "IE-M-CO": "IE-M-CK",
                   "IE-M-TA": "IE-M-TY"}  # fmt: skip
COUNTY_RENAMES = {
    "GB-ENG-CHS": "Cheshire and Wirral", "GB-ENG-ERY": "East Yorkshire",
    "GB-ENG-LAN": "Lancashire and North Merseyside", "GB-ENG-MAN": "Greater Manchester",
    "GB-NIR-DRY": "Derry/Londonderry", "GB-NIR-OMH": "Tyrone",
}  # fmt: skip
#: Tyne and Wear, Halton, Merseyside, Stockton-on-Tees, Belfast, Newry and Mourne.
REMOVED_COUNTY_CODES = ("GB-ENG-GAT", "GB-ENG-HAL", "GB-ENG-KWL", "GB-ENG-STT", "GB-NIR-BFS",
                        "GB-NIR-NYM")  # fmt: skip
CORNWALL_CODE = "GB-ENG-CON"
ISLES_OF_SCILLY_CODE = "GB-ENG-IOS"
#: Names for the whole islands, as ``_normalized`` gives them.
ISLES_OF_SCILLY_NAMES = frozenset({"isles of scilly", "islands of scilly", "scilly",
                                   "scilly isles", "scilly islands"})  # fmt: skip
_PARENTHESIZED = re.compile(r"\([^)]*\)")


def country_names_2026(connection: sqlite3.Connection, _predefined: PredefinedLocations) -> bool:
    """``FixMultipleCountryNames2026.upgrade``; True if the list changed."""
    return rename(connection, STATE_RENAMES)


def ebird_late_2026_states(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    """``EBirdLate2026States.upgrade``; True if the list changed."""
    changed = _thailand(connection, predefined)
    changed |= remove_codes(connection, FORMER_DENMARK_REGION_CODES)
    return changed


def uk_and_ireland_counties(connection: sqlite3.Connection,
                            predefined: PredefinedLocations) -> bool:  # fmt: skip
    """``EBird2026UkAndIrelandCounties.upgrade``; True if the list changed."""
    changed = recode(connection, predefined, IRELAND_RECODES)
    changed |= rename(connection, COUNTY_RENAMES)
    changed |= remove_codes(connection, REMOVED_COUNTY_CODES)
    changed |= _isles_of_scilly(connection, predefined)
    return changed


def _thailand(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    changed = False
    for old in by_code(connection, PHATTHAYA_CODE):
        phatthaya = without_code(connection, old, place_type="city")
        chon_buri = possibly_creating(connection, predefined, CHON_BURI_CODE)
        if chon_buri is not None:
            ops.move_location(connection, phatthaya, ensure(connection, chon_buri))
        changed = True
    return changed


def _isles_of_scilly(connection: sqlite3.Connection, predefined: PredefinedLocations) -> bool:
    changed = False
    for cornwall in by_code(connection, CORNWALL_CODE):
        for scilly in _scilly_places(connection, cornwall):
            county = possibly_creating(connection, predefined, ISLES_OF_SCILLY_CODE)
            if county is None:
                return changed
            replace(connection, county, scilly)
            changed = True
    return changed


def _scilly_places(connection: sqlite3.Connection, parent: int) -> list[int]:
    """Every place inside ``parent`` named for the whole Isles of Scilly, not looking inside
    those it finds."""
    found = []
    for child in ops.children(connection, parent):
        if child.ebird_code is None and _normalized(child.name) in ISLES_OF_SCILLY_NAMES:
            found.append(child.row)
        else:
            found += _scilly_places(connection, child.row)
    return found


def _normalized(name: str) -> str:
    """``normalizeName``: lower case, without anything in parentheses, accents or punctuation,
    a leading "the" or a trailing "Cornwall"."""
    decomposed = unicodedata.normalize("NFD", name)
    text = "".join(c for c in decomposed if not unicodedata.category(c).startswith("M"))
    text = _PARENTHESIZED.sub(" ", text).lower()
    letters = "".join(c if unicodedata.category(c).startswith("L") else " " for c in text)
    return " ".join(letters.split()).removeprefix("the ").removesuffix(" cornwall")
