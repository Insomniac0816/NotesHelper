"""Callouts (task 8.13), without a window: the style and its storage, the rules (one box, no
callout inside another), splitting, copy and paste, Markdown and the colours."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from markdown_check import parser
from notes_helper.core import clipboard, toolbar
from notes_helper.core import tree as ops
from notes_helper.core.callout import CALLOUTS, Callout, callout_of, fill, tone
from notes_helper.core.markdown import to_markdown
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.pill import shows_as_pill
from notes_helper.core.theme_styles import STYLES, contrast
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect

TIP, WARNING = Callout.TIP, Callout.WARNING
HEADING, BLOCK, FIRST, CHILD, SECOND, LINE = range(1, 7)


def _node(
    id_: int, kind: NodeType, parent: int | None = None, at: int = 0, style: Style | None = None
) -> Node:
    return Node(id_, 1, parent, at, kind, f"row {id_}", style or Style(), None, None)


def _tree() -> Tree:
    """A heading holding a block (two lines, the first with a child) and a line."""
    return Tree(
        [
            _node(HEADING, NodeType.HEADING),
            _node(BLOCK, NodeType.BLOCK, HEADING, 0),
            _node(FIRST, NodeType.LINE, BLOCK, 0),
            _node(CHILD, NodeType.LINE, FIRST, 0),
            _node(SECOND, NodeType.LINE, BLOCK, 1),
            _node(LINE, NodeType.LINE, HEADING, 1),
        ]
    )


def _set(tree: Tree, ids: list[int], preset: Callout | None) -> Tree:
    for command in toolbar.set_callout(tree, ids, preset):
        tree = command.apply(tree)
    return tree


def _callouts(tree: Tree) -> dict[int, str]:
    return {n.id: n.style.callout for n in tree.walk() if n.style.callout is not None}


def test_the_style_is_kept_in_json_and_an_unknown_preset_draws_nothing() -> None:
    style = Style(colour="red", pill=False, callout="tip")
    assert Style.from_json(style.to_json()) == style
    assert Style(callout=TIP).to_json() == '{"callout": "tip"}'
    with pytest.raises(ValueError):
        Style.from_json('{"callout": 3}')
    later = Style.from_json('{"callout": "from a later version"}')
    assert later.callout == "from a later version"  # kept, for that version
    assert callout_of(_node(1, NodeType.LINE, style=later)) is None


@pytest.mark.parametrize("kind", list(NodeType))
def test_only_lines_and_blocks_are_callouts(kind: NodeType) -> None:
    node = _node(1, kind, style=Style(callout="tip"))
    assert (callout_of(node) is TIP) == (kind in (NodeType.LINE, NodeType.BLOCK))


@pytest.mark.parametrize("preset", [p for p, _ in CALLOUTS])
def test_a_callout_taken_off_leaves_the_same_row(preset: Callout) -> None:
    before = Tree(
        replace(n, style=Style("large", "red", True)) if n.id == LINE else n for n in _tree().walk()
    )
    on = _set(before, [LINE], preset)
    assert callout_of(on[LINE]) is preset
    assert on[LINE].type is NodeType.LINE
    assert not shows_as_pill(on[LINE], on[HEADING], [])  # a box, not a chip
    assert _set(on, [LINE], None) == before


def test_one_box_goes_around_selected_rows_under_each_other() -> None:
    assert _callouts(_set(_tree(), [BLOCK, FIRST, CHILD], TIP)) == {BLOCK: "tip"}
    # A heading cannot be one, and does not stand for the rows under it.
    assert _callouts(_set(_tree(), [HEADING, FIRST, LINE], TIP)) == {FIRST: "tip", LINE: "tip"}
    # The child's own box goes into the one around both.
    both = _set(_set(_tree(), [CHILD], TIP), [FIRST, CHILD], WARNING)
    assert _callouts(both) == {FIRST: "warning"}


def test_a_callout_inside_a_callout_is_refused() -> None:
    outer = _set(_tree(), [BLOCK], TIP)
    for inside in (FIRST, CHILD):
        assert toolbar.callout_refusal(outer, [inside], WARNING) == toolbar.INSIDE_CALLOUT_TEXT
        assert toolbar.set_callout(outer, [inside], WARNING) == []
    assert toolbar.set_callout(outer, [LINE, CHILD], WARNING) == []  # all or nothing
    inner = _set(_tree(), [CHILD], TIP)
    assert toolbar.callout_refusal(inner, [BLOCK], WARNING) == toolbar.HOLDS_CALLOUT_TEXT
    assert toolbar.callout_refusal(outer, [BLOCK], WARNING) is None  # another preset
    assert toolbar.callout_refusal(outer, [CHILD], None) is None


def test_the_menu_state_follows_the_selection() -> None:
    tree = _set(_tree(), [FIRST, LINE], TIP)
    state = toolbar.CalloutState
    assert toolbar.callout_state(tree, [FIRST]) == state(TIP, True, True)
    assert toolbar.callout_state(tree, [FIRST, LINE]) == state(TIP, True, True)
    assert toolbar.callout_state(tree, [FIRST, SECOND]) == state(None, True, True)
    assert toolbar.callout_state(tree, [SECOND]) == state(None, True, False)
    assert toolbar.callout_state(tree, [HEADING]) == state(None, False, False)
    assert toolbar.callout_state(tree, []) == state(None, False, False)


def test_a_callout_made_a_pill_is_no_longer_a_callout() -> None:
    tree = _set(_tree(), [LINE], TIP)
    for command in toolbar.set_pill(tree, [LINE], True):
        tree = command.apply(tree)
    assert tree[LINE].style == Style(pill=True)


def test_splitting_a_callout_never_makes_a_second_one() -> None:
    tree = _set(_tree(), [LINE, FIRST], TIP)
    end = len(tree[LINE].content)
    for at in (3, end):
        assert _callouts(ops.split(tree, LINE, at, 9)) == {FIRST: "tip", LINE: "tip"}
    # Enter before the text puts an ordinary row above it.
    assert _callouts(ops.split(tree, LINE, 0, 9)) == {FIRST: "tip", 9: "tip"}
    # But the box stays around the rows it holds.
    assert _callouts(ops.split(tree, FIRST, 0, 9)) == {FIRST: "tip", LINE: "tip"}


def test_copied_rows_keep_their_callout() -> None:
    tree = _set(_tree(), [FIRST], WARNING)
    copied = clipboard.copy_rows(tree, [FIRST], lambda path: None)
    assert copied is not None
    back = clipboard.from_json(clipboard.to_json(copied))
    assert back == copied
    ids = iter(range(20, 30))
    pasted = clipboard.paste_nodes(
        copied, note_id=2, new_id=lambda: next(ids), picture=lambda n: None
    )
    assert [n.style.callout for n in pasted] == ["warning", None]


def test_a_callout_is_stored_and_kept_in_versions(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("N").id, "Note")
    node = repo.add_node(note.id, NodeType.LINE, "Look here", style=Style(callout=TIP))
    assert Tree.from_forest(repo.load_tree(note.id))[node.id].style.callout == "tip"
    version = repo.add_version(note.id)
    repo.update_node(node.id, style=Style())
    assert repo.version_tree(version.id)[node.id].style.callout == "tip"


# Markdown


def test_markdown_writes_a_callout_with_what_is_under_it() -> None:
    tree = _set(_tree(), [BLOCK, LINE], TIP)
    assert to_markdown(tree.to_forest()) == (
        "# row 1\n\n"
        "> [!TIP]\n> **row 2**\n>\n> - row 3\n>   - row 4\n> - row 5\n\n"
        "> [!TIP]\n> row 6\n"
    )


def test_markdown_keeps_a_callout_in_its_place_in_a_list() -> None:
    right_under = to_markdown(_set(_tree(), [FIRST], WARNING).to_forest())
    assert "**row 2**\n\n> [!WARNING]\n> row 3\n>\n> - row 4\n\n- row 5\n" in right_under
    deeper = to_markdown(_set(_tree(), [CHILD], WARNING).to_forest())
    assert "- row 3\n  > [!WARNING]\n  > row 4\n- row 5\n" in deeper
    for text in (right_under, deeper):
        kinds = [t.type for t in parser().parse(text)]
        assert kinds.count("blockquote_open") == 1
        assert "code_block" not in kinds
    # The quote ends with the callout: the row after it is an item of the same list.
    tokens = parser().parse(deeper)
    assert [t.type for t in tokens].count("bullet_list_open") == 1


@pytest.mark.parametrize("preset", [p for p, _ in CALLOUTS])
def test_markdown_names_every_preset(preset: Callout) -> None:
    assert f"> [!{preset.name}]\n> row 6\n" in to_markdown(
        _set(_tree(), [LINE], preset).to_forest()
    )


def test_markdown_writes_only_the_outer_of_two_callouts() -> None:
    inner = _set(_tree(), [LINE], WARNING)
    moved = ops.move(_set(inner, [BLOCK], TIP), LINE, BLOCK, 0)
    text = to_markdown(moved.to_forest())
    assert text.count("[!") == 1 and "> [!TIP]" in text and "> - row 6" in text


def test_an_empty_callout_is_left_out_of_markdown() -> None:
    node = replace(_node(1, NodeType.LINE, style=Style(callout="tip")), content="")
    assert to_markdown(Tree([node]).to_forest()) == ""


# Colours


@pytest.mark.parametrize("preset", [p for p, _ in CALLOUTS])
def test_every_preset_reads_well_in_every_style(preset: Callout) -> None:
    for style in STYLES.values():
        for tokens in (style.light, style.dark):
            box = fill(tokens, preset)
            assert contrast(tokens.text, box) >= 7.0, (tokens.name, preset)
            assert contrast(tokens.text_muted, box) >= 4.5, (tokens.name, preset)
            assert contrast(tone(tokens, preset), box) >= 3.0, (tokens.name, preset)  # icon
            for other, _ in CALLOUTS:
                assert other is preset or tone(tokens, other) != tone(tokens, preset)
