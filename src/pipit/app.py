"""Application entry point: Qt setup, the dark theme and the QML main window."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from pipit import APP_ID, APP_NAME, __version__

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
    parser.add_argument("--pack", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--today", default="", help=argparse.SUPPRESS)  # YYYY-MM-DD
    # Unknown args (e.g. Qt's -platform) are passed through to Qt.
    args, _unknown = parser.parse_known_args(argv)
    return args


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

    # Qt is imported lazily so `--version`/`--help` work without a display.
    from datetime import date

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    from pipit.config.settings import load_settings
    from pipit.ui.assembly import AppOptions, LoadError, build, load
    from pipit.ui.backend.theme import apply_theme

    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    QApplication.setOrganizationName("Pipit")
    QApplication.setDesktopFileName(APP_ID)
    QQuickStyle.setStyle(STYLE)

    app = QApplication(argv)
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    testing = bool(args.smoke_test or args.screenshot)
    today = date.fromisoformat(args.today) if args.today else None
    # Tests and screenshots never touch the user's settings file, keyring, browser or backups.
    options = (
        AppOptions.sandboxed(pack_path=args.pack, today=today)
        if testing
        else AppOptions(load_settings(), pack_path=args.pack, today=today)
    )
    apply_theme(app, options.settings.ui_scale)

    backends = build(options)
    if args.screen:
        backends.shell.go(args.screen)
    controller = backends.app
    if args.file is not None and args.file.suffix.lower() == ".bsxm":
        from PySide6.QtCore import QUrl

        controller.importScythebill(QUrl.fromLocalFile(str(args.file.resolve())))
    elif args.list is not None or args.file is not None:
        controller.open_path(args.list or args.file)
    elif not testing:
        controller.reopen_last()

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
        print("error: failed to load the QML user interface", file=sys.stderr)
        return 1
    window = ui.window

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
    ui.engine = None  # the engine goes before the backends
    return code


if __name__ == "__main__":
    raise SystemExit(main())
