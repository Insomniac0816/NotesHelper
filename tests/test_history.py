"""Tests for notes_helper.core.history: commands, undo, redo, grouping and typing.

Trees are written as outlines, as in test_tree.py.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import replace

import pytest

from notes_helper.core.blank_note import starting_tree
from notes_helper.core.history import (
    ChangeType,
    Command,
    DropBlock,
    EditSession,
    History,
    HistoryError,
    Indent,
    Insert,
    InsertMany,
    Merge,
    Move,
    MoveMany,
    Outdent,
    RemoveLine,
    Rename,
    SetContent,
    SetSourcePage,
    SetStyle,
    Split,
    _inserted,
)
from notes_helper.core.model import NodeType, Style
from notes_helper.core.tree import Tree, TreeCycleError, TreeError
from test_tree import BASIC, check, expect, make, node, outline

Ids = dict[str, int]

COMMANDS: list[tuple[str, Callable[[Ids], Command]]] = [
    ("insert", lambda ids: Insert(node(50, "X"), ids["A"], 1)),
    ("move", lambda ids: Move(ids["A"], ids["C1"])),
    ("move_many", lambda ids: MoveMany((ids["A1"], ids["C"]), ids["B"])),
    ("indent", lambda ids: Indent(ids["A2"])),
    ("outdent", lambda ids: Outdent(ids["A1"])),
    ("remove_line", lambda ids: RemoveLine(ids["A1"])),
    ("drop_block", lambda ids: DropBlock(ids["A1"])),
    ("change_type", lambda ids: ChangeType(ids["A1"], NodeType.HEADING)),
    ("set_content", lambda ids: SetContent(ids["A1"], "new text")),
    ("set_style", lambda ids: SetStyle(ids["A1"], Style(size="large", colour="red"))),
    ("set_source_page", lambda ids: SetSourcePage(ids["A1"], 7)),
    ("split", lambda ids: Split(ids["A1"], 1, -1)),
    ("merge", lambda ids: Merge(ids["A2"], ids["A1a"])),
    ("insert_many", lambda ids: InsertMany((node(50, "X"), node(51, "Y")), ids["A"], 1)),
]


class Clock:
    """A clock that only moves when the test says so, so pauses are exact."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def type_text(history: History, node_id: int, text: str, clock: Clock, gap: float = 0.1) -> None:
    """Type ``text`` at the end of the node one character at a time, ``gap`` seconds apart."""
    for char in text:
        clock.now += gap
        history.push(SetContent(node_id, history.tree[node_id].content + char))


def undo_all(history: History) -> None:
    while history.can_undo:
        history.undo()


def redo_all(history: History) -> None:
    while history.can_redo:
        history.redo()


# Single commands


@pytest.mark.parametrize(("name", "make_command"), COMMANDS, ids=[n for n, _ in COMMANDS])
def test_do_undo_redo_restores_each_tree_exactly(
    name: str, make_command: Callable[[Ids], Command]
) -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    command = make_command(ids)
    after = history.push(command)
    assert after == command.apply(tree) != tree
    assert history.tree is after
    assert history.undo_label == command.label

    assert history.undo() == tree
    check(history.tree)
    assert list(history.tree.walk()) == list(tree.walk())
    assert (history.can_undo, history.can_redo) == (False, True)
    assert history.redo_label == command.label

    assert history.redo() == after
    assert list(history.tree.walk()) == list(after.walk())
    assert (history.can_undo, history.can_redo) == (True, False)


def test_undo_and_redo_walk_back_and_forth_through_several_steps() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    trees = [tree]
    for command in [Indent(ids["A2"]), Move(ids["C"], None, 0), DropBlock(ids["B"])]:
        trees.append(history.push(command))
    assert outline(history.tree) == expect("""
        C
          C1
        A
          A1
            A1a
            A2
        """)
    for expected in reversed(trees[:-1]):
        assert history.undo() == expected
    assert not history.can_undo
    for expected in trees[1:]:
        assert history.redo() == expected
    assert not history.can_redo


