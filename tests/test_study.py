"""Study mode's pure parts (task 6.17): the hidden mark, the eye toggle, forgiving
matching, blanks, the session, what study mode draws, and search skipping hidden text."""

from __future__ import annotations

import pytest

from notes_helper.core import marks, toolbar
from notes_helper.core.markdown import render
from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.search import Match, find_matches
from notes_helper.core.study import (
    BLANK_CHAR,
    BLANK_WIDTH,
    COVERED,
    NO_BREAK,
    PEEK_WIDTH,
    Blank,
    BlankState,
    Piece,
    Result,
    StudySession,
    answer_matches,
    blank_width,
    blanks,
    count_text,
    cover_text,
    display,
    normalise_answer,
    note_blanks,
    short_count_text,
    within_one_edit,
)
from notes_helper.core.tree import Tree

Y, G = HIGHLIGHTS[0], HIGHLIGHTS[1]


def _node(
    id_: int, parent: int | None, pos: int, kind: NodeType, text: str, m: tuple[Mark, ...] = ()
) -> Node:
    return Node(id_, 1, parent, pos, kind, text, Style(), None, None, m)


H = Format.HIDDEN
TEXT = "The cache sits near the CPU"  # "cache" 4..9, "CPU" 24..27


def _hidden(*spans: tuple[int, int, Format]) -> tuple[Mark, ...]:
    out: list[Mark] = []
    for start, end, colour in spans:
        out += [Mark(start, end, colour), Mark(start, end, H)]
    return marks.normalise(out, len(TEXT))


# The hidden mark


def test_hidden_only_stays_on_highlighted_text() -> None:
    assert marks.normalise([Mark(0, 5, H)], 10) == ()
    assert marks.normalise([Mark(0, 5, H), Mark(2, 8, Y)], 10) == (
        Mark(2, 5, H),
        Mark(2, 8, Y),
    )


def test_taking_the_highlight_away_takes_hiding_too_but_a_new_colour_keeps_it() -> None:
    hidden = _hidden((4, 9, Y))
    assert marks.set_highlight(hidden, len(TEXT), 4, 9, None) == ()
    assert marks.set_highlight(hidden, len(TEXT), 4, 9, G) == (Mark(4, 9, G), Mark(4, 9, H))


def test_hidden_round_trips_through_json() -> None:
    hidden = _hidden((4, 9, Y))
    assert marks.from_json(marks.to_json(hidden)) == hidden


# The eye toggle


def test_the_cursor_in_a_highlight_toggles_that_whole_highlight() -> None:
    lit = marks.normalise([Mark(4, 9, Y), Mark(24, 27, G)], len(TEXT))
    assert marks.hidden_state(lit, len(TEXT), 6, 6) is False
    hidden = marks.toggle_hidden(lit, len(TEXT), 6, 6)
    assert hidden == marks.normalise([*lit, Mark(4, 9, H)], len(TEXT))
    assert marks.hidden_state(hidden, len(TEXT), 6, 6) is True
    assert marks.hidden_state(hidden, len(TEXT), 9, 9) is True  # just after it
    assert marks.hidden_state(hidden, len(TEXT), 25, 25) is False  # the other one
    assert marks.toggle_hidden(hidden, len(TEXT), 6, 6) == lit


def test_no_highlight_at_the_cursor_means_no_state_and_no_change() -> None:
    lit = (Mark(4, 9, Y),)
    assert marks.hidden_state(lit, len(TEXT), 15, 15) is None
    assert marks.toggle_hidden(lit, len(TEXT), 15, 15) == lit


def test_a_selection_toggles_every_highlight_it_touches() -> None:
    lit = marks.normalise([Mark(4, 9, Y), Mark(24, 27, G)], len(TEXT))
    both = marks.toggle_hidden(lit, len(TEXT), 7, 25)
    assert blanks(TEXT, both) == [Blank(4, 9, Y), Blank(24, 27, G)]
    one = marks.toggle_hidden(lit, len(TEXT), 24, 25)
    assert one == marks.normalise([*lit, Mark(24, 27, H)], len(TEXT))
    # Mixed: hide the one still shown, then both go back to shown.
    mixed = marks.toggle_hidden(one, len(TEXT), 0, len(TEXT))
    assert mixed == both
    assert marks.toggle_hidden(mixed, len(TEXT), 0, len(TEXT)) == lit


