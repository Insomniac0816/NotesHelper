"""Undo and redo for edits to one note's tree. Must not import Qt.

Every edit is a ``Command``: a small object that names a tree operation and its
arguments. ``History.push`` applies it and records one undo step. A step keeps only
the nodes that changed (before and after), so long histories of a large note stay
small, and undo and redo restore the tree exactly.

- ``History.group`` makes several commands one undo step (a multi-node edit).
- Consecutive ``SetContent`` commands on the same node merge into one step, so typing
  is undone a burst at a time. A new step starts after a pause (``TYPING_PAUSE``), when
  a new word starts after a space or newline, after ``end_typing`` (the text box loses
  focus), and after any other command, undo or redo.
- ``EditSession`` is edit mode: Save keeps the tree, Cancel goes back to the snapshot
  taken on entry, and both clear the history.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from notes_helper.core import tree as ops
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Changes, Tree, diff, patch

TYPING_PAUSE = 1.2
"""Seconds without typing after which the next keystroke starts a new undo step."""


class HistoryError(RuntimeError):
    """Undo or redo was asked for when it cannot run (nothing to undo, inside a group)."""


# Commands


class Command(ABC):
    """One edit to the tree."""

    @property
    @abstractmethod
    def label(self) -> str:
        """Short description for the Undo and Redo menu items, e.g. "Indent"."""

    @abstractmethod
    def apply(self, tree: Tree) -> Tree:
        """The tree after the edit. Raises ``TreeError`` if it does not apply."""


@dataclass(frozen=True)
class Insert(Command):
    node: Node
    parent_id: int | None = None
    index: int | None = None
    label: str = "Insert"

    def apply(self, tree: Tree) -> Tree:
        return ops.insert(tree, self.node, self.parent_id, self.index)


@dataclass(frozen=True)
class Move(Command):
    node_id: int
    parent_id: int | None
    index: int | None = None
    label: str = "Move"

    def apply(self, tree: Tree) -> Tree:
        return ops.move(tree, self.node_id, self.parent_id, self.index)


@dataclass(frozen=True)
class MoveMany(Command):
    """Move several nodes as one step; see ``tree.move_many``."""

    node_ids: tuple[int, ...]
    parent_id: int | None
    index: int | None = None
    label: str = "Move"

    def apply(self, tree: Tree) -> Tree:
        return ops.move_many(tree, self.node_ids, self.parent_id, self.index)


@dataclass(frozen=True)
class Indent(Command):
    node_id: int
    label: str = "Indent"

    def apply(self, tree: Tree) -> Tree:
        return ops.indent(tree, self.node_id)


@dataclass(frozen=True)
class Outdent(Command):
    node_id: int
    label: str = "Outdent"

    def apply(self, tree: Tree) -> Tree:
        return ops.outdent(tree, self.node_id)


@dataclass(frozen=True)
class RemoveLine(Command):
    node_id: int
    label: str = "Remove line"

    def apply(self, tree: Tree) -> Tree:
        return ops.remove_line(tree, self.node_id)


@dataclass(frozen=True)
class DropBlock(Command):
    node_id: int
    label: str = "Drop block"

    def apply(self, tree: Tree) -> Tree:
        return ops.drop_block(tree, self.node_id)


@dataclass(frozen=True)
class ChangeType(Command):
    node_id: int
    type: NodeType
    label: str = "Change type"

    def apply(self, tree: Tree) -> Tree:
        return ops.change_type(tree, self.node_id, self.type)


@dataclass(frozen=True)
class SetContent(Command):
    """Replace a node's whole text. Pushed on each keystroke; see ``History`` for merging."""

    node_id: int
    content: str
    label: str = "Typing"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_content(tree, self.node_id, self.content)


@dataclass(frozen=True)
class SetStyle(Command):
    node_id: int
    style: Style
    label: str = "Change style"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_style(tree, self.node_id, self.style)


# History


@dataclass(frozen=True)
class _Step:
    label: str
    undo: Changes  # applied to the tree after the step, gives the tree before it
    redo: Changes  # applied to the tree before the step, gives the tree after it

    @classmethod
    def between(cls, label: str, before: Tree, after: Tree) -> _Step:
        return cls(label, undo=diff(after, before), redo=diff(before, after))

    def then(self, later: _Step) -> _Step:
        """This step followed by ``later``, as one step with this step's label."""
        return _Step(
            self.label,
            undo={**later.undo, **self.undo},  # this step's "before" wins
            redo={**self.redo, **later.redo},  # the later step's "after" wins
        )


