"""The query being edited (``QueryDraft``), without Qt: Scythebill's rules for adding,
removing and changing rows, and its JSON exactly as Scythebill stores it."""

from __future__ import annotations

import json

import pytest

from pipit.query.draft import FIELD_TYPES, QueryDraft

NEW_QUERY = '{"fields":[{"type":"LOCATION","value":{"type":"IN"},"bool":"ALL"}]}'


@pytest.fixture
def draft() -> QueryDraft:
    return QueryDraft()


def _types(draft: QueryDraft) -> list[str]:
    return [row["type"] for row in draft.rows]


def test_a_new_query_is_one_location_row(draft: QueryDraft) -> None:
    assert draft.to_json() == NEW_QUERY


def test_adding_takes_the_first_field_type_not_used(draft: QueryDraft) -> None:
    draft.add()
    draft.add()
    assert _types(draft) == ["LOCATION", "DATE", "USER"]
    draft.set_type(1, "FIRST_SIGHTINGS")
    draft.add()
    assert _types(draft)[-1] == "DATE"


def test_adding_with_every_type_used_adds_a_date(draft: QueryDraft) -> None:
    for _ in range(len(FIELD_TYPES) - 1):
        draft.add()
    assert _types(draft) == [spec["type"] for spec in FIELD_TYPES]
    draft.add()
    assert _types(draft)[-1] == "DATE"


def test_a_new_row_starts_with_its_own_copy_of_the_default(draft: QueryDraft) -> None:
    draft.set_type(0, "SIGHTING_STATUS")
    draft.set_value(0, "statusId", "INTRODUCED")
    draft.add()
    draft.set_type(1, "SIGHTING_STATUS")
    assert draft.rows[1]["value"] == {"type": "IS", "statusId": "none"}


def test_removing_the_last_row_leaves_a_location_row(draft: QueryDraft) -> None:
    draft.set_type(0, "DATE")
    draft.remove(0)
    assert draft.to_json() == NEW_QUERY


def test_removing_out_of_range_changes_nothing(draft: QueryDraft) -> None:
    changes: list[None] = []
    draft.subscribe(lambda: changes.append(None))
    draft.remove(3)
    draft.remove(-1)
    draft.set_operation(1, "ANY")
    draft.set_value(1, "id", "x")
    draft.set_type(5, "DATE")
    assert changes == [] and draft.to_json() == NEW_QUERY


def test_changing_type_keeps_the_operation_and_resets_the_value(draft: QueryDraft) -> None:
    draft.set_operation(0, "NEVER")
    draft.set_value(0, "id", "L1")
    draft.set_type(0, "TIMES_SIGHTED")
    assert draft.rows == [{"type": "TIMES_SIGHTED", "bool": "NEVER",
                           "value": {"type": "EXACTLY", "count": 1}}]  # fmt: skip


def test_the_same_type_or_an_unknown_one_changes_nothing(draft: QueryDraft) -> None:
    draft.set_value(0, "id", "L1")
    changes: list[None] = []
    draft.subscribe(lambda: changes.append(None))
    draft.set_type(0, "LOCATION")
    draft.set_type(0, "NO_SUCH_FIELD")
    assert changes == [] and draft.rows[0]["value"] == {"type": "IN", "id": "L1"}


def test_count_is_an_int_and_distance_a_float(draft: QueryDraft) -> None:
    draft.set_value(0, "type", "IS_NEARER_THAN")
    draft.set_value(0, "distance", 150)
    draft.set_value(0, "milesOrKilometers", "KILOMETERS")
    draft.set_value(0, "id", "L1")
    draft.add()
    draft.set_type(1, "TIMES_SIGHTED")
    draft.set_value(1, "count", 5.0)
    assert draft.to_json() == (
        '{"fields":[{"type":"LOCATION","value":{"type":"IS_NEARER_THAN","id":"L1",'
        '"milesOrKilometers":"KILOMETERS","distance":150.0},"bool":"ALL"},'
        '{"type":"TIMES_SIGHTED","value":{"type":"EXACTLY","count":5},"bool":"ALL"}]}'
    )


def test_an_empty_or_null_value_removes_the_key(draft: QueryDraft) -> None:
    draft.set_type(0, "DATE")
    draft.set_value(0, "from", "2024-01-01")
    draft.set_value(0, "to", "2024-12-31")
    draft.set_value(0, "from", "")
    draft.set_value(0, "to", None)
    assert draft.rows[0]["value"] == {"type": "DURING"}


