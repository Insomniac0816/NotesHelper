"""Highlights (task 6.16) without the UI: the marks, the row edits and their undo steps,
storage, search, copy and paste, Markdown export and the theme tokens."""

from __future__ import annotations

from pathlib import Path

import pytest
from markdown_it import MarkdownIt

from notes_helper.core import clipboard, toolbar
from notes_helper.core import marks as fm
from notes_helper.core.editing import edit_summary
from notes_helper.core.history import EditSession
from notes_helper.core.markdown import escape, to_markdown
from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.tree import Tree, set_marks
from notes_helper.db import Repository, connect
from notes_helper.ui.theme import DARK, LIGHT
from notes_helper.ui.theme.tokens import ThemeTokens

B = Format.BOLD
Y, G, BL, P, OR = HIGHLIGHTS


def _node(node_id: int, content: str, marks: fm.Marks = (), *, position: int = 0) -> Node:
    return Node(node_id, 1, None, position, NodeType.LINE, content, Style(), None, None, marks)


# The marks


def test_five_highlight_colours_in_the_popover_order() -> None:
    assert [f.value for f in HIGHLIGHTS] == [
        "highlight_yellow",
        "highlight_green",
        "highlight_blue",
        "highlight_pink",
        "highlight_orange",
    ]
    assert [f for f, _ in toolbar.HIGHLIGHT_COLOURS] == list(HIGHLIGHTS)
    assert toolbar.HIGHLIGHT_COLOURS[0] == (Y, "Yellow")  # the key's colour at first


def test_a_new_colour_replaces_the_old_and_keeps_other_formats() -> None:
    marks = fm.set_highlight((Mark(0, 10, B),), 10, 0, 6, Y)
    assert marks == (Mark(0, 6, Y), Mark(0, 10, B))
    marks = fm.set_highlight(marks, 10, 3, 10, G)
    assert marks == (Mark(0, 3, Y), Mark(0, 10, B), Mark(3, 10, G))
    assert fm.set_highlight(marks, 10, 0, 10, None) == (Mark(0, 10, B),)


def test_one_highlight_per_character_when_stored_marks_overlap() -> None:
    assert fm.normalise((Mark(0, 4, Y), Mark(2, 6, P)), 6) == (Mark(0, 2, Y), Mark(2, 6, P))


def test_toggle_highlight_removes_only_a_full_highlight_of_any_colour() -> None:
    marks = (Mark(0, 3, G), Mark(3, 6, P))
    assert fm.highlighted(marks, 0, 6)
    assert fm.toggle_highlight(marks, 6, 0, 6, Y) == ()  # fully highlighted: off
    partly = (Mark(0, 3, G),)
    assert not fm.highlighted(partly, 0, 6)
    assert fm.toggle_highlight(partly, 6, 0, 6, Y) == (Mark(0, 6, Y),)
    assert not fm.highlighted(partly, 2, 2)  # an empty range is never highlighted


def test_highlights_round_trip_through_json_as_colour_keys() -> None:
    marks = (Mark(0, 4, B), Mark(2, 8, BL))
    text = fm.to_json(marks)
    assert text == '[[0,4,"bold"],[2,8,"highlight_blue"]]'
    assert fm.from_json(text) == marks


# Row edits: one undo step each, the rows marked changed


def test_highlighting_selected_rows_is_one_undo_step() -> None:
    saved = Tree([_node(1, "alpha"), _node(2, "beta", position=1)])
    session = EditSession(saved)
    session.push_all("Highlight", toolbar.set_highlight(session.tree, {1, 2}, P))
    assert session.tree[1].marks == (Mark(0, 5, P),)
    assert session.tree[2].marks == (Mark(0, 4, P),)
    assert session.history.undo_label == "Highlight"
    assert edit_summary(saved, session.tree).edited == {1, 2}  # the change bars
    session.history.undo()
    assert not session.tree[1].marks and not session.tree[2].marks
    session.history.redo()
    assert session.tree[2].marks == (Mark(0, 4, P),)


def test_the_key_on_rows_removes_only_when_every_row_is_highlighted() -> None:
    tree = Tree([_node(1, "alpha", (Mark(0, 5, G),)), _node(2, "beta", position=1)])
    commands = toolbar.toggle_highlight(tree, {1, 2}, Y)
    assert [c.marks for c in commands] == [(Mark(0, 5, Y),), (Mark(0, 4, Y),)]  # type: ignore[attr-defined]
    full = Tree(
        [_node(1, "alpha", (Mark(0, 5, G),)), _node(2, "beta", (Mark(0, 4, OR),), position=1)]
    )
    commands = toolbar.toggle_highlight(full, {1, 2}, Y)
    assert [c.marks for c in commands] == [(), ()]  # type: ignore[attr-defined]


