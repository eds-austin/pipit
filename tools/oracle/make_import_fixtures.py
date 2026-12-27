"""Write the made-up eBird "My Data" exports that tools/oracle/ImportOracle.java and Pipit's
import tests read, and their cases:

- ``my_data.csv``: checklists in California, Costa Rica and England, with every protocol,
  groups, forms and subspecies, "sp.", slash and hybrid names, repeated rows, a name eBird
  doesn't use, places Scythebill builds in (grouped names, built-in counties, a county the
  list already has under another name), photos, breeding codes and comments that need quoting.
  Its Costa Rica checklist repeats one of tests/fixtures/bsxm/trip_report.bsxm's visits, so
  importing it there (as ``trip_report.no_observers.bsxm``, written here without the list's
  observers) finds duplicates and dates the list already has; importing it into the list
  with its observers asks who saw them, and finds them at other places.
- ``my_data_hours.csv``: an older export, with durations in hours and "Species Comments".
- ``my_data_bad_date.csv``: a date eBird would never write, which stops the import.
- ``coordinates.scythebill.csv``: Scythebill CSV whose country is missing or isn't one, with
  coordinates to find it by and without (``COORDINATE_ROWS``).
- ``observers.scythebill.csv``: Scythebill CSV naming observers (``OBSERVER_ROWS``).
- ``freeform.scythebill.csv``, ``freeform_rules.scythebill.csv``,
  ``freeform_places_2026.scythebill.csv`` (``FREEFORM_PLACES_2026_ROWS``) and
  ``freeform_unplaced.scythebill.csv``: Scythebill CSV with places only as handwritten text
  (``FREEFORM_ROWS``, ``FREEFORM_RULES_ROWS``, ``FREEFORM_UNPLACED_ROWS``).
- ``freeform_coordinates.scythebill.csv`` and
  ``freeform_coordinates_unplaced.scythebill.csv``: handwritten places that name no known
  place, with coordinates to place them by (``FREEFORM_COORDINATES_ROWS``) and without, where
  nothing is found, or where the species contradict them
  (``FREEFORM_COORDINATES_UNPLACED_ROWS``).
- ``taxonomies.scythebill.csv``, ``avilist.scythebill.csv`` and
  ``mammals_only.scythebill.csv``: Scythebill CSV with a Taxonomy column, naming several
  taxonomies or one (``TAXONOMY_ROWS``, ``AVILIST_ROWS``, ``MAMMALS_ONLY_ROWS``), for
  ``tests/fixtures/bsxm/visits_mammals.bsxm`` and its test-mammals.

``locations_seen.csv`` is a life list with a column of ticks for each of several locations, some
inside others (``LOCATIONS_SEEN``); ``locations_guessed.csv`` is one whose headers say which
(``LOCATIONS_GUESSED``); ``yard_list.csv`` has ticks for new locations (``YARD_LIST``);
and ``lumped_names.csv`` has names that are other species at some of them (``LUMPED_NAMES``).
``sheet*`` are ``make_spreadsheet_fixtures.py``'s.

``trip_report.scythebill.csv`` and ``trip_report.no_observers.scythebill.csv`` are the two
lists' Save as Scythebill CSV (``tools/oracle/export_scythebill_csv.py``), not written here.

    python -I tools/oracle/make_import_fixtures.py tests/fixtures/imports
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

NEW = "../bsxm/new_list.scythebill.bsxm"
MAMMALS = "../bsxm/visits_mammals.bsxm"
TRIPS = "../bsxm/trip_report.no_observers.bsxm"
OBSERVED = "../bsxm/trip_report.bsxm"
HEADER = [
    "Submission ID", "Common Name", "Scientific Name", "Taxonomic Order", "Count",
    "State/Province", "County", "Location ID", "Location", "Latitude", "Longitude", "Date",
    "Time", "Protocol", "Duration (Min)", "All Obs Reported", "Distance Traveled (km)",
    "Area Covered (ha)", "Number of Observers", "Breeding Code", "Observation Details",
    "Checklist Comments", "ML Catalog Numbers",
]  # fmt: skip

TRAVELING = "eBird - Traveling Count"
STATIONARY = "eBird - Stationary Count"
CASUAL = "eBird - Casual Observation"
AREA = "eBird - Exhaustive Area Count"
PELAGIC = "eBird Pelagic Protocol"
HISTORICAL = "Historical"
BANDING = "eBird--Banding Protocol"
NOCTURNAL = "eBird - Nocturnal Flight Call Count"


class Checklist:
    """One eBird checklist's columns; ``species`` adds its rows."""

    def __init__(self, submission: str, region: str, county: str, location_id: str,  # noqa: PLR0917
                 location: str, latitude: str, longitude: str, date: str, time: str,
                 protocol: str, duration: str = "", complete: str = "1",
                 distance: str = "", area: str = "", observers: str = "1",
                 comments: str = "") -> None:  # fmt: skip
        self.columns = {
            "Submission ID": submission, "State/Province": region, "County": county,
            "Location ID": location_id, "Location": location, "Latitude": latitude,
            "Longitude": longitude, "Date": date, "Time": time, "Protocol": protocol,
            "Duration (Min)": duration, "All Obs Reported": complete,
            "Distance Traveled (km)": distance, "Area Covered (ha)": area,
            "Number of Observers": observers, "Checklist Comments": comments,
        }  # fmt: skip
        self.rows: list[dict[str, str]] = []

    def species(self, common: str, scientific: str, count: str, *, order: str = "1",
                breeding: str = "", details: str = "", photos: str = "") -> Checklist:  # fmt: skip
        self.rows.append(
            {
                **self.columns,
                "Common Name": common,
                "Scientific Name": scientific,
                "Taxonomic Order": order,
                "Count": count,
                "Breeding Code": breeding,
                "Observation Details": details,
                "ML Catalog Numbers": photos,
            }
        )
        return self


def my_data() -> list[Checklist]:
    madrona = ("US-CA", "Los Angeles", "L1001", "Madrona Marsh Preserve", "33.8250",
               "-118.3410")  # fmt: skip
    morning = Checklist("S1001", *madrona, "2024-04-13", "07:15 AM", TRAVELING, "95", "1",
                        "2.1", "", "2", "Windy, \"cool\" morning")  # fmt: skip
    morning.species("Mallard", "Anas platyrhynchos", "4")
    morning.species("Anna's Hummingbird", "Calypte anna", "2", breeding="NY Nest with Young (NY)",
                    photos="612345 612346")  # fmt: skip
    morning.species("Song Sparrow (California Coast)", "Melospiza melodia [heermanni Group]",
                    "3")  # fmt: skip
    morning.species("California Scrub-Jay", "Aphelocoma californica", "X")
    morning.species("Black Phoebe", "Sayornis nigricans", "1",
                    details="Flycatching over the pond, then \"chip\" calls")  # fmt: skip
    morning.species("duck sp.", "Anatidae sp.", "2")
    morning.species("Greater/Lesser Yellowlegs", "Tringa melanoleuca/flavipes", "1")
    morning.species("Mallard x American Black Duck (hybrid)", "Anas platyrhynchos x rubripes",
                    "1")  # fmt: skip
    morning.species("Mallard", "Anas platyrhynchos", "2", details="A second flock")
    afternoon = Checklist("S1002", *madrona, "2024-04-13", "04:30 PM", STATIONARY, "30", "1",
                          "", "", "1")  # fmt: skip
    afternoon.species("House Finch", "Haemorhous mexicanus", "5")
    afternoon.species("Rock Pigeon (Feral Pigeon)", "Columba livia (Feral Pigeon)", "12")
    afternoon.species("Mallard (Domestic type)", "Anas platyrhynchos (Domestic type)", "3")
    ballona = Checklist("S1003", "US-CA", "Los Angeles", "L1002",
                        "Ballona Wetlands--Freshwater Marsh", "33.9688", "-118.4290",
                        "2024-04-14", "", TRAVELING, "60", "1", "1.5")  # fmt: skip
    ballona.species("Snowy Egret", "Egretta thula", "2")
    ballona.species("Western Gull", "Larus occidentalis", "10")
    ballona.species("Pinkish Warbler", "Setophaga rosea", "1", details="Not a real bird")
    backyard = Checklist("S1004", "US-CA", "Orange", "L1003", "Backyard", "33.6600",
                         "-117.9000", "2024-04-15", "08:00 AM", CASUAL, "", "0")  # fmt: skip
    backyard.species("Dark-eyed Junco (Oregon)", "Junco hyemalis [oreganus Group]", "1")
    backyard.species("Red-tailed Hawk", "Buteo jamaicensis", "1", breeding="F Flyover (F)")
    marin = Checklist("S1005", "US-CA", "Marin", "L1004", "Muir Woods", "37.8970",
                      "-122.5810", "2024-04-20", "10:00 AM", AREA, "45", "1", "", "2.5",
                      "3")  # fmt: skip
    marin.species("Steller's Jay", "Cyanocitta stelleri", "2")
    marin.species("Yellow-rumped Warbler (Audubon's)", "Setophaga coronata auduboni", "4")
    pelagic = Checklist("S1006", "US-CA", "", "L1005", "Pelagic--Monterey Bay", "36.8000",
                        "-122.0000", "2024-04-21", "07:00 AM", PELAGIC, "240", "1",
                        "35.4", "", "20")  # fmt: skip
    pelagic.species("Western Gull", "Larus occidentalis wymani", "30")
    banding = Checklist("S1007", *madrona, "2024-05-01", "06:30 AM", BANDING, "180", "1",
                        "", "", "4")  # fmt: skip
    banding.species("Song Sparrow", "Melospiza melodia", "6")
    history = Checklist("S1008", "US-CA", "Los Angeles", "L1001", "Madrona Marsh Preserve",
                        "33.8250", "-118.3410", "1998-06-15", "", HISTORICAL, "", "0")  # fmt: skip
    history.species("Bald Eagle", "Haliaeetus leucocephalus", "1")
    flight = Checklist("S1009", "US-CA", "Los Angeles", "L1006", "Home (33.85, -118.35)",
                       "33.85", "-118.35", "2024-05-02", "09:15 PM", NOCTURNAL, "60", "1",
                       "", "", "1")  # fmt: skip
    flight.species("Swainson's Thrush", "Catharus ustulatus", "14")
    carara = Checklist("S2001", "CR-P", "", "L2001",
                       "Parque Nacional Carara--Sendero Laguna Meándrica", "9.7800", "-84.6000",
                       "2025-02-02", "06:15 AM", TRAVELING, "120", "1", "2.0", "", "2")  # fmt: skip
    carara.species("Common Ground Dove", "Columbina passerina", "3")
    carara.species("Lesser Nighthawk", "Chordeiles acutipennis", "1")
    carara.species("Scarlet Macaw", "Ara macao", "6", details="Pair at nest cavity",
                   breeding="ON Occupied Nest (ON)")  # fmt: skip
    poas = Checklist("S2002", "CR-A", "", "L2002", "Volcán Poás", "10.1900", "-84.2300",
                     "2025-02-20", "07:00 AM", STATIONARY, "", "1", "", "", "2")  # fmt: skip
    poas.species("Resplendent Quetzal (Costa Rican)", "Pharomachrus mocinno costaricensis", "1")
    poas.species("Clay-colored Thrush", "Turdus grayi", "3")
    dungeness = Checklist("S3001", "GB-ENG", "Kent", "L3001", "Dungeness RSPB", "50.9260",
                          "0.9640", "2023-09-10", "10:00 AM", TRAVELING, "120", "1", "3.0",
                          "", "4", "Lovely day; the café was open")  # fmt: skip
    dungeness.species("Eurasian Blackbird", "Turdus merula", "3")
    dungeness.species("European Robin", "Erithacus rubecula", "2")
    dungeness.species("Gray Heron", "Ardea cinerea", "1")
    dungeness.species("Great Tit", "Parus major", "4")
    dungeness.species("gull sp.", "Larinae sp.", "40")
    return [morning, afternoon, ballona, backyard, marin, pelagic, banding, history, flight,
            carara, poas, dungeness]  # fmt: skip