def test_the_toggle_on_selected_rows_is_one_command_per_row_with_its_label() -> None:
    tree = Tree(
        [
            _node(1, None, 0, NodeType.BLOCK, TEXT, (Mark(4, 9, Y),)),
            _node(2, 1, 0, NodeType.LINE, "plain"),
            _node(3, 1, 1, NodeType.LINE, TEXT, _hidden((24, 27, G))),
        ]
    )
    assert toolbar.rows_hidden_state(tree, [2]) is None
    assert toolbar.rows_hidden_state(tree, [1, 3]) is False
    commands, label = toolbar.toggle_hidden(tree, [1, 2, 3])
    assert label == toolbar.HIDE_LABEL
    assert len(commands) == 1  # row 3 is hidden already, row 2 has no highlight
    for command in commands:
        tree = command.apply(tree)
    assert toolbar.rows_hidden_state(tree, [1, 3]) is True
    commands, label = toolbar.toggle_hidden(tree, [1, 3])
    assert label == toolbar.SHOW_LABEL and len(commands) == 2


def test_markdown_writes_a_hidden_highlight_as_a_plain_highlight() -> None:
    lit = [(part, f) for part, f in marks.runs(TEXT, _hidden((4, 9, Y)))]
    assert render(lit) == "The ==cache== sits near the CPU"


# Matching


@pytest.mark.parametrize(
    ("attempt", "answer"),
    [
        ("cache", "cache"),
        ("CACHE", "Cache"),
        ("  main   memory ", "main memory"),
        ("cache.", "cache"),
        ("cache", "(cache)"),
        ('"cache"', "cache,"),
        ("registr", "register"),  # one left out, 8 letters
        ("registers", "register"),  # one added
        ("regester", "register"),  # one changed
        ("Cachee", "caches"),  # changed, 6 letters
    ],
)
def test_forgiving_matches(attempt: str, answer: str) -> None:
    assert answer_matches(attempt, answer)


@pytest.mark.parametrize(
    ("attempt", "answer"),
    [
        ("", "cache"),
        ("   ", "cache"),
        ("cash", "cache"),  # 5 letters: no typo allowed
        ("cachr", "cache"),
        ("regstr", "register"),  # two left out
        ("main  mem", "main memory"),
        ("CPU", "GPU"),
    ],
)
def test_wrong_answers(attempt: str, answer: str) -> None:
    assert not answer_matches(attempt, answer)


def test_normalise_and_one_edit() -> None:
    assert normalise_answer("  ¿Main,  Memory?! ") == "main,  memory".replace("  ", " ")
    assert within_one_edit("abc", "abc")
    assert within_one_edit("abc", "abxc")
    assert within_one_edit("abxc", "abc")
    assert within_one_edit("abc", "abd")
    assert not within_one_edit("abc", "acb")
    assert not within_one_edit("abc", "a")


# Blanks and the session


def test_blanks_are_hidden_runs_of_one_colour() -> None:
    hidden = marks.normalise(
        [Mark(4, 9, Y), Mark(9, 14, G), Mark(4, 14, H), Mark(24, 27, Y)], len(TEXT)
    )
    assert blanks(TEXT, hidden) == [Blank(4, 9, Y), Blank(9, 14, G)]
    assert blanks(TEXT, ()) == []
    assert blanks(TEXT, [Mark(4, 9, Y), Mark(0, 3, Format.BOLD)]) == []  # nothing hidden
    assert blanks(TEXT, iter(hidden)) == [Blank(4, 9, Y), Blank(9, 14, G)]  # read once


def test_note_blanks_in_reading_order() -> None:
    first = TreeNode(_node(1, None, 0, NodeType.BLOCK, TEXT, _hidden((24, 27, Y))))
    child = TreeNode(_node(2, 1, 0, NodeType.LINE, TEXT, _hidden((4, 9, Y))))
    first.children.append(child)
    assert note_blanks([first]) == [(1, 24), (2, 4)]


def test_the_session_checks_reveals_counts_and_resets() -> None:
    session = StudySession()
    a, b, c = (1, 4), (1, 24), (2, 0)
    assert session.state(a) == COVERED
    session.type(a, "cach")
    assert session.state(a) == BlankState(Result.COVERED, "cach")
    assert session.check(a, "Cache", "cache")
    assert not session.check(b, "GPU", "CPU")
    assert session.state(b) == BlankState(Result.WRONG, "GPU")
    session.type(b, "more")  # answered: typing changes nothing
    assert session.state(b) == BlankState(Result.WRONG, "GPU")
    session.reveal_all([a, b, c])
    assert session.state(a).result is Result.RIGHT  # answered ones stay so
    assert session.state(c).result is Result.REVEALED
    assert session.correct([a, b, c]) == 1
    assert count_text(session.correct([a, b, c]), 3) == "1 / 3 correct"
    assert short_count_text(session.correct([a, b, c]), 3) == "1 / 3"
    session.reset()
    assert all(session.state(k) == COVERED for k in (a, b, c))


