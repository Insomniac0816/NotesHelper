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
- The history also holds the note's title, so renaming the note (``Rename``) is undone
  and redone like any edit, together with the chapter node that repeats the title.
  The link goes both ways: in an ``EditSession``, changing that chapter's text renames
  the note in the same step (``EditSession.title_chapter``).
- ``EditSession`` is edit mode: Save keeps the tree and title, Cancel goes back to the
  snapshot taken on entry, and both clear the history. It also keeps one empty block in
  a note that would otherwise have no nodes, and hands out ids for new nodes.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from notes_helper.core import tree as ops
from notes_helper.core.editing import EditSummary, edit_summary, one_line
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.outline import same_title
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

    def apply_note(self, tree: Tree, title: str) -> tuple[Tree, str]:
        """The tree and the note title after the edit. Most commands leave the title."""
        return self.apply(tree), title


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
    """Replace a node's whole text. Pushed on each keystroke; see ``History`` for merging.
    With ``renames``, the node is the chapter holding the note's title, and the title
    follows its text (a blank text keeps the title it had)."""

    node_id: int
    content: str
    label: str = "Typing"
    renames: bool = False

    def apply(self, tree: Tree) -> Tree:
        return ops.set_content(tree, self.node_id, self.content)

    def apply_note(self, tree: Tree, title: str) -> tuple[Tree, str]:
        after = self.apply(tree)
        return after, (one_line(self.content) or title) if self.renames else title


@dataclass(frozen=True)
class Split(Command):
    """Enter: cut the node's text at ``at``; the rest becomes new node ``new_id``."""

    node_id: int
    at: int
    new_id: int
    label: str = "Split"

    def apply(self, tree: Tree) -> Tree:
        return ops.split(tree, self.node_id, self.at, self.new_id)


@dataclass(frozen=True)
class Merge(Command):
    """Backspace at the start of a node: join it onto the end of ``into_id``."""

    node_id: int
    into_id: int
    label: str = "Merge"

    def apply(self, tree: Tree) -> Tree:
        return ops.merge(tree, self.node_id, self.into_id)


@dataclass(frozen=True)
class InsertMany(Command):
    """Several new nodes side by side, as one step (a multi-line paste)."""

    nodes: tuple[Node, ...]
    parent_id: int | None = None
    index: int | None = None
    label: str = "Paste"

    def apply(self, tree: Tree) -> Tree:
        return ops.insert_many(tree, self.nodes, self.parent_id, self.index)


@dataclass(frozen=True)
class Rename(Command):
    """Rename the note from ``previous`` to ``title``. A chapter node whose text reads
    as the previous title (the one the reader hides) is renamed with it, so the two
    never drift apart. A title that is blank once trimmed changes nothing."""

    title: str
    previous: str
    label: str = "Rename"

    def apply(self, tree: Tree) -> Tree:
        title = one_line(self.title)
        if not title:
            return tree
        for node in tree.walk():
            if node.type is NodeType.CHAPTER and same_title(node.content, self.previous):
                tree = ops.set_content(tree, node.id, title)
        return tree

    def apply_note(self, tree: Tree, title: str) -> tuple[Tree, str]:
        new_title = one_line(self.title)
        if not new_title:
            return tree, title
        return self.apply(tree), new_title


@dataclass(frozen=True)
class TitleFollows(Command):
    """``command``, and if it changes the text of chapter ``chapter_id`` (the one holding
    the note's title: a split, a merge, a paste), the title follows that text. A blank
    text keeps the title it had."""

    command: Command
    chapter_id: int

    @property
    def label(self) -> str:
        return self.command.label

    def apply(self, tree: Tree) -> Tree:
        return self.command.apply(tree)

    def apply_note(self, tree: Tree, title: str) -> tuple[Tree, str]:
        after, title = self.command.apply_note(tree, title)
        if self.chapter_id not in after or after[self.chapter_id].type is not NodeType.CHAPTER:
            return after, title
        text = after[self.chapter_id].content
        if self.chapter_id in tree and tree[self.chapter_id].content == text:
            return after, title  # its text did not change: nothing to follow
        return after, one_line(text) or title


