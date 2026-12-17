"""Species ranked by where and when you've seen them give exactly Scythebill's scores
(tools/oracle/ScorerOps.java: LocationTaxonScorer as is, on tests/fixtures/bsxm/scorer.bsxm
and queries.bsxm). Each case is a location and a month ("-": no date), or "editor:LOC",
the checklist editor's: no sightings, LOC's parent, no date, or "new:LOC:CODE:MONTH", a
built-in place not in the list yet, inside LOC, which Scythebill adds to score it."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Any

import pytest

from pipit.domain.locations import predefined_locations
from pipit.entry.context import ListContext
from pipit.entry.scorer import location_scores, ranked
from pipit.entry.session import LocationKind
from pipit.entry.taxa import EntryTaxa
from pipit.query.checklists import Checklists
from pipit.query.model import load_query_list
from pipit.storage.database import ListDatabase
from pipit.storage.lists import import_bsxm
from pipit_taxonomy.taxa.model import Taxonomy

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"


def _oracle(path: Path) -> dict[str, dict[str, int]]:
    cases: dict[str, dict[str, int]] = {}
    current: dict[str, int] = {}
    for line in gzip.decompress(path.read_bytes()).decode().splitlines():
        if line.startswith("== "):
            current = cases[line[3:]] = {}
        else:
            taxon, score = line.split()
            current[taxon] = int(score)
    return cases


ORACLES = [
    (fixture, display, case)
    for fixture in ("scorer", "queries")
    for display in ("clements", "avilist")
    for case in _oracle(FIXTURES / f"{fixture}.scores_{display}.scythebill.txt.gz")
]


@pytest.fixture(scope="module")
def taxonomies(pack: Any) -> dict[str, Taxonomy]:
    base, avilist = pack.load_base_and_avilist()
    return {"clements": base, "avilist": avilist}


@pytest.fixture(scope="module")
def lists(pack: Any, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    opened = {}
    for name in ("scorer", "queries"):
        result = import_bsxm(FIXTURES / f"{name}.bsxm", tmp_path_factory.mktemp(name) / "l.pipit",
                             pack.base_taxonomy_id, pack.base_taxon_ids(),
                             predefined_locations(pack))  # fmt: skip
        database = ListDatabase.open(result.list_path)
        query_list = load_query_list(database.connection)
        opened[name] = (query_list, Checklists(pack, database.connection, query_list))
    return opened


def _scores(taxonomy: Taxonomy, lists: dict[str, Any], fixture: str, case: str) -> dict[str, int]:
    query_list, checklists = lists[fixture]
    place, _, month = case.partition(":")
    if place == "new":
        parent, code, month = month.split(":")
        new_place = checklists.checklist_for_codes(taxonomy, [code])
        when = None if month == "-" else int(month)
        return location_scores(taxonomy, query_list, checklists, parent, when,
                               new_place=new_place)  # fmt: skip
    if place == "editor":
        return location_scores(taxonomy, query_list, checklists, query_list.parent[month], None,
                               sightings=[], custom_checklists=False)  # fmt: skip
    return location_scores(taxonomy, query_list, checklists, place,
                           None if month == "-" else int(month))  # fmt: skip


@pytest.mark.scythebill
@pytest.mark.parametrize(("fixture", "display", "case"), ORACLES)
def test_scores_match_scythebill(
    fixture: str, display: str, case: str, taxonomies: dict[str, Taxonomy], lists: dict[str, Any]
) -> None:
    expected = _oracle(FIXTURES / f"{fixture}.scores_{display}.scythebill.txt.gz")[case]
    found = _scores(taxonomies[display], lists, fixture, case)
    assert found == expected


@pytest.mark.scythebill
def test_buckets_months_and_rarities(taxonomies: dict[str, Taxonomy], lists: Any) -> None:
    """At Lake Merritt in January: Mallard, seen there often and in winter, first; the
    California checklist alone gives 3 in the state's bucket, times 64 in the month."""
    scores = _scores(taxonomies["clements"], lists, "scorer", "lakmer:1")
    assert ranked(scores, ["spGaviaimm", "spAnasrub", "spAnaspla"])[0] == "spAnaspla"
    # Bay Area rarity (1 point) and California (3), all in January: (1 * 100 + 3 * 10) * 64
    assert scores["spCasuaben"] > 0
    assert ranked(scores, ["spNoSuchTaxon", "spAnaspla"]) == ["spAnaspla", "spNoSuchTaxon"]


@pytest.mark.scythebill
def test_search_ranks_by_score_and_mixes_in_subspecies(
    pack: Any, taxonomies: dict[str, Taxonomy], lists: dict[str, Any]
) -> None:
    """At Lake Merritt in January, "loon": all match a later word, so the score decides
    (Common Loon, seen there in June, first). "mallard": the species, then the subspecies
    seen there (Scythebill's mixer), though its name doesn't match. "egret": Snowy Egret,
    seen nearby, before the alphabetically first."""
    base = taxonomies["clements"]
    taxa = EntryTaxa(base, base)
    scores = _scores(base, lists, "scorer", "lakmer:1")

    def ids(query: str, **options: Any) -> list[str]:
        return [match.taxon_id for match in taxa.search(query, limit=4, scores=scores, **options)]

    assert ids("loon")[0] == "spGaviaimm"
    found = ids("loon")
    assert [scores.get(t, 0) for t in found] == sorted((scores.get(t, 0) for t in found),
                                                       reverse=True)  # fmt: skip
    assert ids("mallard")[:2] == ["spAnaspla", "sspAnasplacon"]
    assert "sspAnasplacon" not in ids("mallard", mix=False)
    assert ids("egret")[:2] == ["spEgretthu", "sspEgretthubre"]
    # The exact name still comes first, whatever the score.
    assert ids("little egret")[0] == "spEgretgar"


@pytest.mark.scythebill
def test_the_list_context_scores_a_built_in_place_not_in_the_list(
    pack: Any, taxonomies: dict[str, Taxonomy], tmp_path: Path
) -> None:
    """Choosing Alberta, not in the list, scores as Scythebill does once it's added."""
    result = import_bsxm(FIXTURES / "scorer.bsxm", tmp_path / "s.pipit", pack.base_taxonomy_id,
                         pack.base_taxon_ids(), predefined_locations(pack))  # fmt: skip
    with ListDatabase.open(result.list_path) as database:
        context = ListContext(database.connection, pack, predefined_locations(pack))
        alberta = next(
            choice for choice in context.find_places("alberta", limit=50)
            if choice.kind is LocationKind.PREDEFINED and choice.code == "CA-AB"
        )  # fmt: skip
        expected = _oracle(FIXTURES / "scorer.scores_clements.scythebill.txt.gz")[
            "new:_ct_canada:CA-AB:5"
        ]
        assert context.scores(alberta, taxonomies["clements"], 5) == expected
