"""ListSession: the open list loaded once, contexts and checklists kept until ``invalidate``,
refusals returned rather than raised, and read-only sessions for worker threads."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from pipit.query.engine import StoredQuery
from pipit.query.fields_place_time import UnsupportedQueryError
from pipit.query.fields_simple import QueryJsonError
from pipit.query.session import ListSession, QueryRun, Refused
from pipit.storage.lists import import_bsxm
from pipit_taxonomy.taxa.model import Taxonomy, TaxonType

FIXTURES = Path(__file__).parents[1] / "fixtures" / "bsxm"
ALL = '{"fields": []}'


class _AnyTaxon:
    def __contains__(self, item: object) -> bool:
        return True


@pytest.fixture
def list_path(tmp_path: Path) -> Path:
    return import_bsxm(FIXTURES / "queries.bsxm", tmp_path / "q.pipit", "clements2026",
                       _AnyTaxon()).list_path  # fmt: skip


@pytest.fixture
def connection(list_path: Path) -> Any:
    opened = sqlite3.connect(list_path)
    yield opened
    opened.close()


def test_the_list_and_users_load_once_until_invalidated(connection: Any) -> None:
    session = ListSession(connection)
    first = session.query_list
    assert session.query_list is first
    assert session.users == frozenset(
        xml_id for (xml_id,) in connection.execute("SELECT xml_id FROM users")
    )
    session.invalidate()
    assert session.query_list is not first


def test_user_names_follow_the_list(connection: Any) -> None:
    session = ListSession(connection)
    names = session.user_names()
    assert set(names) == session.users
    connection.execute("UPDATE users SET name = 'Renamed'")
    assert session.user_names() is names  # kept until invalidated
    session.invalidate()
    assert {name for name, _abbreviation in session.user_names().values()} <= {"Renamed"}


def test_contexts_are_kept_per_taxonomy_depth_and_extended(connection: Any) -> None:
    session = ListSession(connection)
    birds = Taxonomy("clements2026", "Clements")
    species = session.context(birds)
    assert session.context(birds, TaxonType.SPECIES) is species
    assert session.context(birds, TaxonType.FAMILY) is not species
    assert session.context(birds, extended="mammals") is not species
    assert species.users == session.users and species.query_list is session.query_list
    # the same ID reloaded (the list's own taxonomy edited) is a new taxonomy
    assert session.context(Taxonomy("clements2026", "Clements")) is not species
    session.invalidate()
    assert session.context(birds) is not species


def test_no_pack_means_no_checklists_or_place_names(connection: Any) -> None:
    session = ListSession(connection)
    assert session.checklists() is None
    assert session.place_names() is None


def test_parse_returns_the_query_or_why_not(connection: Any) -> None:
    session = ListSession(connection)
    assert isinstance(session.parse(ALL), StoredQuery)
    refused = session.parse("not json")
    assert isinstance(refused, Refused) and refused.message


@pytest.mark.parametrize(
    "error",
    [
        QueryJsonError("bad json"),
        UnsupportedQueryError("not yet"),
        ValueError("bad value"),
        KeyError("missing"),
    ],
)
def test_run_turns_each_refusal_into_refused(connection: Any, error: Exception,
                                             caplog: pytest.LogCaptureFixture) -> None:  # fmt: skip
    caplog.set_level(logging.INFO, logger="pipit.query.session")
    session = ListSession(connection)
    context = session.context(Taxonomy("clements2026", "Clements"))

    def compute(run: QueryRun) -> None:
        raise error

    assert session.run(context, ALL, compute, "test report") == Refused(str(error))
    assert "test report refused" in caplog.text


def test_run_hands_compute_the_context_and_query(connection: Any) -> None:
    session = ListSession(connection)
    context = session.context(Taxonomy("clements2026", "Clements"))
    run = session.run(context, ALL, lambda run: run, "test")
    assert isinstance(run, QueryRun)
    assert run.context is context and run.query.fields == () and run.checklists is None


def test_other_errors_are_not_refusals(connection: Any) -> None:
    session = ListSession(connection)
    context = session.context(Taxonomy("clements2026", "Clements"))

    def compute(run: QueryRun) -> None:
        raise RuntimeError("a bug")

    with pytest.raises(RuntimeError):
        session.run(context, ALL, compute, "test")


def test_open_readonly_rejects_writes_and_closes(list_path: Path) -> None:
    with ListSession.open_readonly(list_path) as session:
        assert session.query_list.sightings
        connection = session.connection
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("DELETE FROM sightings")
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


@pytest.mark.scythebill
def test_checklists_and_place_names_are_kept_until_invalidated(connection: Any,
                                                               pack: Any) -> None:  # fmt: skip
    session = ListSession(connection, pack)
    checklists = session.checklists()
    names = session.place_names()
    assert checklists is not None and names is not None
    assert session.checklists() is checklists and session.place_names() is names
    assert set(names.places) == set(session.query_list.places)
    session.invalidate()
    assert session.checklists() is not checklists
    assert session.place_names() is not names


@pytest.mark.scythebill
def test_open_readonly_with_a_pack(list_path: Path, built_pack: Path) -> None:
    with ListSession.open_readonly(list_path, built_pack) as session:
        assert session.checklists() is not None
        pack = session.pack
    assert pack is not None