def title_chapter(tree: Tree, title: str) -> int | None:
    """The chapter holding the note's title: the first chapter whose text reads as
    ``title``, or None."""
    for node in tree.walk():
        if node.type is NodeType.CHAPTER and same_title(node.content, title):
            return node.id
    return None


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
    title_undo: str | None = None  # the title before the step, if the step changed it
    title_redo: str | None = None  # the title after the step, if the step changed it

    @classmethod
    def between(
        cls, label: str, before: Tree, after: Tree, title_before: str, title_after: str
    ) -> _Step:
        renamed = title_before != title_after
        return cls(
            label,
            undo=diff(after, before),
            redo=diff(before, after),
            title_undo=title_before if renamed else None,
            title_redo=title_after if renamed else None,
        )

    def then(self, later: _Step) -> _Step:
        """This step followed by ``later``, as one step with this step's label."""
        return _Step(
            self.label,
            undo={**later.undo, **self.undo},  # this step's "before" wins
            redo={**self.redo, **later.redo},  # the later step's "after" wins
            title_undo=self.title_undo if self.title_undo is not None else later.title_undo,
            title_redo=later.title_redo if later.title_redo is not None else self.title_redo,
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
        title: str = "",
        clock: Callable[[], float] = time.monotonic,
        typing_pause: float = TYPING_PAUSE,
    ) -> None:
        self._tree = tree
        self._title = title
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []
        self._clock = clock
        self._typing_pause = typing_pause
        self._typing_node: int | None = None  # SetContent on it merges into the top step
        self._typed_at = 0.0  # clock time of the last keystroke in that step
        self._word_ended = False  # that keystroke typed a space or newline
        self._group_start: Tree | None = None
        self._group_title = ""
        self._group_redo: list[_Step] = []  # restored if the group fails
        self._group_label = ""
        self._group_depth = 0

    @property
    def tree(self) -> Tree:
        return self._tree

    @property
    def title(self) -> str:
        """The note's title as it is now."""
        return self._title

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
        before, title_before = self._tree, self._title
        after, title_after = command.apply_note(before, title_before)
        now = self._clock()
        typing = command.node_id if isinstance(command, SetContent) else None
        # self._typing_node is only set while the top undo step is typing into it.
        merge = (
            typing is not None
            and typing == self._typing_node
            and now - self._typed_at <= self._typing_pause
        )
        if after == before and title_after == title_before:
            if not merge:
                self._typing_node = None
            return before
        self._tree, self._title = after, title_after
        self._redo.clear()
        if self._group_depth:
            return after
        inserted = ""
        if typing is not None:
            inserted = _inserted(before[typing].content, after[typing].content)
            if self._word_ended and inserted and not inserted[0].isspace():
                merge = False  # the first letter of a new word
        step = _Step.between(command.label, before, after, title_before, title_after)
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
            self._group_title = self._title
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
            self._tree, self._title = start, self._group_title
            self._redo = redo
        elif self._tree != start or self._title != self._group_title:
            self._undo.append(
                _Step.between(self._group_label, start, self._tree, self._group_title, self._title)
            )

    def undo(self) -> Tree:
        """Revert the last step and return the tree. Raises ``HistoryError`` if there is
        none, or inside a group."""
        if not self.can_undo:
            raise HistoryError("nothing to undo" if not self._group_depth else "inside a group")
        self.end_typing()
        step = self._undo.pop()
        self._tree = patch(self._tree, step.undo)
        if step.title_undo is not None:
            self._title = step.title_undo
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
        if step.title_redo is not None:
            self._title = step.title_redo
        self._undo.append(step)
        return self._tree

    def clear(self, tree: Tree | None = None, title: str | None = None) -> None:
        """Forget all steps, and start again from ``tree`` and ``title`` if given."""
        if self._group_depth:
            raise HistoryError("cannot clear the history inside a group")
        if tree is not None:
            self._tree = tree
        if title is not None:
            self._title = title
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


def blank_block(node_id: int, note_id: int) -> Node:
    """An empty block the student wrote: where to type in a note with no other nodes."""
    return Node(
        id=node_id,
        note_id=note_id,
        parent_id=None,
        position=0,
        type=NodeType.BLOCK,
        content="",
        style=Style(),
        source_page=None,
        image_path=None,
    )