def write(path: Path, header: list[str], checklists: list[Checklist]) -> None:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    for checklist in checklists:
        for row in checklist.rows:
            writer.writerow([row.get(column, "") for column in header])
    path.write_text(out.getvalue(), encoding="utf-8")


def hours_header() -> list[str]:
    renamed = {"Duration (Min)": "Duration (Hrs)", "Observation Details": "Species Comments"}
    return [renamed.get(column, column) for column in HEADER]


#: eBird Record Format rows (no header): common, genus, species, count, comments, location,
#: latitude, longitude, date, time, state, country, protocol, observers, duration (min),
#: complete, distance (miles), area (acres), checklist comments.
RECORD_ROWS = [
    ["Mallard", "Anas", "platyrhynchos", "4", "", "Madrona Marsh Preserve", "33.825",
     "-118.341", "04/13/2024", "07:15", "CA", "US", "traveling", "2", "95", "Y", "1.3", "",
     "Windy"],
    ["Mallard", "Anas", "platyrhynchos", "2", "Second flock", "Madrona Marsh Preserve",
     "33.825", "-118.341", "04/13/2024", "07:15", "CA", "US", "traveling", "2", "95", "Y",
     "1.3", "", "Windy"],
    ["Mallard (Domestic type)", "Anas", "platyrhynchos", "3", "", "Madrona Marsh Preserve",
     "33.825", "-118.341", "04/13/2024", "07:15", "CA", "US", "traveling", "2", "95", "Y",
     "1.3", "", "Windy"],
    ["Dark-eyed Junco", "Junco", "hyemalis oreganus", "X", "", "Madrona Marsh Preserve",
     "33.825", "-118.341", "04/13/2024", "07:15", "CA", "US", "traveling", "2", "95", "Y",
     "1.3", "", "Windy"],
    ["Greater/Lesser Yellowlegs", "Tringa", "melanoleuca/flavipes", "1", "",
     "Madrona Marsh Preserve", "33.825", "-118.341", "04/13/2024", "07:15", "CA", "US",
     "traveling", "2", "95", "Y", "1.3", "", "Windy"],
    ["Mallard x American Black Duck (hybrid)", "Anas", "platyrhynchos x rubripes", "1", "",
     "Madrona Marsh Preserve", "33.825", "-118.341", "04/13/2024", "07:15", "CA", "US",
     "traveling", "2", "95", "Y", "1.3", "", "Windy"],
    ["Mallerd", "Anas", "platyrhyncos", "5", "", "Ballona Wetlands", "", "", "04-14-24",
     "4:30 PM", "CA", "US", "stationary", "1", "0", "N", "", "", ""],
    ["Western Gull", "Larus", "occidentalis wymani", "10", "", "Ballona Wetlands", "", "",
     "04-14-24", "4:30 PM", "CA", "US", "stationary", "1", "0", "N", "", "", ""],
    ["Snowy Egret", "Egretta", "thula", "2", "", "Ballona Wetlands", "", "", "04/14/2024",
     "", "CA", "US", "area", "3", "45", "Y", "", "2.5", "Marsh walk"],
    ["Red-tailed Hawk", "Buteo", "jamaicensis", "1", "", "Backyard", "", "", "04/15/2024",
     "08:00", "CA", "US", "casual", "", "", "", "", "", ""],
    ["Anna's Hummingbird", "Calypte", "anna", "2", "", "Backyard", "", "", "04/16/2024",
     "08:00", "CA", "US", "incidental", "", "", "", "", "", ""],
    ["Scarlet Macaw", "Ara", "macao", "6", "", "Costa Rica", "", "", "02/02/2025", "06:15",
     "", "", "traveling", "2", "120", "Y", "1.2", "", ""],
    ["Steller's Jay", "Cyanocitta", "stelleri", "2", "", "Oregon", "", "", "05/01/2024",
     "09:00", "", "", "", "", "", "", "", "", ""],
    ["Gray Jay", "Perisoreus", "canadensis", "1", "", "Ontario", "", "", "06/01/2024",
     "", "", "", "historical", "", "", "", "", "", ""],
    ["Willow Ptarmigan", "Lagopus", "lagopus", "3", "Flushed [Denali Highway]", "Alaska",
     "", "", "06/20/2023", "", "", "", "", "", "", "", "", "", ""],
    ["Eurasian Blackbird", "Turdus", "merula", "3", "", "Dungeness RSPB", "50.926", "0.964",
     "09/10/2023", "10:00", "ENG", "GB", "traveling", "4", "120", "Y", "1.9", "",
     "Lovely day"],
    ["Common Ground Dove", "Columbina", "passerina", "3", "", "Carara", "", "",
     "02/02/2025", "06:15", "P", "CR", "traveling", "2", "120", "Y", "1.2", "", ""],
    ["Pinkish Warbler", "Setophaga", "rosea", "1", "", "Carara", "", "", "02/02/2025",
     "06:15", "P", "CR", "traveling", "2", "120", "Y", "1.2", "", ""],
    ["duck sp.", "Anatidae", "sp.", "4", "", "Carara", "", "", "02/02/2025", "06:15", "P",
     "CR", "traveling", "2", "120", "Y", "1.2", "", ""],
]  # fmt: skip
LIFE_2023 = [
    ["Row #", "Taxon Order", "Category", "Common Name", "Scientific Name", "Count", "Location",
     "S/P", "Date", "LocID", "SubID", "Exotic", "Countable"],
    ["1", "320", "species", "Mallard", "Anas platyrhynchos", "4", "Madrona Marsh Preserve",
     "US-CA", "13 Apr 2024", "L1001", "S1001", "", "1"],
    ["2", "2010", "species", "Rock Pigeon", "Columba livia", "X", "Home (33.85, -118.35)",
     "US-CA", "02 May 2024", "", "S1009", "N", "1"],
    ["3", "640", "species", "Ring-necked Pheasant", "Phasianus colchicus", "1", "Backyard",
     "US-CA", "15 Apr 2024", "L1003", "S1004", "Y", "1"],
    ["4", "30001", "species", "Dark-eyed Junco", "Junco hyemalis oreganus", "1", "Backyard",
     "US-CA", "15-Apr-24", "L1003", "S1004", "", "1"],
    ["5", "8000", "species", "Scarlet Macaw", "Ara macao", "6", "Carara", "CR-P",
     "02 Feb 2025", "L2001", "S2001", "", "1"],
    ["6", "29000", "species", "Eurasian Blackbird", "Turdus merula", "3", "Dungeness RSPB",
     "GB-ENG", "10 Sept 2023", "L3001", "S3001", "", "1"],
    ["7", "31000", "species", "Pinkish Warbler", "Setophaga rosea", "1", "Backyard", "US-CA",
     "16 Apr 2024", "L1003", "S1005", "", "1"],
    ["8", "28000", "species", "Swainson's Thrush", "Catharus ustulatus", "14",
     "Pond - 33.85x-118.35", "US-CA", "02-May-24", "", "S1010", "", "1"],
    ["9", "7000", "species", "Common Ground Dove", "Columbina passerina", "3",
     "Lake 9.78, -84.60", "CR-P", "01 Feb 2025", "", "S2002", "", "1"],
    ["10", "7100", "species", "Lesser Nighthawk", "Chordeiles acutipennis", "1", "",
     "CR-", "2 Feb 2025", "", "S2003", "", "1"],
]  # fmt: skip
LIFE_OLD = [
    ["Row #", "Species", "Count", "Location", "S/P", "Date"],
    ["1", "Mallard - Anas platyrhynchos", "4", "Madrona Marsh Preserve", "US-CA",
     "13 Apr 2024"],
    ["2", "Rock Pigeon (Feral Pigeon) (Columba livia (Domestic type))", "12",
     "Home (33.85, -118.35)", "US-CA", "02 May 2024"],
    ["3", "Anna's Hummingbird (Calypte anna)", "2", "Backyard", "US-CA", "15-Apr-24"],
    ["4", "Haliaeetus leucocephalus", "1", "Madrona Marsh Preserve", "US-CA", "15 Jun 1998"],
    ["5", "Scarlet Macaw", "6", "Carara", "CR-P", "02 Feb 2025"],
    ["6", "Common Ground Dove", "3", "Carara", "CR-P", "1 Feb 2025"],
    ["7", "Turdus merula", "3", "Dungeness RSPB", "GB-ENG", "10 Sep 2023"],
]  # fmt: skip
SCYTHEBILL_HEADER = [
    "Common", "Genus", "Species", "Subspecies", "Date", "Start time", "End time", "Number",
    "Female", "Heard only", "Status", "Breeding", "Photos", "Description", "Region",
    "Country", "State", "County", "City", "Location", "Location 2", "Latitude", "Longitude",
    "Location Description", "Observation type", "Duration", "Distance", "Area", "Party size",
    "Visit comments", "Visit photos", "Trip name", "Trip start date", "Trip end date",
    "Trip notes", "Trip links",
]  # fmt: skip
_MADRONA = ["North America", "United States", "California", "Los Angeles", "",
            "Madrona Marsh", ""]  # fmt: skip


