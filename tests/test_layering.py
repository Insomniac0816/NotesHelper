"""core/ and importer/ must stay free of Qt (see CLAUDE.md layout)."""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "notes_helper"


QT_PACKAGES = {"PySide6", "PyQt6", "shiboken6"}


def _qt_imports(path: Path) -> list[str]:
    """The Qt modules ``path`` imports, as ``file: module``."""
    offenders = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        offenders += [f"{path.name}: {n}" for n in names if n.split(".")[0] in QT_PACKAGES]
    return offenders


@pytest.mark.parametrize("subpackage", ["core", "importer"])
def test_no_qt_imports(subpackage: str) -> None:
    offenders = []
    for path in (PACKAGE / subpackage).rglob("*.py"):
        offenders += _qt_imports(path)
    assert offenders == []


@pytest.mark.parametrize("module", ["settings_defs", "theme_tokens", "theme_styles"])
def test_settings_and_tokens_are_free_of_qt(module: str) -> None:
    """Task 7.4: the settings definitions and theme tokens stay in core/, without Qt."""
    path = PACKAGE / "core" / f"{module}.py"
    assert path.exists()
    assert _qt_imports(path) == []