def test_labels() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    assert (history.undo_label, history.redo_label) == (None, None)
    history.push(Indent(ids["A2"]))
    history.push(Move(ids["C"], None, 0, label="Drag"))
    assert history.undo_label == "Drag"
    history.undo()
    assert (history.undo_label, history.redo_label) == ("Indent", "Drag")


def test_new_command_after_undo_clears_redo() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(Indent(ids["A2"]))
    history.undo()
    history.push(Outdent(ids["A1"]))
    assert not history.can_redo
    with pytest.raises(HistoryError, match="nothing to redo"):
        history.redo()


def test_undo_or_redo_with_nothing_recorded_raises() -> None:
    history = History(Tree())
    with pytest.raises(HistoryError, match="nothing to undo"):
        history.undo()
    with pytest.raises(HistoryError, match="nothing to redo"):
        history.redo()


def test_command_that_changes_nothing_records_nothing() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(Move(ids["A"], None, 0))  # already there
    history.push(SetContent(ids["A"], "A"))
    history.push(SetStyle(ids["A"], Style()))
    history.push(ChangeType(ids["A"], NodeType.LINE))
    history.push(MoveMany((), None))
    assert history.tree == tree
    assert not history.can_undo


@pytest.mark.parametrize(
    ("command", "error"),
    [
        (Move(1, 3), TreeCycleError),  # A under its grandchild A1a
        (Indent(1), TreeError),
        (Outdent(1), TreeError),
        (DropBlock(99), TreeError),
        (Insert(node(1, "dup")), TreeError),
    ],
)
def test_failed_command_changes_neither_tree_nor_history(
    command: Command, error: type[Exception]
) -> None:
    tree, ids = make(BASIC)
    assert (ids["A"], ids["A1a"]) == (1, 3)
    history = History(tree, clock=Clock())
    history.push(Indent(ids["A2"]))
    history.push(SetContent(ids["B"], "Bee"))
    history.undo()
    before = history.tree
    with pytest.raises(error):
        history.push(command)
    assert history.tree is before
    assert (history.undo_label, history.redo_label) == ("Indent", "Typing")
    assert history.redo() == SetContent(ids["B"], "Bee").apply(before)


def test_insert_undone_and_redone_on_an_empty_tree() -> None:
    history = History(Tree())
    history.push(Insert(node(1, "first")))
    history.push(Insert(node(2, "second"), 1))
    undo_all(history)
    assert history.tree == Tree() and len(history.tree) == 0
    redo_all(history)
    assert outline(history.tree) == expect("""
        first
          second
        """)


# Grouping


def test_move_many_is_one_undo_step() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(MoveMany((ids["A1"], ids["A2"], ids["C1"]), ids["B"]))
    assert [n.content for n in history.tree.children(ids["B"])] == ["A1", "A2", "C1"]
    assert history.undo() == tree
    assert not history.can_undo


def test_group_makes_one_step_with_its_label() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(SetContent(ids["C"], "See"))
    before = history.tree
    with history.group("Make red"):
        for label in ("A", "B", "C1"):
            history.push(SetStyle(ids[label], Style(colour="red")))
        history.push(DropBlock(ids["A2"]))
        assert not history.can_undo  # undo waits for the group to end
        with pytest.raises(HistoryError, match="inside a group"):
            history.undo()
    after = history.tree
    assert history.undo_label == "Make red"
    assert history.undo() == before
    assert history.undo() == tree
    history.redo()
    assert history.redo() == after


def test_nested_groups_make_one_step_with_the_outer_label() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    with history.group("Outer"):
        history.push(Indent(ids["A2"]))
        with history.group("Inner"):
            history.push(Indent(ids["C"]))
        history.push(Outdent(ids["A1a"]))
    assert history.undo_label == "Outer"
    assert history.undo() == tree
    assert not history.can_undo