def _row(common: str, genus: str, species: str, date: str, place: list[str],
         **extra: str) -> list[str]:  # fmt: skip
    values = dict(zip(SCYTHEBILL_HEADER, [""] * len(SCYTHEBILL_HEADER), strict=True))
    values.update({"Common": common, "Genus": genus, "Species": species, "Date": date})
    values.update(zip(["Region", "Country", "State", "County", "City", "Location",
                       "Location 2"], place, strict=True))  # fmt: skip
    values.update({key.replace("_", " "): value for key, value in extra.items()})
    return [values[column] for column in SCYTHEBILL_HEADER]


SCYTHEBILL_ROWS = [
    SCYTHEBILL_HEADER,
    _row("Mallard", "Anas", "platyrhynchos", "2024-04-13", _MADRONA, Start_time="07:15",
         End_time="08:45", Number="4", Female="Y", Latitude="33.825", Longitude="-118.341",
         Observation_type="traveling", Distance="2.1", Party_size="2"),
    _row("Anna's Hummingbird", "Calypte", "anna", "2024-04-13", _MADRONA,
         Start_time="07:15", Number="2", Breeding="NY",
         Photos="[* Hover \\] shot](https://example.org/a.jpg)\nhttps://example.org/b.jpg",
         Latitude="33.825", Longitude="-118.341", Visit_comments="Windy"),
    _row("Black Phoebe", "Sayornis", "nigricans", "2024-04-13", _MADRONA, Start_time="07:15",
         Number="1", Description="On the fence", Latitude="33.8260001",
         Longitude="-118.3420009", Visit_photos="https://example.org/visit.jpg"),
    _row("", "", "", "2024-04-13", _MADRONA, Number="7", Description="Total"),
    _row("Song Sparrow", "Melospiza", "melodia", "2024-04-14", _MADRONA,
         Subspecies="heermanni", Number="3", Heard_only="1", Status="not by me"),
    _row("Common Wood-Pigeon", "Columba", "palumbus", "2023-05-01",
         ["", "Deutschland", "Bayern", "", "München", "Englischer Garten", ""], Number="5",
         Observation_type="stationary", Duration="30", Party_size="1"),
    _row("Eurasian Blackbird", "Turdus", "merula", "2023-05-02",
         ["", "UK", "Lincs.", "", "", "Gibraltar Point", ""], Number="2",
         Location_Description="Dunes and saltmarsh"),
    _row("Steller's Jay", "Cyanocitta", "stelleri", "2024-04",
         ["", "United States", "CA", "Marin County", "", "Muir Woods", "Cathedral Grove"]),
    _row("Javan Kingfisher", "Halcyon", "cyanoventris", "2019-08-01",
         ["", "Indonesia", "Bali", "", "", "Ubud", ""], Number="1"),
    _row("Galapagos Mockingbird", "Mimus", "parvulus", "2018",
         ["", "Ecuador", "Galápagos", "", "", "Santa Cruz", ""], Number="3"),
    _row("Bald Eagle", "Haliaeetus", "leucocephalus", "", _MADRONA, Number="1",
         Trip_name="Big Year", Trip_start_date="2024-01-01", Trip_end_date="2024-12-31",
         Trip_notes="Every county", Trip_links="[Blog](https://example.org/blog)"),
    _row("Red-tailed Hawk", "Buteo", "jamaicensis", "2024-06-01", _MADRONA, Number="1",
         Trip_name="Big Year", Trip_start_date="2024-01-01", Trip_end_date="2024-12-31"),
    _row("Snowy Egret", "Egretta", "thula", "", _MADRONA, Number="2",
         Trip_start_date="2024-05-01", Trip_end_date="2024-05-03"),
    _row("Pinkish Warbler", "Setophaga", "rosea", "2024-04-14", _MADRONA, Number="1"),
    _row("Gray Heron", "Ardea", "cinerea", "2024-04-14",
         ["Nowhereland", "", "", "", "", "Lake", ""], Number="1"),
]  # fmt: skip
# Rows whose country is missing or isn't one, so Scythebill takes it from the coordinates.
COORDINATE_ROWS = [
    SCYTHEBILL_HEADER,
    # Missing: with a city, a state, a region
    _row("Mallard", "Anas", "platyrhynchos", "2024-01-01",
         ["", "", "", "", "Lisboa", "River front", ""], Latitude="38.707", Longitude="-9.136"),
    _row("Gadwall", "Mareca", "strepera", "2024-01-02",
         ["", "", "Bayern", "", "", "Englischer Garten", ""],
         Latitude="48.164", Longitude="11.605"),
    _row("Common Wood-Pigeon", "Columba", "palumbus", "2024-01-03",
         ["Africa", "", "", "", "", "Teide", ""], Latitude="28.272", Longitude="-16.642"),
    # Not a country's name: a state in the code, a country without states, one in three parts
    _row("Eurasian Blackbird", "Turdus", "merula", "2024-01-04",
         ["", "Zzyzxland", "", "", "", "Tuileries", ""], Latitude="48.8635", Longitude="2.327"),
    _row("White Wagtail", "Motacilla", "alba", "2024-01-05",
         ["", "Zzyzxland", "", "", "", "Harbor", ""], Latitude="55.676", Longitude="12.568"),
    _row("Song Thrush", "Turdus", "philomelos", "2024-01-06",
         ["", "Zzyzxland", "", "", "", "Heath", ""], Latitude="51.56", Longitude="-0.16"),
    # A state of its own beside the coordinates' one
    _row("Snowy Egret", "Egretta", "thula", "2024-01-07",
         ["", "Zzyzxland", "CA", "", "", "Lake shore", ""],
         Latitude="39.09", Longitude="-119.9"),
    # Offshore, a lake, and islands apart from their state
    _row("Western Gull", "Larus", "occidentalis", "2024-01-08",
         ["", "Zzyzxland", "", "", "", "Pelagic", ""], Latitude="36.7", Longitude="-122.6"),
    _row("Herring Gull", "Larus", "argentatus", "2024-01-09",
         ["", "Zzyzxland", "", "", "", "Ferry", ""], Latitude="43.5", Longitude="-87.2"),
    _row("Sooty Tern", "Onychoprion", "fuscatus", "2024-01-10",
         ["", "Zzyzxland", "", "", "", "Crater", ""], Latitude="-27.18", Longitude="-109.43"),
    _row("Northern Fulmar", "Fulmarus", "glacialis", "2024-01-11",
         ["", "Zzyzxland", "", "", "", "Weather station", ""], Latitude="70.94", Longitude="-8.7"),
    # Nothing found: open sea, zeros, no coordinates, half of them
    _row("Bald Eagle", "Haliaeetus", "leucocephalus", "2024-01-12",
         ["", "Zzyzxland", "", "", "", "Ocean", ""], Latitude="5.0", Longitude="-140.0"),
    _row("Red-tailed Hawk", "Buteo", "jamaicensis", "2024-01-13",
         ["", "Zzyzxland", "", "", "", "Zeros", ""], Latitude="0.0", Longitude="0.0"),
    _row("Black Phoebe", "Sayornis", "nigricans", "2024-01-14",
         ["", "Zzyzxland", "", "", "", "Nowhere", ""]),
    _row("Gray Heron", "Ardea", "cinerea", "2024-01-15",
         ["", "", "", "", "Someplace", "Pond", ""]),
    _row("Song Sparrow", "Melospiza", "melodia", "2024-01-16",
         ["", "Zzyzxland", "", "", "", "Half", ""], Latitude="48.8635"),
    # A country it knows, which the coordinates (in Spain) don't change
    _row("House Finch", "Haemorhous", "mexicanus", "2024-01-17",
         ["", "Portugal", "", "", "", "Border", ""], Latitude="40.4", Longitude="-3.7"),
]  # fmt: skip
SCYTHEBILL_DATES = [
    SCYTHEBILL_HEADER,
    _row("Mallard", "Anas", "platyrhynchos", "4/13/2024", _MADRONA, Number="1"),
    _row("Gadwall", "Mareca", "strepera", "4/14/2024", _MADRONA, Number="2"),
    _row("Snowy Egret", "Egretta", "thula", "1/2/2017", _MADRONA, Number="1"),
    _row("Western Gull", "Larus", "occidentalis", "Dec 5, 2005", _MADRONA, Number="3"),
    _row("Black Phoebe", "Sayornis", "nigricans", "Jan 30, 2006", _MADRONA),
    _row("Song Sparrow", "Melospiza", "melodia", "05-Mar-2024", _MADRONA),
    _row("House Finch", "Haemorhous", "mexicanus", "2024.04.13", _MADRONA),
    _row("Anna's Hummingbird", "Calypte", "anna", "2024-04-20", _MADRONA),
    _row("Bald Eagle", "Haliaeetus", "leucocephalus", "", _MADRONA, Trip_name="Spring",
         Trip_start_date="3/1/2024", Trip_end_date="5/31/2024"),
]  # fmt: skip
#: Undated rows' Visit comments are their trip's notes (Scythebill 2ccefe950's
#: ``addTripNotes``): a dated row's stay its visit's, repeats and text already there are
#: added once, others on a line of their own, and a row with Trip notes keeps its comments
#: out of them.
_SPRING = {"Trip_name": "Spring", "Trip_start_date": "2024-03-01", "Trip_end_date": "2024-03-05"}
_AUTUMN = {"Trip_name": "Autumn", "Trip_start_date": "2024-10-01", "Trip_end_date": "2024-10-03"}
_UNNAMED = {"Trip_start_date": "2024-11-01", "Trip_end_date": "2024-11-02"}
TRIP_COMMENT_ROWS = [
    SCYTHEBILL_HEADER,
    _row("Mallard", "Anas", "platyrhynchos", "2024-03-02", _MADRONA, Number="2",
         Visit_comments="Windy", **_SPRING),
    _row("Gadwall", "Mareca", "strepera", "", _MADRONA, Visit_comments="Great trip", **_SPRING),
    _row("Snowy Egret", "Egretta", "thula", "", _MADRONA, Visit_comments="Great trip",
         **_SPRING),
    _row("Black Phoebe", "Sayornis", "nigricans", "", _MADRONA,
         Visit_comments="Rain on day two", **_SPRING),
    _row("Song Sparrow", "Melospiza", "melodia", "", _MADRONA, Visit_comments="Great",
         **_SPRING),
    _row("Bald Eagle", "Haliaeetus", "leucocephalus", "", _MADRONA, Trip_notes="Hawk watch",
         Visit_comments="Not a note", **_AUTUMN),
    _row("Red-tailed Hawk", "Buteo", "jamaicensis", "", _MADRONA,
         Visit_comments="Clear skies\nLight wind", **_AUTUMN),
    _row("Western Gull", "Larus", "occidentalis", "", _MADRONA,
         Visit_comments="Gulls only", **_UNNAMED),
]  # fmt: skip
CHECKLIST_HEADER = ["Species", "Count", "Location", "Observation type", "Observation date",
                    "Start Time", "Duration", "Distance", "Area", "Elevation", "Party Size",
                    "Complete Checklist", "# of species", "Details"]  # fmt: skip
