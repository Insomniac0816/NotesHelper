"""Card labels, search and sort for the Notebooks screen (core/library.py)."""

from dataclasses import replace
from datetime import datetime

import pytest

from notes_helper.core.library import (
    NotebookSort,
    arrange,
    count_label,
    initials,
    local_date,
    matches,
    notebook_name,
)
from notes_helper.core.model import Notebook, NotebookSummary


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Computer", "CO"),
        ("computer organisation", "CO"),
        ("  Data   Structures and Algorithms ", "DS"),
        ("x", "X"),
        ("(Biology) 101", "B1"),
        ("--", "?"),
        ("", "?"),
    ],
)
def test_initials(name: str, expected: str) -> None:
    assert initials(name) == expected


def test_blank_name_becomes_untitled() -> None:
    assert notebook_name("   ") == "Untitled notebook"
    assert notebook_name("  Maths ") == "Maths"


def test_count_label() -> None:
    assert count_label(1, "note") == "1 note"
    assert count_label(0, "note") == "0 notes"
    assert count_label(1204, "figure") == "1,204 figures"


def test_local_date_converts_from_utc() -> None:
    utc = "2026-12-12T23:30:00Z"
    expected = datetime.fromisoformat(utc).astimezone().date().isoformat()
    assert local_date(utc) == expected
    assert local_date("2026-12-12 garbled") == "2026-12-12"


def test_matches_every_word_ignoring_case() -> None:
    assert matches("Computer Organisation", "organ COMP")
    assert not matches("Computer Organisation", "biology")
    assert matches("Anything", "   ")


def _summary(
    notebook_id: int, name: str, created: str, changed: str, notes: int = 0
) -> NotebookSummary:
    return NotebookSummary(Notebook(notebook_id, name, None, created, created), notes, 0, changed)


SUMMARIES = [
    _summary(1, "beta", "2026-01-01T00:00:00Z", "2026-03-01T00:00:00Z"),
    _summary(2, "Alpha", "2026-02-01T00:00:00Z", "2026-02-01T00:00:00Z"),
    _summary(3, "gamma", "2026-01-15T00:00:00Z", "2026-04-01T00:00:00Z"),
]


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        (NotebookSort.LAST_CHANGED, [3, 1, 2]),
        (NotebookSort.NAME, [2, 1, 3]),
        (NotebookSort.CREATED, [2, 3, 1]),
    ],
)
def test_arrange_sorts(sort: NotebookSort, order: list[int]) -> None:
    assert [s.notebook.id for s in arrange(SUMMARIES, "", sort)] == order


def test_arrange_filters_and_breaks_ties_newest_first() -> None:
    same = [
        _summary(1, "Same", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        _summary(2, "same", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        _summary(3, "Other", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
    ]
    assert [s.notebook.id for s in arrange(same, "SAME", NotebookSort.NAME)] == [2, 1]


def _pinned(summary: NotebookSummary) -> NotebookSummary:
    notebook = replace(summary.notebook, pinned_at="2026-12-20T00:00:00Z")
    return replace(summary, notebook=notebook)


@pytest.mark.parametrize("sort", list(NotebookSort))
def test_arrange_puts_bookmarked_first_in_every_sort(sort: NotebookSort) -> None:
    """Task 8.14: bookmarked notebooks first, each group in the chosen order."""
    plain = [s.notebook.id for s in arrange(SUMMARIES, "", sort)]
    marked = {plain[-1], plain[1]}
    summaries = [_pinned(s) if s.notebook.id in marked else s for s in SUMMARIES]
    got = [s.notebook.id for s in arrange(summaries, "", sort)]
    assert got == [i for i in plain if i in marked] + [i for i in plain if i not in marked]


def test_arrange_search_keeps_bookmarked_matches_first() -> None:
    same = [
        _summary(1, "Maths A", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        _pinned(_summary(2, "Maths B", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")),
        _pinned(_summary(3, "Physics", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")),
    ]
    assert [s.notebook.id for s in arrange(same, "maths", NotebookSort.NAME)] == [2, 1]
