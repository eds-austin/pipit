"""Splits and lumps since a chosen taxonomy version (Scythebill's ``SplitsAndLumpsPanel``),
for the birds only. QML: ``special.splits``."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipit.query.engine import EngineContext
from pipit.query.session import QueryRun, Refused
from pipit.special.splits_lumps import (
    SECTIONS,
    SplitsAndLumps,
    SplitsUnavailableError,
    describe,
    splits_report,
    versions_for,
)
from pipit.special.splits_lumps import totals as splits_totals
from pipit.ui.backend.list_model import DictListModel
from pipit.ui.backend.special_reports.base import SpecialReport

log = logging.getLogger(__name__)


class SplitsReportBackend(SpecialReport):
    updated = Signal()

    key = "splits"
    label = "splits and lumps"

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._version = ""
        self._versions: list[list[str]] = []
        self._totals = ""
        self.rows_model = DictListModel(["heading", "text"])

    # ------------------------------------------------------------ a run

    def clear(self) -> None:
        self._totals = ""

    def check(self, context: EngineContext) -> str | None:
        if context.extended is not None:  # Scythebill offers them for its bird taxonomies only
            return ("Splits and lumps are for the birds: choose AviList or eBird/Clements on "
                    "Taxonomies (Ctrl+8).")  # fmt: skip
        return None

    def count(self, context: EngineContext) -> Any:
        pack = self._app.pack
        assert pack is not None  # there's a context
        offered = [list(version) for version in versions_for(context.taxonomy)]
        if [v[0] for v in offered] != [v[0] for v in self._versions]:
            self._versions = offered
            self._version = offered[0][0]
        rows_of_version = pack.split_report_rows(self._version)
        if not rows_of_version:
            log.info("splits and lumps unavailable: no table")
            return Refused("This data pack has no splits-and-lumps tables: rebuild it with "
                           "pipit-build-pack.")  # fmt: skip

        def compute(run: QueryRun) -> Any:
            try:
                return splits_report(run.context, run.query, rows_of_version)
            except SplitsUnavailableError as error:  # a ValueError: not a refusal
                log.info("splits and lumps unavailable: %s", error)
                return Refused("Splits and lumps aren't available for this taxonomy version.")

        return self.run_query(context, compute)

    def show(self, found: SplitsAndLumps | None) -> None:
        rows: list[dict[str, Any]] = []
        context = self.shown_context
        if found is not None and context is not None:
            self._totals = ("No splits or lumps found." if found.is_empty()
                            else splits_totals(found))  # fmt: skip
            for title, attribute in SECTIONS:
                results = getattr(found, attribute)
                if results:
                    rows.append({"heading": True, "text": title})
                    rows.extend({"heading": False, "text": describe(result, context.taxonomy)}
                                for result in results)  # fmt: skip
        self.rows_model.replace_all(rows)
        self.updated.emit()

    # ------------------------------------------------------------ for QML

    @Property("QVariantList", notify=updated)
    def versions(self) -> list[list[str]]:
        """(version, label) the display taxonomy offers."""
        return self._versions

    @Property(str, notify=updated)
    def version(self) -> str:
        return self._version

    @Slot(str)
    def setVersion(self, version: str) -> None:
        if version == self._version:
            return
        self._version = version
        self.updated.emit()
        self.invalidate()

    @Property(str, notify=updated)
    def totals(self) -> str:
        return self._totals

    @Property(QObject, constant=True)
    def rows(self) -> DictListModel:
        return self.rows_model
