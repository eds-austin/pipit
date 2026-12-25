"""Asking Pipit to show a sighting, a visit or a trip from outside it (#86): what can be
shown, and passing the request to a running Pipit that has the list open (no Qt).

Each running Pipit listens on a socket of its own in ``paths.running_dir()``, whichever
list it has open: from the moment it starts (``listen_in``), so one still starting is found
too, though it answers once its window is up (``pipit.ui.backend.show_requests``).
``ask_running`` asks each of them in turn; one that has the list open takes the request. A
request is one line of JSON, and so is the answer.
"""

from __future__ import annotations

import contextlib
import json
import logging
import secrets
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

log = logging.getLogger(__name__)

SOCKET_SUFFIX = ".sock"
#: Where the token is that lets a window come forward on Wayland (Qt looks there too).
TOKEN_VARIABLE = "XDG_ACTIVATION_TOKEN"
#: How long a running Pipit has to answer: it may be busy, saving an import, say.
ANSWER_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class SightingTarget:
    noun: ClassVar[str] = "sighting"
    uuid: str  # the permanent id (docs/LISTS.md), not the row's


@dataclass(frozen=True, slots=True)
class VisitTarget:
    noun: ClassVar[str] = "visit"
    location_xml_id: str
    date: str  # as the list has it: "2026-05-12"
    start_time: str | None  # "08:00"


@dataclass(frozen=True, slots=True)
class TripTarget:
    noun: ClassVar[str] = "trip"
    xml_id: str


type Target = SightingTarget | VisitTarget | TripTarget


def _target_to_json(target: Target) -> dict[str, Any]:
    match target:
        case SightingTarget(uuid):
            return {"sighting": uuid}
        case VisitTarget(location, date, start):
            return {"visit": [location, date, start or ""]}
        case TripTarget(xml_id):
            return {"trip": xml_id}


def _target_from_json(show: Any) -> Target | None:
    match show:
        case {"sighting": str(uuid)}:
            return SightingTarget(uuid)
        case {"visit": [str(location), str(date), str(start)]}:
            return VisitTarget(location, date, start or None)
        case {"trip": str(xml_id)}:
            return TripTarget(xml_id)
    return None


@dataclass(frozen=True, slots=True)
class ShowRequest:
    list_path: Path
    target: Target
    #: Lets the window come forward on Wayland, from the app that started this one ("" if none).
    token: str
    #: When the asker stops waiting (``time.monotonic``, the same clock in every process). A
    #: Pipit that gets to the request later must leave it: another window has opened by then.
    until: float

    def to_line(self) -> bytes:
        return json.dumps({
            "list": str(self.list_path), "show": _target_to_json(self.target),
            "token": self.token, "until": self.until,
        }).encode() + b"\n"  # fmt: skip

    @classmethod
    def from_line(cls, line: bytes) -> ShowRequest | None:
        """None if it isn't one."""
        match _parsed(line):
            case {"list": str(path), "show": show, "token": str(token),
                  "until": int() | float() as until}:  # fmt: skip
                target = _target_from_json(show)
                return None if target is None else cls(Path(path), target, token, until)
        return None


def _parsed(line: bytes) -> Any:
    try:
        return json.loads(line)
    except ValueError:  # not JSON, or not text
        return None


def answer_line(*, taken: bool) -> bytes:
    return json.dumps({"taken": taken}).encode() + b"\n"


@dataclass(frozen=True, slots=True)
class Listener:
    socket: socket.socket
    address: Path

    def close(self) -> None:
        self.socket.close()
        self.address.unlink(missing_ok=True)


def listen_in(folder: Path) -> Listener | None:
    """A socket of this Pipit's own in ``folder``, already taking connections. None, and why
    in the log, if there can't be one: Pipit works without it."""
    address = folder / f"{secrets.token_hex(4)}{SOCKET_SUFFIX}"
    unready = address.with_suffix(".new")
    listener = socket.socket(socket.AF_UNIX)
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        listener.bind(str(unready))
        listener.listen()
        # Found only now: one that refuses a connection is taken for a crashed one's
        unready.rename(address)
    except OSError as error:
        log.warning("can't be asked to show anything: %s", error)
        listener.close()
        return None
    return Listener(listener, address)


def ask_running(
    folder: Path, list_path: Path, target: Target, token: str = "", timeout: float = ANSWER_SECONDS
) -> bool:
    """Ask the Pipits listening in ``folder`` to show ``target``; whether one with the list
    open took it. The socket of one that crashed is deleted."""
    path = list_path.absolute()
    for address in sorted(folder.glob(f"*{SOCKET_SUFFIX}")):
        request = ShowRequest(path, target, token, time.monotonic() + timeout)
        try:
            if _ask(address, request, timeout):
                return True
        except ConnectionRefusedError:  # nothing is listening any more
            with contextlib.suppress(OSError):
                address.unlink()
        except OSError:  # too busy to answer, or it has just quit
            continue
    return False


def _ask(address: Path, request: ShowRequest, timeout: float) -> bool:
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(timeout)
        connection.connect(str(address))
        connection.sendall(request.to_line())
        with connection.makefile("rb") as lines:
            return bool(_parsed(lines.readline()) == {"taken": True})
