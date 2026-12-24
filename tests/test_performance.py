"""A 200-page lecture imports in under a minute and reads smoothly (task 5.5).

The bounds are far above what the numbers in ``docs/performance.md`` show, so a slow or
busy machine still passes: these catch a change that makes big notes slow again, such
as writing pictures on the import's own thread or laying out every row at each scroll.
``tools/perf_import.py`` gives the real numbers.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.importer.pipeline import ImportOutcome, import_file, library_path
from notes_helper.ui.reader.note_view import NoteView
from pdf_builder import build_pdf, lecture_pages

PAGES = 200
IMPORT_LIMIT_S = 60.0  # "Done when": import under a minute
OPEN_LIMIT_S = 10.0
SCROLL_STEP_LIMIT_MS = 100.0  # smooth is about 16; this only catches a real slowdown


@pytest.fixture(scope="module")
def big(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[Repository, Path, ImportOutcome, float]]:
    folder = tmp_path_factory.mktemp("big")
    pdf = build_pdf(folder / "lecture.pdf", lecture_pages(PAGES))
    library = folder / "library"
    library.mkdir()
    conn = connect(library / "library.sqlite3")
    repo = Repository(conn)
    start = time.perf_counter()
    outcome = import_file(pdf, repo, "Big", library)
    seconds = time.perf_counter() - start
    yield repo, library, outcome, seconds
    conn.close()


def test_a_200_page_pdf_imports_in_under_a_minute(
    big: tuple[Repository, Path, ImportOutcome, float],
) -> None:
    repo, library, outcome, seconds = big
    assert outcome.pages == PAGES
    assert seconds < IMPORT_LIMIT_S, f"import took {seconds:.1f} s"
    nodes = [n for top in repo.load_tree(outcome.note.id) for n in top.walk()]
    pictures = [n for n in nodes if n.node.type is NodeType.IMAGE]
    assert len(pictures) == PAGES // 2  # one per second slide; the logo is left out
    for picture in pictures:
        assert picture.node.image_path is not None
        assert library_path(library, picture.node.image_path).stat().st_size > 0
    lines = [n for n in nodes if "about topic" in n.node.content]
    assert len(lines) == 6 * PAGES  # no body text lost on the way


def test_the_200_page_note_opens_and_scrolls_smoothly(
    qtbot: QtBot, big: tuple[Repository, Path, ImportOutcome, float]
) -> None:
    repo, library, outcome, _ = big
    forest = repo.load_tree(outcome.note.id)
    view = NoteView()
    qtbot.addWidget(view)
    view.resize(1000, 800)
    start = time.perf_counter()
    view.set_note(
        forest,
        set(),
        text_size=16,
        show_pages=False,
        image_path=lambda stored: library_path(library, stored),
    )
    view.show()
    QApplication.processEvents()
    opened = time.perf_counter() - start
    assert opened < OPEN_LIMIT_S, f"opening took {opened:.1f} s"

    bar = view.verticalScrollBar()
    assert bar.maximum() > 50 * view.viewport().height()  # a long page to scroll through
    steps = range(0, bar.maximum(), bar.maximum() // 100)
    start = time.perf_counter()
    for y in steps:
        bar.setValue(y)
        view.viewport().repaint()
    per_step = (time.perf_counter() - start) / len(steps) * 1000
    assert per_step < SCROLL_STEP_LIMIT_MS, f"{per_step:.0f} ms a scroll step"