GERMAN_HEADER = ["Arten", "Anzahl", "Ort", "Beobachtungsart", "Beobachtungsdatum",
                 "Anfangszeit", "Dauer", "Distanz", "Gebiet", "Höhe", "Anzahl Beobachtende",
                 "vollständige Checkliste", "# Arten", "Details"]  # fmt: skip


def _checklist(place: str, date: str, time: str, protocol: str, duration: str,  # noqa: PLR0917
               distance: str, area: str, party: str, complete: str,
               birds: list[tuple[str, str, str]]) -> list[list[str]]:  # fmt: skip
    return [[name, count, place, protocol, date, time, duration, distance, area, "", party,
             complete, str(len(birds)), details] for name, count, details in birds]  # fmt: skip


CHECKLISTS = {
    "S1001.csv": [CHECKLIST_HEADER, *_checklist(
        "Madrona Marsh Preserve", "13 Apr 2024", "7:15 AM", "Traveling",
        "1 hour(s), 35 minute(s)", "1.3 mile(s)", "", "2", "Yes", [
            ("Mallard (Anas platyrhynchos)", "4", ""),
            ("Anna's Hummingbird", "2", "Hovering at the sage"),
            ("Melospiza melodia", "3", ""),
            ("Rock Pigeon (Feral Pigeon) (Columba livia (Domestic type))", "12", ""),
            ("duck sp. (Anatidae sp.)", "2", ""),
            ("Pinkish Warbler", "1", "")])],
    "S1002.csv": [CHECKLIST_HEADER, *_checklist(
        "Backyard (33.66, -117.9)", "15 Apr 2024", "08:00", "Stationary", "45 minute(s)", "",
        "", "1", "Yes", [("Dark-eyed Junco (Oregon)", "1", ""),
                         ("Red-tailed Hawk", "X", "")])],
    "S1003.csv": [GERMAN_HEADER, *_checklist(
        "Englischer Garten", "01.05.2023", "09:00", "Strecke", "2 Stunde(n)", "3.0 Kilometer",
        "", "1", "Ja", [("Ringeltaube (Columba palumbus)", "5", ""),
                        ("Columba palumbus", "1", "")])],
    "S1004.csv": [CHECKLIST_HEADER, *_checklist(
        "Ballona Wetlands", "Apr 14, 2024", "4:30 PM", "Exhaustive Area Count",
        "1 hour(s)", "", "2.5 ha", "3", "Yes", [("Snowy Egret", "2", ""),
                                                ("Western Gull", "10", "")])],
    "S1099.csv": [CHECKLIST_HEADER, *_checklist(
        "Somewhere Pond", "13 Apr 2024", "", "Incidental", "", "", "", "1", "No",
        [("Mallard", "1", "")])],
}  # fmt: skip
#: eBird API answers, as Pipit and the oracle's local server read them: path -> JSON text.
EBIRD_API = {
    "product/checklist/view/S1001": {"subnational1Code": "US-CA", "locId": "L1001",
                                     "numObservers": 2, "obs": []},
    "ref/hotspot/info/L1001": {"subnational1Code": "US-CA", "subnational2Name": "Los Angeles"},
    "product/checklist/view/S1002": {"subnational1Code": "US-CA", "locId": "L9002",
                                     "numObservers": 1, "obs": []},
    "ref/hotspot/info/L9002": None,
    "product/checklist/view/S1003": {"subnational1Code": "DE-BY", "locId": "L3003",
                                     "numObservers": 1, "obs": []},
    "ref/hotspot/info/L3003": {"subnational1Code": "DE-BY", "subnational2Name": "München"},
    "product/checklist/view/S1004": {"subnational1Code": "US-CA", "locId": "L1002",
                                     "numObservers": 3, "obs": []},
    "ref/hotspot/info/L1002": {"subnational1Code": "US-CA", "subnational2Name": "Los Angeles"},
}  # fmt: skip
UNKNOWN_PLACE_ROWS = [
    ["Mallard", "Anas", "platyrhynchos", "1", "", "Somewhere Pond", "", "", "04/13/2024",
     "", "", "", "", "", "", "", "", "", ""],
]  # fmt: skip

#: Observers (``UserFieldMapper``): abbreviations (split on commas, slashes and spaces) with
#: or without names (one per line), names alone (matched by name, else added with an
#: abbreviation of their own), the same name spaced differently, a repeated name, an
#: abbreviation no observer can have (the row fails), and none.
OBSERVER_HEADER = ["Common", "Genus", "Species", "Date", "Region", "Country", "State",
                   "County", "City", "Location", "Observers", "Observer Names"]  # fmt: skip
_DUCKS = [
    ("Mallard", "Anas", "platyrhynchos", "EW", ""),
    ("Gadwall", "Mareca", "strepera", "ZZ", ""),
    ("American Wigeon", "Mareca", "americana", "AB,QR", "Ann Bell\nQuinn Ray"),
    ("Northern Shoveler", "Spatula", "clypeata", "", "Cy"),
    ("Cinnamon Teal", "Spatula", "cyanoptera", "", "Dana Fox\nDana Fox"),
    ("Green-winged Teal", "Anas", "crecca", "", "  Gil   Hart "),
    ("Ruddy Duck", "Oxyura", "jamaicensis", "", "Gil   Hart"),
    ("Bufflehead", "Bucephala", "albeola", "", "Gil Hart"),
    ("Lesser Scaup", "Aythya", "affinis", "EW/AB EW", ""),
    ("Ring-necked Duck", "Aythya", "collaris", "MN,OP", "Mo Nash"),
    ("Canvasback", "Aythya", "valisineria", "", "Eric W"),
    ("Redhead", "Aythya", "americana", "X\nY", ""),
    ("Hooded Merganser", "Lophodytes", "cucullatus", "", ""),
    ("Common Merganser", "Mergus", "merganser", "", "Ann Bellamy"),
    ("Wood Duck", "Aix", "sponsa", "  ", "Pat Lee"),
]  # fmt: skip
OBSERVER_ROWS = [
    OBSERVER_HEADER,
    *[[common, genus, species, f"2024-05-{day:02d}", "North America", "United States",
       "California", "Los Angeles", "", "Madrona Marsh", observers, names]
      for day, (common, genus, species, observers, names) in enumerate(_DUCKS, start=1)],
]  # fmt: skip


def _freeform(common: str, genus: str, species: str, date: str, text: str,
              **extra: str) -> list[str]:  # fmt: skip
    """A row whose place is handwritten text alone (no region, country, state, county or
    city): "Site, Area" goes in Location 2 and Location (most specific last)."""
    inner, _, outer = text.rpartition(", ") if extra.pop("split", "") else ("", "", text)
    return _row(common, genus, species, date, ["", "", "", "", "", outer, inner], **extra)


#: Handwritten places Scythebill places from the text and the rest of the file: a county
#: and a site written three ways (merged, with a note), a county suffix and state code,
#: Kent settled by the nearest day, a code alias and an "inside" alias, bare and "Nr" text
#: placed by the same day, species and a site written elsewhere, the period fallback, a
#: misspelled country, a direction abbreviation, a region alias and its default, an island
#: alias, a two-letter code settled by the countries the file names, and a row of totals.
FREEFORM_ROWS = [
    SCYTHEBILL_HEADER,
    *[_freeform(*bird, "2024-04-13", "Madrona Marsh, Los Angeles, California", Number="2",
                Latitude="33.825", Longitude="-118.341",
                Location_Description="Seasonal wetland")
      for bird in (("Anna's Hummingbird", "Calypte", "anna"),
                   ("Black Phoebe", "Sayornis", "nigricans"),
                   ("California Towhee", "Melozone", "crissalis"))],
    _freeform("Song Sparrow", "Melospiza", "melodia", "2024-04-13",
              "Madrona Marsh, Los Angeles, California", Latitude="33.9", Longitude="-118.3"),
    _freeform("Western Gull", "Larus", "occidentalis", "2024-04-14",
              "Madrona Marssh, Los Angeles, California"),
    _freeform("Acorn Woodpecker", "Melanerpes", "formicivorus", "2024-04-14",
              "Madrona Marsh Preserve, Los Angeles Co., CA"),
    _freeform("", "", "", "2024-04-14", "Madrona Marsh Preserve, Los Angeles Co., CA",
              Number="9", Description="Total"),
    _freeform("California Quail", "Callipepla", "californica", "2024-04-15",
              "Point Reyes, Marin, CA"),
    _freeform("Steller's Jay", "Cyanocitta", "stelleri", "2024-04-20", "Nisqually, W.A."),
    _freeform("Common Wood-Pigeon", "Columba", "palumbus", "2023-05-01",
              "Dungeness RSPB, Kent, England"),
    _freeform("European Robin", "Erithacus", "rubecula", "2023-05-01",
              "Dungeness RSPB, Kent, England"),
    _freeform("Great Tit", "Parus", "major", "2023-05-02", "Sandwich Bay, Kent", split="1"),
    _freeform("Dunnock", "Prunella", "modularis", "2023-05-03", "Gibraltar Point, Lincs."),
    _freeform("Eurasian Blue Tit", "Cyanistes", "caeruleus", "2023-05-03",
              "Rye Harbour, Sussex"),
    *[_freeform(*bird, "2025-02-01", "Carara, Costa Rica")
      for bird in (("Scarlet Macaw", "Ara", "macao"),
                   ("Great Kiskadee", "Pitangus", "sulphuratus"),
                   ("Clay-colored Thrush", "Turdus", "grayi"))],
    *[_freeform(*bird, "2025-02-01", "Hotel garden")
      for bird in (("Clay-colored Thrush", "Turdus", "grayi"),
                   ("Rufous-tailed Hummingbird", "Amazilia", "tzacatl"),
                   ("Blue-gray Tanager", "Thraupis", "episcopus"),
                   ("Great Kiskadee", "Pitangus", "sulphuratus"))],
    _freeform("Orange-chinned Parakeet", "Brotogeris", "jugularis", "2025-02-02",
              "Nr Carara"),
    _freeform("Resplendent Quetzal", "Pharomachrus", "mocinno", "2025-02-03",
              "Savegre Mountain Lodge. Costa Rica"),
    _freeform("Taiwan Blue-Magpie", "Urocissa", "caerulea", "2025-11-10", "Yehliu, Tiawan"),
    _freeform("Lilac-breasted Roller", "Coracias", "caudatus", "2025-08-01",
              "Kruger NP, S Africa"),
    _freeform("Bornean Bristlehead", "Pityriasis", "gymnocephala", "2025-09-01",
              "Kinabalu Park, Sabah, Borneo"),
    _freeform("Rhinoceros Hornbill", "Buceros", "rhinoceros", "2025-09-02",
              "Danum Valley, Borneo"),
    _freeform("Eurasian Hoopoe", "Upupa", "epops", "2025-06-01", "S'Albufera, Menorca"),
]  # fmt: skip
#: More of the resolver's rules: Kent settled by where the file's other places are (Texas's
#: counties), a site named like a built-in county ("San Diego, California"), Georgia
#: settled by the countries the file names, and bare names placed from the nearest other
#: days and their species, the second only once the first is placed.
TAXONOMY_HEADER = ["Taxonomy", "Common", "Scientific", "Subspecies", "Date", "Start time",
                   "Number", "Region", "Country", "State", "County", "City", "Location 1",
                   "Location 2", "Description"]  # fmt: skip
