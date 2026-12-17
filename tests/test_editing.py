"""Edit mode in core (task 4.1): split, merge, multi-line paste, renaming the note, and the
edit session's empty block and new ids. Outlines as in test_tree."""

from __future__ import annotations

import pytest

from notes_helper.core.editing import (
    edit_summary,
    is_multiline,
    one_line,
    pasted_lines,
    reordered,
)
from notes_helper.core.history import (
    DropBlock,
    EditSession,
    History,
    InsertMany,
    Merge,
    RemoveLine,
    Rename,
    SetContent,
    Split,
)
from notes_helper.core.model import NodeType, Style
from notes_helper.core.tree import (
    Tree,
    TreeCycleError,
    TreeError,
    change_type,
    insert_many,
    merge,
    move,
    set_content,
    set_style,
    split,
)
from test_history import Clock
from test_tree import BASIC, NOTE, check, expect, make, node, outline

# Split


def test_split_puts_the_text_after_the_cursor_in_a_new_sibling_right_below() -> None:
    tree, ids = make(BASIC)
    tree = set_content(tree, ids["A1"], "Hello world")
    after = split(tree, ids["A1"], 5, -1)
    assert outline(after) == expect(
        """
        A
          Hello
            A1a
           world
          A2
        B
        C
          C1
        """
    )
    assert after[-1].parent_id == ids["A"] and after[-1].position == 1


def test_split_keeps_type_style_and_page_and_the_node_keeps_its_children() -> None:
    tree, ids = make(BASIC)
    style = Style(size="large", colour="red")
    tree = set_style(change_type(tree, ids["A"], NodeType.HEADING), ids["A"], style)
    after = split(tree, ids["A"], 0, -1)
    new = after[-1]
    assert (new.type, new.style, new.content, new.source_page) == (
        NodeType.HEADING,
        style,
        "A",
        1,
    )
    assert after[ids["A"]].content == ""
    assert [n.content for n in after.children(ids["A"])] == ["A1", "A2"]
    assert after.children(-1) == []


def test_split_at_the_end_makes_an_empty_node_the_student_writes() -> None:
    tree, ids = make(BASIC)
    after = split(tree, ids["B"], 1, -1)
    assert (after[-1].content, after[-1].source_page) == ("", None)
    assert after[ids["B"]].content == "B"


def test_splitting_a_caption_makes_a_line_not_another_picture() -> None:
    tree = Tree([node(1, "Figure 1", type_=NodeType.IMAGE, image_path="a.png")])
    after = split(tree, 1, 6, 2)
    assert (after[1].type, after[1].image_path, after[1].content) == (
        NodeType.IMAGE,
        "a.png",
        "Figure",
    )
    assert (after[2].type, after[2].image_path, after[2].content) == (NodeType.LINE, None, " 1")


@pytest.mark.parametrize("at", [-1, 3])
def test_split_outside_the_text_is_refused(at: int) -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError):
        split(tree, ids["A1"], at, -1)


def test_split_with_a_used_id_is_refused() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError):
        split(tree, ids["A1"], 1, ids["B"])


# Merge


def test_merge_joins_the_text_and_moves_the_children_to_the_end() -> None:
    tree, ids = make(
        """
        A
          A1
        B
          B1
          B2
        """
    )
    tree = change_type(tree, ids["A"], NodeType.HEADING)
    after = merge(tree, ids["B"], ids["A"])
    assert outline(after) == expect(
        """
        AB
          A1
          B1
          B2
        """
    )
    assert after[ids["A"]].type is NodeType.HEADING
    assert ids["B"] not in after


def test_merge_into_the_last_line_of_the_previous_subtree() -> None:
    tree, ids = make(BASIC)
    after = merge(tree, ids["B"], ids["A2"])
    assert outline(after) == expect(
        """
        A
          A1
            A1a
          A2B
        C
          C1
        """
    )


def test_merge_a_first_child_into_its_parent() -> None:
    tree, ids = make(BASIC)
    after = merge(tree, ids["A1"], ids["A"])
    assert outline(after) == expect(
        """
        AA1
          A2
          A1a
        B
        C
          C1
        """
    )


def test_merge_into_its_own_subtree_is_refused() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeCycleError):
        merge(tree, ids["A"], ids["A1a"])
    with pytest.raises(TreeCycleError):
        merge(tree, ids["A"], ids["A"])


def test_pictures_neither_merge_nor_absorb() -> None:
    tree, ids = make(BASIC)
    tree = change_type(tree, ids["A2"], NodeType.IMAGE)
    with pytest.raises(TreeError):
        merge(tree, ids["A2"], ids["A1a"])
    with pytest.raises(TreeError):
        merge(tree, ids["B"], ids["A2"])


# Insert many


def test_insert_many_puts_the_nodes_side_by_side() -> None:
    tree, ids = make(BASIC)
    after = insert_many(tree, [node(-1, "X"), node(-2, "Y")], ids["A"], 1)
    assert outline(after) == expect(
        """
        A
          A1
            A1a
          X
          Y
          A2
        B
        C
          C1
        """
    )