class History:
    """The undo and redo stacks for one tree, and the tree as it is now.

    ``clock`` gives the time in seconds (tests pass their own); ``typing_pause`` is the
    idle time after which typing starts a new step.
    """

    def __init__(
        self,
        tree: Tree,
        *,
        clock: Callable[[], float] = time.monotonic,
        typing_pause: float = TYPING_PAUSE,
    ) -> None:
        self._tree = tree
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []
        self._clock = clock
        self._typing_pause = typing_pause
        self._typing_node: int | None = None  # SetContent on it merges into the top step
        self._typed_at = 0.0  # clock time of the last keystroke in that step
        self._word_ended = False  # that keystroke typed a space or newline
        self._group_start: Tree | None = None
        self._group_redo: list[_Step] = []  # restored if the group fails
        self._group_label = ""
        self._group_depth = 0

    @property
    def tree(self) -> Tree:
        return self._tree

    @property
    def can_undo(self) -> bool:
        return bool(self._undo) and not self._group_depth

    @property
    def can_redo(self) -> bool:
        return bool(self._redo) and not self._group_depth

    @property
    def undo_label(self) -> str | None:
        """Label of the step Undo would revert, e.g. "Indent"; None if there is none."""
        return self._undo[-1].label if self._undo else None

    @property
    def redo_label(self) -> str | None:
        return self._redo[-1].label if self._redo else None

    def push(self, command: Command) -> Tree:
        """Apply the command and record it, clearing the redo stack. Returns the new tree.

        A command that changes nothing records nothing. If the command raises
        (``TreeError``), the tree and the history stay as they were.
        """
        before = self._tree
        after = command.apply(before)
        now = self._clock()
        typing = command.node_id if isinstance(command, SetContent) else None
        # self._typing_node is only set while the top undo step is typing into it.
        merge = (
            typing is not None
            and typing == self._typing_node
            and now - self._typed_at <= self._typing_pause
        )
        if after == before:
            if not merge:
                self._typing_node = None
            return before
        self._tree = after
        self._redo.clear()
        if self._group_depth:
            return after
        inserted = ""
        if typing is not None:
            inserted = _inserted(before[typing].content, after[typing].content)
            if self._word_ended and inserted and not inserted[0].isspace():
                merge = False  # the first letter of a new word
        step = _Step.between(command.label, before, after)
        if merge:
            step = self._undo.pop().then(step)
            if all(step.undo.get(i) == node for i, node in step.redo.items()):
                self._typing_node = None  # typed back to the text the step started from
                return after
        self._undo.append(step)
        self._typing_node = typing
        self._typed_at = now
        self._word_ended = inserted[-1:].isspace()
        return after

    def end_typing(self) -> None:
        """Stop merging text edits into the current step (call when focus leaves a node)."""
        self._typing_node = None

    @contextmanager
    def group(self, label: str) -> Iterator[None]:
        """Record every command pushed inside the block as one undo step.

        Groups can nest; the outermost one makes the step and gives the label. If the
        block raises, the tree goes back to how it was before the outermost group and
        nothing is recorded.
        """
        if not self._group_depth:
            self._group_start = self._tree
            self._group_redo = list(self._redo)
            self._group_label = label
            self.end_typing()
        self._group_depth += 1
        try:
            yield
        except BaseException:
            self._group_depth -= 1
            if not self._group_depth:
                self._end_group(record=False)
            raise
        self._group_depth -= 1
        if not self._group_depth:
            self._end_group(record=True)

    def _end_group(self, *, record: bool) -> None:
        start, self._group_start = self._group_start, None
        assert start is not None
        self.end_typing()
        redo, self._group_redo = self._group_redo, []
        if not record:
            self._tree = start
            self._redo = redo
        elif self._tree != start:
            self._undo.append(_Step.between(self._group_label, start, self._tree))

    def undo(self) -> Tree:
        """Revert the last step and return the tree. Raises ``HistoryError`` if there is
        none, or inside a group."""
        if not self.can_undo:
            raise HistoryError("nothing to undo" if not self._group_depth else "inside a group")
        self.end_typing()
        step = self._undo.pop()
        self._tree = patch(self._tree, step.undo)
        self._redo.append(step)
        return self._tree

    def redo(self) -> Tree:
        """Apply the last undone step again and return the tree. Raises ``HistoryError``
        if there is none, or inside a group."""
        if not self.can_redo:
            raise HistoryError("nothing to redo" if not self._group_depth else "inside a group")
        self.end_typing()
        step = self._redo.pop()
        self._tree = patch(self._tree, step.redo)
        self._undo.append(step)
        return self._tree

    def clear(self, tree: Tree | None = None) -> None:
        """Forget all steps, and start again from ``tree`` if one is given."""
        if self._group_depth:
            raise HistoryError("cannot clear the history inside a group")
        if tree is not None:
            self._tree = tree
        self._undo.clear()
        self._redo.clear()
        self.end_typing()


def _inserted(old: str, new: str) -> str:
    """The text typed or pasted to turn ``old`` into ``new`` ("" for a deletion)."""
    shorter = min(len(old), len(new))
    start = 0  # length of the common prefix
    while start < shorter and old[start] == new[start]:
        start += 1
    end = 0  # length of the common suffix, not overlapping the prefix
    while end < shorter - start and old[-1 - end] == new[-1 - end]:
        end += 1
    return new[start : len(new) - end]


class EditSession:
    """Edit mode for one note: a snapshot taken on entry and the history of edits since.

    Save keeps the edited tree and Cancel restores the snapshot; both clear the history,
    so undo never reaches back past an earlier Save or Cancel. Writing the result to the
    database (and autosaving drafts) is up to the caller.
    """

    def __init__(self, tree: Tree, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._snapshot = tree
        self.history = History(tree, clock=clock)

    @property
    def snapshot(self) -> Tree:
        """The tree as it was on entering edit mode."""
        return self._snapshot

    @property
    def tree(self) -> Tree:
        return self.history.tree

    @property
    def changed(self) -> bool:
        """True if the tree differs from the snapshot."""
        return self.history.tree != self._snapshot

    def save(self) -> Tree:
        """Keep the edits and clear the history. Returns the tree to store."""
        tree = self.history.tree
        self.history.clear()
        self._snapshot = tree
        return tree

    def cancel(self) -> Tree:
        """Throw away the edits and clear the history. Returns the snapshot."""
        self.history.clear(self._snapshot)
        return self._snapshot
