"""Opening, importing and exporting lists.

Import is all-or-nothing and self-checking: the ``.bsxm`` is read and upgraded, every taxon
is checked against the data pack, the list is written in one transaction, and then the
stored list is exported and compared byte for byte with the in-memory export. Any
difference deletes the new list and raises, so an import can never quietly lose data.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Container
from dataclasses import dataclass, field
from pathlib import Path

from pipit.bsxm.reader import BsxmError, read_bsxm
from pipit.bsxm.upgrades import STORED_LIST_UPGRADERS, apply_upgrades, check_upgradable
from pipit.bsxm.writer import write_bsxm
from pipit.domain.locations import PredefinedLocations
from pipit.domain.report import ReportSet
from pipit.storage import backup, integrity
from pipit.storage.database import ListDatabase
from pipit.storage.errors import EditRefusedError
from pipit.storage.location_ops import reassign_new_built_in_locations
from pipit.storage.pack_upgrade import (
    PackUpgrade,
    PackUpgradeError,
    needs_upgrade,
    upgrade_stored_list,
)
from pipit.storage.place_upgrades import run_place_upgrades, unavailable_upgrades
from pipit.storage.repository import load_report, save_report
from pipit.upgrade.taxonomy import TaxonomyUpgrader, UpgradeError, UpgradeTracker
from pipit_taxonomy.taxa.sighting_taxon import SightingTaxon, SightingTaxonType

LIST_SUFFIX = ".pipit"


class ImportFailedError(RuntimeError):
    pass


@dataclass
class ImportResult:
    list_path: Path
    sightings: int
    locations: int
    visits: int
    upgrades_applied: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: The taxonomy upgrade, when the file was in an older taxonomy (its notes: taxa to
    #: check, sightings that became a sp.).
    taxonomy_upgrade: UpgradeTracker | None = None


@dataclass
class OpenedList:
    database: ListDatabase
    problems: list[str]
    #: Set when the list was upgraded as it opened: to a newer taxonomy, newer places or both.
    pack_upgrade: PackUpgrade | None = None

    @property
    def read_only(self) -> bool:
        return self.database.read_only


def unknown_taxa(report: ReportSet, base_taxon_ids: Container[str]) -> list[str]:
    """Taxon IDs the list uses that neither the data pack nor its own taxonomies know."""
    extended = {taxonomy.id: taxonomy for taxonomy in report.extended_taxonomies}
    unknown: dict[str, None] = {}

    def check(taxon: SightingTaxon, taxonomy_id: str | None) -> None:
        ids = taxon.ids
        if taxonomy_id is None:
            missing = [taxon_id for taxon_id in ids if taxon_id not in base_taxon_ids]
        else:
            missing = [t for t in ids if extended[taxonomy_id].get(t) is None]
        for taxon_id in missing:
            unknown[taxon_id if taxonomy_id is None else f"{taxonomy_id}:{taxon_id}"] = None

    for sighting in report.sightings:
        check(sighting.taxon, sighting.taxonomy_id)
    for checklist in report.checklists:
        for entry in checklist.entries:
            if entry.taxon.type is not SightingTaxonType.SINGLE_WITH_SECONDARY_SUBSPECIES:
                check(entry.taxon, None)
    return list(unknown)


def import_bsxm(
    source: Path,
    target: Path,
    base_taxonomy_id: str,
    base_taxon_ids: Container[str],
    predefined: PredefinedLocations | None = None,
    *,
    upgrader: TaxonomyUpgrader | None = None,
) -> ImportResult:
    """Create the list ``target`` from the Scythebill file ``source``.

    With ``upgrader``, a file in an older eBird/Clements taxonomy is upgraded to the data
    pack's (``pipit.upgrade.taxonomy``) rather than refused.

    With ``predefined``, Scythebill's on-load ``ReassignNewBuiltInLocations`` runs too
    (after the stored list has been checked against the file), so the list matches what
    Scythebill shows after opening the same file."""
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    try:
        result = read_bsxm(source, base_taxonomy_id, base_taxon_ids)
    except BsxmError as error:
        raise ImportFailedError(f"{source.name}: {error}") from error
    report = result.report
    check_upgradable(report, base_taxonomy_id,
                     upgrader.upgradable_from() if upgrader is not None else ())  # fmt: skip
    tracker = None
    if report.taxonomy_id != base_taxonomy_id:
        assert upgrader is not None
        try:
            tracker = upgrader.upgrade(report)
        except UpgradeError as error:
            raise ImportFailedError(f"{source.name}: {error}") from error
    applied = apply_upgrades(report, unavailable_upgrades(predefined))
    unknown = unknown_taxa(report, base_taxon_ids)
    if unknown:
        raise ImportFailedError(
            f"{source.name} uses {len(unknown)} taxa this data pack doesn't have, "
            f"e.g. {', '.join(unknown[:5])}"
        )
    expected = write_bsxm(report)
    database = ListDatabase.create(target)
    try:
        with database.bulk(f"Import {source.name}") as connection:
            save_report(connection, report)
            stored = write_bsxm(load_report(connection))
            if stored != expected:
                raise ImportFailedError(
                    "the stored list does not export identically; import cancelled"
                )
            if predefined is None:
                needed = [name for name in applied if name in STORED_LIST_UPGRADERS]
                if needed:
                    raise ImportFailedError(f"{source.name} needs {', '.join(needed)}, which "
                                            "needs the predefined locations")  # fmt: skip
            else:
                try:
                    run_place_upgrades(connection, applied, predefined)
                except EditRefusedError as error:
                    raise ImportFailedError(f"{source.name}: {error}") from error
                reassigned = reassign_new_built_in_locations(connection, predefined)
                if reassigned:
                    result.warnings.append(
                        "locations replaced by new built-in ones: " + ", ".join(reassigned)
                    )
        problems = integrity.check(database.connection, base_taxon_ids)
        if problems:
            raise ImportFailedError("the stored list failed its checks: " + "; ".join(problems))
    except BaseException:
        database.close()
        for suffix in ("", "-wal", "-shm"):
            Path(str(target) + suffix).unlink(missing_ok=True)
        raise
    database.close()
    return ImportResult(
        target,
        sightings=len(report.sightings),
        locations=len(report.iter_locations()),
        visits=len(report.visits),
        upgrades_applied=applied,
        warnings=result.warnings,
        taxonomy_upgrade=tracker,
    )


def export_bsxm(database: ListDatabase, target: Path) -> int:
    """Write the list as a Scythebill file (atomically). Returns the number of bytes."""
    data = write_bsxm(load_report(database.connection))
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".partial") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    temporary.chmod(_file_mode(target))
    temporary.replace(target)
    return len(data)


def _file_mode(target: Path) -> int:
    """Keep an existing file's permissions; otherwise the usual 0o666 less the umask."""
    if target.exists():
        return target.stat().st_mode & 0o777
    mask = os.umask(0)
    os.umask(mask)
    return 0o666 & ~mask


