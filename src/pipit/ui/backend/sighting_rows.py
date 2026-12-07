"""A sighting as a row of a sightings list (the Reports screen's, and the timeline's species
browser): its date (or date range), time, place, count and details."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pipit.browse.dates import display_date
from pipit.query.model import QSighting

DATE_RANGE = " \u2013 "  # an en dash between two dates

#: Sighting statuses as the sighting editor names them.
STATUS_CHOICES = [
    ["none", "(None)"], ["notAccepted", "Not accepted"], ["bvd", "Better view desired"],
    ["intro", "Introduced"], ["provisionallyIntroduced", "Provisionally introduced"],
    ["notEstablished", "Not established"],
    ["restrained", "Restrained"], ["domestic", "Domestic"], ["idUncertain", "Uncertain ID"],
    ["unsatisfactoryViews", "Unsatisfactory views"], ["notByMe", "Not by me"], ["dead", "Dead"],
    ["signs", "Signs only"],
]  # fmt: skip
_STATUS_LABELS = dict((key, label) for key, label in STATUS_CHOICES)  # fmt: skip


def date_text(sighting: QSighting) -> str:
    start, end = sighting.start_date, sighting.end_date
    if start is None:
        return "No date"
    first = display_date(start.year, start.month, start.day)
    if sighting.date is None and end is not None and end != start:
        return f"{first}{DATE_RANGE}{display_date(end.year, end.month, end.day)}"
    return first


def sighting_row(sighting: QSighting, places: Mapping[str, str]) -> dict[str, Any]:
    """``places``: each place's label."""
    s = sighting
    return {
        "date": date_text(s), "time": "" if s.time is None else s.time.strftime("%H:%M"),
        "place": places.get(s.location_xml_id or "", "No location"),
        "count": s.count or "",
        "details": " · ".join(part for part in (
            "heard only" if s.heard_only else "", "photo" if s.photographed else "",
            "" if s.status == "none" else _STATUS_LABELS.get(s.status, s.status),
            s.description) if part),
    }  # fmt: skip
