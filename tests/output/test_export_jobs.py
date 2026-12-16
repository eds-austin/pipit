"""The export jobs on their own, without Qt: the options built from settings, and each job
run on a fixture list (their output is checked against Scythebill in the oracle tests)."""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pipit.config.settings import AppSettings
from pipit.domain.locations import predefined_locations
from pipit.output.export_jobs import (
    CsvJob,
    EBirdJob,
    MadeTripReport,
    PrintJob,
    SpreadsheetJob,
    TripReportJob,
    WordJob,
    letter_paper,
    print_options,
    spreadsheet_options,
    trip_report_options,
    uses_miles,
)
from pipit.storage.lists import import_bsxm
from pipit_taxonomy.taxa.model import TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
WASHINGTON = json.dumps({"fields": [{"type": "LOCATION", "bool": "ALL",
                                     "value": {"type": "IN", "id": "wa"}}]})  # fmt: skip


def test_options_follow_the_settings() -> None:
    settings = replace(AppSettings(), print_compact=True, print_maximum_sightings=3,
                       xlsx_show_notes=True, xlsx_user_output="NAMES",
                       trip_itinerary=False, distance_unit="mi")  # fmt: skip
    printed = print_options(settings)
    assert printed.compact and printed.maximum_sightings == 3
    spreadsheet = spreadsheet_options(settings)
    assert spreadsheet.show_notes and spreadsheet.user_output == "NAMES"
    trip = trip_report_options(settings, country="DE")
    assert not trip.itinerary and trip.use_miles


@pytest.mark.parametrize(
    ("unit", "country", "miles"),
    [
        ("auto", "US", True),
        ("auto", "GB", True),
        ("auto", "DE", False),
        ("km", "US", False),
        ("mi", "DE", True),
    ],
)
def test_miles_by_choice_then_country(unit: str, country: str, miles: bool) -> None:
    assert uses_miles(unit, country) is miles


def test_letter_paper_by_country() -> None:
    assert letter_paper("US")
    assert not letter_paper("DE")


# ------------------------------------------------------------------ the jobs (need the pack)


@pytest.fixture(scope="module")
def birds(pack: Any) -> Any:
    base, _avilist = pack.load_base_and_avilist()
    return base


def _list(pack: Any, folder: Path, name: str) -> Path:
    path = folder / f"{name}.pipit"
    import_bsxm(FIXTURES / f"{name}.bsxm", path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    return path


@pytest.mark.scythebill
def test_print_writes_the_page(pack: Any, built_pack: Path, birds: Any, tmp_path: Path) -> None:
    job = PrintJob(_list(pack, tmp_path, "queries"), built_pack, birds, TaxonType.SPECIES,
                   WASHINGTON, "queries", "2 Dec 2026", print_options(AppSettings()))  # fmt: skip
    outcome = job.run()
    assert outcome.message == "Opened in your browser to print"
    assert outcome.path is not None and outcome.path.suffix == ".html"
    assert "<html" in outcome.path.read_text(encoding="utf-8")


@pytest.mark.scythebill
def test_spreadsheet_is_written_where_chosen(pack: Any, built_pack: Path, birds: Any,
                                             tmp_path: Path) -> None:  # fmt: skip
    target = tmp_path / "wa.xlsx"
    job = SpreadsheetJob(_list(pack, tmp_path, "queries"), built_pack, birds, TaxonType.SPECIES,
                         WASHINGTON, spreadsheet_options(AppSettings()), target)  # fmt: skip
    outcome = job.run()
    assert outcome.message == "Saved wa.xlsx" and outcome.path == target
    assert zipfile.is_zipfile(target)


@pytest.mark.scythebill
def test_scythebill_csv_counts_its_sightings(pack: Any, built_pack: Path, birds: Any,
                                             tmp_path: Path) -> None:  # fmt: skip
    target = tmp_path / "wa.csv"
    job = CsvJob(_list(pack, tmp_path, "queries"), built_pack, birds, TaxonType.SPECIES,
                 WASHINGTON, target, excel_compatible=False)  # fmt: skip
    outcome = job.run()
    assert outcome.path == target
    assert outcome.message.startswith("Saved ") and outcome.message.endswith(
        " sightings as Scythebill CSV in wa.csv"
    )
    assert target.read_text(encoding="utf-8").startswith('"Taxonomy","Common","Scientific"')


@pytest.mark.scythebill
def test_ebird_writes_record_format(pack: Any, built_pack: Path, tmp_path: Path) -> None:
    target = tmp_path / "wa.csv"
    outcome = EBirdJob(_list(pack, tmp_path, "queries"), built_pack, WASHINGTON, target).run()
    assert outcome.path == target
    assert outcome.message.startswith("Saved ") and "records for eBird in wa.csv" in (
        outcome.message
    )
    assert target.read_text(encoding="utf-8").count("\n") > 100


@pytest.mark.scythebill
def test_ebird_with_nothing_detailed_enough_writes_nothing(pack: Any, built_pack: Path,
                                                           tmp_path: Path) -> None:  # fmt: skip
    nowhere = json.dumps({"fields": [{"type": "LOCATION", "bool": "ALL",
                                      "value": {"type": "IS_NOT_SET"}}]})  # fmt: skip
    target = tmp_path / "none.csv"
    outcome = EBirdJob(_list(pack, tmp_path, "queries"), built_pack, nowhere, target).run()
    assert outcome.path is None and outcome.message.startswith("No sightings to export")
    assert not target.exists()


@pytest.mark.scythebill
def test_trip_report_then_word(pack: Any, built_pack: Path, birds: Any, tmp_path: Path) -> None:
    job = TripReportJob(_list(pack, tmp_path, "trip_report"), built_pack, birds,
                        TaxonType.SPECIES, '{"fields": []}',
                        trip_report_options(AppSettings(), country="DE"), ("cr1",))  # fmt: skip
    outcome = job.run()
    made = outcome.payload
    assert isinstance(made, MadeTripReport)
    assert outcome.path == made.page and made.page.read_text(encoding="utf-8") == made.html
    assert outcome.message == "Trip report copied to the clipboard and opened in your browser"
    target = tmp_path / "trip.docx"
    saved = WordJob(made.report, target, letter_paper=False).run()
    assert saved.message == "Saved trip.docx" and saved.path == target
    assert zipfile.is_zipfile(target)
