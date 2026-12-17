"""Trip reports exactly as Scythebill writes them (tools/oracle/PrintOracle.java's trip mode:
TripReportDocOutput as SaveAsTripReportAction sets it up, on
tests/fixtures/bsxm/trip_report.bsxm). The HTML and its plain-text copy must be
byte-identical: the fixtures keep each one's size and SHA-256. So must the Word document's
``word/document.xml`` and its relationships (the package's metadata says who wrote it and
when). To see a difference, run the oracle (tools/oracle/run.sh) and diff its files with
Pipit's."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.output.trip_report import (
    TripReport,
    TripReportOptions,
    load_report_data,
    trip_report,
    trips_trip_report,
)
from pipit.query.checklists import Checklists
from pipit.query.engine import EngineContext
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit.storage.repository import load_extended_taxonomies
from pipit_taxonomy.taxa.model import TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures"
TRIP = FIXTURES / "oracle" / "trip_report"


def _docx_summarizer() -> ModuleType:
    path = Path(__file__).parents[2] / "tools" / "oracle" / "summarize_docx.py"
    spec = importlib.util.spec_from_file_location("summarize_docx", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SUMMARIZE_DOCX = _docx_summarizer()


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().split("\n") if line.strip()]


def _options(case: dict[str, Any]) -> TripReportOptions:
    options = case["options"]
    return TripReportOptions(
        include_scientific=options["includeScientific"], itinerary=options["includeItinerary"],
        species_table=options["includeSpeciesTable"], species_list=options["includeSpeciesList"],
        show_status=options["showStatus"], lifers_in_bold=options["lifersInBold"],
        use_miles=case["useMiles"],
        show_all_taxonomies=options.get("showAllTaxonomies", False),
    )  # fmt: skip


class Reporter:
    def __init__(self, pack: Any, bsxm: Path, tmp_path: Path) -> None:
        result = import_bsxm(bsxm, tmp_path / "list.pipit", pack.base_taxonomy_id,
                             pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
        self.database = ListDatabase.open(result.list_path)
        connection = self.database.connection
        self.query_list = load_query_list(connection)
        self.checklists = Checklists(pack, connection, self.query_list)
        self.data = load_report_data(connection, self.query_list)
        self.clements, self.avilist = pack.load_base_and_avilist()
        self.extended = {taxonomy.id: taxonomy
                         for taxonomy in load_extended_taxonomies(connection)}  # fmt: skip
        self.contexts: dict[tuple[str, str], EngineContext] = {}

    def report(self, case: dict[str, Any]) -> TripReport:
        key = (case["display"], case["depth"])
        if key not in self.contexts:
            display = case["display"]
            taxonomy = self.extended.get(display) or (
                self.avilist if display == "avilist" else self.clements
            )
            self.contexts[key] = EngineContext(
                self.query_list, taxonomy, TaxonType[case["depth"].upper()],
                users=frozenset(self.data.users),
                extended=display if display in self.extended else None,
            )  # fmt: skip
        # The list's other taxonomies: the birds (in eBird/Clements) and its own
        extended = case["display"] if case["display"] in self.extended else None
        others = [(taxonomy_id, taxonomy) for taxonomy_id, taxonomy
                  in [(None, self.clements), *self.extended.items()]
                  if taxonomy_id != extended]  # fmt: skip
        trips = None
        if "trips" in case:
            trips = [self.query_list.trips[xml_id] for xml_id in case["trips"]]
        if case.get("fromTrips"):
            assert trips is not None
            return trips_trip_report(context=self.contexts[key], checklists=self.checklists,
                                     data=self.data, trips=trips, options=_options(case),
                                     names_preference=case["namesOrder"],
                                     others=others)  # fmt: skip
        return trip_report(context=self.contexts[key], checklists=self.checklists,
                           data=self.data, query_json=json.dumps(case["query"]),
                           options=_options(case), names_preference=case["namesOrder"],
                           trips=trips, others=others)  # fmt: skip


def _summary(name: str, data: bytes) -> dict[str, Any]:
    return {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


@pytest.fixture(scope="module")
def reporter(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> Reporter:
    return Reporter(pack, FIXTURES / "bsxm" / "trip_report.bsxm",
                    tmp_path_factory.mktemp("trip"))  # fmt: skip


def _differing(reporter: Reporter, suffix: str = "") -> list[str]:
    html_expected = {line["name"]: line for line in _jsonl(TRIP / f"html{suffix}.jsonl")}
    text_expected = {line["name"]: line for line in _jsonl(TRIP / f"text{suffix}.jsonl")}
    docx_expected = {line["name"]: line for line in _jsonl(TRIP / f"docx{suffix}.jsonl")}
    differing = []
    for case in _jsonl(TRIP / f"cases{suffix}.jsonl"):
        if html_expected[case["name"]].get("error"):
            continue  # Scythebill fails on it (see make_trip_report_cases.py)
        report = reporter.report(case)
        html, text = report.html()
        name = case["name"]
        if _summary(name, html.encode()) != html_expected[name]:
            differing.append(f"{name}.html")
        if _summary(name, text.encode()) != text_expected[name]:
            differing.append(f"{name}.txt")
        if SUMMARIZE_DOCX.summary(name, report.word()[0]) != docx_expected[name]:
            differing.append(f"{name}.docx")
    return differing


@pytest.mark.scythebill
def test_reports_match_scythebill(reporter: Reporter) -> None:
    assert _differing(reporter) == []


@pytest.mark.scythebill
def test_reports_in_a_list_taxonomy(pack: Any, tmp_path: Path) -> None:
    """In queries_mammals.bsxm's own taxonomy: everything, its trips (from the Reports and
    the Trips screens), and the birds, whose report lists the mammals' lifers too; and with
    "show all taxonomies", a section for the other taxonomy, both ways round."""
    reporter = Reporter(pack, FIXTURES / "bsxm" / "queries_mammals.bsxm", tmp_path)
    assert _differing(reporter, ".mammals") == []


@pytest.mark.private
def test_real_list_reports(pack: Any, tmp_path: Path) -> None:
    """Eric's list (never copied): ``PIPIT_PRIVATE_BSXM``, and in ``PIPIT_PRIVATE_TRIP``
    PrintOracle's trip-mode output for it: ``cases.jsonl`` with the files of each case."""
    bsxm = os.environ.get("PIPIT_PRIVATE_BSXM")
    oracle = os.environ.get("PIPIT_PRIVATE_TRIP")
    if not bsxm or not oracle:
        pytest.skip("set PIPIT_PRIVATE_BSXM and PIPIT_PRIVATE_TRIP to run")
    reporter = Reporter(pack, Path(bsxm), tmp_path)
    differing = []
    for case in _jsonl(Path(oracle) / "cases.jsonl"):
        name = case["name"]
        if (Path(oracle) / f"{name}.error").exists():
            continue  # Scythebill fails on it (a synthetic region as the report's place)
        report = reporter.report(case)
        html, text = report.html()
        if html.encode() != (Path(oracle) / f"{name}.html").read_bytes():
            differing.append(f"{name}.html")
        if text.encode() != (Path(oracle) / f"{name}.txt").read_bytes():
            differing.append(f"{name}.txt")
        theirs = zipfile.ZipFile(Path(oracle) / f"{name}.docx")
        mine = zipfile.ZipFile(io.BytesIO(report.word()[0]))
        for part in ("word/document.xml", "word/_rels/document.xml.rels"):
            if mine.read(part) != theirs.read(part):
                differing.append(f"{name}.docx")
                break
    assert differing == []