def test_group_that_changes_nothing_records_nothing() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    with history.group("Nothing"):
        pass
    with history.group("Back and forth"):
        history.push(Indent(ids["A2"]))
        history.push(Outdent(ids["A2"]))
    assert history.tree == tree
    assert not history.can_undo


def test_group_that_fails_is_rolled_back_whole() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(Indent(ids["A2"]))
    history.undo()
    with pytest.raises(TreeCycleError), history.group("Bad"):
        history.push(DropBlock(ids["C"]))
        history.push(Move(ids["A"], ids["A1"]))
    assert history.tree == tree
    assert not history.can_undo
    assert history.redo_label == "Indent"  # the redo step survives a rolled-back group
    with history.group("Good"):  # and the history still works
        history.push(DropBlock(ids["C"]))
    assert history.undo() == tree


# Typing


def test_typing_a_word_in_one_node_is_one_step() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock)
    type_text(history, ids["A1"], "notes", clock)
    assert history.tree[ids["A1"]].content == "A1notes"
    assert history.undo_label == "Typing"
    assert history.undo() == tree
    assert not history.can_undo
    assert history.redo()[ids["A1"]].content == "A1notes"


def test_a_pause_in_typing_starts_a_new_step() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock)
    type_text(history, ids["B"], "ee", clock)
    clock.now += 1.3  # longer than TYPING_PAUSE
    type_text(history, ids["B"], "pp", clock)
    assert history.undo()[ids["B"]].content == "Bee"
    assert history.undo() == tree


def test_the_pause_counts_from_the_last_keystroke() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock)
    type_text(history, ids["B"], "slowly", clock, gap=1.0)  # 6 s in all, never idle 1.2 s
    assert history.undo() == tree


def test_typing_pause_can_be_set() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock, typing_pause=5.0)
    type_text(history, ids["B"], "ab", clock, gap=3.0)
    assert history.undo() == tree


def test_each_word_is_its_own_step_with_the_spaces_after_it() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock)
    type_text(history, ids["B"], "ig  dog\nruns", clock)
    assert history.tree[ids["B"]].content == "Big  dog\nruns"
    assert history.undo()[ids["B"]].content == "Big  dog\n"
    assert history.undo()[ids["B"]].content == "Big  "
    assert history.undo() == tree


def test_deleting_does_not_end_a_word() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock)
    type_text(history, ids["B"], "ig ", clock)
    history.push(SetContent(ids["B"], "Big"))  # backspace over the space
    type_text(history, ids["B"], "ger", clock)
    assert history.undo() == tree


def test_paste_with_spaces_inside_stays_in_the_step() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    history = History(tree, clock=clock)
    type_text(history, ids["B"], "1", clock)
    history.push(SetContent(ids["B"], "B1 two three"))
    type_text(history, ids["B"], "s", clock)
    assert history.undo() == tree


@pytest.mark.parametrize(
    ("old", "new", "inserted"),
    [
        ("", "x", "x"),
        ("ab", "abc", "c"),
        ("ac", "abc", "b"),
        ("aa", "aaa", "a"),
        ("abc", "ac", ""),
        ("abc", "aXYc", "XY"),
        ("abc", "xyz", "xyz"),
        ("word", "word ", " "),
    ],
)
def test_inserted_text(old: str, new: str, inserted: str) -> None:
    assert _inserted(old, new) == inserted


def test_typing_step_ends_when_focus_leaves() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(SetContent(ids["A1"], "A1 x"))
    history.end_typing()
    history.push(SetContent(ids["A1"], "A1 xy"))
    assert history.undo()[ids["A1"]].content == "A1 x"
    assert history.undo() == tree


def test_typing_in_another_node_starts_a_new_step() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(SetContent(ids["A1"], "one"))
    history.push(SetContent(ids["A2"], "two"))
    history.push(SetContent(ids["A2"], "two!"))
    assert history.undo()[ids["A1"]].content == "one"
    assert history.undo() == tree