_LAKE_MERRITT = ["North America", "United States", "California", "", "", "Bay Area",
                 "Lake Merritt"]  # fmt: skip
_MAASAI_MARA = ["Africa", "Kenya", "", "", "", "Maasai Mara", ""]


def _in_taxonomy(taxonomy: str, common: str, scientific: str, date: str, number: str, *,
                 place: list[str] = _LAKE_MERRITT, subspecies: str = "", start: str = "08:00",
                 description: str = "") -> list[str]:  # fmt: skip
    return [taxonomy, common, scientific, subspecies, date, start, number, *place,
            description]  # fmt: skip


#: A Scythebill CSV of several taxonomies (Scythebill's Save as "Scythebill CSV (all
#: taxonomies)", 8071a92cd), for visits_mammals.bsxm: birds and test-mammals already in the
#: list (duplicates), new ones of each, a mammal seen twice on one checklist (merged), a
#: mammal subspecies, a mammal at a new place with a mammal checklist (Kenya), an AviList
#: row, a row naming no taxonomy, names to resolve in each taxonomy (the mammal first in the
#: file), and rows in a taxonomy the list doesn't have.
TAXONOMY_ROWS = [
    TAXONOMY_HEADER,
    _in_taxonomy("clements", "Mallard", "Anas platyrhynchos", "2026-08-08", "4"),
    _in_taxonomy("test-mammals", "Tiger", "Panthera tigris", "2026-08-08", "1"),
    _in_taxonomy("test-mammals", "Asiatic Lion", "Panthera leo", "2026-09-01", "1",
                 subspecies="persica"),
    _in_taxonomy("test-mammals", "Jaguar", "Panthera onca", "2026-09-01", "1",
                 description="First"),
    _in_taxonomy("WorldReptiles", "Green Iguana", "Iguana iguana", "2026-09-01", "1"),
    _in_taxonomy("test-mammals", "Jaguar", "Panthera onca", "2026-09-01", "2",
                 description="Second"),
    _in_taxonomy("clements", "Great Egret", "Ardea alba", "2026-09-01", "3"),
    _in_taxonomy("test-mammals", "Snow Leopard", "Panthera uncia", "2026-09-01", "1"),
    _in_taxonomy("clements", "Pinkish Warbler", "Setophaga rosea", "2026-09-01", "1"),
    _in_taxonomy("avilist", "Great Blue Heron", "Ardea herodias", "2026-09-01", "1"),
    _in_taxonomy("", "Snowy Egret", "Egretta thula", "2026-09-01", "2"),
    _in_taxonomy("test-mammals", "Lion", "Panthera leo", "2026-09-05", "6", place=_MAASAI_MARA,
                 start=""),
    _in_taxonomy("WorldReptiles", "Nile Crocodile", "Crocodylus niloticus", "2026-09-05", "1",
                 place=_MAASAI_MARA, start=""),
]  # fmt: skip

#: A file of one taxonomy, AviList: it stays AviList whichever bird taxonomy is shown.
AVILIST_ROWS = [
    TAXONOMY_HEADER,
    _in_taxonomy("avilist", "Great Egret", "Ardea alba", "2026-09-01", "3"),
    _in_taxonomy("avilist", "Mallard", "Anas platyrhynchos", "2026-09-01", "2"),
]  # fmt: skip

#: A file of one taxonomy, test-mammals: it goes into the taxonomy shown (birds), as a file
#: naming none would.
MAMMALS_ONLY_ROWS = [
    TAXONOMY_HEADER,
    _in_taxonomy("test-mammals", "Tiger", "Panthera tigris", "2026-09-01", "1"),
    _in_taxonomy("test-mammals", "Great Egret", "Ardea alba", "2026-09-01", "1"),
]  # fmt: skip

FREEFORM_RULES_ROWS = [
    SCYTHEBILL_HEADER,
    _freeform("Elf Owl", "Micrathene", "whitneyi", "2024-03-01", "Big Bend NP, Brewster, Texas"),
    _freeform("Aplomado Falcon", "Falco", "femoralis", "2024-03-05",
              "Laguna Atascosa, Cameron, Texas"),
    _freeform("Scissor-tailed Flycatcher", "Tyrannus", "forficatus", "2024-03-20",
              "Some Ranch, Kent", split="1"),
    _freeform("California Gnatcatcher", "Polioptila", "californica", "2024-06-01",
              "San Diego, California"),
    _freeform("Red-cockaded Woodpecker", "Dryobates", "borealis", "2024-07-01",
              "Okefenokee, Georgia"),
    _freeform("Green Jay", "Cyanocorax", "yncas", "2024-01-10", "Rio Grande Valley, Texas"),
    *[_freeform(*bird, "2024-01-12", "Ranch pond")
      for bird in (("Green Jay", "Cyanocorax", "yncas"),
                   ("Plain Chachalaca", "Ortalis", "vetula"),
                   ("Great Kiskadee", "Pitangus", "sulphuratus"),
                   ("Long-billed Thrasher", "Toxostoma", "longirostre"))],
    *[_freeform(*bird, "2024-01-14", "Resaca")
      for bird in (("Altamira Oriole", "Icterus", "gularis"),
                   ("Olive Sparrow", "Arremonops", "rufivirgatus"),
                   ("Green Jay", "Cyanocorax", "yncas"))],
]  # fmt: skip
#: eBird's late-2026 places: Scilly still written inside Cornwall, its aliases, old and dropped
#: county names, the old names of renamed states, and letters with strokes written without.
FREEFORM_PLACES_2026_ROWS = [
    SCYTHEBILL_HEADER,
    *[_freeform("Mallard", "Anas", "platyrhynchos", f"2024-10-{day:02d}", text)
      for day, text in enumerate((
          "Hugh Town, Isles of Scilly, Cornwall, England", "Tresco, Scilly, Cornwall",
          "Bryher, Scilly Isles", "Hayle Estuary, Cornwall", "Hilbre, Cheshire, England",
          "Leighton Moss, Lancashire, England", "Spurn, East Riding of Yorkshire",
          "Pennington Flash, Manchester, England", "Seaforth, Merseyside",
          "Whitburn, Tyne & Wear", "Lough Fea, Co Tyrone", "An Creagan, Omagh",
          "Magilligan, Derry", "Clifden, Galway, Ireland", "Jeziorsko, Lodzkie, Poland",
          "Tatry, Malopolskie, Poland", "Blavand, Sydvestjylland, Denmark",
          "Tonder, Sonderjylland, Denmark", "Sandvig, Bornholm, Denmark"), start=1)],
]  # fmt: skip
_CALIFORNIAN = [("Anna's Hummingbird", "Calypte", "anna"),
                ("California Towhee", "Melozone", "crissalis"),
                ("Western Gull", "Larus", "occidentalis"),
                ("Acorn Woodpecker", "Melanerpes", "formicivorus"),
                ("California Quail", "Callipepla", "californica"),
                ("Nuttall's Woodpecker", "Dryobates", "nuttallii")]  # fmt: skip
#: Handwritten places Scythebill can't place, and asks about: text naming nothing known,
#: a name of two places, an abbreviation of two, and a place its species contradict.
FREEFORM_UNPLACED_ROWS = [
    SCYTHEBILL_HEADER,
    _freeform("Mallard", "Anas", "platyrhynchos", "2020-01-01", "Back garden"),
    _freeform("White Wagtail", "Motacilla", "alba", "2020-03-01", "Tbilisi, Georgia"),
    _freeform("Common Starling", "Sturnus", "vulgaris", "2020-05-01", "Lake shore, Aus."),
    *[_freeform(*bird, "2020-07-01", "Central Park, England") for bird in _CALIFORNIAN],
    # Placed, and so evidence: a nearby day suggests its country for "Parking lot", but not
    # for "Motel", whose species have never been seen there
    _freeform("Black Phoebe", "Sayornis", "nigricans", "2020-09-01",
              "Madrona Marsh, Los Angeles, California"),
    _freeform("Mallard", "Anas", "platyrhynchos", "2020-09-03", "Parking lot"),
    *[_freeform(*bird, "2020-09-01", "Motel")
      for bird in (("Scarlet Macaw", "Ara", "macao"),
                   ("Resplendent Quetzal", "Pharomachrus", "mocinno"),
                   ("Orange-chinned Parakeet", "Brotogeris", "jugularis"))],
]  # fmt: skip