class EditSession:
    """Edit mode for one note: a snapshot taken on entry and the history of edits since.

    Save keeps the edited tree and title, Cancel restores the snapshot; both clear the
    history, so undo never reaches back past an earlier Save or Cancel. Writing the result
    to the database (and autosaving drafts) is up to the caller.

    There is always somewhere to type: a note with no nodes gets one empty block, and an
    edit pushed through ``push`` that would leave no nodes leaves one empty block instead,
    in the same undo step. The block a note with no nodes starts with is not a change:
    leaving it untouched, the session has nothing to save.

    The chapter holding the note's title (``title_chapter``) is linked to it both ways:
    renaming the note renames the chapter, and changing the chapter's text renames the
    note, in the same undo step. The link is to the node, so it holds while the text is
    typed letter by letter; a cleared chapter keeps the last title.

    New nodes take ids from ``new_id``: negative numbers, so they never meet a stored
    node's id. Storage gives them real ids on Save. ``draft`` (a tree and title autosaved
    earlier) resumes an edit session that was never saved or cancelled; Cancel still
    goes back to the snapshot.
    """

    def __init__(
        self,
        tree: Tree,
        *,
        title: str = "",
        note_id: int | None = None,
        draft: tuple[Tree, str] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._snapshot = tree
        self._snapshot_title = title
        self._note_id = note_id if note_id is not None else tree.note_id
        start_tree, start_title = draft if draft is not None else (tree, title)
        ids = [n.id for n in tree.walk()] + [n.id for n in start_tree.walk()]
        self._last_id = min([0, *ids])
        start_tree = self._with_block(start_tree)
        # With a draft, what was saved is the baseline: an empty block of its own would
        # count as a change.
        self._start = start_tree if draft is None else tree
        self.history = History(start_tree, title=start_title, clock=clock)
        self._title_chapter = title_chapter(start_tree, start_title)

    def new_id(self) -> int:
        """An id for a new node, unused in this session."""
        self._last_id -= 1
        return self._last_id

    @property
    def note_id(self) -> int | None:
        return self._note_id

    @property
    def snapshot(self) -> Tree:
        """The tree as it was on entering edit mode (or at the last Save)."""
        return self._snapshot

    @property
    def snapshot_title(self) -> str:
        return self._snapshot_title

    @property
    def tree(self) -> Tree:
        return self.history.tree

    @property
    def title(self) -> str:
        return self.history.title

    @property
    def changed(self) -> bool:
        """True if the tree or the title differs from the snapshot."""
        return self.history.tree != self._start or self.history.title != self._snapshot_title

    def summary(self) -> EditSummary:
        """What differs from the saved note. The empty block a note with no nodes starts
        with is not counted until something is typed in it."""
        tree, start = self.history.tree, self._start
        summary = edit_summary(self._snapshot, tree)
        blank = {
            i
            for i in summary.added
            if i in start and i not in self._snapshot and tree[i] == start[i]
        }
        if not blank:
            return summary
        return EditSummary(summary.added - blank, summary.edited, summary.removed)

    @property
    def title_chapter(self) -> int | None:
        """The id of the chapter holding the note's title, if it has one: the same node
        for as long as it is a chapter in the tree (an undo can bring it back), else the
        first chapter that reads as the title."""
        tree, chapter_id = self.history.tree, self._title_chapter
        if (
            chapter_id is not None
            and chapter_id in tree
            and tree[chapter_id].type is NodeType.CHAPTER
        ):
            return chapter_id
        found = title_chapter(tree, self.history.title)
        if found is not None:
            self._title_chapter = found
        return found

    def _linked(self, command: Command) -> Command:
        """``command``, with the note's title following the title chapter's text."""
        chapter_id = self.title_chapter
        if chapter_id is None or isinstance(command, Rename | TitleFollows):
            return command
        if isinstance(command, SetContent):  # kept as is, so typing still merges
            return replace(command, renames=command.node_id == chapter_id)
        return TitleFollows(command, chapter_id)

    def push(self, command: Command) -> Tree:
        """Apply the command as one undo step, keeping one empty block if it would leave
        the note with no nodes. Returns the new tree."""
        command = self._linked(command)
        history = self.history
        if len(command.apply(history.tree)) or not len(history.tree):
            return history.push(command)
        with history.group(command.label):
            history.push(command)
            history.push(Insert(self._blank()))
        return history.tree

    def push_all(self, label: str, commands: list[Command]) -> Tree:
        """Apply several commands as one undo step (an edit on a selection). If any
        raises ``TreeError``, none applies."""
        if len(commands) == 1:
            return self.push(commands[0])
        with self.history.group(label):
            for command in commands:
                self.push(command)
        return self.history.tree

    def rename(self, title: str) -> bool:
        """Rename the note as one undo step. A blank title changes nothing. True if the
        title changed."""
        before = self.title
        self.push(Rename(title, before))
        return self.title != before

    def _blank(self) -> Node:
        if self._note_id is None:
            raise HistoryError("the session needs a note id to add an empty block")
        return blank_block(self.new_id(), self._note_id)

    def _with_block(self, tree: Tree) -> Tree:
        return tree if len(tree) else ops.insert(tree, self._blank())

    def save(self) -> Tree:
        """Keep the edits and clear the history. Returns the tree to store."""
        tree = self.history.tree
        self.history.clear()
        self._snapshot = self._start = tree
        self._snapshot_title = self.history.title
        return tree

    def cancel(self) -> Tree:
        """Throw away the edits and clear the history. Returns the snapshot."""
        self.history.clear(self._with_block(self._snapshot), self._snapshot_title)
        self._start = self.history.tree
        return self._snapshot
