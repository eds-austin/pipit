"""Guessing what each column of a spreadsheet holds, from its header and, failing that, its
contents.

Ported from Scythebill ``ui/.../imports/ColumnGuesser.java``.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from pipit.domain.locations import country_code
from pipit.domain.report import Location
from pipit.imports.columns import ColumnMapping, Field, Target, is_check_mark, is_tick
from pipit.imports.location_headers import LocationHeaders
from pipit.imports.spreadsheet import SheetCell, SpreadsheetTable


class GuessKind(Enum):
    EXACT = "exact"  # the header is Scythebill's own name for the field
    GUESSED = "guessed"  # another name for it, or the column's contents
    NOT_NEEDED = "notNeeded"  # something sightings don't keep, like a family or a list number
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Guess:
    mapping: ColumnMapping
    kinds: dict[int, GuessKind]

    def kind_of(self, column: int) -> GuessKind:
        return self.kinds.get(column, GuessKind.NONE)


#: How many rows are looked at for a column's contents.
SAMPLE_ROWS = 200
#: The share of a column's filled cells that must look alike to guess from contents.
CONTENT_THRESHOLD = 0.8
#: How many times more ticks one country's columns need than any other's to settle a header
#: that could be a location in either ("Essex", with British ticked far more than Hawaii).
COUNTRY_FACTOR = 2
#: What a location's column of ticks may hold for "not seen there".
_NOT_SEEN = frozenset({"0", "N", "n", "-"})
_BINOMIAL = re.compile(r"[A-Z][a-z]+ [a-z]+(-[a-z]+)?( [a-z]+(-[a-z]+)?)?")
_LOCATION_LEVEL = re.compile(r"location(\d+)")
#: The epithet beside a genus column, else the species' name.
_SPECIES_HEADERS = frozenset({"species", "art", "arten", "especie", "especies"})


def _by_name(names: dict[Field, str]) -> dict[str, Field]:
    return {name: field for field, words in names.items() for name in words.split()}


#: Other names for fields, as ``normalize`` leaves them; in English, German and Spanish.
_SYNONYMS = _by_name({
    Field.COMMON: "commonname englishname name bird birdname birdspecies vernacularname "
                  "vernacular deutschername vogel vogelart nombre nombrecomun ave",
    Field.SCIENTIFIC: "latin latinname scientificname sciname binomial wissenschaftlichername "
                      "lateinischername lateinisch nombrecientifico nombrelatino",
    Field.SUBSPECIES: "ssp subsp unterart subespecie",
    Field.DATE: "obsdate observationdate dateobserved sightingdate datum fecha startdate "
                "datefrom startdatum fechainicio fechadeinicio",
    Field.END_DATE: "dateto enddatum fechafin fechadefin fechafinal",
    Field.START_TIME: "time uhrzeit zeit hora",
    Field.NUMBER: "count qty quantity howmany individuals anzahl individuen cantidad",
    Field.DESCRIPTION: "notes note comments comment remarks bemerkung bemerkungen notizen "
                       "kommentar notas comentarios observaciones",
    Field.LOCATION: "place site locality locationname ort fundort lugar sitio localidad",
    Field.STATE: "province stateprovince bundesland provincia",
    Field.COUNTRY: "land pais",
    Field.COUNTY: "condado",
    Field.CITY: "town stadt ciudad",
    Field.LATITUDE: "lat breitengrad latitud",
    Field.LONGITUDE: "lon lng long laengengrad langengrad longitud",
    Field.HEARD_ONLY: "heard",
    Field.PHOTOGRAPHED: "photo photograph foto fotografiert",
    Field.BREEDING: "breedingcode brutcode",
    Field.COMPLETE_LIST: "complete",
    Field.OBSERVER_NAMES: "observer observers beobachter observador observadores",
})  # fmt: skip

#: The taxonomy above the species, list and sequence numbers, and ticks for the whole world.
_NOT_NEEDED_WORDS = (
    "order ordnung orden family familyname familie familienname familia nombredefamilia "
    "subfamily unterfamilie subfamilia no nr num seq sequence taxonomicorder taxonorder "
    "sortorder tickno ticknumber lifelistno lifelistnumber lfdnr numero nro "
    "life lifelist world worldlist total totals gesamt"
)
_NOT_NEEDED = frozenset(_NOT_NEEDED_WORDS.split())

#: Short names for yes/no fields, only for columns of check marks: "H" means nothing on its
#: own, but a column of "x"s headed "H" is surely Heard only.
_CHECK_MARK_HEADERS = _by_name({
    Field.HEARD_ONLY: "h ho heard heardonly gehort gehoert oido oida",
    Field.PHOTOGRAPHED: "p ph photo photos pic foto fotos photographed",
    Field.MALE: "m male mannlich maennlich macho",
    Field.FEMALE: "f female weiblich hembra",
    Field.ADULT: "ad adult adulto",
    Field.IMMATURE: "imm juv immature juvenile juvenil",
})  # fmt: skip


def normalize(header: str) -> str:
    """A header without accents, case, spaces or punctuation: "Fecha (día)" is "fechadia"."""
    decomposed = unicodedata.normalize("NFD", header)
    plain = "".join(c for c in decomposed if not unicodedata.category(c).startswith("M"))
    return re.sub(r"[^a-zA-Z0-9]", "", plain).lower()


#: (A location seen needs its location, which a header of Scythebill's doesn't give.)
_EXACT = {normalize(field.header): field for field in Field
          if field not in (Field.LOCATION_LEVEL, Field.LOCATION_SEEN)}  # fmt: skip


class _Guesser:
    def __init__(self, table: SpreadsheetTable, location_headers: LocationHeaders | None) -> None:
        self.table = table
        self.location_headers = location_headers
        self.headers = [normalize(header) for header in table.header]
        self.has_genus = "genus" in self.headers
        self.sample = table.rows[:SAMPLE_ROWS]
        self.targets: dict[int, Target] = {}
        self.kinds: dict[int, GuessKind] = {}

    def guess(self) -> Guess:
        # Scythebill's own names first, so they win over another column's guess
        for column, header in enumerate(self.headers):
            self._assign(column, self._exact(column, header), GuessKind.EXACT)
        for column, header in enumerate(self.headers):
            if column in self.targets:
                continue
            field = self._synonym(column, header)
            if field is not None:
                self._assign(column, Target(field), GuessKind.GUESSED)
            elif header in _NOT_NEEDED or self.table.header[column] == "#":
                self.kinds[column] = GuessKind.NOT_NEEDED
        self._guess_locations_seen()
        # Then contents, for the two fields that say the most
        for column in range(len(self.headers)):
            if column in self.targets or column in self.kinds:
                continue
            if self._mostly(column, _is_date):
                self._assign(column, Target(Field.DATE), GuessKind.GUESSED)
            elif self._mostly(column, _is_binomial):
                self._assign(column, Target(Field.SCIENTIFIC), GuessKind.GUESSED)
        return Guess(ColumnMapping(self.targets), self.kinds)

    def _guess_locations_seen(self) -> None:
        """``guessPlaces``: columns of ticks whose headers name a location. A header naming
        several is settled by the countries of the other columns, counting their ticks."""
        if self.location_headers is None:
            return
        ambiguous: dict[int, list[Location]] = {}
        ticks_by_country: Counter[str] = Counter()
        for column, header in enumerate(self.table.header):
            if column in self.targets or column in self.kinds:
                continue
            ticks = self._ticks_for_a_location(column)
            if not ticks:
                continue
            named = self.location_headers.find(header)
            if len(named) == 1:
                self._assign_seen(column, named[0])
                country = country_code(named[0])
                if country is not None:
                    ticks_by_country[country] += ticks
            elif named:
                ambiguous[column] = named
        for column, named in ambiguous.items():
            settled = _settled_by_country(named, ticks_by_country)
            if settled is not None:
                self._assign_seen(column, settled)

    def _assign_seen(self, column: int, location: Location) -> None:
        target = Target(Field.LOCATION_SEEN, location_id=location.id)
        self._assign(column, target, GuessKind.GUESSED)

    def _ticks_for_a_location(self, column: int) -> int:
        """How many ticks a column has, if it's mostly ticks, marks for "not seen" and their
        total (a large share of a short list); else 0."""
        ticks = sum(1 for row in self.table.rows if is_tick(row[column]))
        expected = _NOT_SEEN | {str(ticks)}
        if ticks and self._mostly(column, lambda cell: is_tick(cell) or cell.text in expected):
            return ticks
        return 0

    def _assign(self, column: int, target: Target | None, kind: GuessKind) -> None:
        """Unless the target is already some other column's."""
        if target is not None and target not in self.targets.values():
            self.targets[column] = target
            self.kinds[column] = kind

    def _exact(self, column: int, header: str) -> Target | None:
        level = _LOCATION_LEVEL.fullmatch(header)
        if level is not None:
            number = int(level.group(1))
            return Target(Field.LOCATION_LEVEL, number) if number > 0 else None
        field = _EXACT.get(header)
        if field is Field.SPECIES and not self.has_genus:
            return None  # the species' name, in anyone's file but Scythebill's
        if field is Field.PHOTOS and self._check_marks(column):
            field = Field.PHOTOGRAPHED  # check marks say whether there are photos
        return None if field is None else Target(field)

    def _synonym(self, column: int, header: str) -> Field | None:
        field = _CHECK_MARK_HEADERS.get(header) if self._check_marks(column) else None
        if field is None and header in _SPECIES_HEADERS:
            field = Field.SPECIES if self.has_genus else Field.COMMON
        if field is None:
            field = _SYNONYMS.get(header)
        if field is Field.COMMON and self._mostly(column, _is_binomial):
            return Field.SCIENTIFIC
        return field

    def _filled(self, column: int) -> list[SheetCell]:
        return [row[column] for row in self.sample if row[column].text]

    def _check_marks(self, column: int) -> bool:
        """Whether a column holds only check marks: surely a yes/no field."""
        filled = self._filled(column)
        return bool(filled) and all(is_check_mark(cell) for cell in filled)

    def _mostly(self, column: int, test: Callable[[SheetCell], bool]) -> bool:
        filled = self._filled(column)
        passing = sum(1 for cell in filled if test(cell))
        return bool(filled) and passing >= CONTENT_THRESHOLD * len(filled)


def _settled_by_country(named: list[Location], ticks: Counter[str]) -> Location | None:
    """``settleByCountryTicks``: the one location in the country with far more ticks than any
    other's, or None."""
    countries = Counter(country_code(location) for location in named)
    ranked = sorted(((ticks[country], country) for country in countries if country is not None),
                    reverse=True)  # fmt: skip
    if not ranked:
        return None
    most, country = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else 0
    # (Two in that country, like Essex counties in several states: no telling)
    if most == 0 or most < COUNTRY_FACTOR * runner_up or countries[country] > 1:
        return None
    return next(location for location in named if country_code(location) == country)


def _is_binomial(cell: SheetCell) -> bool:
    return _BINOMIAL.fullmatch(cell.text) is not None


def _is_date(cell: SheetCell) -> bool:
    """An Excel date (not a time alone, which is on 1899-12-31)."""
    return cell.moment is not None and cell.moment.year > 1900


def guess_columns(table: SpreadsheetTable,
                  location_headers: LocationHeaders | None = None) -> Guess:  # fmt: skip
    """``location_headers``: the locations a header may name; without it, no column is guessed
    to be a location seen."""
    return _Guesser(table, location_headers).guess()
