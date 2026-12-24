"""Write tests/fixtures/bsxm/places_2026.bsxm: a made-up Clements 2026 list, saved before eBird's
late-2026 places, using every place that Scythebill's three upgrades for them change
(CountryNames2026, EBirdLate2026States and EBird2026UkAndIrelandCounties).

It's the empty list Scythebill creates (new_list.scythebill.bsxm), without those upgrades, with:
- every renamed state and county; one whose new name a user's place beside it already has (they
  become one), and one where a place inside both has the same name (Scythebill leaves it alone);
- the four recoded Irish counties, with places inside, and one new county already there;
- every place that loses its code: Denmark's regions, Phatthaya (with a user's Phatthaya already
  inside Chon Buri) and the counties of England and Northern Ireland;
- user's places that the new built-in ones replace: Fyn and Kobenhavn in Denmark, and three for
  the whole Isles of Scilly in Cornwall (one nested; two with a St Agnes), beside a place that
  only sounds like them;
- a sighting and a visit at every place, two visits that meet when their places become one, a
  trip and a custom checklist at places that change.

    python -I tools/oracle/make_places_2026_fixture.py
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

BSXM = Path(__file__).parents[2] / "tests" / "fixtures" / "bsxm"
LATE_2026 = ("CountryNames2026", "EBirdLate2026States", "EBird2026UkAndIrelandCounties")


@dataclass
class Place:
    name: str
    code: str | None = None
    kind: str = "location"
    children: list[Place] = field(default_factory=list)


def state(code: str, name: str, *children: Place) -> Place:
    return Place(name, code, "state", list(children))


def county(code: str, name: str, *children: Place) -> Place:
    return Place(name, code, "county", list(children))


def own(name: str, *children: Place, kind: str = "location") -> Place:
    return Place(name, None, kind, list(children))


#: What to put inside each place of the empty list, by its ID.
PLACES = {
    "_ct_spain": [state("ES-IB", "Illes Baleares", own("Albufera")),
                  state("ES-VC", "Valenciana, Comunidad", own("El Hondo")),
                  own("Comunitat Valenciana", own("Albufera de Valencia"))],
    "_ct_poland": [state("PL-DS", "Dolnoslaskie"), state("PL-LD", "Lódzkie", own("Jeziorsko")),
                   state("PL-MA", "Malopolskie", own("Tatry")),
                   own("Małopolskie", own("Tatry")),  # both have a Tatry: left alone
                   state("PL-SK", "Swietokrzyskie"), state("PL-SL", "Slaskie"),
                   state("PL-WN", "Warminsko-mazurskie", own("Łuknajno"))],
    "_ct_venezu": [state("VE-X", "Vargas", own("Junquito"))],
    "_ct_thaila": [state("TH-S", "Phatthaya", own("Jomtien Beach"), own("Pier")),
                   state("TH-20", "Chon Buri", own("Phatthaya", own("Pier"), kind="town"))],
    "_ct_denmar": [state("DK-81", "Region Nordjylland", own("Skagen")),
                   state("DK-82", "Region Midtjylland", own("Aarhus", kind="town")),
                   state("DK-83", "Region Syddanmark"), state("DK-84", "Region Hovedstaden"),
                   state("DK-85", "Region Sjælland", own("Gedser")),
                   own("Fyn", own("Bagenkop")), own("Kobenhavn")],
    "_ct_irelan": [
        state("IE-C", "Connaught", county("IE-C-G", "Galway", own("Clifden", kind="town"))),
        state("IE-L", "Leinster", county("IE-L-D", "Dublin", own("Bull Island"), own("Howth"))),
        state("IE-M", "Munster", county("IE-M-CO", "Cork", own("Cape Clear")),
              county("IE-M-TA", "Tipperary"), county("IE-M-KY", "Kerry"))],
    "_scyco_GB-ENG": [
        county("GB-ENG-CHS", "Cheshire", own("Hilbre")),
        county("GB-ENG-ERY", "East Riding of Yorkshire", own("Spurn")),
        county("GB-ENG-LAN", "Lancashire", own("Leighton Moss")),
        county("GB-ENG-MAN", "Manchester"),
        own("Greater Manchester", own("Pennington Flash"), kind="county"),
        county("GB-ENG-GAT", "Tyne and Wear", own("Whitburn")),
        county("GB-ENG-HAL", "Halton"),
        county("GB-ENG-KWL", "Merseyside", own("Seaforth")),
        county("GB-ENG-STT", "Stockton-on-Tees"),
        county("GB-ENG-CON", "Cornwall", own("Scilly", own("St Agnes", own("Troytown"))),
               own("Islands", own("The Scilly Islands (Cornwall)", own("St Agnes"), own("Tresco")),
                   own("St Mary's")),
               own("Isles of Scilly, Cornwall"), own("Scilly ferry terminal")),
    ],
    "_scyco_GB-NIR": [
        county("GB-NIR-DRY", "Derry", own("Lough Foyle")),
        county("GB-NIR-OMH", "Omagh"),
        own("Tyrone", own("Lough Fea")),
        county("GB-NIR-BFS", "Belfast", own("Belfast Lough")),
        county("GB-NIR-NYM", "Newry and Mourne"),
    ],
}  # fmt: skip
TAXA = ("spAnaspla", "spAnasrub", "spArdeaalb", "spOxyurjam")


def _xml(place: Place, indent: str, ids: list[str]) -> list[str]:
    if place.code is None:
        base = re.sub("[^a-z]", "", place.name.lower())[:8]
        xml_id, n = base, 1
        while xml_id in ids:
            xml_id, n = f"{base}{n}", n + 1
    else:
        xml_id = f"_scyco_{place.code}"
    ids.append(xml_id)
    code = "" if place.code is None else f' ebirdCode="{place.code}"'
    start = f"{indent}<{place.kind} id={quoteattr(xml_id)} name={quoteattr(place.name)}{code}"
    if not place.children:
        return [start + "/>"]
    lines = [start + ">"]
    for child in place.children:
        lines += _xml(child, indent + "  ", ids)
    return [*lines, f"{indent}</{place.kind}>"]


def build(text: str) -> str:
    ids: list[str] = []
    out: list[str] = []
    for line in text.split("\n"):
        if any(f">{name}<" in line for name in LATE_2026):
            continue
        found = re.match(r'( *)<(country|state) id="([^"]+)".*/>$', line)
        if found is None or found.group(3) not in PLACES:
            out.append(line)
            continue
        out.append(line[:-2] + ">")
        for place in PLACES[found.group(3)]:
            out += _xml(place, found.group(1) + "  ", ids)
        out.append(f"{found.group(1)}</{found.group(2)}>")
    days = [f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(len(ids))]
    where = list(zip(ids, days, strict=True))
    # Two visits that meet when their places become one: only one can stay.
    where += [("scilly", "2026-11-01"), ("thescill", "2026-11-01")]
    records = ['  <trip id="week" loc="_scyco_DK-84" startDate="2026-10-01" endDate="2026-10-08" '
               'name="A week"/>']  # fmt: skip
    records += [f'  <sighting taxon="{TAXA[i % 4]}" loc="{xml_id}" date="{day}" time="08:00" '
                f'count="{1 + i % 9}"/>' for i, (xml_id, day) in enumerate(where)]  # fmt: skip
    records.append('  <sighting taxon="spAnaspla" loc="_scyco_DK-84" date="2026-10-02" '
                   'trip="week"/>')  # fmt: skip
    records += ['  <checklist loc="_scyco_GB-ENG-KWL">', '    <entry taxon="spAnaspla"/>',
                "  </checklist>"]  # fmt: skip
    for xml_id, day in where:
        records += [f'  <visit-info loc="{xml_id}" date="{day}" time="08:00" '
                    'observationType="historical">', f"    <comments>At {xml_id}</comments>",
                    "  </visit-info>"]  # fmt: skip
    at = out.index("  </locations>") + 1
    out[at:at] = records
    return "\n".join(out)


if __name__ == "__main__":
    source = (BSXM / "new_list.scythebill.bsxm").read_text(encoding="utf-8")
    (BSXM / "places_2026.bsxm").write_text(build(source), encoding="utf-8")