@pytest.mark.parametrize("between", ["command", "undo-redo", "group"])
def test_other_actions_end_the_typing_step(between: str) -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(SetContent(ids["A1"], "A1 x"))
    if between == "command":
        history.push(Indent(ids["A2"]))
    elif between == "undo-redo":
        history.undo()
        history.redo()
    else:
        with history.group("Style"):
            history.push(SetStyle(ids["A1"], Style(size="large")))
    history.push(SetContent(ids["A1"], "A1 xy"))
    assert history.undo()[ids["A1"]].content == "A1 x"


def test_typing_back_to_the_start_leaves_no_step() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(Indent(ids["A2"]))
    history.push(SetContent(ids["B"], "Bx"))
    history.push(SetContent(ids["B"], "B"))
    assert history.undo_label == "Indent"
    history.push(SetContent(ids["B"], "By"))  # a new typing step, not merged into Indent
    assert history.undo()[ids["B"]].content == "B"
    assert history.undo() == tree


def test_typing_after_a_no_op_does_not_merge_into_an_earlier_step() -> None:
    tree, ids = make(BASIC)
    history = History(tree, clock=Clock())
    history.push(Indent(ids["A2"]))
    history.push(SetContent(ids["B"], "B"))  # focus enters B, nothing typed yet
    history.push(SetContent(ids["B"], "Bx"))
    assert history.undo()[ids["B"]].content == "B"
    assert history.undo_label == "Indent"


# Random sequences


def test_random_do_undo_redo_sequences_match_a_list_of_snapshots() -> None:
    """Compare the history with the simplest model: a list of whole trees and a cursor."""
    rng = random.Random(2024)
    tree, _ = make(BASIC)
    history = History(tree, clock=Clock())
    states, at = [tree], 0
    next_id = 100
    for _ in range(3000):
        roll = rng.random()
        if roll < 0.2 and history.can_undo:
            at -= 1
            assert history.undo() == states[at]
        elif roll < 0.35 and history.can_redo:
            at += 1
            assert history.redo() == states[at]
        else:
            ids = [n.id for n in history.tree.walk()]
            target = rng.choice(ids) if ids else 0
            parent = rng.choice([None, *ids])
            command = rng.choice(
                [
                    Insert(node(next_id, str(next_id)), parent),
                    Move(target, parent),
                    MoveMany(tuple(rng.sample(ids, min(3, len(ids)))), parent),
                    Indent(target),
                    Outdent(target),
                    RemoveLine(target),
                    DropBlock(target),
                    ChangeType(target, rng.choice(list(NodeType))),
                    SetContent(target, rng.choice(["x", "y", "z"])),
                    SetStyle(target, Style(colour=rng.choice([None, "red", "blue"]))),
                ]
            )
            next_id += 1
            try:
                after = history.push(command)
            except TreeError:
                continue
            history.end_typing()
            if after != states[at]:
                del states[at + 1 :]
                states.append(after)
                at += 1
        check(history.tree)
        assert history.tree == states[at]
        assert history.can_undo == (at > 0)
        assert history.can_redo == (at < len(states) - 1)
    undo_all(history)
    assert history.tree == states[0] == tree
    redo_all(history)
    assert history.tree == states[-1]


# Edit session (Save and Cancel)


def test_save_keeps_the_edits_and_the_history() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    assert not session.changed and session.kept is None
    session.history.push(Indent(ids["A2"]))
    session.history.push(DropBlock(ids["C"]))
    session.history.undo()
    assert session.changed
    saved = session.save()
    assert saved == session.tree == session.snapshot == Indent(ids["A2"]).apply(tree)
    assert not session.changed
    # Undo and redo carry on past the Save (task 6.10).
    assert session.history.can_undo and session.history.can_redo
    assert session.kept is not None and session.kept.tree == saved