def test_heard_only_is_the_whole_value(draft: QueryDraft) -> None:
    draft.set_type(0, "ALLOW_HEARD_ONLY")
    assert draft.rows[0]["value"] is False
    draft.set_value(0, "value", True)
    draft.add()
    assert draft.to_json().startswith(
        '{"fields":[{"type":"ALLOW_HEARD_ONLY","value":true,"bool":"ALL"},'
    )
    draft.set_value(0, "value", None)
    assert draft.to_json().startswith(  # Gson leaves a null out
        '{"fields":[{"type":"ALLOW_HEARD_ONLY","bool":"ALL"},'
    )


def test_value_keys_follow_scythebills_order_whatever_order_they_were_set(
    draft: QueryDraft,
) -> None:
    draft.set_type(0, "DATE")
    draft.set_value(0, "to", "2024-12-31")
    draft.set_value(0, "from", "2024-01-01")
    draft.set_value(0, "type", "BETWEEN")
    assert draft.to_json() == (
        '{"fields":[{"type":"DATE","value":{"type":"BETWEEN",'
        '"from":"2024-01-01","to":"2024-12-31"},"bool":"ALL"}]}'
    )


def test_a_stored_query_round_trips_byte_for_byte(draft: QueryDraft) -> None:
    stored = (
        '{"fields":[{"type":"LOCATION","value":{"type":"IN","id":"L9"},"bool":"ALL"},'
        '{"type":"DATE","value":{"type":"THIS_YEAR"},"bool":"ALL"},'
        '{"type":"FAMILY","value":{"type":"IS_NOT_IN","id":"f12"},"bool":"NEVER"},'
        '{"type":"SEX_AGE","value":{"type":"IS_MALE"},"bool":"ANY"}]}'
    )
    draft.load_json(stored)
    assert draft.to_json() == stored


def test_an_older_query_takes_its_operation_from_the_top(draft: QueryDraft) -> None:
    draft.load_json('{"type":"ANY","fields":[{"type":"USER","value":{"type":"INCLUDES"}}]}')
    assert draft.rows == [{"type": "USER", "bool": "ANY", "value": {"type": "INCLUDES"}}]
    draft.load_json('{"fields":[{"type":"USER","value":{"type":"INCLUDES"}}]}')
    assert draft.rows[0]["bool"] == "ALL"


def test_an_unreadable_query_raises_and_changes_nothing(draft: QueryDraft) -> None:
    changes: list[None] = []
    draft.subscribe(lambda: changes.append(None))
    for bad in ("not json", '{"nofields":[]}', '{"fields":[{"value":1}]}'):
        with pytest.raises((ValueError, KeyError)):
            draft.load_json(bad)
    assert changes == [] and draft.to_json() == NEW_QUERY


def test_compare_at_sets_the_first_place_row(draft: QueryDraft) -> None:
    draft.set_value(0, "type", "NOT_IN")
    draft.add()
    draft.set_type(1, "LOCATION")
    draft.compare_at("L42")
    assert [row["value"] for row in draft.rows] == [{"type": "IN", "id": "L42"},
                                                     {"type": "IN"}]  # fmt: skip


def test_compare_at_adds_a_place_row_if_there_is_none(draft: QueryDraft) -> None:
    draft.set_type(0, "DATE")
    draft.set_operation(0, "ANY")
    draft.compare_at("L42")
    assert json.loads(draft.to_json())["fields"][1] == {
        "type": "LOCATION", "value": {"type": "IN", "id": "L42"}, "bool": "ALL"}  # fmt: skip


def test_reset_is_a_new_query(draft: QueryDraft) -> None:
    draft.add()
    draft.set_operation(0, "NEVER_ALL")
    draft.reset()
    assert draft.to_json() == NEW_QUERY


def test_every_edit_tells_each_listener_once(draft: QueryDraft) -> None:
    first: list[str] = []
    second: list[str] = []
    draft.subscribe(lambda: first.append(draft.to_json()))
    draft.subscribe(lambda: second.append(draft.to_json()))
    draft.add()
    draft.set_type(1, "USER")
    draft.set_operation(1, "ANY")
    draft.set_value(1, "id", "me")
    draft.compare_at("L1")
    draft.remove(1)
    draft.load_json(NEW_QUERY)
    draft.reset()
    assert len(first) == 8 and first == second
    assert first[-1] == NEW_QUERY  # told after the change, not before
