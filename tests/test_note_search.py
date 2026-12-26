"""Search in every note (task 8.23), without Qt: the query in ``Repository.search_notes``
and what is marked in a found row (core/note_search.py)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from notes_helper.core.model import NodeType
from notes_helper.core.note_search import (
    FoundNotes,
    Marked,
    found_label,
    mark,
    searchable,
    very_short,
)
from notes_helper.core.search import find_in_text
from notes_helper.core.table import Table
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _note(repo: Repository, notebook: str, title: str, *lines: str) -> tuple[int, int, list[int]]:
    """A note with one block per line, in a new notebook: (notebook, note, node ids)."""
    book = repo.create_notebook(notebook)
    note = repo.create_note(book.id, title)
    return book.id, note.id, [repo.add_node(note.id, NodeType.BLOCK, t).id for t in lines]


# The query


def test_a_result_names_its_note_and_notebook(repo: Repository) -> None:
    book, note, [row, _] = _note(repo, "Physics", "Lecture 4", "Entropy never falls", "Heat")
    found = repo.search_notes("entropy")
    [hit] = found.notes
    assert (hit.note_id, hit.title, hit.notebook_id, hit.notebook) == (
        note, "Lecture 4", book, "Physics",
    )  # fmt: skip
    assert [(r.node_id, r.text) for r in hit.rows] == [(row, "Entropy never falls")]
    assert (found.shown, found.total, found.note_total) == (1, 1, 1)
    assert hit.more == 0 and hit.next_row is None


def test_it_finds_the_same_rows_as_search(repo: Repository) -> None:
    _note(repo, "A", "One", "second law of thermodynamics", "the law", "Second-hand lawn", "")
    _note(repo, "B", "Two", "law, then a second", "café")
    for query in ("law", "second law", "law sec", "cafe", '"quoted', "NOT", "  ", "*"):
        rows = {r.node_id for n in repo.search_notes(query).notes for r in n.rows}
        assert rows == {node.id for node in repo.search(query)}, query


def test_five_rows_a_note_and_the_next_one(repo: Repository) -> None:
    _, long, ids = _note(repo, "A", "Long", *(f"energy {n}" for n in range(28)))
    _, short, _ = _note(repo, "B", "Short", "a much longer sentence about energy and its uses")
    found = repo.search_notes("energy")
    by_note = {n.note_id: n for n in found.notes}
    assert len(by_note[long].rows) == 5 and by_note[long].more == 23
    following = by_note[long].next_row
    assert following is not None
    assert following.node_id in ids
    assert following.node_id not in {r.node_id for r in by_note[long].rows}
    assert len(by_note[short].rows) == 1 and by_note[short].more == 0
    assert (found.shown, found.total, found.note_total) == (6, 29, 2)
    assert found_label(found) == "6 of 29"


def test_fifty_rows_in_all_with_the_totals(repo: Repository) -> None:
    for n in range(16):
        _note(repo, f"Book {n}", "Note", *["energy"] * 10)
    found = repo.search_notes("energy")
    assert (found.shown, found.total, found.note_total) == (50, 160, 16)
    assert [len(n.rows) for n in found.notes] == [5] * 10
    assert all(n.more == 5 and n.next_row is not None for n in found.notes)
    assert found_label(found) == "50 of 160"


def test_the_limit_can_fall_inside_a_note(repo: Repository) -> None:
    for n in range(3):
        _note(repo, f"Book {n}", "Note", *["energy"] * 4)
    found = repo.search_notes("energy", limit=6)
    assert [len(n.rows) for n in found.notes] == [4, 2]
    assert found.notes[0].next_row is None
    assert found.notes[1].more == 2 and found.notes[1].next_row is not None


def test_getting_started_is_left_out_of_rows_and_totals(repo: Repository) -> None:
    guide, _, _ = _note(repo, "Getting started", "Read", "search the note")
    _, mine, _ = _note(repo, "Physics", "Mine", "search")
    found = repo.search_notes("search", skip_notebook=guide)
    assert [n.note_id for n in found.notes] == [mine]
    assert (found.total, found.note_total) == (1, 1)


def test_a_tag_filter_limits_the_results(repo: Repository) -> None:
    a, note_a, _ = _note(repo, "A", "One", "energy")
    b, note_b, _ = _note(repo, "B", "Two", "energy")
    _note(repo, "C", "Three", "energy")
    red, blue = repo.create_tag("Red", "tag_red"), repo.create_tag("Blue", "tag_blue")
    repo.set_notebook_tag(a, red.id, True)
    repo.set_notebook_tag(a, blue.id, True)
    repo.set_notebook_tag(b, blue.id, True)
    found = repo.search_notes("energy", tag_ids={red.id})
    assert [n.note_id for n in found.notes] == [note_a] and found.total == 1
    both = repo.search_notes("energy", tag_ids={red.id, blue.id})  # any of them, once each
    assert {n.note_id for n in both.notes} == {note_a, note_b} and both.total == 2


def test_a_table_gives_its_cell_text(repo: Repository) -> None:
    _, note, _ = _note(repo, "A", "One")
    table = Table((("Metal", "Density"), ("Iron", "7.9")))
    repo.add_node(note, NodeType.TABLE, table.to_json())
    [hit] = repo.search_notes("density").notes
    assert hit.rows[0].type is NodeType.TABLE
    assert hit.rows[0].text == table.cell_text() and "{" not in hit.rows[0].text
    assert json.loads(table.to_json())


def test_only_saved_text_is_found(repo: Repository) -> None:
    _, note, [row] = _note(repo, "A", "One", "saved")
    node = repo.get_node(row)
    assert node is not None
    repo.save_draft(note, "One", Tree([replace(node, content="drafted")]))
    assert repo.search_notes("drafted") == FoundNotes()
    assert repo.search_notes("saved").total == 1


# What is marked


@pytest.mark.parametrize(
    ("text", "query", "marked", "find"),
    [
        ("The entropy of a system", "ENTR", ["entr"], "entr"),
        (
            "The second law, the Second Law",
            "second law",
            ["second law", "Second Law"],
            "second law",
        ),
        ("Law, then a second", "second law", ["Law", "second"], "second"),  # any order
        ("first-order rate", "first order", ["first-order"], "first-order"),
        ("Résumé of a café", "resume cafe", ["Résumé", "café"], "Résumé"),
        ("Cafe\u0301 noir", "cafe", ["Cafe\u0301"], "Cafe\u0301"),
        ("lawn and outlaw", "law", ["law"], "law"),  # from the start of a word
        ("x+y=2", "x+y=2", ["x+y=2"], "x+y=2"),
        ("Water is H₂O", "h₂o", ["H₂O"], "H₂O"),
        ("snake_case", "case", ["case"], "case"),
        ("ab abc", "ab abc", ["ab abc"], "ab abc"),
        ("abc then ab", "ab abc", ["abc", "ab"], "abc"),  # overlapping words, marked once
        ("second\nlaw", "second law", ["second", "law"], "second"),  # the box holds one line
        ("nothing here", "zebra", [], ""),
        ("nothing here", "* +", [], ""),
    ],
)
def test_mark(text: str, query: str, marked: list[str], find: str) -> None:
    result = mark(text, query)
    assert [text[start : start + length] for start, length in result.spans] == marked
    assert result.find == find
    if find:  # the note's find box finds it, as it is, in the row
        assert find_in_text(text, find)


def test_mark_of_a_blank_query() -> None:
    assert mark("text", "  ") == Marked()


def test_what_is_long_enough_to_look_for() -> None:
    assert not searchable(" a ") and searchable("ab")


def test_labels() -> None:
    assert found_label(FoundNotes()) == "0 rows in 0 notes"


# The heading above a very short row (task 9.3)


@pytest.mark.parametrize(
    ("text", "short"),
    [
        ("Cache", True),
        ("Types of cache", True),
        ("Cache is fast memory", False),
        ("高速缓存", True),
        ("高速缓存存储器位于处理器和主存之间", False),  # one "word", but a whole sentence
        ("CPU 高速缓存", True),
    ],
)
def test_very_short(text: str, short: bool) -> None:
    assert very_short(text) is short


def _under(repo: Repository, *headings: str, row: str) -> str:
    """The heading a result shows for ``row``, under a chapter and then headings."""
    note = repo.create_note(repo.create_notebook("Architecture").id, "Lecture 4")
    parent = None
    for level, text in enumerate(headings):
        kind = NodeType.HEADING if level else NodeType.CHAPTER
        parent = repo.add_node(note.id, kind, text, parent_id=parent).id
    block = repo.add_node(note.id, NodeType.BLOCK, "Something else", parent_id=parent)
    found = repo.add_node(note.id, NodeType.LINE, row, parent_id=block.id)
    rows = {r.node_id: r for n in repo.search_notes("cache").notes for r in n.rows}
    return rows[found.id].heading


def test_a_very_short_row_shows_the_nearest_heading(repo: Repository) -> None:
    assert _under(repo, "Memory", "Memory\nhierarchy", row="Cache") == "Memory hierarchy"


def test_a_heading_that_says_the_same_is_passed_over(repo: Repository) -> None:
    assert _under(repo, "Memory", "CACHE", "", row="Cache") == "Memory"


def test_no_heading_for_a_fuller_row_or_with_none_above(repo: Repository) -> None:
    assert _under(repo, "Memory", row="Cache is fast memory") == ""
    assert _under(repo, row="Cache") == ""
    assert _under(repo, "Cache", row="Cache") == ""


def test_the_order_of_the_results_stays(repo: Repository) -> None:
    _, _, ids = _note(repo, "A", "One", "Cache", "Cache is fast memory near the processor")
    [note] = repo.search_notes("cache").notes
    assert [r.node_id for r in note.rows] == ids  # the shorter first, as before