def test_insert_many_refuses_used_or_repeated_ids() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError):
        insert_many(tree, [node(-1, "X"), node(-1, "Y")])
    with pytest.raises(TreeError):
        insert_many(tree, [node(ids["B"], "X")])
    assert insert_many(tree, []) is tree


# Paste


def test_pasted_lines_drop_blanks_and_bullet_marks_but_keep_numbering() -> None:
    text = "• First\r\n\n  - Second  \n* Third\n1. Fourth\n•Fifth\n-5 °C\n*args\n   \n"
    assert pasted_lines(text) == [
        "First",
        "Second",
        "Third",
        "1. Fourth",
        "Fifth",
        "-5 °C",
        "*args",
    ]


def test_paragraph_and_line_separators_split_lines() -> None:
    assert pasted_lines("a\u2029b\u2028c\rd") == ["a", "b", "c", "d"]


def test_one_line_is_not_multiline() -> None:
    assert not is_multiline("just one\n\n")
    assert is_multiline("one\ntwo")


def test_one_line_titles() -> None:
    assert one_line("  Chapter\n4   Memory ") == "Chapter 4 Memory"


# Rename


def _titled() -> tuple[Tree, dict[str, int]]:
    tree, ids = make(
        """
        Chapter 4 Memory
          CS1234
        Other chapter
        """
    )
    for label in ("Chapter 4 Memory", "Other chapter"):
        tree = change_type(tree, ids[label], NodeType.CHAPTER)
    return tree, ids


def test_rename_changes_the_title_only_in_one_step() -> None:
    tree, ids = _titled()
    history = History(tree, title="chapter 4  memory", clock=Clock())
    history.push(Rename("  Memory\nSystems "))
    assert history.title == "Memory Systems"
    assert history.tree == tree  # not even the chapter reading as the old title changes
    assert history.tree[ids["Chapter 4 Memory"]].content == "Chapter 4 Memory"
    assert history.undo_label == "Rename"
    history.undo()
    assert history.title == "chapter 4  memory"
    assert history.tree == tree
    history.redo()
    assert history.title == "Memory Systems"


def test_rename_leaves_every_chapter() -> None:
    tree, _ = _titled()
    history = History(tree, title="Lecture 4", clock=Clock())
    history.push(Rename("Memory"))
    assert history.title == "Memory"
    assert history.tree == tree
    assert history.can_undo


def test_a_blank_rename_changes_nothing() -> None:
    tree, _ = _titled()
    history = History(tree, title="Chapter 4 Memory", clock=Clock())
    history.push(Rename("  \n "))
    assert history.title == "Chapter 4 Memory"
    assert not history.can_undo


def test_rename_inside_a_group_and_a_failed_group_restores_the_title() -> None:
    tree, ids = _titled()
    history = History(tree, title="Chapter 4 Memory", clock=Clock())
    with history.group("Edit"):
        history.push(Rename("New"))
        history.push(SetContent(ids["CS1234"], "X"))
    history.undo()
    assert history.title == "Chapter 4 Memory" and history.tree == tree
    with pytest.raises(TreeError), history.group("Edit"):
        history.push(Rename("New"))
        history.push(SetContent(999, "X"))
    assert history.title == "Chapter 4 Memory" and history.tree == tree


# Edit session


def test_cancel_after_many_edits_restores_the_original_exactly() -> None:
    tree, ids = _titled()
    session = EditSession(tree, title="Chapter 4 Memory", clock=Clock())
    session.push(Split(ids["CS1234"], 2, session.new_id()))
    session.push(Merge(ids["Other chapter"], ids["CS1234"]))
    session.push(SetContent(ids["Chapter 4 Memory"], "typed"))
    session.rename("Renamed")
    session.push(InsertMany((node(session.new_id(), "pasted"),)))
    session.history.undo()
    assert session.changed
    assert session.cancel() == tree
    assert session.tree == tree and list(session.tree.walk()) == list(tree.walk())
    assert session.title == "Chapter 4 Memory"
    assert not session.changed and not session.history.can_undo


def test_save_keeps_the_title() -> None:
    tree, _ = _titled()
    session = EditSession(tree, title="Chapter 4 Memory")
    assert session.rename("Memory")
    assert session.changed
    session.save()
    assert session.snapshot_title == session.title == "Memory"
    assert not session.changed


def test_new_ids_are_negative_and_unused() -> None:
    tree = Tree([node(3, "A"), node(-4, "B", position=1)])
    session = EditSession(tree)
    first, second = session.new_id(), session.new_id()
    assert first == -5 and second == -6


def test_a_note_with_no_nodes_gets_one_empty_block_that_is_not_a_change() -> None:
    session = EditSession(Tree(), title="Blank", note_id=7)
    (block,) = session.tree.walk()
    assert (block.type, block.content, block.note_id, block.source_page) == (
        NodeType.BLOCK,
        "",
        7,
        None,
    )
    assert block.id < 0
    assert not session.changed
    session.push(SetContent(block.id, "hi"))
    assert session.changed
    assert session.cancel() == Tree()
    assert len(session.tree) == 1 and not session.changed


