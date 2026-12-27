"""Time opening, scrolling and editing imported notes, long and ordinary (task 9.10).

Usage::

    uv run python tools/perf_open.py                       # a generated note, no PDF needed
    uv run python tools/perf_open.py long.pdf short.pdf    # the notes of these PDFs

Each PDF is imported into a library in a temporary folder, which is deleted at the end, and
its note is used in a real ``MainWindow``. Set ``QT_QPA_PLATFORM=offscreen`` to run it with
no window. Record the numbers in ``docs/performance.md``.

- **Open**: from Home, until the page is shown. The median of 5 runs.
- **Scroll**: 60 steps of 120 px (a wheel notch) from the top, each painted.
- **Go to the end** and **to the middle**: the last row, then the middle one, brought into view.
- **Edit mode** on and off, and one Indent and its undo in the middle of the note.

"Rows made" is how many of the note's rows are widgets once it is open.
"""

from __future__ import annotations

import argparse
import shutil
import statistics
import tempfile
from itertools import pairwise
from pathlib import Path

from perf_edit import big_note, make_window, reader_of, settle, timed
from PySide6.QtWidgets import QApplication

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.search import reading_order
from notes_helper.db import Repository, connect
from notes_helper.importer.pipeline import import_file
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.node_row import NodeRow

RUNS = 5


def ms(seconds: float) -> str:
    return f"{seconds * 1000:,.0f} ms"


def indentable(forest: list[TreeNode]) -> list[int]:
    """The lines right under a sibling line, in reading order: they can be indented."""
    return [
        below.node.id
        for top in forest
        for item in top.walk()
        for above, below in pairwise(item.children)
        if above.node.type is NodeType.LINE and below.node.type is NodeType.LINE
    ]


def measure(window: MainWindow, notebook_id: int, note_id: int, name: str) -> None:
    took = []
    for _ in range(RUNS):
        window.show_notebooks()
        settle()
        took.append(timed(lambda: window.open_notebook(notebook_id, note_id)))
    reader = reader_of(window)
    view = reader.note_view
    ids = list(reading_order(view.forest))
    made = len(view.findChildren(NodeRow))
    print(f"{name}: {len(ids):,} rows, {made:,} made")
    print(f"  Open: {ms(statistics.median(took))} (slowest {ms(max(took))})")

    bar = view.verticalScrollBar()

    def scroll(value: int) -> None:
        bar.setValue(value)
        view.viewport().repaint()

    scroll(0)
    steps = [timed(lambda: scroll(bar.value() + 120)) for _ in range(60)]
    print(f"  Scroll step: {statistics.median(steps) * 1000:.1f} ms (slowest {ms(max(steps))})")
    middle = ids[len(ids) // 2]
    print(f"  Go to the end: {ms(timed(lambda: view.reveal(ids[-1])))}")
    print(f"  Go to the middle: {ms(timed(lambda: view.reveal(middle)))}")
    print(f"  Edit mode on: {ms(timed(reader.enter_edit_mode))}")
    editor = reader.editor
    assert editor is not None
    lines = indentable(view.forest)
    line = lines[len(lines) // 2]
    row = view.row(line)
    assert row is not None
    view.focus_row(row)
    settle()
    print(f"  Indent: {ms(timed(lambda: editor.indent([line])))}")
    print(f"  Undo: {ms(timed(editor.undo))}")
    print(f"  Edit mode off: {ms(timed(reader.save_edits))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", type=Path, nargs="*", help="PDFs to import (none: a made note)")
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    apply_theme(app)
    folder = Path(tempfile.mkdtemp(prefix="perf-open-"))
    try:
        repo = Repository(connect(folder / "library.db"))
        book = repo.create_notebook("Perf")
        notes: list[tuple[str, int]] = []
        if not args.pdf:
            notes.append(("Synthetic", big_note(repo, book.id, 1400)[0]))
        for number, pdf in enumerate(args.pdf, start=1):
            outcome = import_file(pdf, repo, "Perf", folder)
            notes.append((f"PDF {number}, {outcome.pages} pages", outcome.note.id))
        window = make_window(repo, folder)
        for name, note_id in notes:
            note = repo.get_note(note_id)
            assert note is not None
            measure(window, note.notebook_id, note_id, name)
        window.close()
        window.deleteLater()
        settle()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
