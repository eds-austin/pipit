"""The one way Pipit's UI is put together: the app controller, the shell and every screen's
backend (``build``), then the QML engine and main window over them (``load``).

``pipit.app`` and the UI tests both start the app through here, so a test runs the window
the way it really starts. What reaches outside the app (the settings file, the system
keyring, the browser, the backups folder, other starts of the app) comes in through ``AppOptions``;
``AppOptions.sandboxed`` touches none of it, for tests, screenshots and the smoke test.
The QApplication, its style and theme (``theme.apply_theme``) are the caller's.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path
from tempfile import mkdtemp
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtQml import QQmlApplicationEngine

from pipit.config import paths
from pipit.config.settings import AppSettings, SettingsStore, save_settings
from pipit.ebird import api
from pipit.query.draft import QueryDraft
from pipit.ui.backend.app_controller import AppController
from pipit.ui.backend.checklist_backend import ChecklistBackend
from pipit.ui.backend.entry_backend import EntryBackend
from pipit.ui.backend.home_areas_backend import HomeAreasBackend
from pipit.ui.backend.home_backend import HomeBackend
from pipit.ui.backend.imports_backend import ImportsBackend
from pipit.ui.backend.inferred_trips import InferredTrips
from pipit.ui.backend.locations_backend import LocationsBackend
from pipit.ui.backend.reports_backend import ReportsBackend
from pipit.ui.backend.settings_backend import SettingsBackend
from pipit.ui.backend.shell import Shell
from pipit.ui.backend.show_requests import ShowRequests
from pipit.ui.backend.sighting_cut import SightingCut
from pipit.ui.backend.special_backend import SpecialBackend
from pipit.ui.backend.species_backend import SpeciesBackend
from pipit.ui.backend.taxonomies_backend import TaxonomiesBackend
from pipit.ui.backend.theme import IconProvider, load_fonts
from pipit.ui.backend.trips_backend import TripsBackend
from pipit.ui.backend.upgrade_backend import UpgradeBackend

QML_DIR = Path(__file__).resolve().parent / "qml"


def _no_browser(_url: QUrl) -> bool:
    return True


def _no_key() -> str | None:
    return None


def _keep_no_key(_key: str | None) -> None:
    return None


def _no_save(_settings: AppSettings) -> None:
    return None


@dataclass(frozen=True)
class AppOptions:
    """Everything the app takes from the world outside it."""

    settings: AppSettings
    save: Callable[[AppSettings], None] = save_settings
    pack_path: Path | None = None  # None: the newest pack found (data_pack_paths)
    backups_root: Path | None = None  # None: the user's backups folder
    load_in_background: bool = True
    today: date | None = None  # None: the real date
    open_url: Callable[[QUrl], object] = QDesktopServices.openUrl
    read_key: Callable[[], str | None] = api.stored_key
    write_key: Callable[[str | None], None] = api.store_key
    #: Where to listen for another start asking to show something (None: don't).
    running_dir: Path | None = field(default_factory=paths.running_dir)

    @classmethod
    def sandboxed(
        cls,
        *,
        settings: AppSettings | None = None,
        pack_path: Path | None = None,
        backups_root: Path | None = None,
        today: date | None = None,
    ) -> AppOptions:
        """Default settings never saved, no keyring, no browser, backups in a temporary
        folder (unless given), the list loaded in the foreground, no other start answered."""
        return cls(
            settings=settings if settings is not None else AppSettings(),
            save=_no_save,
            pack_path=pack_path,
            backups_root=backups_root or Path(mkdtemp(prefix="pipit-backups-")),
            load_in_background=False,
            today=today,
            open_url=_no_browser,
            read_key=_no_key,
            write_key=_keep_no_key,
            running_dir=None,
        )


@dataclass
class Backends:
    """The objects QML sees, each under its field's name (``app``, ``entry``, …)."""

    shell: Shell
    app: AppController
    entry: EntryBackend
    locations: LocationsBackend
    species: SpeciesBackend
    trips: TripsBackend
    homes: HomeAreasBackend
    checklist: ChecklistBackend
    reports: ReportsBackend
    special: SpecialBackend
    home: HomeBackend
    imports: ImportsBackend
    settings: SettingsBackend
    upgrade: UpgradeBackend
    taxonomies: TaxonomiesBackend
    cut: SightingCut
    requests: ShowRequests

    def named(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def build(options: AppOptions) -> Backends:
    """The controller (no list open yet), the shell and every screen's backend."""
    settings = SettingsStore(options.settings, options.save)  # the one copy, for all of them
    app = AppController(
        settings,
        pack_path=options.pack_path,
        backups_root=options.backups_root,
        load_in_background=options.load_in_background,
    )
    draft = QueryDraft()  # the query being edited: Reports builds it, Special counts it
    inferred = InferredTrips(app)  # Trips, Locations and the timeline show them
    reports = ReportsBackend(app, inferred, draft, open_url=options.open_url)
    shell = Shell(settings, open_url=options.open_url)
    locations = LocationsBackend(app, inferred)
    species = SpeciesBackend(app)
    trips = TripsBackend(app, inferred)
    return Backends(
        shell=shell,
        app=app,
        entry=EntryBackend(app, options.today),
        locations=locations,
        species=species,
        trips=trips,
        homes=HomeAreasBackend(app, options.today),
        checklist=ChecklistBackend(app),
        reports=reports,
        special=SpecialBackend(app, reports, draft),
        home=HomeBackend(app),
        imports=ImportsBackend(app),
        settings=SettingsBackend(app, read_key=options.read_key, write_key=options.write_key),
        upgrade=UpgradeBackend(app),
        taxonomies=TaxonomiesBackend(app),
        cut=app.cut,
        requests=ShowRequests(
            app, shell, species, locations, trips, running_dir=options.running_dir
        ),
    )


@dataclass
class Ui(Backends):
    """The loaded main window over its backends. ``errors`` collects QML warnings."""

    engine: QQmlApplicationEngine | None = None
    window: Any = None
    icons: IconProvider | None = None
    errors: list[str] = field(default_factory=list)

    def close(self) -> None:
        """Close the window and the list, and let go of the engine."""
        self.requests.close()
        self.window.close()
        self.app.close_list()
        self.engine = None  # the last reference: deletes it


class LoadError(RuntimeError):
    """Main.qml didn't load; the message holds QML's errors."""


def load(
    backends: Backends,
    *,
    version: str,
    maximized: bool,
    size: tuple[int, int] | None = None,
    on_warning: Callable[[str], None] | None = None,
) -> Ui:
    """Main.qml over ``backends``, with the bundled mono font and the settings' UI scale.
    QML warnings go to ``on_warning`` as they come, and are all kept in ``Ui.errors``.
    From then on it answers other starts of the app (``ShowRequests.listen``)."""
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML_DIR))
    icons = IconProvider()
    engine.addImageProvider("icon", icons)
    context = engine.rootContext()
    context.setContextProperty("pipitMonoFamily", load_fonts()[1])
    context.setContextProperty("pipitUiScale", backends.app.settings.ui_scale)
    for name, backend in backends.named().items():
        context.setContextProperty(name, backend)
    engine.setInitialProperties({"appVersion": version, "maximized": maximized})
    errors: list[str] = []

    def warned(warnings: list[Any]) -> None:
        for warning in warnings:
            text = warning.toString()
            errors.append(text)
            if on_warning is not None:
                on_warning(text)

    engine.warnings.connect(warned)
    engine.load(QML_DIR / "Main.qml")
    if not engine.rootObjects():
        raise LoadError("\n".join(errors) or "failed to load the QML user interface")
    window = engine.rootObjects()[0]
    if size is not None:
        window.setProperty("width", size[0])
        window.setProperty("height", size[1])
    backends.requests.listen(window)
    return Ui(**backends.named(), engine=engine, window=window, icons=icons, errors=errors)
