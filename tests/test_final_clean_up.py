"""The final clean-up of version 1.4 (task 9.17), what needs no window: work that was made
faster gives the same answer as before, and errors that were hidden are written down."""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from notes_helper.core import toolbar
from notes_helper.core.flashcards import CardRow, Grade, Session
from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.pill import item_shows_as_pill, shows_as_pill
from notes_helper.core.search import fold
from notes_helper.core.tree import Tree, TreeError, move_many
from notes_helper.db import Repository, connect
from notes_helper.error_log import ErrorLog, note_once, use_log
from notes_helper.ui.help.tips import left_out_notice
from notes_helper.ui.page_view import PageImages
from notes_helper.ui.workshop.review_page import left_text


def _node(
    node_id: int,
    parent: int | None,
    place: int,
    kind: NodeType,
    text: str,
    pill: bool | None = None,
) -> Node:
    return Node(node_id, 1, parent, place, kind, text, Style(pill=pill), None, None)


def _random_tree(rng: random.Random, size: int) -> Tree:
    nodes: list[Node] = []
    count: dict[int | None, int] = {}
    for i in range(1, size + 1):
        parent = rng.choice([None, *(n.id for n in nodes)])
        kind = rng.choice([NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK, NodeType.LINE])
        place = count.get(parent, 0)
        nodes.append(_node(i, parent, place, kind, f"row {i}"))
        count[parent] = place + 1
    return Tree(nodes)


def test_a_drop_is_refused_where_it_would_change_nothing() -> None:
    """``drop_spot`` no longer tries the move: it must still say what trying it says."""
    rng = random.Random(917)
    refused = allowed = 0
    for _ in range(1200):
        tree = _random_tree(rng, rng.randint(2, 14))
        ids = rng.sample(range(1, len(tree) + 1), rng.randint(1, min(3, len(tree))))
        target, place = rng.randint(1, len(tree)), rng.choice(list(toolbar.DropPlace))
        tops = toolbar.outermost(tree, ids)
        if any(target == n.id for i in tops for n in tree.subtree(i)):
            assert toolbar.drop_spot(tree, ids, target, place) is None
            continue
        inside = place is toolbar.DropPlace.INSIDE
        parent = target if inside else tree[target].parent_id
        rest = [n.id for n in tree.children(parent) if n.id not in tops]
        index = len(rest) if inside else rest.index(target) + (place is toolbar.DropPlace.AFTER)
        try:
            changes = move_many(tree, tops, parent, index) != tree
        except TreeError:
            continue
        spot = toolbar.drop_spot(tree, ids, target, place)
        assert spot == ((parent, index) if changes else None)
        allowed, refused = allowed + changes, refused + (not changes)
    assert allowed > 50 and refused > 10  # both answers were tried


@pytest.mark.parametrize(
    "text", ["", "Plain TEXT 123", "Café CRÈME", "\uff21\uff22", "記憶體 Cache"]
)
def test_folding_plain_text_the_quick_way_is_the_same(text: str) -> None:
    whole = fold(text + "é")  # the other way: not plain
    assert whole[: len(fold(text))] == fold(text)


def test_a_line_is_a_pill_by_the_same_rule_on_the_page_and_in_a_pdf() -> None:
    chapter = _node(1, None, 0, NodeType.CHAPTER, "Chapter 1")
    texts = [("Cache", None), ("Not one", False), ("A long line of text. " * 5, None), ("x", True)]
    lines = [
        _node(i, 1, i - 2, NodeType.LINE, text, pill)
        for i, (text, pill) in enumerate(texts, start=2)
    ]
    items = [TreeNode(n) for n in lines]
    top = TreeNode(chapter, items)
    for index, item in enumerate(items):
        assert item_shows_as_pill(item, top) == shows_as_pill(item.node, chapter, lines[:index])
        assert item_shows_as_pill(item, None) == shows_as_pill(item.node, None, [])
    assert item_shows_as_pill(items[3], top) and not item_shows_as_pill(items[1], top)


# Versions


