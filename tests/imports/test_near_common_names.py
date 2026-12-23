"""``EditDistance`` and ``NearCommonNames``: Scythebill's own ``EditDistanceTest`` and
``NearCommonNamesTest``, case for case."""

from __future__ import annotations

import pytest

from pipit.imports.edit_distance import edits_between, is_one_swap
from pipit.imports.near_common_names import NearCommonNames, NearNameIndex, near_key

#: Some words of current names.
NEAR = NearCommonNames(
    {"australian", "crake", "crane", "thornbill", "thornbird", "silverbill", "silverbird",
     "common", "tern", "teal", "willow", "yellow", "warbler", "malayan", "partridge",
     "himalayan", "shrike", "babbler"}
)  # fmt: skip


@pytest.mark.parametrize(
    ("first", "second", "edits"),
    [("nisus", "niuss", 1), ("warbler", "warlber", 1),  # a swap is one edit
     ("nisus", "nanus", 2), ("warbler", "warbles", 1), ("warbler", "warbl", 2),
     ("", "tern", 4), ("tern", "tern", 0)],
)  # fmt: skip
def test_edits_between(first: str, second: str, edits: int) -> None:
    assert edits_between(first, second) == edits


@pytest.mark.parametrize(
    ("first", "second", "swapped"),
    [("rail", "rali", True), ("rail", "aril", True), ("rail", "rail", False),
     ("rail", "lair", False), ("swan", "sanw", False), ("rail", "rails", False)],
)  # fmt: skip
def test_one_swap(first: str, second: str, swapped: bool) -> None:
    assert is_one_swap(first, second) is swapped


def test_the_index_finds_near_matches_only() -> None:
    index: NearNameIndex[str] = NearNameIndex()
    index.add("philippine collared dove", "philippine")
    index.add("australian crake", "crake")
    index.add("rufous brushfinch", "brushfinch")
    assert NEAR.near_matches(index, "phillipine collared dove", 2) == ["philippine"]
    assert NEAR.near_matches(index, "rufous brush finch", 2) == ["brushfinch"]
    assert NEAR.near_matches(index, "australian crane", 2) == []


@pytest.mark.parametrize(
    ("imported", "name"),
    [
        # Misspellings
        ("phillipine collared dove", "philippine collared dove"),
        ("epaulette oriole", "epaulet oriole"),
        ("swainsons hawk", near_key("swainson's hawk")),
        # A swap, even in a short word, which otherwise must match exactly
        ("plain laughingthrush", "plain laughnigthrush"),
        ("lewins rali", "lewins rail"),
        ("mute sawn", "mute swan"),
        ("snowy olw", "snowy owl"),
        # A real word that isn't the last can change, and so can the last, to one that isn't real
        ("malayan partridge", "malaysian partridge"),
        ("himalayan shrike babbler", "himalayan shrike babber"),
        # Suffixes and plurals
        ("great crested tern", "greater crested tern"),
        ("gold naped finch", "golden naped finch"),
        ("tahiti sandpiper", "tahitian sandpiper"),
        ("thekla lark", near_key("thekla's lark")),
        # Words run together
        ("cuzco brush finch", "cuzco brushfinch"),
    ],
)
def test_variants_match(imported: str, name: str) -> None:
    assert NEAR.matches(imported, name, 2)


@pytest.mark.parametrize(
    ("imported", "name"),
    [
        # Short words must match exactly
        ("common teal", "common tern"),
        ("sulu pitta", "sula pitta"),
        ("reed warbler", "red warbler"),
        ("mute sanw", "mute swan"),  # a swap with another change
        # Changed words must start the same
        ("yellow warbler", "willow warbler"),
        ("himalayan laughingthrush", "malayan laughingthrush"),
        ("chaffinch", "hawfinch"),
        # The last word is another real one
        ("australian crane", "australian crake"),
        ("little thornbill", "little thornbird"),
        ("silverbill", "silverbird"),
        # "-ian" isn't a suffix: Austral Thrush is South American
        ("australian thrush", "austral thrush"),
        # Words run together that also change
        ("sula cuckoo shrike", "sulu cuckooshrike"),
    ],
)
def test_other_names_do_not_match(imported: str, name: str) -> None:
    assert not NEAR.matches(imported, name, 2)


def test_edits_are_limited() -> None:
    assert not NEAR.matches("phillipine collared dove", "philippine collared dove", 1)
    assert NEAR.matches("veraguas mango", "veraguan mango", 1)
    assert NEAR.matches("wren warlber", "wren warbler", 1)


@pytest.mark.parametrize(
    ("name", "key"),
    [("apurímac brush finch", "apurimac brush finch"),
     ("mrs. moreau's warbler", "mrs moreaus warbler"), ("[black swan]", "black swan")],
)  # fmt: skip
def test_keys_ignore_accents_and_punctuation(name: str, key: str) -> None:
    assert near_key(name) == key