def test_cancel_restores_the_snapshot_and_clears_the_history() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    session.history.push(SetContent(ids["A1"], "typed"))
    session.history.push(MoveMany((ids["A"], ids["C"]), ids["B"]))
    session.history.push(DropBlock(ids["B"]))
    session.history.undo()
    assert session.cancel() == tree
    assert session.tree == tree
    assert not session.changed
    assert not session.history.can_undo and not session.history.can_redo


def test_cancel_after_save_goes_back_to_the_save() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    session.history.push(Indent(ids["A2"]))
    saved = session.save()
    session.history.push(DropBlock(ids["A"]))
    assert session.cancel() == saved != tree


# Undo across Save (task 6.10)


def test_undo_past_a_save_says_so_and_redo_comes_back() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    session = EditSession(tree, clock=clock)
    type_text(session.history, ids["A1"], "x", clock)
    session.history.push(Indent(ids["A2"]))
    session.save()
    session.history.push(DropBlock(ids["C"]))
    history = session.history
    assert history.undo_label == "Drop block" and not history.undo_before_save
    history.undo()
    assert history.undo_label == "Indent (before last Save)" and history.undo_before_save
    history.undo()
    assert history.undo_label == "Typing (before last Save)"
    history.undo()
    assert history.tree == tree and history.undo_label is None
    redo_all(history)
    assert history.tree == DropBlock(ids["C"]).apply(session.snapshot)


def test_typing_after_a_save_starts_a_new_step() -> None:
    tree, ids = make(BASIC)
    clock = Clock()
    session = EditSession(tree, clock=clock)
    type_text(session.history, ids["A1"], "ab", clock)
    session.save()
    type_text(session.history, ids["A1"], "cd", clock)  # no pause, still one word
    assert session.history.undo_label == "Typing"
    session.history.undo()
    assert session.tree == session.snapshot
    assert session.history.undo_label == "Typing (before last Save)"


def test_a_new_edit_after_undoing_past_a_save_clears_redo_and_stays_after_it() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    history = session.history
    history.push(Indent(ids["A2"]))
    history.push(SetStyle(ids["A1"], Style(colour="red"), label="Make red"))
    session.save()
    history.undo()
    history.push(DropBlock(ids["C"]))
    assert not history.can_redo
    assert history.undo_label == "Drop block"  # made after the Save
    history.undo()
    assert history.undo_label == "Indent (before last Save)"


def test_cancel_goes_back_to_the_last_save_with_its_history() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    session.history.push(Indent(ids["A2"]))
    saved = session.save()
    session.history.undo()  # past the Save
    session.history.push(DropBlock(ids["A"]))
    assert session.cancel() == saved
    assert session.tree == saved and not session.changed
    assert session.history.undo_label == "Indent (before last Save)"
    assert not session.history.can_redo
    session.history.undo()
    assert session.tree == tree  # undo may reach further back than Cancel


def test_a_kept_history_carries_on_in_the_next_session() -> None:
    tree, ids = make(BASIC)
    first = EditSession(tree, title="Memory")
    first.history.push(Indent(ids["A2"]))
    first.rename("Memory 2")
    first.history.push(DropBlock(ids["C"]))
    first.history.undo()
    saved = first.save()
    kept = first.kept
    assert kept is not None

    second = EditSession(saved, title="Memory 2", kept=kept)
    assert not second.changed and second.history.can_redo
    assert second.history.undo_label == "Rename (before last Save)"
    second.history.undo()
    assert second.title == "Memory" and second.changed
    second.history.redo()
    second.history.redo()  # the redo carried over too
    assert second.tree == DropBlock(ids["C"]).apply(saved)

    with pytest.raises(ValueError, match="as it was saved"):
        EditSession(tree, title="Memory 2", kept=kept)  # not the tree it was saved as


def test_new_ids_never_meet_a_node_the_kept_history_can_bring_back() -> None:
    tree, ids = make(BASIC)
    first = EditSession(tree)
    gone = first.new_id()
    first.history.push(Insert(node(gone, "pasted"), ids["A"]))
    first.history.undo()  # only the redo step knows the new node now
    saved = first.save()
    second = EditSession(saved, kept=first.kept)
    assert second.new_id() < gone