def test_versions_keep_their_titles_and_are_pruned_the_same(tmp_path: Path) -> None:
    """Saving reads the versions' dates alone: the list still has titles, and pruning takes
    the same ones."""
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Maths").id, "Integrals")
    row = repo.add_node(note.id, NodeType.LINE, "first")
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for day in range(12):
        tree = Tree.from_forest(repo.load_tree(note.id))
        changed = Tree([replace(tree[row.id], content=f"day {day}")])
        repo.save_tree(note.id, changed, now=start + timedelta(days=day), keep_original=True)
    versions = repo.list_versions(note.id)
    assert len(versions) >= 2 and {v.title for v in versions} == {"Integrals"}
    dates = repo._version_dates(note.id)
    assert [(v.id, v.created_at, v.name) for v in dates] == [
        (v.id, v.created_at, v.name) for v in versions
    ]
    restored, _ids = repo.restore_version(versions[-1].id)
    assert restored.title == "Integrals"
    assert repo.load_tree(note.id)[0].node.content == "day 0"


# Errors the app deals with itself


@pytest.fixture
def log(tmp_path: Path) -> Iterator[ErrorLog]:
    made = ErrorLog(tmp_path / "errors.log", "test")
    use_log(made)
    yield made
    use_log(None)


def test_an_error_dealt_with_is_written_down_once(log: ErrorLog) -> None:
    for what in ("a", "a", "b"):
        note_once(what, ValueError(f"about {what}"))
    text = log.path.read_text(encoding="utf-8")
    assert text.count("ValueError: about a") == 1 and text.count("ValueError: about b") == 1


def test_a_pdf_that_cannot_be_drawn_is_in_the_log_once(log: ErrorLog, tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a PDF")
    for _ in range(3):
        pages = PageImages(bad)
        assert pages.image(1, 200) is None
        pages.close()
    assert log.path.read_text(encoding="utf-8").count("Traceback") == 1


def test_with_no_app_running_nothing_is_written() -> None:
    use_log(None)
    note_once("a", ValueError("x"))  # no error either


# Words


def test_what_was_left_out_comes_first() -> None:
    text = left_out_notice(1714)
    assert text.startswith("Page numbers, headers, decorations and the like were left out (1,714")
    assert "(1 item)" in left_out_notice(1) and "Something missing?" in text
    assert "Open original" in left_out_notice(3, crop=False)


def test_each_answer_moves_a_review_on() -> None:
    """Six new cards, each answered twice: the number left stayed at six before."""

    session = Session([CardRow(i, 1, 1) for i in range(1, 4)])
    now = datetime(2026, 12, 30, 12, tzinfo=UTC)
    seen = [session.progress]
    texts = []
    for _ in range(20):
        if not session.left:
            break
        texts.append(left_text(session.left, session.to_repeat))
        session.grade(Grade.GOOD, now)
        seen.append(session.progress)
    assert seen == sorted(set(seen)) and seen[0] == 0.0 and seen[-1] == 1.0
    assert texts[:4] == [
        "3 cards left",
        "2 cards left  ·  1 to repeat",
        "1 card left  ·  2 to repeat",
        "3 to repeat",
    ]
    session.undo()
    assert session.progress == seen[-2]


def test_an_old_version_is_restored_after_a_change_with_no_version(tmp_path: Path) -> None:
    """A highlight made while reading has no version, so a restore adds one first. That pruned
    the old version about to be restored, and the restore failed."""
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Maths").id, "Integrals")
    row = repo.add_node(note.id, NodeType.LINE, "first")
    now = datetime(2026, 12, 30, tzinfo=UTC)

    def save(text: str, when: datetime, *, version: bool = True) -> None:
        tree = Tree.from_forest(repo.load_tree(note.id))
        changed = Tree([replace(tree[row.id], content=text)])
        repo.save_tree(note.id, changed, now=when, keep_original=True, version=version)

    for hour in range(4):  # on one day, long ago: pruning keeps only the last of them
        save(f"hour {hour}", now - timedelta(days=60, hours=-hour))
    save("highlighted", now, version=False)
    oldest = next(v for v in reversed(repo.list_versions(note.id)) if not v.name)
    repo.restore_version(oldest.id, now=now)
    assert repo.load_tree(note.id)[0].node.content == "hour 0"
