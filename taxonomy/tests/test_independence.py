"""pipit-taxonomy stands alone: nothing in it imports Pipit, so another app can install it
without Pipit (and Pipit's internals can change without breaking that app), or Qt, so it
runs headless and under any UI."""

from __future__ import annotations

import ast
from pathlib import Path

import pipit_taxonomy

PACKAGE = Path(pipit_taxonomy.__file__).parent


def _imported(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
    return names


def _importing(*top_level: str) -> list[str]:
    sources = sorted(PACKAGE.rglob("*.py"))
    assert sources
    return sorted(
        f"{path.relative_to(PACKAGE)}: {name}"
        for path in sources
        for name in _imported(ast.parse(path.read_text(encoding="utf-8")))
        if name.split(".")[0] in top_level
    )


def test_nothing_imports_pipit() -> None:
    found = _importing("pipit")
    assert not found, "pipit-taxonomy must not import Pipit:\n  " + "\n  ".join(found)


def test_nothing_imports_qt() -> None:
    found = _importing("PySide6", "shiboken6")
    assert not found, "pipit-taxonomy must not import Qt:\n  " + "\n  ".join(found)
