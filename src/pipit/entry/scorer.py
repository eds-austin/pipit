"""Ranking species by where and when you've seen them: Scythebill's ``LocationTaxonScorer``
with its ``TaxonScorer``.

Every sighting at or inside a location that the current one is in (or the current one
itself) counts: three points, or one for a rarity, in that location's bucket, nine at most.
Each level nearer the current location is worth ten times more. Sightings within two months
of the current month (around the year) multiply their bucket by 64, 27 or 8. The checklists
of the current location and those it's in count as one sighting of each species on them,
there and in the current month. A species gets the score of every sighting of it, its
subspecies and groups too; a subspecies or group also gets its own.

Scythebill also adds a bonus from OpenBirding's regional lists, which Pipit doesn't have.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from pipit.query.checklists import Checklist, Checklists
from pipit.query.model import QSighting, QueryList
from pipit_taxonomy.taxa.mapped import MappedTaxonomy
from pipit_taxonomy.taxa.model import Taxon, Taxonomy, TaxonType
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

#: Most points counted in one location bucket: three sightings, or nine rarities.
MAX_BUCKET_COUNT = 9
_RARITIES = frozenset({"RARITY", "RARITY_FROM_INTRODUCED"})
_NEW_PLACE = "\0new"


@dataclass(slots=True)
class _Accumulator:
    """``LocationScoreAccumulator``: points and the best month multiplier per bucket."""

    buckets: list[int]
    months: list[int] = field(default_factory=list)

    def score(self) -> int:
        total = 0
        multiplier = 1
        for count, month in zip(self.buckets, self.months, strict=True):
            increment = multiplier * min(count, MAX_BUCKET_COUNT)
            # Only within two months: cubed, 64 the same month, 27 next to it, 8 two away.
            date_multiplier = month - 3
            if date_multiplier > 1:
                increment *= date_multiplier**3
            total += increment
            multiplier *= 10
        return total


def location_scores(
    taxonomy: Taxonomy,
    query_list: QueryList,
    checklists: Checklists,
    location: str | None,
    month: int | None,
    *,
    sightings: Iterable[QSighting] | None = None,
    taxonomy_id: str | None = None,
    custom_checklists: bool = True,
    new_place: Checklist | None = None,
) -> dict[str, int]:
    """``LocationTaxonScorer.newTaxonScorer`` then ``getScore``: each taxon of ``taxonomy``
    that scores, for entering at ``location`` in ``month`` (None: no date). ``sightings``
    defaults to the list's; ``taxonomy_id`` is the sightings' taxonomy when ``taxonomy`` is
    one of the list's own (None: the built-in base). Without ``custom_checklists``, only
    built-in checklists count, as in Scythebill's checklist editor (an empty list's).
    ``new_place`` is the checklist of a built-in place inside ``location`` that isn't in the
    list yet: Scythebill adds it to score with its checklist."""
    chain: list[str] = [] if new_place is None else [_NEW_PLACE]
    current = location
    while current is not None:
        chain.append(current)
        current = query_list.parent.get(current)
    if not chain:
        return {}
    scorer = _Scorer(taxonomy, query_list.parent, chain, month)
    # The checklists as if each species on them was seen there once, on the day.
    for xml_id in chain:
        checklist = new_place if xml_id == _NEW_PLACE else checklists.checklist(taxonomy, xml_id)
        if checklist is None or not (custom_checklists or checklist.built_in):
            continue
        for taxon, status in checklist.statuses.items():
            rarity = status in _RARITIES
            for part in _checklist_parts(taxon, scorer.mapped):
                scorer.accumulate(part, xml_id, month, rarity)
    for sighting in query_list.sightings if sightings is None else sightings:
        if sighting.taxonomy_id == taxonomy_id:
            start = sighting.start_date
            scorer.accumulate(sighting.taxon, sighting.location_xml_id,
                              None if start is None else start.month, False)  # fmt: skip
    scores = {}
    for key, accumulator in scorer.accumulators.items():
        score = accumulator.score()
        if score:
            scores[key] = score
    return scores


class _Scorer:
    """``TaxonScorer`` with ``LocationScoreAccumulatorFactory``: one accumulator per key."""

    def __init__(self, taxonomy: Taxonomy, parent: Mapping[str, str | None], chain: list[str],
                 month: int | None) -> None:  # fmt: skip
        self.taxonomy = taxonomy
        self.mapped = taxonomy if isinstance(taxonomy, MappedTaxonomy) else None
        self.month = month
        self.accumulators: dict[str, _Accumulator] = {}
        self._parent = parent
        self._size = len(chain)
        self._buckets = {xml_id: len(chain) - 1 - index for index, xml_id in enumerate(chain)}
        self._bucket_of: dict[str, int] = {}
        self._resolved: dict[SightingTaxon, SightingTaxon | None] = {}

    def bucket(self, place: str | None) -> int:
        """``getLocationBucket``: the place's or the nearest above it in the chain; -1."""
        if place is None:
            return -1
        if place not in self._bucket_of:
            found = self._buckets.get(place)
            above = self._parent.get(place)
            while found is None and above is not None:
                found = self._buckets.get(above)
                above = self._parent.get(above)
            self._bucket_of[place] = -1 if found is None else found
        return self._bucket_of[place]

    def resolve(self, taxon: SightingTaxon) -> SightingTaxon | None:
        """``ReportSetScanner``: into a mapped taxonomy; others are as recorded."""
        if self.mapped is None:
            return taxon
        if taxon not in self._resolved:
            into = self.mapped.resolve_into(taxon)
            self._resolved[taxon] = None if into is None else into.sighting_taxon
        return self._resolved[taxon]

    def accumulate(self, recorded: SightingTaxon, place: str | None, month: int | None,
                   rarity: bool) -> None:  # fmt: skip
        """``ScoringRunnable.process`` and ``LocationScoreAccumulator.accumulate``: the
        species' key, and a subspecies' or group's own."""
        taxon = self.resolve(recorded)
        if taxon is None or taxon.type is not SightingTaxonType.SINGLE:
            return
        found = self.taxonomy.get(taxon.id)
        species = _species_of(found)
        if found is None or species is None:
            return
        index = self.bucket(place)
        keys = [species.id] if found.type is TaxonType.SPECIES else [species.id, found.id]
        for key in keys:
            accumulator = self.accumulators.get(key)
            if accumulator is None:
                accumulator = _Accumulator([0] * self._size, [0] * self._size)
                self.accumulators[key] = accumulator
            if index < 0:
                continue
            if self.month is not None and month is not None:
                distance = abs(month - self.month)
                distance = min(distance, 12 - distance)
                accumulator.months[index] = max(accumulator.months[index], 7 - distance)
            accumulator.buckets[index] += 1 if rarity else 3


def _checklist_parts(taxon: SightingTaxon, mapped: MappedTaxonomy | None) -> list[SightingTaxon]:
    """``addSightingsSimulatingChecklist``: in a mapped taxonomy, the base taxon it maps to,
    or each part of a sp."""
    if mapped is None:
        return [taxon]
    base = mapped.mapping_of(taxon)
    if base is None:
        return []
    if base.type in (SightingTaxonType.SINGLE, SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES):
        return [base]
    return [SightingTaxon.single(taxon_id) for taxon_id in base.ids]


def _species_of(taxon: Taxon | None) -> Taxon | None:
    """``TaxonUtils.getParentOfType(taxon, species)``."""
    while taxon is not None and taxon.type is not TaxonType.SPECIES:
        taxon = taxon.parent
    return taxon


def ranked(scores: Mapping[str, int], taxa: Iterable[str]) -> list[str]:
    """``TaxonScorer.ordering().sortedCopy``: highest score first, ties as given."""
    return sorted(taxa, key=lambda taxon_id: -scores.get(taxon_id, 0))