#: Handwritten places that name no known place, which Scythebill puts inside the location at
#: their coordinates.
FREEFORM_COORDINATES_ROWS = [
    SCYTHEBILL_HEADER,
    # A state, a country without states, a code in three parts
    _freeform("Eurasian Blackbird", "Turdus", "merula", "2024-01-04", "Back garden",
              Latitude="48.8635", Longitude="2.327", Location_Description="Behind the house"),
    _freeform("White Wagtail", "Motacilla", "alba", "2024-01-20", "Harbor wall, Boatyard",
              Latitude="55.676", Longitude="12.568"),
    _freeform("Song Thrush", "Turdus", "philomelos", "2024-02-05", "Heath",
              Latitude="51.56", Longitude="-0.16"),
    # Named like the county there
    _freeform("Anna's Hummingbird", "Calypte", "anna", "2024-02-20", "Los Angeles",
              Latitude="34.05", Longitude="-118.24"),
    # Offshore, a lake, and islands apart from their state
    _freeform("Western Gull", "Larus", "occidentalis", "2024-03-05", "Pelagic",
              Latitude="36.7", Longitude="-122.6"),
    _freeform("Herring Gull", "Larus", "argentatus", "2024-03-20", "Ferry",
              Latitude="43.5", Longitude="-87.2"),
    _freeform("Sooty Tern", "Onychoprion", "fuscatus", "2024-04-05", "Crater",
              Latitude="-27.18", Longitude="-109.43"),
    _freeform("Northern Fulmar", "Fulmarus", "glacialis", "2024-04-20", "Weather station",
              Latitude="70.94", Longitude="-8.7"),
    # Split at the period only to look for a known place
    _freeform("Mallard", "Anas", "platyrhynchos", "2024-05-05", "Upper hide. Lagoon",
              Latitude="38.707", Longitude="-9.136"),
    # Other coordinates (in Spain) on its second row, and another spelling
    _freeform("Gadwall", "Mareca", "strepera", "2024-05-20", "Reservoir path",
              Latitude="48.164", Longitude="11.605"),
    _freeform("Mallard", "Anas", "platyrhynchos", "2024-05-20", "Reservoir path",
              Latitude="40.4", Longitude="-3.7"),
    _freeform("Gray Heron", "Ardea", "cinerea", "2024-05-21", "Reservoir pathh",
              Latitude="48.165", Longitude="11.606"),
    # A place it knows, which the coordinates (in Spain) don't change
    _freeform("House Finch", "Haemorhous", "mexicanus", "2024-06-05", "Border, Portugal",
              Latitude="40.4", Longitude="-3.7"),
    # Placed by its coordinates, and so evidence for one without them
    _freeform("Scarlet Macaw", "Ara", "macao", "2025-02-01", "Lodge balcony",
              Latitude="9.75", Longitude="-84.6"),
    *[_freeform(*bird, "2025-02-01", "Hotel garden")
      for bird in (("Clay-colored Thrush", "Turdus", "grayi"),
                   ("Rufous-tailed Hummingbird", "Amazilia", "tzacatl"),
                   ("Blue-gray Tanager", "Thraupis", "episcopus"),
                   ("Great Kiskadee", "Pitangus", "sulphuratus"))],
]  # fmt: skip
#: Those it can't: no coordinates, half of them, ones that aren't numbers, zeros, open sea, a
#: place with no country, and coordinates the species contradict. The last one is placed.
FREEFORM_COORDINATES_UNPLACED_ROWS = [
    SCYTHEBILL_HEADER,
    _freeform("Mallard", "Anas", "platyrhynchos", "2020-01-01", "Back garden"),
    _freeform("Song Sparrow", "Melospiza", "melodia", "2020-02-01", "Half", Latitude="48.8635"),
    _freeform("Gadwall", "Mareca", "strepera", "2020-03-01", "Words",
              Latitude="north", Longitude="west"),
    _freeform("Red-tailed Hawk", "Buteo", "jamaicensis", "2020-04-01", "Zeros",
              Latitude="0.0", Longitude="0.0"),
    _freeform("Bald Eagle", "Haliaeetus", "leucocephalus", "2020-05-01", "Ocean",
              Latitude="5.0", Longitude="-140.0"),
    _freeform("Sooty Tern", "Onychoprion", "fuscatus", "2020-06-01", "Reef",
              Latitude="8.64", Longitude="111.92"),
    *[_freeform(*bird, "2020-07-01", "Orchard, Long field", Latitude="48.8635",
                Longitude="2.327") for bird in _CALIFORNIAN],
    _freeform("Mallard", "Anas", "platyrhynchos", "2020-09-01", "River front",
              Latitude="38.707", Longitude="-9.136"),
]  # fmt: skip
FREEFORM_FILES = {
    "freeform": FREEFORM_ROWS,
    "freeform_unplaced": FREEFORM_UNPLACED_ROWS,
    "freeform_rules": FREEFORM_RULES_ROWS,
    "freeform_places_2026": FREEFORM_PLACES_2026_ROWS,
    "freeform_coordinates": FREEFORM_COORDINATES_ROWS,
    "freeform_coordinates_unplaced": FREEFORM_COORDINATES_UNPLACED_ROWS,
}


def write_record(path: Path, rows: list[list[str]]) -> None:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def without_observers(source: Path, target: Path) -> None:
    """The list with its observers left out: Pipit imports only into lists without them."""
    text = source.read_text(encoding="utf-8")
    text = re.sub(r"  <user [^>]*/>\n", "", text)
    text = re.sub(r' users="[^"]*"', "", text)
    target.write_text(text, encoding="utf-8")


#: A life list: where each species was first seen, and ticks for locations, some inside others.
#: Its names mean the same species everywhere (``LUMPED_NAMES`` has some that don't).
LOCATIONS_SEEN_HEADER = [
    "Bird", "Scientific name", "First seen", "Place first seen", "British", "Essex", "USA",
    "California", "Los Angeles", "Hawaii", "Spain", "Costa Rica", "Bay Area", "Point Reyes",
    "Europe", "Remarks"]  # fmt: skip
LOCATIONS_SEEN = [
    # First seen in Essex, so not in the United Kingdom again, nor Europe
    ["Mallard", "Anas platyrhynchos", "1987-05-02", "Abberton Reservoir, Essex, England",
     "1", "1", "1", "1", "", "1", "x", "", "1", "", "1", "common"],
    # The same species again, with one new tick
    ["Mallard", "Anas platyrhynchos", "", "", "1", "", "", "", "", "1", "X", "1", "", "", "", ""],
    # Every way to tick, and what isn't one
    ["Gray Heron", "Ardea cinerea", "1988-01-10", "", "x", "", "0", "N", "", "", "X", "", "",
     "", "", ""],
    ["Great Egret", "Ardea alba", "", "", "Y", "y", "✓", "✔", "1", "", "1.0", "yes", "", "1",
     "", ""],
    # Hawaii is in the other United States
    ["Rock Pigeon", "Columba livia", "", "Honolulu, Hawaii", "1", "", "1", "", "", "1", "1",
     "1", "", "", "", ""],
    # Introduced in some of them
    ["House Sparrow", "Passer domesticus", "2001-06-01", "Madrid, Spain", "1", "", "1", "",
     "", "", "1", "1", "1", "1", "", ""],
    ["Mute Swan", "Cygnus olor", "", "", "1", "", "1", "1", "", "", "", "", "", "", "1", ""],
    ["Egyptian Goose", "Alopochen aegyptiaca", "", "", "", "1", "", "", "1", "", "1", "", "",
     "", "", ""],
    # Two rows of one checklist: merged, with both rows' ticks
    ["Black Phoebe", "Sayornis nigricans", "2024-04-13", "Madrona Marsh, California",
     "", "", "1", "", "", "", "", "1", "", "", "", ""],
    ["Black Phoebe", "Sayornis nigricans", "2024-04-13", "Madrona Marsh, California",
     "", "", "", "", "1", "", "", "", "", "1", "", ""],
    # Not imported: its ticks aren't either
    ["Pinkish Warbler", "Setophaga rosea", "", "", "1", "1", "1", "", "", "", "", "", "", "",
     "", ""],
    ["", "", "", "", "9", "4", "8", "5", "4", "4", "8", "6", "3", "4", "4", ""],
]  # fmt: skip
#: Their columns, by the locations' IDs (the same in each list); not in the sheet's order,
#: which the sightings follow (after the ones guessed). The trip list has Bay Area and, inside
#: it, Point Reyes.
SEEN_AT = {"2": "DATE", "3": "LOCATION", "7": "PLACE_SEEN:_usst_califo",
           "4": "PLACE_SEEN:_ct_unikin",
           "5": "PLACE_SEEN:_scyco_GB-ENG-ESS", "6": "PLACE_SEEN:_ct_unista",
           "8": "PLACE_SEEN:_scyco_US-CA-037", "9": "PLACE_SEEN:_usst_hawaii",
           "10": "PLACE_SEEN:_ct_spain", "11": "PLACE_SEEN:_ct_cosric",
           "14": "PLACE_SEEN:__europe"}  # fmt: skip
SEEN_AT_TRIPS = {**SEEN_AT, "12": "PLACE_SEEN:bayare", "13": "PLACE_SEEN:poirey"}

#: A yard list: ticks for new locations, one of them inside a location also ticked.
YARD_LIST_HEADER = ["Bird", "Yard", "Work", "California", "Never", "Point Reyes"]
YARD_LIST = [
    ["Mallard", "1", "", "1", "", "1"],
    ["Mallard", "1", "x", "", "0", ""],
    ["House Sparrow", "Y", "1", "", "", ""],
    ["Mute Swan", "", "", "1", "", "1"],
    ["No Such Bird", "1", "1", "1", "1", "1"],
]
#: Yard's column comes before California's, whose sightings still come first. Nothing is seen
#: at Never, so it goes again, and Spain with it if nothing else uses it.
YARDS = {"1": "PLACE_SEEN:_usst_califo+Yard", "2": "PLACE_SEEN:_ct_unikin+Work",
         "3": "PLACE_SEEN:_usst_califo", "4": "PLACE_SEEN:_ct_spain+Never",
         "5": None}  # fmt: skip
#: The trip list has Point Reyes in Bay Area already: that one is used.
YARDS_TRIPS = {**YARDS, "5": "PLACE_SEEN:bayare+Point Reyes"}

#: A life list with lumped names, ticked where they're different species. Its headers say which
#: locations.
LUMPED_NAMES_HEADER = [
    "Bird", "First seen", "Place first seen", "South Africa", "Ethiopia", "Kenya", "India",
    "Malaysia", "Japan", "California", "Costa Rica", "Ecuador", "Brazil", "Africa"]  # fmt: skip
