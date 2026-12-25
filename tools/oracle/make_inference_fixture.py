"""Write tests/fixtures/bsxm/inference.bsxm, a made-up list for trip inference, and its cases
(tests/fixtures/oracle/inference/cases.json) for tools/oracle/InferenceOracle.java.

It's the empty list Scythebill creates, with places that have coordinates, places that only the
map can place (built-in countries, states and counties), and places with neither. Home is San
Francisco (2008 to 2013), then Seattle. Between days near home, a seeded random generator adds
trips: some crossing borders or regions, some with gaps, some only "somewhere in" a big place,
some seen on one visit only. There are saved trips (with and without a place, partly dated, or
with only undated sightings attached), and sightings dated to a month or a year.

Each case is the list's preferences with other settings, and whether the units are miles.

    python -I tools/oracle/make_inference_fixture.py
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import quoteattr

FIXTURES = Path(__file__).parents[2] / "tests" / "fixtures"
PREFERENCES = "com.scythebill.birdlist.ui.panels.trips.TripInferencePreferences"

#: ID: (parent, type, name, eBird code, position)
Place = tuple[str, str, str, str | None, tuple[float, float] | None]
PLACES: dict[str, Place] = {
    # Home, and around it
    "sfco": ("_usst_califo", "county", "San Francisco", "US-CA-075", None),
    "ggpark": ("sfco", "park", "Golden Gate Park", None, (37.7694, -122.4862)),
    "lakmer": ("sfco", "location", "Lake Merced", None, (37.7280, -122.4934)),
    "sfoff": ("sfco", "location", "Offshore", None, None),
    "marin": ("_usst_califo", "county", "Marin", "US-CA-041", None),
    "ptreyes": ("marin", "park", "Point Reyes", None, (38.0420, -122.9880)),
    "montco": ("_usst_califo", "county", "Monterey", "US-CA-053", None),
    "mosslan": ("montco", "town", "Moss Landing", None, (36.8044, -121.7869)),
    "somewhere": ("_usst_califo", "location", "Somewhere", None, None),
    "kingco": ("_usst_washin", "county", "King", "US-WA-033", None),
    "discov": ("kingco", "park", "Discovery Park", None, (47.6573, -122.4066)),
    "marymoor": ("kingco", "park", "Marymoor Park", None, (47.6627, -122.1140)),
    "skagit": ("_usst_washin", "county", "Skagit", "US-WA-057", None),
    "fir": ("skagit", "location", "Fir Island", None, None),
    # Elsewhere in the country
    "impco": ("_usst_califo", "county", "Imperial", "US-CA-025", None),
    "salton": ("impco", "park", "Salton Sea", None, None),
    "inyo": ("_usst_califo", "county", "Inyo", "US-CA-027", None),
    "deathval": ("inyo", "park", "Death Valley", None, (36.4614, -116.8656)),
    "okanogan": ("_usst_washin", "county", "Okanogan", "US-WA-047", None),
    "malheur": ("_usst_oregon", "park", "Malheur", None, (43.2650, -118.8430)),
    "ruby": ("_usst_nevada", "location", "Ruby Lake", None, None),
    "kauai": ("_usst_hawaii", "location", "Kauai", None, (22.0964, -159.5261)),
    # Abroad
    "bc": ("_ct_canada", "state", "British Columbia", "CA-BC", None),
    "reifel": ("bc", "park", "Reifel", None, (49.0980, -123.1790)),
    "sabah": ("_ct_malays", "state", "Sabah", "MY-12", None),
    "kinabalu": ("sabah", "park", "Kinabalu", None, (6.0057, 116.5430)),
    "sarawak": ("_ct_malays", "state", "Sarawak", "MY-13", None),
    "cusco": ("_ct_peru", "state", "Cusco", "PE-CUS", None),
    "manu": ("cusco", "park", "Manu", None, (-12.2570, -71.5790)),
    "pichincha": ("_ct_ecuado", "state", "Pichincha", "EC-P", None),
    "mindo": ("pichincha", "town", "Mindo", None, (-0.0500, -78.7720)),
    "taveuni": ("_ct_fiji", "location", "Taveuni", None, (-16.8500, -179.9700)),
    "vanua": ("_ct_fiji", "location", "Vanua Levu", None, (-16.6000, 179.2000)),
    "camargue": ("_ct_france", "location", "Camargue", None, (43.5000, 4.5000)),
    "texel": ("_ct_nether", "location", "Texel", None, None),
    "mahe": ("_ct_seyche", "location", "Mahé", None, None),
    "norfolk": ("_ct_unikin", "location", "Norfolk", None, (52.9500, 0.8500)),
    "highsea": ("_ct_higsea2", "location", "Out at sea", None, None),
}  # fmt: skip
#: Where a day near home is spent; mostly inside the home county, so that it becomes home.
NEAR = {
    "sfco": ["ggpark"] * 5 + ["lakmer"] * 5 + ["sfoff", "ptreyes", "mosslan", "somewhere",
                                               "_usst_califo"],
    "kingco": ["discov"] * 5 + ["marymoor"] * 4 + ["fir", "_usst_washin"],
}  # fmt: skip
#: The legs of each kind of trip: places seen for a few days, one after another.
TRIPS = [
    ["salton"], ["deathval", "salton"], ["malheur"], ["malheur", "ruby"], ["okanogan"],
    ["kauai"], ["reifel"], ["bc", "okanogan"], ["kinabalu"], ["kinabalu", "sarawak"],
    ["manu"], ["manu", "mindo"], ["taveuni", "vanua"], ["camargue", "texel"], ["texel"],
    ["norfolk", "mahe"], ["mahe"], ["_ct_icelan"], ["_ct_kenya", "mahe"], ["highsea"],
    ["_ct_unikin", "norfolk"], ["ggpark"], ["deathval"], ["_usst_nevada"], ["kinabalu", "manu"],
]  # fmt: skip
SAVED_TRIPS = [
    '<trip id="borneo" loc="_ct_malays" startDate="2009-09-01" endDate="2009-09-30" '
    'name="Borneo"/>',
    '<trip id="spring" startDate="2012-04" endDate="2012-05" name="Spring"/>',
    '<trip id="kenya" loc="_ct_kenya" startDate="2016" endDate="2016" name="Kenya"/>',
    '<trip id="attached" loc="mindo" startDate="2018-02-01" endDate="2018-02-02" name="Mindo"/>',
]


def _own(**settings: object) -> str:
    return json.dumps({PREFERENCES: settings}, indent=2)


CASES = [
    {"name": "default", "preferences": None, "miles": False},
    {"name": "miles", "preferences": None, "miles": True},
    {"name": "short", "preferences": _own(dayTripKilometers=60.123456), "miles": False},
    {"name": "far", "preferences": _own(dayTripKilometers=700), "miles": True},
    {"name": "own_areas", "miles": False, "preferences": _own(
        homeAreas=[{"locationId": "ggpark", "start": "2008-01", "end": "2010-06"},
                   {"locationId": "_usst_washin", "start": "2015-01"},
                   {"locationId": "_ct_unikin", "start": "2016-01", "end": "2016-12"}],
        hiddenDates=["2010-07-04"])},
    {"name": "no_home_then", "miles": False, "preferences": _own(
        homeAreas=[{"locationId": "taveuni", "start": "2008-01"}])},
    {"name": "unreadable", "miles": False, "preferences": _own(
        homeAreas=[{"locationId": "kingco", "start": "2008"},
                   {"locationId": "gone", "start": "2008-01", "end": "2008-12"},
                   {"locationId": "kingco", "start": "2012-06", "end": "2012-01"},
                   {"start": "2009-01"}],
        hiddenDates=["2010-02-30", "soon"])},
]  # fmt: skip


def _location(xml_id: str, indent: str) -> list[str]:
    _, kind, name, code, at = PLACES[xml_id]
    line = f"{indent}<{kind} id={quoteattr(xml_id)} name={quoteattr(name)}"
    line += "" if code is None else f' ebirdCode="{code}"'
    line += "" if at is None else f' lat="{at[0]:.7f}" long="{at[1]:.7f}"'
    inside = [each for child in PLACES if PLACES[child][0] == xml_id
              for each in _location(child, indent + "  ")]  # fmt: skip
    return [f"{line}>", *inside, f"{indent}</{kind}>"] if inside else [f"{line}/>"]


def _sightings() -> list[str]:
    chance = random.Random(124)
    rows: list[str] = []

    def see(place: str, when: str, extra: str = "") -> None:
        rows.append(f'  <sighting taxon="spAnaspla" loc="{place}" date="{when}"{extra}/>')

    def outing(place: str, day: date) -> None:
        see(place, day.isoformat())
        if chance.random() < 0.3:  # a second visit
            see(place, day.isoformat(), ' time="15:30"')

    day = date(2008, 1, 5)
    while day < date(2020, 1, 1):
        home = "sfco" if day < date(2014, 1, 1) else "kingco"
        for _ in range(chance.randint(4, 10)):
            outing(chance.choice(NEAR[home]), day)
            day += timedelta(days=chance.randint(1, 6))
        if chance.random() < 0.5:
            for place in chance.choice(TRIPS):
                for _ in range(chance.randint(1, 6)):
                    outing(place, day)
                    if chance.random() < 0.1:  # two places in a day
                        outing(chance.choice([*NEAR[home], place]), day)
                    day += timedelta(days=chance.choice([1, 1, 1, 1, 2, 3, 5]))
                if chance.random() < 0.15:
                    day += timedelta(days=chance.randint(5, 18))
    see("kinabalu", "2011-03")
    see("kinabalu", "2011")
    see("mindo", "2018-02-20", ' trip="attached"')  # outside the trip's own dates
    chance.shuffle(rows)
    return rows


def build(text: str) -> str:
    out: list[str] = []
    for line in text.split("\n"):
        parent = line.split('id="', 1)[1].split('"', 1)[0] if ' id="' in line else ""
        inside = [child for child in PLACES if PLACES[child][0] == parent]
        indent = line[: len(line) - len(line.lstrip())]
        lines = [each for child in inside for each in _location(child, indent + "  ")]
        if not lines:
            out.append(line)
        elif line.endswith("/>"):
            kind = line.lstrip()[1:].split(" ", 1)[0]
            out += [line[:-2] + ">", *lines, f"{indent}</{kind}>"]
        else:
            out += [line, *lines]
    at = out.index("  </locations>") + 1
    out[at:at] = [*(f"  {trip}" for trip in SAVED_TRIPS), *_sightings()]
    return "\n".join(out)


if __name__ == "__main__":
    source = (FIXTURES / "bsxm" / "new_list.scythebill.bsxm").read_text(encoding="utf-8")
    (FIXTURES / "bsxm" / "inference.bsxm").write_text(build(source), encoding="utf-8")
    cases = FIXTURES / "oracle" / "inference" / "cases.json"
    cases.parent.mkdir(parents=True, exist_ok=True)
    cases.write_text(json.dumps(CASES, indent=1) + "\n", encoding="utf-8")
