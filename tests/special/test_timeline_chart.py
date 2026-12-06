"""The timeline chart's geometry (``TimelineChart``): span and zoom, the axes, the bars and
skyline, the time axis's labels, and the latest lifers. The data under it is checked against
Scythebill in test_timeline_against_scythebill.py."""

from __future__ import annotations

from datetime import date

from pipit.domain.partial_date import PartialDate
from pipit.special.timeline import Lifer, Period, Timeline
from pipit.special.timeline_chart import (
    Axis,
    Span,
    TickSpacing,
    TickUnit,
    bar_axis,
    biggest_between,
    full_span,
    is_skyline,
    latest_lifers,
    life_list_axis,
    life_list_steps,
    skyline,
    tick_center,
    tick_spacing,
    ticks,
    zoom,
)


def _day(year: int, month: int, day: int) -> int:
    return date(year, month, day).toordinal()


def _timeline(days: list[date], latest: date | None = None) -> Timeline:
    lifers = [Lifer(f"sp{i}", day) for i, day in enumerate(days)]
    return Timeline(lifers, {lifer.species_id: lifer.day for lifer in lifers}, [], [], {}, 0,
                    0, 0, latest or (days[-1] if days else None))  # fmt: skip


def _period(when: PartialDate, count: int, lifers: int = 0) -> Period:
    return Period(when, tuple(f"s{i}" for i in range(count)), None, lifers)


def test_full_span_is_whole_years() -> None:
    found = _timeline([date(2010, 5, 3), date(2012, 2, 1)], latest=date(2013, 7, 4))
    assert full_span(found, date(2026, 1, 1)) == Span(_day(2010, 1, 1), _day(2013, 12, 31))
    # Nothing dated: this year
    empty = full_span(_timeline([]), date(2026, 6, 1))
    assert empty == Span(_day(2026, 1, 1), _day(2026, 1, 1) + 364)


def test_zoom_is_at_least_two_weeks_inside_the_full_span() -> None:
    full = Span(_day(2010, 1, 1), _day(2012, 12, 31))
    assert zoom(full, _day(2011, 3, 1), _day(2011, 6, 30)) == Span(
        _day(2011, 3, 1), _day(2011, 6, 30)
    )
    narrow = zoom(full, _day(2011, 3, 10), _day(2011, 3, 12))
    assert narrow.days == 14
    assert narrow == Span(_day(2011, 3, 11) - 7, _day(2011, 3, 11) + 6)
    assert zoom(full, _day(2009, 1, 1), _day(2010, 1, 3)).start == full.start
    assert zoom(full, _day(2012, 12, 31), _day(2012, 12, 30)).end == full.end


def test_life_list_axis_fits_the_view_in_round_steps() -> None:
    days = [date(2010, 1, 1)] * 130 + [date(2011, 6, 1)] * 55
    found = _timeline(days)
    whole = Span(_day(2010, 1, 1), _day(2011, 12, 31))
    assert life_list_axis(found, whole, 4) == Axis(0, 200, 50)  # nice_step(185 / 4)
    later = Span(_day(2011, 1, 1), _day(2011, 12, 31))
    assert life_list_axis(found, later, 4) == Axis(120, 200, 20)  # 130 to 185: nice_step(55 / 4)


def test_life_list_steps_through_the_view() -> None:
    found = _timeline([date(2010, 1, 5), date(2010, 1, 5), date(2010, 3, 1),
                       date(2011, 2, 1)], latest=date(2011, 5, 1))  # fmt: skip
    view = Span(_day(2010, 2, 1), _day(2010, 12, 31))
    assert life_list_steps(found, view) == [(view.start, 2), (_day(2010, 3, 1), 3),
                                            (view.end + 1, 3)]  # fmt: skip
    # The line stops after the latest sighting
    whole = Span(_day(2010, 1, 1), _day(2011, 12, 31))
    assert life_list_steps(found, whole)[-1] == (_day(2011, 5, 2), 4)