LUMPED_NAMES = [
    # Red-cowled in Ethiopia and Kenya; Africa adds nothing, whichever species it would be
    ["Red-collared Widowbird", "", "", "1", "1", "", "", "", "", "", "", "", "", "1"],
    # Its Ethiopian one again, and a new tick
    ["Red-collared Widowbird", "2019-02-03", "Kruger, South Africa", "1", "1", "1", "", "", "",
     "", "", "", "", ""],
    # Western, Eastern and American, first seen as one of them
    ["Barn Owl", "1990-05-06", "Abberton Reservoir, Essex, England", "1", "", "", "1", "1", "",
     "1", "1", "", "", ""],
    # Several species in one location: a "sp." there
    ["Blue-crowned Motmot", "", "", "", "", "", "", "", "", "", "1", "1", "1", ""],
    ["Audubon's Shearwater", "", "", "1", "", "1", "", "", "", "", "", "1", "1", ""],
    ["Black-headed Grosbeak", "2001-06-01", "Yosemite, California", "", "", "", "1", "", "1",
     "1", "", "", "", ""],
    ["Bar-tailed Lark", "", "", "1", "", "", "1", "", "", "", "", "", "", ""],
    # Doubtful names: not on the checklist where first seen, but on a ticked location's
    ["Bald Ibis", "2005-07-08", "Yosemite, California", "1", "", "", "", "", "", "", "", "", "",
     ""],
    # ... on the second row's only
    ["Asian Pied Starling", "", "", "", "", "", "", "", "", "", "1", "", "", ""],
    ["Asian Pied Starling", "", "", "", "", "", "1", "1", "", "", "", "", "", ""],
    # ... on neither, so it's asked about
    ["Bar-tailed Pheasant", "", "", "", "", "", "", "", "", "1", "1", "", "", ""],
    # Unknown, with ticks
    ["Mystery Bird", "", "", "1", "", "", "1", "", "", "", "", "", "", ""],
]  # fmt: skip
LUMPED_AT = {"1": "DATE", "2": "LOCATION"}

#: A British life list, for guessing its columns: Essex is England's (British has far more
#: ticks than Hawaii), Georgia is the state (Hawaii has ticks, the country has none), and UK is
#: British again. Kenya has numbers of birds, and France has one tick, marks for "not seen" and
#: a total. (In ``LOCATIONS_SEEN``, with as many ticks in the US as in Britain, Essex stays not
#: recognized.)
LOCATIONS_GUESSED_HEADER = [
    "No", "Family", "Bird", "Scientific name", "British", "Essex", "Hawai'i", "S Africa", "UAE",
    "UK", "W Pal", "Georgia", "Kenya", "France", "N America", "Kruger, South Africa", "Spian",
    "World", "Trinidad", "Notes"]  # fmt: skip
LOCATIONS_GUESSED = [
    ["1", "Ducks", "Mallard", "Anas platyrhynchos", "1", "1", "1", "", "x", "1", "1", "1", "12",
     "0", "1", "", "1", "1", "", "common"],
    ["2", "Herons", "Gray Heron", "Ardea cinerea", "1", "1", "", "1", "x", "1", "1", "", "3",
     "N", "", "1", "✓", "1", "", ""],
    ["3", "Herons", "Great Egret", "Ardea alba", "1", "", "", "Y", "", "1", "1", "1", "40",
     "1", "1", "1", "", "1", "1", ""],
    ["4", "Pigeons", "Rock Pigeon", "Columba livia", "1", "1", "1", "1", "X", "1", "1", "1", "7",
     "-", "1", "", "1", "1", "1", ""],
    ["5", "Sparrows", "House Sparrow", "Passer domesticus", "1", "1", "", "1", "", "1", "1", "",
     "25", "", "", "", "1", "1", "", "garden"],
    ["6", "Ducks", "Mute Swan", "Cygnus olor", "1", "", "", "", "", "1", "1", "", "2",
     "", "", "", "", "1", "", ""],
    ["", "", "", "", "6", "4", "2", "4", "3", "6", "6", "3", "", "1", "3", "2", "4", "6", "2",
     ""],
]  # fmt: skip


