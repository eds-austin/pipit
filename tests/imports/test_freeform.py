"""Handwritten location text (``pipit.imports.freeform``): Scythebill's own unit tests of
``FreeformLocationParser`` and of the resolver's name comparisons, case for case
(``FreeformLocationParserTest``, ``FreeformLocationResolverTest``). The resolver itself is
checked against Scythebill on whole files (``test_my_data_against_scythebill.py``, the
``csv_freeform_*`` cases)."""

from __future__ import annotations

import pytest

from pipit.imports.freeform import (
    edit_distance,
    longest_agreeing_path,
    parse,
    similar,
    split_last_part_at_period,
)


def _texts(text: str) -> list[str]:
    return [part.text for part in parse(text)]


def _anchor(text: str) -> str:
    parts = parse(text)
    assert len(parts) == 1
    return parts[0].anchor


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        ("Lodge Trail, Sabah, Borneo", ["Lodge Trail", "Sabah", "Borneo"]),
        ("  Upper   Falls ,Peru  ", ["Upper Falls", "Peru"]),
        ("", []),
        (" , ,", []),
        ("Upper Falls,, . ,Peru,", ["Upper Falls", "Peru"]),
        ("Upper Falls, Brazil, brazil.", ["Upper Falls", "Brazil"]),
        (
            "Upper Falls, Brazil, Lower Town, Brazil",
            ["Upper Falls", "Brazil", "Lower Town", "Brazil"],
        ),
        ("Upper Falls, Outback, W,A,", ["Upper Falls", "Outback", "WA"]),
        ("Upper Falls, N.,T.", ["Upper Falls", "NT"]),
        ("Upper Falls, X", ["Upper Falls", "X"]),
        ("Nr, Upper Falls, WA", ["Nr Upper Falls", "WA"]),
        ("Near, Upper Falls", ["Near Upper Falls"]),
        ("Upper Falls, Nr.", ["Upper Falls"]),
        ("Mt. Something NP., Peru", ["Mt. Something NP.", "Peru"]),
    ],
)
def test_parts(text: str, parts: list[str]) -> None:
    assert _texts(text) == parts


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("Heard Island", "Heard Island"),
        ("Isle of Wight", "Isle of Wight"),
        ("Southern Lakes", "Southern Lakes"),
        ("Nr. Upper Falls", "Upper Falls"),
        ("Nr.Upper Falls", "Upper Falls"),
        ("NR Upper Falls", "Upper Falls"),
        ("Near Upper Falls", "Upper Falls"),
        ("Nearctic Lake", "Nearctic Lake"),
        ("Nrima Hill", "Nrima Hill"),
        ("West of Christmas Island", "Christmas Island"),
        ("Northeast of Heard Island", "Heard Island"),
        ("North-west of Heard Island", "Heard Island"),
        ("SW of Some City", "Some City"),
        ("N of Some City", "Some City"),
        ("31km West of Some Town", "Some Town"),
        ("12 km from Some Town", "Some Town"),
        ("towards Heard Island", "Heard Island"),
        ("Approaching Christmas Island", "Christmas Island"),
        ("En Route to Some Park", "Some Park"),
        ("Coastal Chile", "Chile"),
        ("Nr. North of Some Town", "Some Town"),
        ("Between Some Town and Other Town", ""),
        ("Towards", "Towards"),
        ("Nr. Towards", "Towards"),
    ],
)
def test_anchor(text: str, anchor: str) -> None:
    assert _anchor(text) == anchor


def test_split_last_part_at_period() -> None:
    def split(text: str) -> list[str] | None:
        found = split_last_part_at_period(parse(text))
        return None if found is None else [part.text for part in found]

    assert split("Upper Falls. Peru") == ["Upper Falls", "Peru"]
    assert split("Lower Town, Mt. Something. Peru") == ["Lower Town", "Mt. Something", "Peru"]
    assert split("Upper Falls, Peru") is None
    assert split("Upper Falls, NSW.") is None
    assert split_last_part_at_period([]) is None


def test_edit_distance_counts_a_swap_as_one() -> None:
    assert edit_distance("tiawan", "taiwan") == 1
    assert edit_distance("abc", "abc") == 0
    assert edit_distance("abc", "abxc") == 1


def test_similar_names() -> None:
    assert similar("mira tola plains", "mira tolla plains")
    assert not similar("pond 1 road", "pond 2 road")
    assert not similar("upper lake x", "lower lake x")


def test_longest_agreeing_path() -> None:
    assert longest_agreeing_path([[], ["a"], ["a", "b"]]) == ["a", "b"]
    assert longest_agreeing_path([["b"], ["a", "b"]]) == ["a", "b"]
    assert longest_agreeing_path([["a"], ["b"]]) is None
