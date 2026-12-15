"""Tests for notes_helper.core.kept_history: undo history kept after Save (task 6.10)."""

from __future__ import annotations

from notes_helper.core.kept_history import KEPT_NOTES, KeptHistories
from notes_helper.core.tree import Tree
from test_tree import node


def _tree(text: str) -> Tree:
    return Tree([node(1, text)])


def test_a_kept_value_comes_back_while_the_note_is_as_saved() -> None:
    kept: KeptHistories[str] = KeptHistories()
    kept.put(7, _tree("a"), "Memory", "history")
    assert kept.get(7, _tree("a"), "Memory") == "history"
    assert kept.get(7, _tree("a"), "Memory") == "history"  # given back, not taken
    assert kept.get(8, _tree("a"), "Memory") is None


def test_a_changed_tree_or_title_drops_it() -> None:
    kept: KeptHistories[str] = KeptHistories()
    kept.put(7, _tree("a"), "Memory", "history")
    assert kept.get(7, _tree("changed"), "Memory") is None
    assert 7 not in kept
    assert kept.get(7, _tree("a"), "Memory") is None  # gone for good

    kept.put(7, _tree("a"), "Memory", "history")
    assert kept.get(7, _tree("a"), "Renamed") is None
    assert 7 not in kept


def test_only_the_ten_most_recently_saved_notes_keep_their_history() -> None:
    assert KEPT_NOTES == 10
    kept: KeptHistories[int] = KeptHistories()
    for note_id in range(1, 11):
        kept.put(note_id, _tree("a"), "", note_id)
    kept.put(1, _tree("a"), "", 1)  # saved again: now the most recent
    kept.put(11, _tree("a"), "", 11)
    assert len(kept) == 10
    assert 2 not in kept  # saved longest ago
    assert all(note_id in kept for note_id in (1, *range(3, 12)))


def test_drop_and_clear() -> None:
    kept: KeptHistories[str] = KeptHistories(limit=3)
    kept.put(1, _tree("a"), "", "x")
    kept.put(2, _tree("a"), "", "y")
    kept.drop(1)
    kept.drop(5)  # not kept: nothing happens
    assert 1 not in kept and 2 in kept
    kept.clear()
    assert len(kept) == 0
