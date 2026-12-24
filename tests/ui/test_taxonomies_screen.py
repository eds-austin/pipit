"""The Taxonomies screen driven by the keyboard (offscreen): switch the birds between AviList
and eBird/Clements, browse the list's own taxonomy (the test mammals) on Species and Locations,
and delete it with its sightings, then undo."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from qt_wait import wait_until
from test_enter_screen import Running, _start, _stop, alt, ctrl, database_rows, key, wait_focus

from pipit.domain.locations import predefined_locations
from pipit.output.export_jobs import ExportKind
from pipit.storage.lists import import_bsxm

pytestmark = [pytest.mark.ui, pytest.mark.scythebill]
FIXTURE = Path(__file__).parents[1] / "fixtures" / "bsxm" / "taxonomies.bsxm"
MAMMALS = "SELECT count(*) FROM sightings WHERE taxonomy_id = 'test-mammals'"


@pytest.fixture
def running(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> Iterator[Running]:
    path = tmp_path / "taxonomies.pipit"
    import_bsxm(FIXTURE, path, pack.base_taxonomy_id, pack.base_taxon_ids(),
                predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    yield started
    _stop(started)


def species_names(running: Running) -> list[str]:
    return [row["common"] for row in running.species.taxa_model.rows() if not row["heading"]]


def test_taxonomies_by_keyboard(running: Running) -> None:
    window = running.window
    app = running.app
    taxonomies = running.taxonomies
    assert taxonomies.keys == ["avilist", "clements", "test-mammals"]
    assert taxonomies.current == "avilist"
    # Birds only on Species: no lions among them.
    ctrl(window, "Key_3")
    wait_until(lambda: len(species_names(running)) > 0)
    assert "Lion" not in species_names(running)

    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")
    key(window, "Key_Down")
    key(window, "Key_Return")  # eBird/Clements, saved for next time
    wait_until(lambda: taxonomies.current == "clements")
    assert app.settings.display_taxonomy == "clements"

    key(window, "Key_Down")
    key(window, "Key_Return")  # the test mammals, on Species and Locations
    wait_until(lambda: taxonomies.current == "test-mammals")
    assert app.browseTaxonomyName == "Test Mammals"
    assert app.settings.display_taxonomy == "clements"  # birds elsewhere stay as they were
    ctrl(window, "Key_3")
    wait_until(lambda: "Lion" in species_names(running))
    assert set(species_names(running)) == {"Lion", "Cave Lion"}  # the Asiatic Lion is a Lion
    lion = next(row for row in running.species.taxa_model.rows() if row["common"] == "Lion")
    assert lion["sightings"] == 3

    # Delete them (with their 4 sightings); browsing goes back to the birds. Ctrl+Z undoes.
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")
    key(window, "Key_Delete")
    wait_focus(running, "confirmDeleteTaxonomy")
    key(window, "Key_Return")
    wait_until(lambda: database_rows(running, MAMMALS) == [(0,)])
    wait_until(lambda: taxonomies.keys == ["avilist", "clements"])
    assert taxonomies.current == "clements"
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, MAMMALS) == [(4,)])
    wait_until(lambda: taxonomies.keys == ["avilist", "clements", "test-mammals"])
    assert not running.errors  # type: ignore[attr-defined]


BTXM = FIXTURE.parent.parent / "btxm"


def test_btxm_files_by_keyboard(running: Running, tmp_path: Path) -> None:
    from PySide6.QtCore import QUrl
    from test_enter_screen import type_text

    window = running.window
    taxonomies = running.taxonomies
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")

    # Save the list's taxonomy: Scythebill's own file.
    saved = tmp_path / "mammals"
    taxonomies.exportTaxonomy("test-mammals", QUrl.fromLocalFile(str(saved)))
    assert (tmp_path / "mammals.btxm").read_bytes() == (BTXM / "test-mammals.btxm").read_bytes()

    # A newer version without the cave lion: asked for, then reviewed.
    taxonomies.importTaxonomy(QUrl.fromLocalFile(str(BTXM / "test-mammals.v3.btxm")))
    wait_until(lambda: taxonomies.replaceStage == "names")
    assert taxonomies.replacement["common"] == "Cave Lion"
    assert (taxonomies.replacement["mapped"], taxonomies.replacement["unmapped"]) == (3, 1)
    wait_focus(running, "replaceNameField")
    type_text(window, "leopard")
    wait_until(lambda: taxonomies.matches.rowCount() > 0)
    key(window, "Key_Return")
    wait_until(lambda: taxonomies.replaceStage == "review")
    assert taxonomies.replacement["chosen"] == 1
    wait_focus(running, "confirmReplaceTaxonomy")
    key(window, "Key_Return")
    wait_until(lambda: taxonomies.replaceStage == "idle")
    assert database_rows(running, "SELECT name FROM ext_taxonomies") == [("Test Mammals 2",)]
    assert database_rows(
        running,
        "SELECT taxon_id FROM sightings WHERE location_xml_id = '_scyco_GB-ENG-KEN' "
        "AND taxonomy_id = 'test-mammals'",
    ) == [("spPanpar2",)]
    assert list((tmp_path / "backups").rglob("pre-taxonomy-replace-*.zip"))
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, "SELECT name FROM ext_taxonomies")
               == [("Test Mammals",)])  # fmt: skip
    assert not running.errors  # type: ignore[attr-defined]


def test_alt_left_goes_back_in_the_replace_dialog(running: Running, tmp_path: Path) -> None:
    """From the review to the names, and from a name to the one before it; the screen behind
    stays, though there's one to go back to. Closed, Alt+Left is the window's again (#108)."""
    from PySide6.QtCore import QUrl

    window = running.window
    taxonomies = running.taxonomies
    ctrl(window, "Key_3")
    wait_until(lambda: running.shell.currentKey == "species")
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")

    # A newer version with neither the lion nor the cave lion: two or more names to ask for.
    text = (BTXM / "test-mammals.v3.btxm").read_text(encoding="utf-8")
    start = text.index('<species name="leo"')
    end = text.index("</species>", start) + len("</species>")
    newer = tmp_path / "no-lions.btxm"
    newer.write_text(text[:start] + text[end:], encoding="utf-8")
    taxonomies.importTaxonomy(QUrl.fromLocalFile(str(newer)))
    wait_until(lambda: taxonomies.replaceStage == "names")
    wait_focus(running, "replaceNameField")
    first = taxonomies.replacement["common"]
    ctrl(window, "Key_L")
    second = taxonomies.replacement["common"]
    assert second != first

    alt(window, "Key_Left")
    assert taxonomies.replacement["common"] == first
    assert running.shell.currentKey == "taxonomies"

    for _ in range(taxonomies.replacement["taxa"]):
        assert taxonomies.replaceStage == "names"
        last = taxonomies.replacement["common"]
        ctrl(window, "Key_L")
    assert taxonomies.replaceStage == "review"
    wait_focus(running, "confirmReplaceTaxonomy")
    alt(window, "Key_Left")
    assert taxonomies.replaceStage == "names"
    assert taxonomies.replacement["common"] == last
    wait_focus(running, "replaceNameField")
    assert running.shell.currentKey == "taxonomies"

    key(window, "Key_Escape")
    wait_until(lambda: taxonomies.replaceStage == "idle")
    wait_focus(running, "taxonomyList")
    alt(window, "Key_Left")
    wait_until(lambda: running.shell.currentKey == "species")
    assert not running.errors  # type: ignore[attr-defined]


def test_the_replace_dialog_keeps_the_keys(running: Running) -> None:
    """The keys that lead to another screen do nothing on either page, so the focus stays in the
    dialog and Esc closes it. Closed, they work again (#113)."""
    from PySide6.QtCore import QUrl

    window = running.window
    taxonomies = running.taxonomies
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")

    for stage, field in (("names", "replaceNameField"), ("review", "confirmReplaceTaxonomy")):
        taxonomies.importTaxonomy(QUrl.fromLocalFile(str(BTXM / "test-mammals.v3.btxm")))
        wait_until(lambda: taxonomies.replaceStage == "names")
        wait_focus(running, "replaceNameField")
        if stage == "review":
            ctrl(window, "Key_L")
        assert taxonomies.replaceStage == stage
        wait_focus(running, field)
        for name in ("Key_3", "Key_8", "Key_N", "Key_K"):
            ctrl(window, name)
            assert running.shell.currentKey == "taxonomies"
            wait_focus(running, field)
        key(window, "Key_Escape")
        wait_until(lambda: taxonomies.replaceStage == "idle")
        wait_focus(running, "taxonomyList")

    ctrl(window, "Key_3")
    wait_until(lambda: running.shell.currentKey == "species")
    assert not running.errors  # type: ignore[attr-defined]


def test_adding_a_taxonomy(qapp: object, pack: Any, built_pack: Path, tmp_path: Path) -> None:
    from PySide6.QtCore import QUrl

    path = tmp_path / "trips.pipit"
    import_bsxm(FIXTURE.parent / "trips.bsxm", path, pack.base_taxonomy_id,
                pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    started = _start(path, built_pack, tmp_path / "backups")
    try:
        taxonomies = started.taxonomies
        assert taxonomies.keys == ["avilist", "clements"]
        taxonomies.importTaxonomy(QUrl.fromLocalFile(str(BTXM / "test-mammals.btxm")))
        wait_until(lambda: taxonomies.keys == ["avilist", "clements", "test-mammals"])
        assert taxonomies.replaceStage == "idle"
        assert not started.errors  # type: ignore[attr-defined]
    finally:
        _stop(started)


def test_save_as_scythebill_csv_all_taxonomies(running: Running, tmp_path: Path) -> None:
    """Scythebill CSV (all taxonomies): offered in a list with a taxonomy of its own, and
    enabled when the query's sightings are in more than one. From the mammals, the birds go
    in the bird taxonomy shown (AviList), the mammals in theirs (the content is checked
    against Scythebill in tests/csvio)."""
    import csv

    from PySide6.QtCore import QUrl
    from test_special_screen import _find_item

    reports = running.reports
    ctrl(running.window, "Key_6")
    wait_until(lambda: running.shell.currentKey == "reports")
    running.taxonomies.browse("test-mammals")
    reports.run_now()
    wait_until(lambda: reports.totals == "Total species: 2")
    button = _find_item(running.window.contentItem(), "saveScythebillCsvAll")
    assert button.isVisible() and button.isEnabled()
    assert reports.spansSeveralTaxonomies
    name = reports.scythebillCsvAllFileName()
    assert name.startswith("export-") and name.endswith("-all.csv")
    reports.saveScythebillCsvAllTaxonomies(QUrl.fromLocalFile(str(tmp_path / "all")))
    wait_until(lambda: reports.exports.last(ExportKind.CSV) == tmp_path / "all.csv"
               and not reports.savingCsv, timeout=60)  # fmt: skip
    with (tmp_path / "all.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))
    assert rows[0][0] == "Taxonomy"
    assert sorted({row[0] for row in rows[1:]}) == ["avilist", "test-mammals"]
    assert sum(row[0] == "test-mammals" for row in rows[1:]) == 4
    assert len(rows) == 1 + 22
    running.taxonomies.browse("avilist")


def test_reports_in_a_list_taxonomy(running: Running, tmp_path: Path) -> None:
    """Browsing the test mammals, the Reports screen's query runs in them (Lion and Cave
    Lion: 2 species, 4 sightings), and prints, saves as Scythebill CSV and makes a trip
    report in them; Save for eBird says it's for the birds."""
    from PySide6.QtCore import QUrl

    messages: list[str] = []
    running.app.message.connect(messages.append)
    running.taxonomies.browse("test-mammals")
    reports = running.reports
    reports.run_now()
    wait_until(lambda: reports.totals == "Total species: 2")
    assert reports.sightingCount == 4
    reports.printReport(reports.printOptions)
    wait_until(lambda: reports.exports.last(ExportKind.PRINT) is not None, timeout=60)
    page = reports.exports.last(ExportKind.PRINT).read_text(encoding="utf-8")
    assert "Cave Lion" in page and '<p class="taxonomy">Test Mammals</p>' in page

    reports.saveScythebillCsv(QUrl.fromLocalFile(str(tmp_path / "mammals.csv")))
    wait_until(lambda: reports.exports.last(ExportKind.CSV) is not None, timeout=60)
    lines = (tmp_path / "mammals.csv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 5 and any(line.startswith('"test-mammals","Cave Lion"') for line in lines)

    reports.makeTripReport(reports.tripReportOptions)
    wait_until(lambda: reports.exports.last(ExportKind.TRIP_REPORT) is not None, timeout=60)
    report = reports.exports.last(ExportKind.TRIP_REPORT).read_text(encoding="utf-8")
    assert "Cave Lion" in report and "Test Mammals" in report

    reports.saveForEBird(QUrl.fromLocalFile(str(tmp_path / "ebird.csv")))
    assert any("works in the birds" in message for message in messages)
    assert not (tmp_path / "ebird.csv").exists()
    running.taxonomies.browse("avilist")
    reports.run_now()
    wait_until(lambda: reports.totals != "Total species: 2")
    assert not running.errors  # type: ignore[attr-defined]


def test_special_reports_in_a_list_taxonomy(running: Running) -> None:
    """Browsing the test mammals, the Special screen's reports run in them (the family
    report counts Felidae); splits and lumps say they're for the birds."""
    window = running.window
    special = running.special
    running.taxonomies.browse("test-mammals")
    ctrl(window, "Key_7")
    wait_until(lambda: running.shell.currentKey == "special")
    special.run_now()
    wait_until(lambda: special.family.speciesSummary.startswith("Species: 2 of"))
    assert [row["groupId"] for row in special.family.groups_model.rows()] == ["faFel"]
    special.setReport("splits")
    special.run_now()
    wait_until(lambda: "for the birds" in special.splits.error)
    special.setReport("timeline")
    special.run_now()
    wait_until(lambda: special.timeline.summary != "")
    assert not running.errors  # type: ignore[attr-defined]


def test_entering_sightings_in_a_list_taxonomy(running: Running) -> None:
    """Browsing the test mammals, Enter sightings searches them, ticks them at the place and
    saves them in that taxonomy; switching back to the birds keeps the day, and its mammal
    row still saves as a mammal."""
    from PySide6.QtCore import QUrl  # noqa: F401 (Qt loaded)

    window = running.window
    entry = running.entry
    running.taxonomies.browse("test-mammals")
    ctrl(window, "Key_2")
    wait_until(lambda: running.shell.property("currentKey") == "enter")
    wait_focus(running, "dateField")
    key(window, "Key_Tab")
    wait_focus(running, "placeField_A")
    from test_enter_screen import type_text

    type_text(window, "lake merritt")
    key(window, "Key_Return")
    wait_focus(running, "speciesField")
    entry.searchSpecies("tiger")
    wait_until(lambda: entry.matches.rowCount() > 0)
    assert entry.matches.rows()[0]["name"] == "Tiger"
    row = entry.chooseSpecies(0)
    assert row >= 0
    session = entry.session
    assert session.rows[row].taxonomy_id == "test-mammals"
    assert entry.applyCounts(row, "2")
    # Back to the birds: the day is kept, the tiger still a mammal.
    running.taxonomies.browse("avilist")
    wait_until(lambda: entry.session.display_taxonomy_id != "test-mammals")
    assert [r.taxonomy_id for r in entry.session.rows] == ["test-mammals"]
    assert entry.finish()
    assert database_rows(
        running,
        "SELECT taxonomy_id, taxon_id, count FROM sightings "
        "WHERE taxon_id = 'spPantig' AND location_xml_id = 'lakmer'",
    ) == [("test-mammals", "spPantig", "2")]
    assert not running.errors  # type: ignore[attr-defined]


TAXONOMY_CSV = FIXTURE.parent.parent / "taxonomy_csv"


def test_taxonomy_csv_files(running: Running, tmp_path: Path) -> None:
    """Saved as CSV, the list's mammals are Scythebill's export. Added back, the CSV is a new
    version of them (reading a CSV makes new IDs from the names): every sighting is matched
    by name, and Enter replaces them; Ctrl+Z undoes it. A file Scythebill can't read says why."""
    from PySide6.QtCore import QUrl

    window = running.window
    taxonomies = running.taxonomies
    messages: list[str] = []
    running.app.message.connect(messages.append)
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")
    taxonomies.exportTaxonomyCsv("test-mammals", QUrl.fromLocalFile(str(tmp_path / "mammals")))
    saved = tmp_path / "mammals.csv"
    assert saved.read_bytes() == (TAXONOMY_CSV / "test-mammals.scythebill.csv").read_bytes()

    taxa = "SELECT DISTINCT taxon_id FROM sightings WHERE taxonomy_id = 'test-mammals' ORDER BY 1"
    before = database_rows(running, taxa)
    taxonomies.importTaxonomy(QUrl.fromLocalFile(str(saved)))
    wait_until(lambda: taxonomies.replaceStage == "review")
    assert taxonomies.replacement["unmapped"] == 0
    wait_focus(running, "confirmReplaceTaxonomy")
    key(window, "Key_Return")
    wait_until(lambda: taxonomies.replaceStage == "idle")
    after = database_rows(running, taxa)
    assert len(after) == len(before) and after != before
    assert database_rows(running, MAMMALS) == [(4,)]
    ctrl(window, "Key_Z")
    wait_until(lambda: database_rows(running, taxa) == before)

    taxonomies.importTaxonomy(QUrl.fromLocalFile(str(TAXONOMY_CSV / "error_no_name.csv")))
    wait_until(lambda: any("error_no_name.csv" in message for message in messages))
    assert 'Could not read error_no_name.csv: No "Name" row was found.' in messages


class _Releases:
    """A fake releases.scythebill.com: the versions, and Mammals of the World (the test
    mammals under its ID); anything else fails."""

    def __init__(self) -> None:
        from pipit_taxonomy.taxa.downloads import VERSIONS_URL

        self.versions_url = VERSIONS_URL
        mammals = (BTXM / "test-mammals.btxm").read_bytes()
        renamed = b'id="mammal-watching" name="Mammal Watching 2026"'
        self.world = mammals.replace(b'id="test-mammals" name="Test Mammals"', renamed)
        assert self.world != mammals
        self.versions = {"mammal-watching": "Mammal Watching 2026", "WorldOdonata": "Odonata"}
        self.asked: list[str] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        from pipit_taxonomy.taxa.downloads import DownloadError

        self.asked.append(url)
        if url == self.versions_url:
            return json.dumps(self.versions).encode()
        if url.endswith("/mammal-watching.btxm"):
            return self.world
        raise DownloadError("offline")


WORLD_IDS = "SELECT taxonomy_id FROM ext_taxonomies"


def test_download_world_taxonomies(running: Running) -> None:
    """Ctrl+D asks the (fake) releases server for the versions, and only then: each world
    taxonomy is offered with its status; Space marks, Enter downloads. One is added (Ctrl+Z
    undoes it), one fails and says why."""
    window = running.window
    taxonomies = running.taxonomies
    server = taxonomies.transport = _Releases()
    ctrl(window, "Key_8")
    wait_focus(running, "taxonomyList")
    assert server.asked == []
    ctrl(window, "Key_D")
    wait_until(lambda: taxonomies.downloadStage == "choosing")
    wait_focus(running, "downloadOfferList")
    assert server.asked == [server.versions_url]
    statuses = {o["id"]: o["status"] for o in taxonomies.downloadOffers}
    assert statuses["mammal-watching"] == "Not installed"
    key(window, "Key_Space")  # Mammals of the World
    key(window, "Key_Down")
    key(window, "Key_Down")
    key(window, "Key_Space")  # Reptiles of the World
    assert [o["id"] for o in taxonomies.downloadOffers if o["chosen"]] == [
        "mammal-watching", "WorldReptiles"]  # fmt: skip
    key(window, "Key_Return")
    wait_until(lambda: taxonomies.downloadStage == "done")
    assert taxonomies.downloadLines == [
        "Mammal Watching 2026 was downloaded and installed.",
        "Could not download Reptiles of the World: offline",
    ]
    assert ("mammal-watching",) in database_rows(running, WORLD_IDS)
    wait_focus(running, "closeDownloadTaxonomies")
    key(window, "Key_Return")
    wait_until(lambda: taxonomies.downloadStage == "idle")
    wait_focus(running, "taxonomyList")
    ctrl(window, "Key_Z")
    wait_until(lambda: ("mammal-watching",) not in database_rows(running, WORLD_IDS))
    assert not running.errors  # type: ignore[attr-defined]


def test_download_a_newer_world_taxonomy(running: Running) -> None:
    """Downloaded, Mammals of the World is up to date and can't be chosen; once the server
    has a newer version, choosing it starts the replacement review, as a file would."""
    taxonomies = running.taxonomies
    server = taxonomies.transport = _Releases()

    def download_first() -> None:
        taxonomies.startDownload()
        wait_until(lambda: taxonomies.downloadStage == "choosing")
        taxonomies.toggleDownload(0)
        taxonomies.downloadChosen()

    download_first()
    wait_until(lambda: taxonomies.downloadStage == "done")
    taxonomies.cancelDownload()
    taxonomies.startDownload()
    wait_until(lambda: taxonomies.downloadStage == "choosing")
    first = taxonomies.downloadOffers[0]
    assert (first["status"], first["enabled"]) == ("Already up to date", False)
    taxonomies.cancelDownload()
    server.versions["mammal-watching"] = "Mammal Watching 2027"
    server.world = server.world.replace(b'name="Mammal Watching 2026"',
                                        b'name="Mammal Watching 2027"')  # fmt: skip
    taxonomies.startDownload()
    wait_until(lambda: taxonomies.downloadStage == "choosing")
    assert taxonomies.downloadOffers[0]["status"] == (
        "Updated version available: Mammal Watching 2027"
    )
    taxonomies.toggleDownload(0)
    taxonomies.downloadChosen()
    wait_until(lambda: taxonomies.replaceStage == "review")
    assert taxonomies.downloadStage == "idle"
    taxonomies.cancelReplace()
    wait_until(lambda: taxonomies.replaceStage == "idle")
    assert not running.errors  # type: ignore[attr-defined]