def test_renumber_follows_the_ids_storage_gives() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    new = session.new_id()
    session.history.push(Insert(node(new, "new"), ids["A"], 0))
    session.history.push(Indent(ids["A1"]))  # under the new node
    session.save()
    session.renumber({new: 90})
    assert 90 in session.tree and new not in session.tree
    assert session.tree[ids["A1"]].parent_id == 90
    assert session.snapshot == session.tree
    assert session.kept is not None and session.kept.tree == session.tree
    undo_all(session.history)
    assert session.tree == tree
    redo_all(session.history)
    assert session.tree == session.snapshot


def test_renumber_onto_an_id_the_history_knows_forgets_the_steps() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    new = session.new_id()
    session.history.push(DropBlock(ids["C1"]))
    session.history.push(Insert(node(new, "new"), ids["A"], 0))
    saved = session.save()
    # Storage reused the dropped node's id for the new one: they could meet in a tree.
    session.renumber({new: ids["C1"]})
    assert session.tree[ids["C1"]].content == "new"
    assert not session.history.can_undo and not session.history.can_redo
    assert session.kept is not None and not session.kept.undo
    assert len(session.tree) == len(saved)


def test_history_cannot_be_cleared_inside_a_group() -> None:
    tree, ids = make(BASIC)
    session = EditSession(tree)
    with session.history.group("Edit"):
        session.history.push(Indent(ids["A2"]))
        with pytest.raises(HistoryError):
            session.save()
    assert session.history.can_undo


# The note title and the nodes are independent (changed after task 4.6)


def _titled(clock: Clock | None = None) -> EditSession:
    """A note "Untitled note" whose first chapter (id 1) reads the same, with a block
    under it (id 2), and a second chapter "Methods" (id 3)."""
    chapter = replace(
        next(starting_tree(1).walk()), id=1, type=NodeType.CHAPTER, content="Untitled note"
    )
    tree = Tree(
        [
            chapter,
            replace(chapter, id=2, parent_id=1, type=NodeType.BLOCK, content=""),
            replace(chapter, id=3, position=1, content="Methods"),
        ]
    )
    return EditSession(tree, title="Untitled note", clock=clock or Clock())


def test_typing_in_a_chapter_that_reads_as_the_title_does_not_rename() -> None:
    clock = Clock()
    session = _titled(clock)
    for text in ("", "C", "Ch", "Chapter 1"):
        session.push(SetContent(1, text))
        clock.now += 0.1
    assert session.tree[1].content == "Chapter 1" and session.title == "Untitled note"
    session.push(SetContent(3, "Untitled note"))  # nor does a chapter typed to match it
    assert session.title == "Untitled note"


def test_splits_merges_and_type_changes_leave_the_title() -> None:
    session = _titled()
    session.push(SetContent(1, "Cells and tissues"))
    session.push(Split(1, 5, -9))
    session.push(Merge(-9, 1))
    session.push(ChangeType(1, NodeType.HEADING))
    session.push(Indent(3))
    assert session.title == "Untitled note"


def test_renaming_changes_no_node_and_is_one_undo_step() -> None:
    session = _titled()
    before = session.tree
    assert session.rename("  Cell\nbiology ")
    assert session.title == "Cell biology" and session.tree == before  # the chapter stays
    assert session.changed and session.history.undo_label == "Rename"
    session.history.undo()
    assert session.title == "Untitled note" and not session.changed
    session.history.redo()
    assert session.title == "Cell biology"
    assert not session.rename("   ") and session.title == "Cell biology"  # blank: no change
    assert session.history.undo_label == "Rename" and len(session.history._undo) == 1


def test_a_rename_command_keeps_the_tree() -> None:
    session = _titled()
    assert Rename("Genetics").apply(session.tree) == session.tree
