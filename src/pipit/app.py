"""Application entry point: Qt setup, the dark theme and the QML main window."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pipit import APP_ID, APP_NAME, __version__
from pipit.config import paths
from pipit.config.settings import load_settings
from pipit.show_request import (
    TOKEN_VARIABLE,
    SightingTarget,
    Target,
    TripTarget,
    VisitTarget,
    ask_running,
    listen_in,
)

QML_DIR = Path(__file__).resolve().parent / "ui" / "qml"  # also pipit.ui.assembly.QML_DIR
ICON_PATH = Path(__file__).resolve().parent / "ui" / "icons" / f"{APP_ID}.svg"
#: Every control is drawn from Pipit's own design tokens (ui/qml/Pipit), on top of
#: Qt Quick Controls' fully customizable Basic style, whatever the desktop style is.
STYLE = "Basic"
OVERLAYS = ("palette", "keys")


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pipit", description=APP_NAME)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="load the UI, verify it started, then exit (used by tests/CI)",
    )
    parser.add_argument(
        "--install-desktop",
        action="store_true",
        help="add Pipit to the application menu for this user (for uv/pipx installs)",
    )
    parser.add_argument(
        "--uninstall-desktop", action="store_true", help="remove what --install-desktop added"
    )
    # Screenshot and test helpers.
    parser.add_argument("--screenshot", metavar="PNG", help=argparse.SUPPRESS)
    parser.add_argument("--screenshot-after", type=int, default=800, help=argparse.SUPPRESS)
    parser.add_argument("--size", default="", help=argparse.SUPPRESS)  # WxH, not maximized
    parser.add_argument("--screen", default="", help=argparse.SUPPRESS)
    parser.add_argument("--overlay", choices=OVERLAYS, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--palette-query", default="", help=argparse.SUPPRESS)
    parser.add_argument("--list", type=Path, default=None, help="open this Pipit list")
    parser.add_argument(
        "file", nargs="?", type=Path, default=None,
        help="a Pipit list to open, or a Scythebill .bsxm file to import",
    )  # fmt: skip
    show = parser.add_mutually_exclusive_group()
    show.add_argument(
        "--sighting", metavar="ID", default=None,
        help="show this sighting (its permanent id), in the Pipit that has the list open if one is",
    )  # fmt: skip
    show.add_argument(
        "--visit", nargs=3, metavar=("LOCATION", "DATE", "START"), default=None,
        help='show this visit: its location\'s id, date and start time ("" for none)',
    )  # fmt: skip
    show.add_argument("--trip", metavar="ID", default=None, help="show this trip")
    parser.add_argument("--pack", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--today", default="", help=argparse.SUPPRESS)  # YYYY-MM-DD
    # Unknown args (e.g. Qt's -platform) are passed through to Qt.
    args, _unknown = parser.parse_known_args(argv)
    if _target(args) is not None and _is_scythebill(args.file):
        parser.error("--sighting, --visit and --trip need a Pipit list, not a Scythebill file")
    return args


def _is_scythebill(path: Path | None) -> bool:
    return path is not None and path.suffix.lower() == ".bsxm"


def _target(args: argparse.Namespace) -> Target | None:
    """What the command line asks to be shown."""
    if args.sighting is not None:
        return SightingTarget(args.sighting)
    if args.visit is not None:
        location, day, start = args.visit
        return VisitTarget(location, day, start or None)
    return None if args.trip is None else TripTarget(args.trip)


def _shown_by_running(args: argparse.Namespace, target: Target) -> bool:
    """Whether a Pipit already running with the list open is showing ``target``."""
    path = _list_path(args)
    token = os.environ.get(TOKEN_VARIABLE, "")
    return path is not None and ask_running(paths.running_dir(), path, target, token)


def _list_path(args: argparse.Namespace) -> Path | None:
    """The list to open: the one given, or else the last one used, if it's still there."""
    if args.list is not None or args.file is not None:
        path: Path = args.list or args.file
        return path
    last = load_settings().last_list
    return Path(last) if last and Path(last).is_file() else None


def main(argv: Sequence[str] | None = None) -> int:  # noqa: PLR0915
    argv = list(sys.argv if argv is None else argv)
    args = _parse_args(argv[1:])
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    if args.install_desktop or args.uninstall_desktop:
        from pipit import desktop_install

        changed = desktop_install.install() if args.install_desktop else desktop_install.uninstall()
        verb = "installed" if args.install_desktop else "removed"
        for path in changed:
            print(f"{verb} {path}")
        return 0

    # Tests and screenshots never touch the user's settings file, keyring, browser or backups,
    # or a running Pipit.
    testing = bool(args.smoke_test or args.screenshot)
    target = _target(args)
    if target is not None and not testing and _shown_by_running(args, target):
        return 0
    # Now, as a second start can come before this one's window is up (a double click, say)
    listener = None if testing else listen_in(paths.running_dir())

    # Qt is imported lazily so `--version`/`--help` work without a display.
    from datetime import date

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    from pipit.ui.assembly import AppOptions, LoadError, build, load
    from pipit.ui.backend.show_requests import open_at_start
    from pipit.ui.backend.theme import apply_theme

    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    QApplication.setOrganizationName("Pipit")
    QApplication.setDesktopFileName(APP_ID)
    QQuickStyle.setStyle(STYLE)

    app = QApplication(argv)
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    today = date.fromisoformat(args.today) if args.today else None
    options = (
        AppOptions.sandboxed(pack_path=args.pack, today=today)
        if testing
        else AppOptions(load_settings(), pack_path=args.pack, today=today, listener=listener)
    )
    apply_theme(app, options.settings.ui_scale)

    backends = build(options)
    if args.screen:
        backends.shell.go(args.screen)
    controller = backends.app
    after_load: Callable[[], None] | None = None
    if _is_scythebill(args.file):
        from PySide6.QtCore import QUrl

        controller.importScythebill(QUrl.fromLocalFile(str(args.file.resolve())))
    elif not testing or args.list is not None or args.file is not None:
        list_path = _list_path(args)
        if list_path is not None:
            after_load = open_at_start(controller, backends.requests, list_path, target)

    size = None
    if args.size:
        width, _, height = args.size.partition("x")
        size = (int(width), int(height))
    try:
        ui = load(
            backends,
            version=__version__,
            maximized=size is None,
            size=size,
            on_warning=lambda text: print(text, file=sys.stderr),
        )
    except LoadError:
        backends.requests.close()
        print("error: failed to load the QML user interface", file=sys.stderr)
        return 1
    window = ui.window
    if after_load is not None:
        after_load()
    elif target is not None:
        controller.message.emit("No list to look in: Ctrl+O opens one")

    if args.overlay:
        from PySide6.QtCore import Q_ARG, QMetaObject

        overlay = args.overlay
        query = args.palette_query
        QTimer.singleShot(
            200,
            lambda: QMetaObject.invokeMethod(
                window, "openOverlay", Q_ARG("QVariant", overlay), Q_ARG("QVariant", query)
            ),
        )

    if args.smoke_test:
        QTimer.singleShot(0, app.quit)
        code = int(app.exec())
        print(f"smoke-test ok: style={QQuickStyle.name()}")
        return code

    if args.screenshot:
        output = Path(args.screenshot)

        def shoot() -> None:
            window.grabWindow().save(str(output))
            app.quit()

        QTimer.singleShot(args.screenshot_after, shoot)

    code = int(app.exec())
    ui.requests.close()
    ui.engine = None  # the engine goes before the backends
    return code


if __name__ == "__main__":
    raise SystemExit(main())