def test_deleting_every_node_leaves_one_empty_block_and_one_undo_brings_them_back() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    session.push(DropBlock(ids["A"]))
    session.push(RemoveLine(ids["B"]))
    session.push(DropBlock(ids["C"]))
    (block,) = session.tree.walk()
    assert (block.type, block.content) == (NodeType.BLOCK, "")
    assert session.history.undo_label == "Drop block"
    session.history.undo()
    assert outline(session.tree) == expect("C\n  C1")
    check(session.tree)


def test_the_session_needs_a_note_id_for_an_empty_block() -> None:
    with pytest.raises(RuntimeError):
        EditSession(Tree())


def test_a_draft_resumes_the_edits_and_cancel_still_goes_to_the_snapshot() -> None:
    tree, ids = _titled()
    edited = split(tree, ids["CS1234"], 2, -3)
    session = EditSession(tree, title="Chapter 4 Memory", draft=(edited, "Renamed"))
    assert session.tree == edited and session.title == "Renamed"
    assert session.changed and not session.history.can_undo
    assert session.new_id() == -4
    session.cancel()
    assert session.tree == tree and session.title == "Chapter 4 Memory"


def test_typing_still_merges_through_push() -> None:
    tree, ids = _titled()
    clock = Clock()
    session = EditSession(tree, clock=clock)
    node_id = ids["CS1234"]
    for text in ("CS1234x", "CS1234xy"):
        clock.now += 0.1
        session.push(SetContent(node_id, text))
    session.history.undo()
    assert session.tree == tree


def test_split_undo_is_one_step() -> None:
    tree, ids = _titled()
    session = EditSession(tree)
    session.push(Split(ids["CS1234"], 4, session.new_id()))
    assert len(session.tree) == len(tree) + 1
    session.history.undo()
    assert session.tree == tree
    session.history.redo()
    assert session.tree[ids["CS1234"]].content == "CS12"


# What changed since Save


def test_edit_summary_counts_added_edited_and_removed() -> None:
    tree, ids = make(BASIC)
    after = split(tree, ids["A1"], 1, -1)  # A1 edited, -1 added
    after = merge(after, ids["C"], ids["B"])  # B edited, C removed, C1 moves under B
    after = change_type(after, ids["A2"], NodeType.HEADING)
    summary = edit_summary(tree, after)
    assert summary.added == {-1}
    assert summary.edited == {ids["A1"], ids["B"], ids["C1"], ids["A2"]}
    assert summary.removed == {ids["C"]}
    assert summary.marked == {-1, ids["A1"], ids["B"], ids["C1"], ids["A2"]}
    assert summary.text == "4 edited, 1 added, 1 removed"
    assert not summary.empty


def test_shifting_among_siblings_is_not_an_edit() -> None:
    tree, _ = make(BASIC)
    after = insert_many(tree, [node(-1, "X")], None, 0)  # A, B, C all shift down
    summary = edit_summary(tree, after)
    assert summary.added == {-1} and not summary.edited and not summary.removed
    assert summary.text == "1 added"
    assert edit_summary(tree, tree).text == "no changes" and edit_summary(tree, tree).empty


def test_a_reorder_marks_the_moved_row_only() -> None:
    # Task 6.7: the change bar shows on rows moved past their siblings.
    tree, ids = make("A\nB\nC\nD")
    after = move(tree, ids["A"], None, 2)  # A past B and C: B, C, D keep their order
    assert outline(after) == "B\nC\nA\nD"
    summary = edit_summary(tree, after)
    assert summary.edited == {ids["A"]} and summary.text == "1 edited"
    assert reordered(tree, after) == {ids["A"]}
    assert edit_summary(tree, move(after, ids["A"], None, 0)).empty  # moved back: no change


def test_swapping_two_neighbours_marks_both() -> None:
    tree, ids = make("A\nB\nC")
    after = move(tree, ids["A"], None, 1)  # the same trees as moving B up
    assert edit_summary(tree, after).edited == {ids["A"], ids["B"]}


def test_a_reorder_under_a_parent_and_a_move_out_of_it() -> None:
    tree, ids = make(BASIC)
    after = move(tree, ids["A2"], ids["A"], 0)  # A2 above A1
    after = move(after, ids["C1"], ids["A"], 0)  # C1 changes parent: its siblings stay
    assert outline(after) == expect(
        """
        A
          C1
          A2
          A1
            A1a
        B
        C
        """
    )
    assert edit_summary(tree, after).edited == {ids["C1"], ids["A1"], ids["A2"]}
    after = insert_many(tree, [node(-1, "X")], ids["A"], 0)  # an insert alone is no reorder
    assert reordered(tree, after) == set()


def test_the_session_summary_ignores_the_untouched_empty_block() -> None:
    session = EditSession(Tree(), note_id=7)
    assert session.summary().empty
    (block,) = session.tree.walk()
    session.push(SetContent(block.id, "typed"))
    assert session.summary().added == {block.id}


def test_a_recovered_draft_of_a_blank_note_counts_only_what_was_added() -> None:
    draft = Tree([node(-1, "typed")])
    session = EditSession(Tree(), note_id=NOTE, draft=(draft, "Blank"))
    summary = session.summary()
    assert summary.added == {-1} and not summary.removed