def open_list(
    path: Path,
    base_taxon_ids: Container[str] | None = None,
    backups_root: Path | None = None,
    *,
    upgrader: TaxonomyUpgrader | None = None,
    predefined: PredefinedLocations | None = None,
) -> OpenedList:
    """Open a list. If any check fails it is reopened read-only ("repair mode") and the
    problems are returned; otherwise today's backup is made (when ``backups_root`` is set).

    With ``upgrader`` (and ``predefined`` and ``backups_root``), a list in an older taxonomy
    than the data pack's, or without its latest upgrades of places, is upgraded first, after a
    snapshot (``pipit.storage.pack_upgrade``); one that can't be upgraded opens read-only."""
    try:
        database = ListDatabase.open(path)
    except Exception as error:  # a damaged file may fail even to open
        with contextlib.suppress(Exception):
            return OpenedList(ListDatabase.open(path, read_only=True), [str(error)])
        raise
    upgraded = None
    if upgrader is not None and needs_upgrade(
        database.connection, upgrader.pack.base_taxonomy_id, predefined
    ):
        problem = None
        if predefined is None or backups_root is None:
            problem = "the list needs an upgrade, and upgrading it needs a backup folder"
        else:
            try:
                upgraded = upgrade_stored_list(database, upgrader, predefined, backups_root)
            except PackUpgradeError as error:
                problem = str(error)
        if problem is not None:
            database.close()
            return OpenedList(ListDatabase.open(path, read_only=True), [problem])
    problems = integrity.check(database.connection, base_taxon_ids)
    if problems:
        database.close()
        return OpenedList(ListDatabase.open(path, read_only=True), problems, upgraded)
    if backups_root is not None:
        backup.daily_backup(database.connection, path, backups_root)
    return OpenedList(database, [], upgraded)
