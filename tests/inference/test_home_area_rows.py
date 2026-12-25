"""The home areas dialog's rows, with the rules of Scythebill's HomeAreasDialog."""

from __future__ import annotations

from datetime import date

import pytest

from pipit.inference.home_area_rows import (
    END_UNREADABLE,
    ENDS_BEFORE_START,
    MONTH_UNREADABLE,
    PLACE_MISSING,
    PLACE_UNKNOWN,
    AreaRow,
    Problem,
    area_rows,
    areas_to_save,
    first_problem,
)
from pipit.inference.settings import HomeArea, YearMonth

TODAY = date(2026, 11, 24)
KNOWN = {"sf", "king", "kent"}


def _area(place: str, start: str, end: str | None = None, *, own: bool = True) -> HomeArea:
    return HomeArea(place, YearMonth.parse(start), None if end is None else YearMonth.parse(end),
                    own)  # fmt: skip


def test_newest_first_without_places_that_are_gone() -> None:
    rows = area_rows([_area("sf", "2010-01", "2013-12"), _area("gone", "2012-01"),
                      _area("king", "2014-01", own=False)], KNOWN, TODAY)  # fmt: skip
    assert [(row.location_id, row.start, row.end) for row in rows] == [
        ("king", "2014-01", ""), ("sf", "2010-01", "2013-12"),
    ]  # fmt: skip
    assert [row.removable for row in rows] == [False, True]  # a suggestion would come back


def test_with_no_home_areas_there_is_an_empty_row_which_is_not_saved() -> None:
    rows = area_rows([], KNOWN, TODAY)
    assert [(row.location_id, row.start, row.end) for row in rows] == [(None, "2026-11", "")]
    assert first_problem(rows, TODAY) is None
    assert areas_to_save(rows, TODAY) == []


def test_a_suggestion_is_saved_only_once_changed() -> None:
    suggested, own = _area("king", "2014-01", own=False), _area("sf", "2010-01", "2013-12")
    rows = area_rows([suggested, own], KNOWN, TODAY)
    assert rows[0].is_suggested(TODAY) and not rows[1].is_suggested(TODAY)
    assert areas_to_save(rows, TODAY) == [own]
    rows[0].start = "2014-02"
    assert not rows[0].is_suggested(TODAY)
    assert areas_to_save(rows, TODAY) == [_area("king", "2014-02"), own]
    rows[0].start = "2014-1"  # back as it was
    assert rows[0].is_suggested(TODAY)
    rows[0].end = "Present"
    assert rows[0].is_suggested(TODAY)


@pytest.mark.parametrize(
    ("change", "field", "text"),
    [
        ({"location_id": None}, "place", PLACE_MISSING),
        ({"location_id": None, "typed": "Kin"}, "place", PLACE_UNKNOWN),
        ({"start": ""}, "start", MONTH_UNREADABLE),
        ({"start": "2014-13"}, "start", MONTH_UNREADABLE),
        ({"start": "1899-12"}, "start", MONTH_UNREADABLE + ", from 1900 to 2026"),
        ({"start": "2027-01"}, "start", MONTH_UNREADABLE + ", from 1900 to 2026"),
        ({"end": "soon"}, "end", END_UNREADABLE),
        ({"end": "2013-12"}, "end", ENDS_BEFORE_START),
    ],
)
def test_what_keeps_a_row_from_being_saved(change: dict[str, str], field: str, text: str) -> None:
    rows = area_rows([_area("king", "2014-01"), _area("sf", "2010-01", "2013-12")], KNOWN, TODAY)
    for name, value in change.items():
        setattr(rows[0], name, value)
    assert first_problem(rows, TODAY) == Problem(0, field, text)
    with pytest.raises(ValueError):
        areas_to_save(rows, TODAY)


def test_a_new_row_with_a_place_typed_but_not_chosen_is_a_problem() -> None:
    row = AreaRow.new(TODAY)
    row.typed = "Kin"
    assert first_problem([row], TODAY) == Problem(0, "place", PLACE_UNKNOWN)


def test_years_an_area_already_had_are_kept() -> None:
    old = _area("kent", "1890-05", "2030-01")
    rows = area_rows([old], KNOWN, TODAY)
    assert areas_to_save(rows, TODAY) == [old]


def test_stepping_months() -> None:
    row = AreaRow(None, "king", "2025-12", "2026-10")
    assert row.stepped("start", 1, TODAY) == "2026-01"
    assert row.stepped("start", -1, TODAY) == "2025-11"
    assert row.stepped("end", 1, TODAY) == "2026-11"
    row.start, row.end = "2026-11", "2026-11"
    assert row.stepped("start", 1, TODAY) == "2026-11"  # not past this month
    assert row.stepped("end", 1, TODAY) == ""  # present
    row.end = ""
    assert row.stepped("end", 1, TODAY) == ""
    assert row.stepped("end", -1, TODAY) == "2026-11"
    row.start = "1900-01"
    assert row.stepped("start", -1, TODAY) == "1900-01"
    row.start = "?"
    assert row.stepped("start", 1, TODAY) == "?"