def main() -> None:
    target = Path(sys.argv[1])
    bsxm = target.parent / "bsxm"
    without_observers(bsxm / "trip_report.bsxm", bsxm / "trip_report.no_observers.bsxm")
    target.mkdir(parents=True, exist_ok=True)
    checklists = my_data()
    write(target / "my_data.csv", HEADER, checklists)
    old = Checklist("S4001", "US-CA", "Los Angeles", "L1001", "Madrona Marsh Preserve",
                    "33.8250", "-118.3410", "2022-10-02", "08:45 AM", TRAVELING, "1.5", "1",
                    "0.8", "", "2")  # fmt: skip
    old.species("White-crowned Sparrow", "Zonotrichia leucophrys", "8", details="Back for winter")
    old.species("Black Phoebe", "Sayornis nigricans", "1")
    write(target / "my_data_hours.csv", hours_header(), [old])
    bad = Checklist("S5001", "US-CA", "Los Angeles", "L1001", "Madrona Marsh Preserve",
                    "33.8250", "-118.3410", "2024-02-30", "08:00 AM", CASUAL)  # fmt: skip
    bad.species("Mallard", "Anas platyrhynchos", "1")
    write(target / "my_data_bad_date.csv", HEADER, [bad])
    write_record(target / "ebird_record.csv", RECORD_ROWS)
    write_record(target / "ebird_record_unknown_place.csv", UNKNOWN_PLACE_ROWS)
    write_record(target / "life_list.csv", LIFE_2023)
    write_record(target / "life_list_old.csv", LIFE_OLD)
    write_record(target / "scythebill.csv", SCYTHEBILL_ROWS)
    write_record(target / "scythebill_dates.csv", SCYTHEBILL_DATES)
    write_record(target / "coordinates.scythebill.csv", COORDINATE_ROWS)
    write_record(target / "trip_comments.scythebill.csv", TRIP_COMMENT_ROWS)
    write_record(target / "observers.scythebill.csv", OBSERVER_ROWS)
    for name, rows in FREEFORM_FILES.items():
        write_record(target / f"{name}.scythebill.csv", rows)
    write_record(target / "taxonomies.scythebill.csv", TAXONOMY_ROWS)
    write_record(target / "avilist.scythebill.csv", AVILIST_ROWS)
    write_record(target / "mammals_only.scythebill.csv", MAMMALS_ONLY_ROWS)
    write_record(target / "locations_seen.csv", [LOCATIONS_SEEN_HEADER, *LOCATIONS_SEEN])
    write_record(target / "yard_list.csv", [YARD_LIST_HEADER, *YARD_LIST])
    write_record(target / "lumped_names.csv", [LUMPED_NAMES_HEADER, *LUMPED_NAMES])
    write_record(target / "locations_guessed.csv",
                 [LOCATIONS_GUESSED_HEADER, *LOCATIONS_GUESSED])  # fmt: skip
    checklists = target / "checklists"
    checklists.mkdir(exist_ok=True)
    for name, rows in CHECKLISTS.items():
        write_record(checklists / name, rows)
    for path, answer in EBIRD_API.items():
        target_file = target / "ebird_api" / f"{path}.json"
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text("" if answer is None else json.dumps(answer), encoding="utf-8")
    cases = [
        {"name": "new_list", "list": NEW, "file": "my_data.csv"},
        {"name": "new_list_avilist", "list": NEW, "file": "my_data.csv",
         "display": "avilist"},
        {"name": "new_list_resolved", "list": NEW, "file": "my_data.csv",
         "taxa": {"Pinkish Warbler|Setophaga rosea": "spCardever"}},
        {"name": "hours", "list": NEW, "file": "my_data_hours.csv"},
        {"name": "bad_date", "list": NEW, "file": "my_data_bad_date.csv"},
        {"name": "trips_only_new", "list": TRIPS, "file": "my_data.csv"},
        # into a list with observers: who saw them is asked, then the duplicate questions
        *[{"name": f"observed_{locations}_{observers}", "list": OBSERVED, "file": "my_data.csv",
           "onlyNewDates": False, "users": ["cy", "ab"], "locations": locations,
           "observers": observers}
          for locations in ("merge", "separate") for observers in ("merge", "existing")],
        {"name": "trips_all_dates", "list": TRIPS, "file": "my_data.csv",
         "onlyNewDates": False},
        {"name": "trips_drop", "list": TRIPS, "file": "my_data.csv", "onlyNewDates": False,
         "duplicates": "drop"},
        {"name": "trips_overwrite", "list": TRIPS, "file": "my_data.csv",
         "onlyNewDates": False, "duplicates": "overwrite"},
        {"name": "trips_avilist", "list": TRIPS, "file": "my_data.csv", "onlyNewDates": False,
         "display": "avilist", "duplicates": "drop"},
    ]  # fmt: skip
    record = [
        {"name": "record_new", "list": NEW, "file": "ebird_record.csv"},
        {"name": "record_new_avilist", "list": NEW, "file": "ebird_record.csv",
         "display": "avilist"},
        {"name": "record_resolved", "list": NEW, "file": "ebird_record.csv",
         "taxa": {"Pinkish Warbler|Setophaga|rosea": "spCardever"}},
        {"name": "record_trips", "list": TRIPS, "file": "ebird_record.csv",
         "duplicates": "drop"},
        {"name": "record_unknown_place", "list": NEW, "file": "ebird_record_unknown_place.csv"},
        # Pipit's own Save for eBird of trip_report.bsxm (checked against Scythebill's in
        # tests/ebird), imported back
        {"name": "record_export_new", "list": NEW, "file": "trip_report.ebird.csv"},
        {"name": "record_export_avilist", "list": NEW, "file": "trip_report.ebird.csv",
         "display": "avilist"},
        {"name": "record_export_back", "list": TRIPS, "file": "trip_report.ebird.csv",
         "duplicates": "drop"},
        {"name": "record_export_overwrite", "list": TRIPS, "file": "trip_report.ebird.csv",
         "duplicates": "overwrite"},
        {"name": "record_export_back_avilist", "list": TRIPS, "file": "trip_report.ebird.csv",
         "display": "avilist", "duplicates": "drop"},
    ]  # fmt: skip
    cases += [{**case, "format": "ebirdRecord"} for case in record]
    life = [
        {"name": "life_new", "list": NEW, "file": "life_list.csv", "format": "lifeList2023"},
        {"name": "life_avilist", "list": NEW, "file": "life_list.csv", "display": "avilist",
         "format": "lifeList2023"},
        {"name": "life_trips", "list": TRIPS, "file": "life_list.csv", "duplicates": "drop",
         "format": "lifeList2023", "taxa": {"Pinkish Warbler|Setophaga rosea": "spCardever"}},
        {"name": "life_old_new", "list": NEW, "file": "life_list_old.csv", "format": "lifeList"},
        {"name": "life_old_trips", "list": TRIPS, "file": "life_list_old.csv",
         "duplicates": "overwrite", "format": "lifeList"},
    ]  # fmt: skip
    cases += life
    scythebill = [
        {"name": "csv_edge_new", "list": NEW, "file": "scythebill.csv"},
        {"name": "csv_edge_avilist", "list": NEW, "file": "scythebill.csv",
         "display": "avilist"},
        {"name": "csv_edge_trips", "list": TRIPS, "file": "scythebill.csv",
         "taxa": {"Pinkish Warbler|||rosea|Setophaga": "spCardever"}},
        # Pipit's own Save as Scythebill CSV (checked against Scythebill's in tests/csvio)
        # of fixture lists, imported into a new list and back into the list
        {"name": "csv_trip_report_new", "list": NEW,
         "file": "trip_report.no_observers.scythebill.csv"},
        {"name": "csv_trip_report_back", "list": TRIPS,
         "file": "trip_report.no_observers.scythebill.csv", "duplicates": "drop"},
        {"name": "csv_trip_report_avilist", "list": NEW, "display": "avilist",
         "file": "trip_report.no_observers.scythebill.csv"},
        {"name": "csv_visits_new", "list": NEW, "file": "visits.scythebill.csv"},
        {"name": "csv_coordinates", "list": NEW, "file": "coordinates.scythebill.csv"},
        {"name": "csv_locations_new", "list": NEW, "file": "locations.scythebill.csv"},
        {"name": "csv_trips_new", "list": NEW, "file": "trips.scythebill.csv"},
        {"name": "csv_trips_back", "list": "../bsxm/trips.bsxm", "file": "trips.scythebill.csv",
         "duplicates": "overwrite"},
        {"name": "csv_checklists_new", "list": NEW, "file": "checklists.scythebill.csv"},
        {"name": "csv_dates_new", "list": NEW, "file": "scythebill_dates.csv"},
        # Undated rows' visit comments as trip notes, into a new list and one with trips
        {"name": "csv_trip_comments_new", "list": NEW, "file": "trip_comments.scythebill.csv"},
        {"name": "csv_trip_comments_trips", "list": TRIPS,
         "file": "trip_comments.scythebill.csv"},
        # Observers: from the file (into a list with or without them), or chosen for a file
        # without any; then the duplicate questions a list with observers asks
        {"name": "csv_observers_new", "list": NEW, "file": "observers.scythebill.csv"},
        {"name": "csv_observers_trips", "list": OBSERVED, "file": "observers.scythebill.csv"},
        {"name": "csv_observed_new", "list": NEW, "file": "trip_report.scythebill.csv"},
        {"name": "csv_observed_back", "list": OBSERVED, "file": "trip_report.scythebill.csv",
         "duplicates": "drop"},
        *[{"name": f"csv_observed_trips_{locations}_{observers}", "list": TRIPS,
           "file": "trip_report.scythebill.csv", "locations": locations,
           "observers": observers}
          for locations in ("merge", "separate") for observers in ("merge", "import", "existing")],
        *[{"name": f"csv_chosen_{observers}", "list": OBSERVED, "users": ["ew"],
           "file": "trip_report.no_observers.scythebill.csv", "locations": "merge",
           "observers": observers}
          for observers in ("merge", "import", "existing")],
        {"name": "csv_observed_trips_avilist", "list": TRIPS, "display": "avilist",
         "file": "trip_report.scythebill.csv", "locations": "merge", "observers": "existing"},
        {"name": "csv_chosen_avilist", "list": OBSERVED, "display": "avilist", "users": ["ab"],
         "file": "trip_report.no_observers.scythebill.csv", "locations": "merge",
         "observers": "merge"},
        # Handwritten places: placed into a new list (in both taxonomies) and into one with
        # places of its own to reuse; and some Scythebill would ask about
        {"name": "csv_freeform_new", "list": NEW, "file": "freeform.scythebill.csv"},
        {"name": "csv_freeform_avilist", "list": NEW, "display": "avilist",
         "file": "freeform.scythebill.csv"},
        {"name": "csv_freeform_trips", "list": TRIPS, "file": "freeform.scythebill.csv"},
        {"name": "csv_freeform_rules", "list": NEW, "file": "freeform_rules.scythebill.csv"},
        {"name": "csv_freeform_places_2026", "list": NEW,
         "file": "freeform_places_2026.scythebill.csv"},
        {"name": "csv_freeform_unplaced", "list": NEW,
         "file": "freeform_unplaced.scythebill.csv"},
        {"name": "csv_freeform_coordinates", "list": NEW,
         "file": "freeform_coordinates.scythebill.csv"},
        {"name": "csv_freeform_coordinates_unplaced", "list": NEW,
         "file": "freeform_coordinates_unplaced.scythebill.csv"},
        *[{"name": f"csv_taxonomies_{name}", "list": MAMMALS, "display": display,
           "file": "taxonomies.scythebill.csv", "duplicates": duplicates,
           "taxa": {"test-mammals|Snow Leopard|Panthera uncia|||": "spPanonc"}}
          for name, display, duplicates in (("drop", "clements", "drop"),
                                            ("avilist", "avilist", "drop"),
                                            ("overwrite", "clements", "overwrite"),
                                            ("import_all", "clements", "importAll"))],
        {"name": "csv_taxonomies_new_list", "list": NEW, "file": "taxonomies.scythebill.csv"},
        {"name": "csv_taxonomy_avilist", "list": MAMMALS, "file": "avilist.scythebill.csv"},
        {"name": "csv_taxonomy_avilist_shown", "list": MAMMALS, "display": "avilist",
         "file": "avilist.scythebill.csv"},
        {"name": "csv_taxonomy_mammals_only", "list": MAMMALS,
         "file": "mammals_only.scythebill.csv",
         "taxa": {"test-mammals|Tiger|Panthera tigris|||": "spArdeaalb"}},
    ]  # fmt: skip
    cases += [{**case, "format": "scythebillCsv"} for case in scythebill]
    checklist_cases = [
        {"name": "checklist_hotspot", "list": NEW, "file": "checklists/S1001.csv"},
        {"name": "checklist_personal", "list": NEW, "file": "checklists/S1002.csv"},
        {"name": "checklist_german", "list": NEW, "file": "checklists/S1003.csv"},
        {"name": "checklist_area", "list": NEW, "file": "checklists/S1004.csv"},
        {"name": "checklist_hotspot_trips", "list": TRIPS, "file": "checklists/S1001.csv",
         "display": "avilist", "taxa": {"Pinkish Warbler": "spCardever"}},
        {"name": "checklist_unknown_place", "list": NEW, "file": "checklists/S1099.csv"},
    ]  # fmt: skip
    cases += [{**case, "format": "ebirdChecklist", "ebirdApi": "ebird_api"}
              for case in checklist_cases]  # fmt: skip
    # Any spreadsheet (make_spreadsheet_fixtures.py writes these files): the same sheet in each
    # kind of file, columns changed from what's guessed, a sheet without dates, trips
    unknown = {"taxa": {"|Pinkish Warbler|Setophaga rosea|||": "spCardever"}}
    spreadsheets = [
        *[{"name": f"sheet_{kind}", "list": NEW, "file": f"sheet.{kind}"}
          for kind in ("csv", "xlsx", "xls")],
        {"name": "sheet_avilist", "list": NEW, "file": "sheet.xlsx", "display": "avilist"},
        {"name": "sheet_resolved", "list": TRIPS, "file": "sheet.xlsx", **unknown},
        {"name": "sheet_chosen", "list": TRIPS, "file": "sheet.xls",
         "columns": {"3": None, "5": "LOCATION_LEVEL:5", "7": "LOCATION_LEVEL:2",
                     "9": "MALE", "12": "VISIT_COMMENTS"}},
        {"name": "sheet_life_list", "list": NEW, "file": "sheet.xlsx", "sheet": "Life list"},
        {"name": "sheet_trips", "list": NEW, "file": "sheet_trips.csv"},
        *[{"name": f"sheet_formats_{kind}", "list": NEW, "file": f"sheet_formats.{kind}"}
          for kind in ("xlsx", "xls")],
        {"name": "sheet_locations_seen", "list": NEW, "file": "locations_seen.csv",
         "columns": SEEN_AT},
        {"name": "sheet_locations_seen_avilist", "list": NEW, "file": "locations_seen.csv",
         "columns": SEEN_AT, "display": "avilist"},
        {"name": "sheet_locations_seen_trips", "list": TRIPS, "file": "locations_seen.csv",
         "columns": SEEN_AT_TRIPS},
        {"name": "sheet_locations_seen_observed", "list": OBSERVED, "file": "locations_seen.csv",
         "columns": SEEN_AT_TRIPS, "users": ["ew", "ab"]},
        {"name": "sheet_new_locations", "list": NEW, "file": "yard_list.csv",
         "columns": YARDS},
        {"name": "sheet_new_locations_trips", "list": TRIPS, "file": "yard_list.csv",
         "columns": YARDS_TRIPS},
        {"name": "sheet_lumped_names", "list": NEW, "file": "lumped_names.csv",
         "columns": LUMPED_AT},
        {"name": "sheet_lumped_names_avilist", "list": NEW, "file": "lumped_names.csv",
         "columns": LUMPED_AT, "display": "avilist"},
        # A name chosen by hand is that species at every location ticked
        {"name": "sheet_lumped_names_trips", "list": TRIPS, "file": "lumped_names.csv",
         "columns": LUMPED_AT, "taxa": {"|Bar-tailed Pheasant||||": "spSyrmahum"}},
        {"name": "sheet_locations_guessed", "list": NEW, "file": "locations_guessed.csv"},
        {"name": "sheet_locations_guessed_avilist", "list": NEW,
         "file": "locations_guessed.csv", "display": "avilist"},
        {"name": "sheet_locations_guessed_trips", "list": TRIPS,
         "file": "locations_guessed.csv"},
    ]  # fmt: skip
    cases += [{**case, "format": "spreadsheet"} for case in spreadsheets]
    lines = [json.dumps({"format": "myData", **case}, ensure_ascii=False) for case in cases]
    (target / "cases.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
