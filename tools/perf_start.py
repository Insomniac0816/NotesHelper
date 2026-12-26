"""Time the start of the app and the Flashcards page (task 9.2).

Usage::

    uv run python tools/perf_start.py            # both
    uv run python tools/perf_start.py --start    # the start only
    uv run python tools/perf_start.py --cards    # the Flashcards page only

Everything runs off screen, on libraries in a temporary folder that is deleted at the end.
Record the numbers in ``docs/performance.md``.

- **Start**: libraries of 40 notes of 601 rows, with 5 and with 25 versions of each note, and
  a board with as many. Each start is a new process that runs ``app.run``. Timed from there:
  until the window shows, and until an unused picture planted before the start is gone. The
  median of 3 starts, after one that is not counted.
- **Flashcards page**: ``CardsPage.show_cards`` for a notebook of 1,000 cards in 20 notes, and
  one of 6,000 cards in 70 notes. The median of 3.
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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from notes_helper import app as notes_app
from notes_helper.core.board import Board, Card
from notes_helper.core.flashcards import CardRow, Memory, Phase
from notes_helper.core.model import NodeType, Note
from notes_helper.db import Repository, connect
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.workshop.cards_page import CardsPage

RUNS = 3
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Time the start and the Flashcards page.")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--cards", action="store_true")
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one is not None:
        start_once(args.one)
        return
    if args.start or not args.cards:
        time_starts()
    if args.cards or not args.start:
        time_cards()


if __name__ == "__main__":
    main()
