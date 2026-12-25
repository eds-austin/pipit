"""Asking a running Pipit to show something (``pipit.show_request``), without Qt: which
sockets are asked, what counts as an answer, and what's left by one that crashed."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from pipit import app
from pipit.config import paths
from pipit.show_request import (
    ShowRequest,
    SightingTarget,
    Target,
    TripTarget,
    VisitTarget,
    ask_running,
)

SIGHTING = SightingTarget("0b9c3c1e-0000-4000-8000-000000000001")


@pytest.fixture
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("run")  # short: a socket's path can't pass 107 bytes


def _listen(path: Path, answer: Callable[[bytes], bytes]) -> list[bytes]:
    """A stand-in for one running Pipit: answers one request, which the list returned gets."""
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    server.listen()
    heard: list[bytes] = []

    def serve() -> None:
        connection, _ = server.accept()
        with connection, connection.makefile("rb") as lines:
            heard.append(lines.readline())
            connection.sendall(answer(heard[0]))
        server.close()

    threading.Thread(target=serve, daemon=True).start()
    return heard


@pytest.mark.parametrize(
    "target",
    [SIGHTING, VisitTarget("lakmer", "2026-08-08", "08:00"),
     VisitTarget("muiwoo", "2026-09-09", None), TripTarget("coast")],
)  # fmt: skip
def test_the_pipit_with_the_list_open_is_told_what_to_show(folder: Path, target: Target) -> None:
    heard = _listen(folder / "a.sock", lambda _line: b'{"taken": true}\n')
    assert ask_running(folder, Path("/lists/mine.pipit"), target, token="activate-me")
    request = ShowRequest.from_line(heard[0])
    assert request is not None
    assert (request.list_path, request.target, request.token) == (
        Path("/lists/mine.pipit"), target, "activate-me"
    )  # fmt: skip


def test_every_running_pipit_is_asked_until_one_has_the_list(folder: Path) -> None:
    first = _listen(folder / "a.sock", lambda _line: b'{"taken": false}\n')
    second = _listen(folder / "b.sock", lambda _line: b'{"taken": true}\n')
    assert ask_running(folder, Path("/lists/mine.pipit"), SIGHTING)
    assert first and second


def test_nothing_running(folder: Path) -> None:
    assert not ask_running(folder, Path("/lists/mine.pipit"), SIGHTING)
    assert not ask_running(folder / "never made", Path("/lists/mine.pipit"), SIGHTING)


def test_a_crashed_pipits_socket_is_cleared_away(folder: Path) -> None:
    left = socket.socket(socket.AF_UNIX)
    left.bind(str(folder / "crashed.sock"))
    left.close()  # the file stays, with nothing listening
    assert not ask_running(folder, Path("/lists/mine.pipit"), SIGHTING)
    assert list(folder.iterdir()) == []


def test_a_pipit_that_never_answers_isnt_waited_for_long(folder: Path) -> None:
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(folder / "stuck.sock"))
    server.listen()
    started = time.monotonic()
    assert not ask_running(folder, Path("/lists/mine.pipit"), SIGHTING, timeout=0.2)
    assert time.monotonic() - started < 2
    server.close()
    assert (folder / "stuck.sock").exists()  # it may only be busy


@pytest.mark.parametrize("answer", [b"", b"nonsense\n", b"[]\n", b"\xff\n"])
def test_an_answer_that_makes_no_sense_is_a_no(folder: Path, answer: bytes) -> None:
    _listen(folder / "a.sock", lambda _line: answer)
    assert not ask_running(folder, Path("/lists/mine.pipit"), SIGHTING)


@pytest.mark.parametrize(
    "line",
    [b"", b"nonsense", b"[]", b"\xff", b"{}",
     json.dumps({"list": "/a", "token": "", "until": 1.0, "show": {"castle": "x"}}).encode(),
     json.dumps({"list": "/a", "token": "", "until": 1.0, "show": {"visit": ["x"]}}).encode(),
     json.dumps({"list": 3, "token": "", "until": 1.0, "show": {"trip": "x"}}).encode()],
)  # fmt: skip
def test_a_request_that_makes_no_sense_is_none(line: bytes) -> None:
    assert ShowRequest.from_line(line) is None


# ------------------------------------------------------------------ the folder


def test_a_development_run_has_a_folder_of_its_own(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Its own settings or data, as CLAUDE.md has it, are enough."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    real = paths.running_dir()
    assert real.is_relative_to(tmp_path / "run" / "pipit")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    development = paths.running_dir()
    assert development != real
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert paths.running_dir() not in (real, development)


# ------------------------------------------------------------------ the command line


@pytest.mark.parametrize(
    "arguments",
    [["--sighting", "a", "--trip", "b"],
     ["--trip", "b", "--visit", "lakmer", "2026-08-08", ""],
     ["--sighting", "a", "List.bsxm"]],
)  # fmt: skip
def test_refused_command_lines(arguments: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        app.main(["pipit", *arguments])
    assert stopped.value.code == 2
    assert "pipit: error:" in capsys.readouterr().err
