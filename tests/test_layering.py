"""core/, importer/ and db/ must stay free of Qt and of the UI (see CLAUDE.md layout)."""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "notes_helper"

QT_PACKAGES = {"PySide6", "PyQt6", "shiboken6"}

LAYERS = ["core", "importer", "db"]


def _imported_modules(source: str) -> list[str]:
    """Every module ``source`` imports, anywhere in the file.

    ``from a import b`` gives both ``a`` and ``a.b``, since ``b`` may be a module
    (``from notes_helper import ui``). A relative import keeps its leading dots, so
    ``from ..ui import x`` gives ``..ui`` and ``from .. import ui`` gives ``..ui``.
    """
    modules = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            if node.module:
                modules.append(base)
            sep = "." if node.module else ""
            modules += [base + sep + alias.name for alias in node.names]
    return modules


def _qt_imports(path: Path) -> list[str]:
    """The Qt modules ``path`` imports, as ``file: module``."""
    names = _imported_modules(path.read_text(encoding="utf-8"))
    return [f"{path.name}: {n}" for n in names if n.split(".")[0] in QT_PACKAGES]


def _is_ui_module(name: str, layer_depth: int) -> bool:
    """Whether ``name`` is ``notes_helper.ui`` or below it.

    ``layer_depth`` is how many packages deep the importing file sits under
    ``notes_helper`` (1 for ``db/x.py``), so its relative imports can be resolved.
    """
    if name.startswith("."):
        level = len(name) - len(name.lstrip("."))
        if level != layer_depth + 1:
            return False  # stays inside the layer, or climbs above notes_helper
        name = "notes_helper." + name[level:]
    return name == "notes_helper.ui" or name.startswith("notes_helper.ui.")


def _ui_imports(source: str, name: str, layer_depth: int) -> list[str]:
    """The UI modules ``source`` imports, as ``name: module``."""
    return [f"{name}: {m}" for m in _imported_modules(source) if _is_ui_module(m, layer_depth)]


@pytest.mark.parametrize("subpackage", LAYERS)
def test_no_qt_imports(subpackage: str) -> None:
    offenders = []
    for path in (PACKAGE / subpackage).rglob("*.py"):
        offenders += _qt_imports(path)
    assert offenders == []


@pytest.mark.parametrize("subpackage", LAYERS)
def test_no_ui_imports(subpackage: str) -> None:
    """Task 8.17: none of the three layers imports notes_helper.ui."""
    offenders = []
    for path in (PACKAGE / subpackage).rglob("*.py"):
        depth = len(path.relative_to(PACKAGE).parts) - 1
        offenders += _ui_imports(path.read_text(encoding="utf-8"), path.name, depth)
    assert offenders == []


@pytest.mark.parametrize(
    "source",
    [
        "import notes_helper.ui",
        "import notes_helper.ui.library.grid as grid",
        "from notes_helper.ui import theme",
        "from notes_helper import ui",
        "from ..ui import theme",
        "from .. import ui",
        "from ..ui.editor import view",
        "def later():\n    from notes_helper.ui.reader import pane\n",
    ],
)
def test_ui_check_catches(source: str) -> None:
    assert _ui_imports(source, "x.py", layer_depth=1) != []


@pytest.mark.parametrize(
    "source",
    [
        "from notes_helper.core import tree",
        "from ..core import tree",
        "from . import ui",  # db/ui.py would be a db module, not the UI
        "import notes_helper.uitools",
    ],
)
def test_ui_check_passes(source: str) -> None:
    assert _ui_imports(source, "x.py", layer_depth=1) == []


def test_ui_check_resolves_nested_files() -> None:
    """In core/sub/x.py, ``..ui`` is core/ui and ``...ui`` is the UI."""
    assert _ui_imports("from ..ui import a", "x.py", layer_depth=2) == []
    assert _ui_imports("from ...ui import a", "x.py", layer_depth=2) != []


@pytest.mark.parametrize("module", ["settings_defs", "theme_tokens", "theme_styles"])
def test_settings_and_tokens_are_free_of_qt(module: str) -> None:
    """Task 7.4: the settings definitions and theme tokens stay in core/, without Qt."""
    path = PACKAGE / "core" / f"{module}.py"
    assert path.exists()
    assert _qt_imports(path) == []
