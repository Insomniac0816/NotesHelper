"""Card labels, search and sort for the Notebooks screen (core/library.py)."""

from dataclasses import replace
from datetime import datetime

import pytest

from notes_helper.core.library import (
    NotebookSort,
    arrange,
    changed_day,
    count_label,
    initials,
    matches,
    notebook_name,
)
from notes_helper.core.model import Notebook, NotebookSummary, Tag
from notes_helper.core.tags import (
    TAG_COLOURS,
    TagColour,
    card_tags,
    find_tag,
    next_colour,
    tag_colour,
    tag_name,
)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Computer", "CO"),
        ("computer organisation", "CO"),
        ("  Data   Structures and Algorithms ", "DS"),
        ("x", "X"),
        ("(Biology) 101", "BI"),  # "B1" before task 9.6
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


def test_changed_day_converts_from_utc() -> None:
    utc = "2026-12-12T23:30:00Z"
    expected = datetime.fromisoformat(utc).astimezone()
    assert changed_day(utc, expected) == f"{expected.day} Dec"
    assert changed_day("2026-12-12 garbled") == "2026-12-12"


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


# Task 8.15: tag filter

_SEM = Tag(1, "Sem 2", "tag_blue")
_EXAM = Tag(2, "Exam soon", "tag_red")
_LAB = Tag(3, "Labs", "tag_green")


def _tagged(summary: NotebookSummary, *tags: Tag) -> NotebookSummary:
    return replace(summary, tags=tags)


TAGGED = [
    _tagged(SUMMARIES[0], _SEM),
    _tagged(SUMMARIES[1], _EXAM, _LAB),
    SUMMARIES[2],
]


@pytest.mark.parametrize("sort", list(NotebookSort))
def test_tag_filter_matches_any_selected_tag_in_every_sort(sort: NotebookSort) -> None:
    plain = [s.notebook.id for s in arrange(TAGGED, "", sort)]
    got = [s.notebook.id for s in arrange(TAGGED, "", sort, {_SEM.id, _LAB.id})]
    assert got == [i for i in plain if i in {1, 2}]
    assert [s.notebook.id for s in arrange(TAGGED, "", sort, {_EXAM.id})] == [2]
    assert [s.notebook.id for s in arrange(TAGGED, "", sort, ())] == plain


def test_tag_filter_combines_with_search() -> None:
    assert [s.notebook.id for s in arrange(TAGGED, "alp", NotebookSort.NAME, {1, 2})] == [2]
    assert arrange(TAGGED, "gamma", NotebookSort.NAME, {1, 2}) == []


@pytest.mark.parametrize("sort", list(NotebookSort))
def test_tag_filter_keeps_bookmarked_first(sort: NotebookSort) -> None:
    summaries = [TAGGED[0], _pinned(TAGGED[1]), _pinned(TAGGED[2])]
    got = [s.notebook.id for s in arrange(summaries, "", sort, {_SEM.id, _EXAM.id})]
    assert got == [2, 1]


def test_tag_filter_with_unknown_tag_matches_nothing() -> None:
    assert arrange(TAGGED, "", NotebookSort.NAME, {99}) == []


def test_card_tags_shows_two_then_a_count() -> None:
    assert card_tags([]) == ([], 0)
    assert card_tags([_SEM, _EXAM]) == ([_SEM, _EXAM], 0)
    assert card_tags([_SEM, _EXAM, _LAB, Tag(4, "x", "tag_grey")]) == ([_SEM, _EXAM], 2)


def test_tag_names_and_colours() -> None:
    assert tag_name("  Exam   soon ") == "Exam soon"
    assert tag_name("   ") == ""
    assert len(tag_name("x" * 100)) == 40
    assert find_tag([_SEM, _EXAM], "exam SOON") == _EXAM
    assert find_tag([_SEM], "Labs") is None
    assert next_colour([]) == "tag_red"
    assert next_colour([_EXAM]) == "tag_orange"
    assert tag_colour("nope").name == "tag_blue"


def _luminance(hex_colour: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("colour", TAG_COLOURS, ids=lambda c: c.name)
def test_tag_colours_read_in_dark_and_light(colour: TagColour) -> None:
    assert _contrast(colour.dark_fill, colour.dark_text) >= 4.5
    assert _contrast(colour.light_fill, colour.light_text) >= 4.5
