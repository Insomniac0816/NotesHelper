"""Time the start of the app, the Flashcards page (task 9.2) and the Card box (task 9.12).

Usage::

    uv run python tools/perf_start.py            # all
    uv run python tools/perf_start.py --start    # the start only
    uv run python tools/perf_start.py --cards    # the Flashcards page only
    uv run python tools/perf_start.py --box      # the Card box only

Everything runs off screen, on libraries in a temporary folder that is deleted at the end.
Record the numbers in ``docs/performance.md``.

- **Start**: libraries of 40 notes of 601 rows, with 5 and with 25 versions of each note, and
  a board with as many. Each start is a new process that runs ``app.run``. Timed from there:
  until the window shows, and until an unused picture planted before the start is gone. The
  median of 3 starts, after one that is not counted.
- **Flashcards page**: ``CardsPage.show_cards`` for a notebook of 1,000 cards in 20 notes, and
  one of 6,000 cards in 70 notes. The median of 3.
- **Card box**: a library of 6,000 cards in 70 notes and 10 notebooks, from a click on its
  button until it is painted, then what is done there. The median of 3.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

from notes_helper import app as notes_app
from notes_helper.core.board import Board, Card
from notes_helper.core.card_box import Sort
from notes_helper.core.flashcards import CardRow, Grade, Memory, Phase
from notes_helper.core.model import NodeType, Note, Style
from notes_helper.db import Repository, connect
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.workshop.cards_page import CardsPage
from notes_helper.ui.workshop.screen import WorkshopScreen

RUNS = 3
INI = QSettings.Format.IniFormat
NOTES = 40
BLOCKS = 100  # of five lines: 601 rows a note
PICTURES = 10  # of each note
LEFTOVER = "notes/1/images/unused.png"
GIVE_UP = 60.0  # s


def build_library(folder: Path, versions: int) -> float:
    """Fill ``folder`` with a library. Returns the size of its history in MB."""
    conn = connect(folder / "library.db")
    repo = Repository(conn)
    book = repo.create_notebook("Computer systems").id
    with repo.transaction():
        for number in range(NOTES):
            note = repo.create_note(book, f"Lecture {number + 1}")
            images = folder / "notes" / str(note.id) / "images"
            images.mkdir(parents=True)
            top = repo.add_node(note.id, NodeType.CHAPTER, note.title, source_page=1)
            for n in range(BLOCKS):
                block = repo.add_node(
                    note.id, NodeType.BLOCK, f"Block {n}", parent_id=top.id, source_page=n + 1
                )
                for k in range(5):
                    text = f"Line {k} of block {n}: some words to read about memory and caches"
                    path = None
                    if k == 0 and n < PICTURES:
                        path = f"notes/{note.id}/images/p{n}.png"
                        (folder / path).write_bytes(b"a picture")
                    repo.add_node(
                        note.id,
                        NodeType.IMAGE if path else NodeType.LINE,
                        text,
                        parent_id=block.id,
                        source_page=n + 1,
                        image_path=path,
                    )
            _add_versions(repo, note.id, versions)
        rows = [item.node.id for item in repo.load_tree(1)[0].children[:30]]
        board = repo.create_board(book, "Map").note_id
        cards = tuple(Card(-n - 1, n * 260.0, 0, source=row) for n, row in enumerate(rows))
        repo.save_board(board, Board("Map", cards))
        _add_versions(repo, board, versions - 1)
    (size,) = conn.execute("SELECT SUM(LENGTH(data)) FROM note_versions").fetchone()
    conn.close()
    return float(size) / 1e6


def _add_versions(repo: Repository, note_id: int, count: int) -> None:
    if count:
        repo.add_version(note_id)
    for _ in range(count - 1):  # all of now, so none is pruned
        repo._conn.execute(
            "INSERT INTO note_versions(note_id, created_at, data) SELECT note_id, created_at, data"
            " FROM note_versions WHERE note_id = ? ORDER BY id DESC LIMIT 1",
            (note_id,),
        )


def start_once(folder: Path) -> None:
    """One start of the app on the library in ``folder``: prints its times as JSON."""
    times: dict[str, float] = {}
    leftover = folder / LEFTOVER
    notes_app.library_dir = lambda: folder
    shown = MainWindow.showEvent

    def show_event(window: MainWindow, event: object) -> None:
        shown(window, event)  # type: ignore[arg-type]
        times.setdefault("shown", time.perf_counter() - begin)
        QTimer.singleShot(0, poll)

    def poll() -> None:
        times.setdefault("events", time.perf_counter() - begin)
        if not leftover.exists() or time.perf_counter() - begin > GIVE_UP:
            times["clean"] = time.perf_counter() - begin
            QApplication.closeAllWindows()
            QApplication.quit()
        else:
            QTimer.singleShot(5, poll)

    MainWindow.showEvent = show_event  # type: ignore[assignment, method-assign]
    begin = time.perf_counter()
    notes_app.run(["perf_start"])
    print(json.dumps(times))


def time_starts() -> None:
    for versions in (5, 25):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            folder = Path(temp)
            size = build_library(folder, versions)
            found: list[dict[str, float]] = []
            for _ in range(RUNS + 1):
                (folder / LEFTOVER).write_bytes(b"not used")
                done = subprocess.run(
                    [sys.executable, __file__, "--one", str(folder)],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                found.append(json.loads(done.stdout.splitlines()[-1]))
            shown, clean = (
                statistics.median(times[key] for times in found[1:]) for key in ("shown", "clean")
            )
            print(
                f"{versions} versions a note ({size:.0f} MB): window shows after"
                f" {shown * 1000:.0f} ms, unused files gone after {clean * 1000:.0f} ms"
            )


def make_cards(count: int, notes: int) -> list[CardRow]:
    """``count`` cards spread over ``notes`` notes: a third new, the others due from ten days
    ago to thirty days from now."""
    rng, now = Random(1), datetime.now(UTC)
    cards = []
    for n in range(count):
        memory = None
        if n % 3:
            due = now + timedelta(days=rng.uniform(-10, 30))
            last = due - timedelta(days=40)
            memory = Memory(Phase.REVIEW, None, 10.0, 5.0, due, last, last)
        cards.append(CardRow(n + 1, n * notes // count + 1, 1, memory))
    return cards


def time_cards() -> None:
    app = QApplication.instance() or QApplication([])
    now = datetime.now(UTC)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        conn = connect(Path(temp) / "library.db")
        repo = Repository(conn)
        book = repo.create_notebook("Computer systems").id
        notes: list[Note] = [repo.create_note(book, f"Lecture {n + 1}") for n in range(70)]
        conn.close()
    for count, used in ((1000, 20), (6000, 70)):
        cards, page = make_cards(count, used), CardsPage()
        times = []
        for _ in range(RUNS):
            begin = time.perf_counter()
            page.show_cards(notes[:used], cards, now)
            times.append(time.perf_counter() - begin)
            app.processEvents()
        print(f"{count} cards in {used} notes: {statistics.median(times) * 1000:.0f} ms")


def time_box() -> None:
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        conn = connect(Path(temp) / "library.db")
        repo = Repository(conn)
        with repo.transaction():
            books = [repo.create_notebook(f"Notebook {n + 1}").id for n in range(10)]
            notes = [repo.create_note(books[n % 10], f"Lecture {n + 1}").id for n in range(70)]
            for card in make_cards(6000, 70):
                text = f"What does part {card.node_id} of the memory hierarchy do?"
                row = repo.add_node(
                    notes[card.note_id - 1], NodeType.BLOCK, text, style=Style(card=True)
                )
                repo.add_node(row.note_id, NodeType.LINE, "The answer", parent_id=row.id)
                if card.memory is not None:
                    repo.record_review(row.id, Grade.GOOD, card.memory)
        settings = QSettings(str(Path(temp) / "s.ini"), INI)
        prefs = AppSettings(settings)
        shop = WorkshopScreen(repo.notebook_summaries, prefs, repo, Path(temp), settings)
        shop.resize(1280, 800)
        shop.show()
        shop.open(None, back=False)
        app.processEvents()

        def timed(name: str, *steps: Callable[[], object]) -> None:
            """The median time of the steps, each followed by its paint."""
            times = []
            for step in steps:
                begin = time.perf_counter()
                step()
                app.processEvents()
                times.append(time.perf_counter() - begin)
            print(f"Card box, 6,000 cards, {name}: {statistics.median(times) * 1000:.0f} ms")

        def reopen() -> None:
            shop.box_button.click()

        times = []
        for _ in range(RUNS):
            begin = time.perf_counter()
            reopen()
            app.processEvents()
            times.append(time.perf_counter() - begin)
            shop.close_box()
            app.processEvents()
        print(f"Card box, 6,000 cards, opened: {statistics.median(times) * 1000:.0f} ms")
        reopen()
        page = shop.box_page
        assert page is not None
        timed("a letter searched", *(lambda t=t: page.search.setText(t) for t in ("1", "12", "2")))
        page.search.clear()
        timed("sorted", *(lambda s=s: page.sort_by(s) for s in Sort))
        timed("all selected", page.list.selectAll)
        timed(
            "a notebook picked",
            *(lambda n=n: page.book_filter.setCurrentIndex(n) for n in (1, 2, 0)),
        )
        timed("a bar picked", *(lambda n=n: page.graph.pick(n) for n in (1, 2, 3)))
        timed("a day of cards paused", page.pause_button.click)
        shop.close()
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Time the start and the flashcards.")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--cards", action="store_true")
    parser.add_argument("--box", action="store_true")
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one is not None:
        start_once(args.one)
        return
    every = not (args.start or args.cards or args.box)
    if args.start or every:
        time_starts()
    if args.cards or every:
        time_cards()
    if args.box or every:
        time_box()


if __name__ == "__main__":
    main()
