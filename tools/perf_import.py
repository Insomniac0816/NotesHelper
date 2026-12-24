"""Time each stage of importing a big PDF, and of reading the note it makes (task 5.5).

Usage::

    uv run python tools/perf_import.py               # 200 pages from fixtures/, else synthetic
    uv run python tools/perf_import.py --synthetic   # the synthetic 200-slide lecture
    uv run python tools/perf_import.py some.pdf      # any PDF

Without a file it builds a 200-page PDF: pages of the PDFs in ``fixtures/`` one after the
other (sorted by name, as many times as needed), or, when there are none, the synthetic
lecture of ``tests/pdf_builder.py``. Everything is written to a temporary folder, which is
deleted at the end. Record the numbers in ``docs/performance.md``.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))  # pdf_builder, for the synthetic lecture

import pypdfium2 as pdfium  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notes_helper.db import Repository, connect  # noqa: E402
from notes_helper.importer.pipeline import Stage, import_file, library_path  # noqa: E402
from notes_helper.ui.reader.note_view import NoteView  # noqa: E402

PAGES = 200


def fixtures_pdf(target: Path, pages: int = PAGES) -> Path | None:
    """``pages`` pages of the fixture PDFs, or None when there are none."""
    sources = sorted((ROOT / "fixtures").glob("*.pdf"))
    if not sources:
        return None
    out = pdfium.PdfDocument.new()
    while len(out) < pages:
        for source in sources:
            doc = pdfium.PdfDocument(source)
            take = min(len(doc), pages - len(out))
            out.import_pages(doc, list(range(take)))
            doc.close()
            if len(out) >= pages:
                break
    out.save(target)
    out.close()
    return target


def synthetic_pdf(target: Path, pages: int = PAGES) -> Path:
    from pdf_builder import build_pdf, lecture_pages

    built: Path = build_pdf(target, lecture_pages(pages))
    return built


def timed[T](label: str, rows: list[tuple[str, float]], run: Callable[[], T]) -> T:
    start = time.perf_counter()
    result = run()
    rows.append((label, time.perf_counter() - start))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", nargs="?", type=Path)
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    folder = Path(tempfile.mkdtemp(prefix="perf-"))
    try:
        pdf: Path | None = args.pdf
        if pdf is None and not args.synthetic:
            pdf = fixtures_pdf(folder / "big.pdf")
        if pdf is None:
            pdf = synthetic_pdf(folder / "big.pdf")
        rows: list[tuple[str, float]] = []
        stages: dict[Stage, float] = {}
        last: list[tuple[Stage, float]] = []

        def progress(stage: Stage, done: int, total: int) -> None:
            now = time.perf_counter()
            if last and last[0][0] != stage:
                stages[last[0][0]] = now - last[0][1]
                last.clear()
            if not last:
                last.append((stage, now))

        library = folder / "library"
        library.mkdir()
        repo = Repository(connect(library / "library.sqlite3"))
        outcome = timed(
            "import, total", rows, lambda: import_file(pdf, repo, "Big", library, progress=progress)
        )
        if last:
            stages[last[0][0]] = time.perf_counter() - last[0][1]
        rows[0:0] = [(f"import: {stage}", seconds) for stage, seconds in stages.items()]

        forest = timed("load the tree", rows, lambda: repo.load_tree(outcome.note.id))
        view = NoteView()
        view.resize(1000, 800)

        def open_note() -> None:
            view.set_note(
                forest,
                set(),
                text_size=16,
                show_pages=False,
                image_path=lambda stored: library_path(library, stored),
            )
            view.show()
            app.processEvents()

        timed("reader: open the note", rows, open_note)
        bar = view.verticalScrollBar()
        steps = range(0, bar.maximum(), 400)

        def scroll() -> None:
            for y in steps:
                bar.setValue(y)
                view.viewport().repaint()

        def enter_edit_mode() -> None:
            view.set_editing(True)
            app.processEvents()

        timed("reader: scroll top to bottom", rows, scroll)
        timed("edit mode: enter", rows, enter_edit_mode)
        timed("edit mode: redraw after an edit", rows, lambda: view.rebuild(view.forest))

        print(f"{outcome.pages} pages, {outcome.nodes} nodes, {outcome.removed} items left out")
        for label, seconds in rows:
            print(f"  {label:<34} {seconds:7.2f} s")
        print(f"  {'reader: one scroll step (400 px)':<34} {rows_ms(rows, steps):7.1f} ms")
        view.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def rows_ms(rows: list[tuple[str, float]], steps: range) -> float:
    seconds = dict(rows)["reader: scroll top to bottom"]
    return seconds / max(len(steps), 1) * 1000


if __name__ == "__main__":
    main()