def test_bar_axis_from_the_biggest_period_in_view() -> None:
    periods = [_period(PartialDate.of(2010), 37), _period(PartialDate.of(2011), 120)]
    assert bar_axis(periods, Span(_day(2010, 1, 1), _day(2010, 12, 31)), 2) == Axis(0, 40, 20)
    assert bar_axis(periods, Span(_day(2010, 1, 1), _day(2011, 12, 31)), 2) == Axis(0, 200, 100)
    assert bar_axis([], Span(0, 1), 2) is None


def test_skyline_keeps_the_biggest_day_per_column() -> None:
    days = [_period(PartialDate.of(2010, 1, d), d % 5 + 1) for d in range(1, 11)]
    view = Span(_day(2010, 1, 1), _day(2010, 1, 10))
    assert is_skyline(days, 2.0)
    assert not is_skyline(days, 3.0)
    assert not is_skyline([_period(PartialDate.of(2010), 3)], 0.1)
    columns = skyline(days, view, 5)  # two days a column
    assert [(column, period.count) for column, period in columns] == [
        (0, 3), (1, 5), (2, 2), (3, 4), (4, 5)]  # fmt: skip


def test_biggest_between() -> None:
    years = [_period(PartialDate.of(2010), 5), _period(PartialDate.of(2011), 9)]
    assert biggest_between(years, _day(2010, 12, 30), _day(2011, 1, 2)) == years[1]
    assert biggest_between(years, _day(2010, 6, 1), _day(2010, 5, 1)) == years[0]
    assert biggest_between(years, _day(2012, 1, 1), _day(2012, 2, 1)) is None


def test_tick_spacing_is_the_finest_that_fits() -> None:
    widths = {TickUnit.DAY: 30.0, TickUnit.MONTH: 50.0, TickUnit.YEAR: 28.0}
    assert tick_spacing(50, widths, 16) == TickSpacing(TickUnit.DAY, 1)
    assert tick_spacing(4, widths, 16) == TickSpacing(TickUnit.DAY, 14)
    assert tick_spacing(3, widths, 16) == TickSpacing(TickUnit.MONTH, 1)
    assert tick_spacing(2, widths, 16) == TickSpacing(TickUnit.MONTH, 2)
    assert tick_spacing(0.1, widths, 16) == TickSpacing(TickUnit.YEAR, 2)
    assert tick_spacing(0.0001, widths, 16) == TickSpacing(TickUnit.YEAR, 50)


def test_ticks() -> None:
    first, last = date(2003, 3, 10), date(2011, 2, 1)
    assert ticks(TickSpacing(TickUnit.YEAR, 5), first, last) == [date(2005, 1, 1),
                                                                 date(2010, 1, 1)]  # fmt: skip
    assert ticks(TickSpacing(TickUnit.MONTH, 3), date(2003, 3, 10), date(2003, 12, 31)) == [
        date(2003, 4, 1), date(2003, 7, 1), date(2003, 10, 1)]  # fmt: skip
    assert ticks(TickSpacing(TickUnit.MONTH, 1), date(2003, 12, 1), date(2004, 1, 5)) == [
        date(2003, 12, 1), date(2004, 1, 1)]  # fmt: skip
    january = (date(2004, 1, 1), date(2004, 1, 31))
    assert [d.day for d in ticks(TickSpacing(TickUnit.DAY, 7), *january)] == [1, 8, 15, 22]
    assert [d.day for d in ticks(TickSpacing(TickUnit.DAY, 14), *january)] == [1, 15]
    assert len(ticks(TickSpacing(TickUnit.DAY, 2), *january)) == 15  # odd days but the 31st
    assert tick_center(TickSpacing(TickUnit.YEAR, 1), date(2004, 1, 1)) == _day(2004, 1, 1) + 183


def test_latest_lifers_newest_first() -> None:
    found = _timeline([date(2010, 1, d) for d in range(1, 7)])
    assert [lifer.species_id for lifer in latest_lifers(found, date(2010, 1, 4))] == [
        "sp3", "sp2", "sp1"]  # fmt: skip
    assert latest_lifers(found, date(2009, 1, 1)) == []