def test_rows_already_in_that_colour_get_no_command() -> None:
    tree = Tree([_node(1, "alpha", (Mark(0, 5, Y),)), _node(2, "", position=1)])
    assert toolbar.set_highlight(tree, {1, 2}, Y) == []


# Storage, search, copy and paste


def _saved(tmp_path: Path) -> tuple[Path, int, int]:
    path = tmp_path / "library.db"
    repo = Repository(connect(path))
    book = repo.create_notebook("Physics")
    note = repo.create_note(book.id, "Waves")
    repo.add_node(note.id, NodeType.LINE, "wave speed")
    tree = Tree(item.node for root in repo.load_tree(note.id) for item in root.walk())
    (node_id,) = (n.id for n in tree.walk())
    repo.save_tree(note.id, set_marks(tree, node_id, (Mark(0, 4, Y), Mark(5, 10, OR))))
    return path, note.id, node_id


def test_highlights_survive_save_and_reopen(tmp_path: Path) -> None:
    path, note_id, _ = _saved(tmp_path)
    (root,) = Repository(connect(path)).load_tree(note_id)
    assert root.node.marks == (Mark(0, 4, Y), Mark(5, 10, OR))


def test_highlights_do_not_affect_search(tmp_path: Path) -> None:
    path, _, _ = _saved(tmp_path)
    repo = Repository(connect(path))
    assert [n.content for n in repo.search("wave")] == ["wave speed"]
    for markup in ("highlight", "yellow", "highlight_orange"):
        assert repo.search(markup) == []


def test_copied_rows_keep_their_highlights() -> None:
    tree = Tree([_node(1, "alpha", (Mark(1, 4, G),))])
    copied = clipboard.copy_rows(tree, {1}, lambda _: None, cut=False)
    assert copied is not None
    pasted = clipboard.from_json(clipboard.to_json(copied))
    assert pasted is not None and pasted.nodes[0].marks == (Mark(1, 4, G),)


# Markdown export


def _export(content: str, marks: fm.Marks) -> str:
    return to_markdown([TreeNode(_node(1, content, marks))])


def test_markdown_writes_every_colour_as_double_equals() -> None:
    assert _export("one two", (Mark(0, 3, Y), Mark(4, 7, P))) == "- ==one== ==two==\n"
    # Touching spans of different colours make one highlight: the colour is lost.
    assert _export("onetwo", (Mark(0, 3, G), Mark(3, 6, BL))) == "- ==onetwo==\n"


def test_markdown_nests_highlights_with_emphasis() -> None:
    marks = (Mark(0, 8, Y), Mark(4, 8, B))
    assert _export("see this", marks) == "- ==see **this**==\n"


def test_markdown_escapes_double_equals_only_where_it_would_highlight() -> None:
    assert escape("userType == 3", line_start=False) == "userType == 3"
    assert escape("a==b", line_start=False) == "a\\=\\=b"
    assert escape("x === y", line_start=False) == "x === y"
    html = str(MarkdownIt("commonmark").renderInline(escape("a==b", line_start=False)))
    assert html == "a==b"  # still shows as typed


# Theme tokens


def _luminance(colour: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _distance(a: str, b: str) -> int:
    return sum(abs(int(a[i : i + 2], 16) - int(b[i : i + 2], 16)) for i in (1, 3, 5))


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
def test_highlight_tokens_keep_text_readable_and_stand_apart(tokens: ThemeTokens) -> None:
    for colour in HIGHLIGHTS:
        value = getattr(tokens, colour.value)
        assert _contrast(tokens.text, value) >= 4.5, colour  # text stays readable
        # A selected row, selected text, and the green changed-row bar still show.
        assert _distance(value, tokens.accent_soft) >= 60, colour
        assert _distance(value, tokens.accent) >= 150, colour
        assert _distance(value, tokens.changed_mark) >= 60, colour
        assert _distance(value, tokens.surface) >= 60, colour  # the highlight shows


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
def test_selected_text_stands_out_from_the_page(tokens: ThemeTokens) -> None:
    """The editor draws selected text as ``on_accent`` on ``accent``: plainly visible on
    the page, and readable."""
    assert _contrast(tokens.accent, tokens.surface) >= 3
    assert _contrast(tokens.accent, tokens.surface_sunken) >= 3
    assert _contrast(tokens.on_accent, tokens.accent) >= 4.5