# What study mode draws


def test_covered_blanks_have_a_fixed_width_whatever_the_answer() -> None:
    spans = [Blank(4, 9, Y), Blank(24, 27, G)]
    shown = display(TEXT, spans, [COVERED, COVERED])
    block = BLANK_CHAR * (BLANK_WIDTH + PEEK_WIDTH)
    assert shown.text == f"The {block} sits near the {block}"
    assert "cache" not in shown.text and "CPU" not in shown.text
    assert [(s.piece, s.colour) for s in shown.spans] == [
        (Piece.COVER, Y),
        (Piece.PEEK, Y),
        (Piece.COVER, G),
        (Piece.PEEK, G),
    ]
    assert shown.place(0) == 0
    assert shown.place(10) == 10 - 5 + BLANK_WIDTH + PEEK_WIDTH  # "sits" moved along
    first = shown.cover(0)
    assert first is not None and shown.text[first.start : first.end] == BLANK_CHAR * BLANK_WIDTH
    assert shown.spoken() == "The blank sits near the blank"


def test_a_covered_block_grows_with_what_is_typed_on_one_line() -> None:
    assert cover_text("") == BLANK_CHAR * BLANK_WIDTH
    assert cover_text("cac") == "cac" + BLANK_CHAR * (BLANK_WIDTH - 3)
    long = "the translation lookaside buffer"
    assert cover_text(long) == long.replace(" ", NO_BREAK) + BLANK_CHAR  # room for the cursor
    shown = display(TEXT, [Blank(4, 9, Y)], [BlankState(Result.COVERED, long)])
    cover = shown.cover(0)
    assert cover is not None and cover.end - cover.start == len(long) + 1
    assert " " not in shown.text[cover.start : cover.end]  # never wraps inside the block
    assert shown.place(10) == 10 - 5 + len(long) + 1 + PEEK_WIDTH
    assert shown.spoken() == "The blank sits near the CPU"  # what was typed is not read


def test_revealed_blanks_show_the_answer_and_a_wrong_attempt_struck_beside_it() -> None:
    spans = [Blank(4, 9, Y), Blank(24, 27, G)]
    states = [BlankState(Result.RIGHT, "cache"), BlankState(Result.WRONG, " GPU  ")]
    shown = display(TEXT, spans, states)
    assert shown.text == "The cache sits near the GPU CPU"
    pieces = [(shown.text[s.start : s.end], s.piece, s.result) for s in shown.spans]
    assert pieces == [
        ("cache", Piece.ANSWER, Result.RIGHT),
        ("GPU", Piece.ATTEMPT, Result.WRONG),
        ("CPU", Piece.ANSWER, Result.WRONG),
    ]
    assert shown.cover(0) is None
    neutral = display(TEXT, spans[:1], [BlankState(Result.REVEALED)])
    assert neutral.text == TEXT


# Search


def test_search_skips_hidden_text_only_in_study_mode() -> None:
    hidden = _hidden((4, 9, Y))
    forest = [TreeNode(_node(1, None, 0, NodeType.BLOCK, TEXT + " cache", hidden))]
    assert find_matches(forest, "cache") == [Match(1, 4, 5), Match(1, 28, 5)]
    assert find_matches(forest, "cache", skip_hidden=True) == [Match(1, 28, 5)]
    assert find_matches(forest, "he cac", skip_hidden=True) == []  # touches the blank
    assert find_matches(forest, "sits", skip_hidden=True) == [Match(1, 10, 4)]


# Settings (task 6.15)


def test_the_typo_allowance_can_be_turned_off() -> None:
    assert answer_matches("lookasde", "lookaside")
    assert not answer_matches("lookasde", "lookaside", typos=False)
    assert answer_matches(" Lookaside. ", "lookaside", typos=False)  # still forgiving
    session = StudySession(typos=False)
    assert not session.check((1, 0), "lookasde", "lookaside")


def test_blanks_can_be_as_long_as_their_answers() -> None:
    spans = [Blank(4, 9, Y), Blank(24, 27, G)]
    shown = display(TEXT, spans, [COVERED, COVERED], answer_length=True)
    first, second = shown.cover(0), shown.cover(1)
    assert first is not None and first.end - first.start == len("cache")
    assert second is not None and second.end - second.start == len("CPU")
    assert "cache" not in shown.text
    assert blank_width("cache", answer_length=False) == BLANK_WIDTH
    assert blank_width("", answer_length=True) == 1  # room for the cursor
