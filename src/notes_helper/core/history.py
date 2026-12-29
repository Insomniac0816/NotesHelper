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
  and redone like any edit. The title and the nodes are independent: renaming the note
  changes no node, and no node's text renames the note (even a chapter that reads the
  same).
- Save keeps the history (task 6.10): ``History.mark_save`` remembers where the last Save
  was, and an undo that steps back past it says so in its label ("Typing (before last
  Save)"). ``History.keep`` gives the history as it is (``SavedHistory``), to carry on
  with the next time the note is edited, and ``History.renumber`` follows the real ids
  new nodes get when they are stored.
- ``EditSession`` is edit mode: Save keeps the tree and title. It also keeps one empty
  block in a note that would otherwise have no nodes, and hands out ids for new
  nodes.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace

from notes_helper.core import tree as ops
from notes_helper.core.editing import EditSummary, edit_summary, one_line
from notes_helper.core.links import (
    LinkTarget,
    follow_titles,
    outside_targets,
    refreshed,
    repointed,
)
from notes_helper.core.marks import Marks
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Changes, Tree, diff, patch

TYPING_PAUSE = 1.2
"""Seconds without typing after which the next keystroke starts a new undo step."""

BEFORE_SAVE = " (before last Save)"
"""Added to the label of an undo step that would go back past the last Save."""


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
    ``marks``: the formatting of the new text, or None to move the old along."""

    node_id: int
    content: str
    label: str = "Typing"
    marks: Marks | None = None

    def apply(self, tree: Tree) -> Tree:
        return ops.set_content(tree, self.node_id, self.content, self.marks)


@dataclass(frozen=True)
class SetTable(Command):
    """A table's rows, columns, column widths or header row changed (task 6.9): ``content``
    is the new JSON. Never merged with typing: each structural change is an undo step of its own.
    Typing in a cell is a ``SetContent``, merged like any typing."""

    node_id: int
    content: str
    label: str = "Change table"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_content(tree, self.node_id, self.content)


@dataclass(frozen=True)
class SetEquation(Command):
    """An equation's LaTeX source changed in the equation editor (task 7.24). Never merged
    with typing: each confirmed edit is an undo step of its own."""

    node_id: int
    content: str
    label: str = "Edit equation"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_content(tree, self.node_id, self.content)


@dataclass(frozen=True)
class SetGraph(Command):
    """A graph changed in the graph sketcher (task 8.10), or a chart (task
    9.21) or a diagram (task 9.25) in its pop-up: one undo step, however many changes were made
    there."""

    node_id: int
    graph: str
    label: str = "Edit graph"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_graph(tree, self.node_id, self.graph)


@dataclass(frozen=True)
class SetSourcePage(Command):
    """The page of the original PDF a node is linked to (task 8.16); None unlinks it."""

    node_id: int
    page: int | None
    label: str = "Link to PDF page"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_source_page(tree, self.node_id, self.page)


@dataclass(frozen=True)
class MakeEquation(Command):
    """A picture or a text row turned into an equation holding ``source`` (task 7.24)."""

    node_id: int
    source: str
    label: str = "Type equation"

    def apply(self, tree: Tree) -> Tree:
        return ops.make_equation(tree, self.node_id, self.source)


@dataclass(frozen=True)
class SetMarks(Command):
    """Bold, italic, code or formula on or off: a node's formatting, its text unchanged.
    Never merged with typing: a format change is an undo step of its own."""

    node_id: int
    marks: Marks
    label: str = "Format"

    def apply(self, tree: Tree) -> Tree:
        return ops.set_marks(tree, self.node_id, self.marks)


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
class InsertTree(Command):
    """New nodes with their children, as one step (pasted rows, task 6.5). See
    ``tree.insert_tree``."""

    nodes: tuple[Node, ...]
    parent_id: int | None = None
    index: int | None = None
    label: str = "Paste"

    def apply(self, tree: Tree) -> Tree:
        return ops.insert_tree(tree, self.nodes, self.parent_id, self.index)


@dataclass(frozen=True)
class Rename(Command):
    """Rename the note to ``title``, on one line. No node changes, not even a chapter
    that reads as the old title. A title that is blank once trimmed changes nothing."""

    title: str
    label: str = "Rename"

    def apply(self, tree: Tree) -> Tree:
        return tree

    def apply_note(self, tree: Tree, title: str) -> tuple[Tree, str]:
        return tree, one_line(self.title) or title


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

    def renumbered(self, ids: Mapping[int, int]) -> _Step:
        return replace(
            self, undo=_renumber_changes(self.undo, ids), redo=_renumber_changes(self.redo, ids)
        )

    def node_ids(self) -> Iterator[int]:
        for changes in (self.undo, self.redo):
            for node_id, node in changes.items():
                yield node_id
                if node is not None and node.parent_id is not None:
                    yield node.parent_id

    def then(self, later: _Step) -> _Step:
        """This step followed by ``later``, as one step with this step's label."""
        return _Step(
            self.label,
            undo={**later.undo, **self.undo},  # this step's "before" wins
            redo={**self.redo, **later.redo},  # the later step's "after" wins
            title_undo=self.title_undo if self.title_undo is not None else later.title_undo,
            title_redo=later.title_redo if later.title_redo is not None else self.title_redo,
        )


def _renumber_node(node: Node, ids: Mapping[int, int]) -> Node:
    parent_id = node.parent_id
    new_parent = None if parent_id is None else ids.get(parent_id, parent_id)
    marks = repointed(node.marks, ids)
    if node.id not in ids and new_parent == parent_id and marks == node.marks:
        return node
    return replace(node, id=ids.get(node.id, node.id), parent_id=new_parent, marks=marks)


def _renumber_changes(changes: Changes, ids: Mapping[int, int]) -> Changes:
    return {
        ids.get(node_id, node_id): None if node is None else _renumber_node(node, ids)
        for node_id, node in changes.items()
    }


def renumbered(tree: Tree, ids: Mapping[int, int]) -> Tree:
    """The tree with its node ids changed as ``ids`` says (old id: new id)."""
    if not ids:
        return tree
    return Tree(_renumber_node(node, ids) for node in tree.walk())


@dataclass(frozen=True)
class SavedHistory:
    """A note's history as it was at a Save, to carry on with when the note is edited
    again (task 6.10). ``tree`` and ``title`` are the note as saved."""

    tree: Tree
    title: str
    undo: tuple[_Step, ...]
    redo: tuple[_Step, ...]
    saved_depth: int  # the undo steps made before the last Save

    def lowest_id(self) -> int:
        """The lowest node id the history knows, or 0 if none is below it: new nodes
        take ids below it so they never meet a node an undo or redo brings back."""
        ids = [n.id for n in self.tree.walk()]
        ids += [i for step in (*self.undo, *self.redo) for i in step.node_ids()]
        return min([0, *ids])

    def outside_links(self) -> set[int]:
        """The rows that links in it lead to and that are not its own (task 9.9)."""
        steps = [c for step in (*self.undo, *self.redo) for c in (step.undo, step.redo)]
        nodes = [*self.tree.walk(), *(n for c in steps for n in c.values() if n is not None)]
        return outside_targets(nodes)


def relinked(saved: SavedHistory, found: Mapping[int, LinkTarget]) -> SavedHistory:
    """A kept history with its links to rows of other notes as those are now (task 9.9): they
    may have been renamed, or be back under another id, since it was kept."""
    if not found:
        return saved

    def fresh(changes: Changes) -> Changes:
        return {i: None if n is None else refreshed(n, found) for i, n in changes.items()}

    return replace(
        saved,
        tree=Tree(refreshed(node, found) for node in saved.tree.walk()),
        undo=tuple(replace(s, undo=fresh(s.undo), redo=fresh(s.redo)) for s in saved.undo),
        redo=tuple(replace(s, undo=fresh(s.undo), redo=fresh(s.redo)) for s in saved.redo),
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
        self._saved_depth = 0  # undo steps made before the last Save (task 6.10)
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
        """Label of the step Undo would revert, e.g. "Indent"; None if there is none.
        A step made before the last Save says so: "Indent (before last Save)"."""
        if not self._undo:
            return None
        return self._undo[-1].label + (BEFORE_SAVE if self.undo_before_save else "")

    @property
    def undo_before_save(self) -> bool:
        """True if Undo would go back past the last Save."""
        return 0 < len(self._undo) <= self._saved_depth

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
        after = follow_titles(before, after)  # links to what changed, in the same step (9.9)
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
        self._record(step)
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
            self._record(
                _Step.between(self._group_label, start, self._tree, self._group_title, self._title)
            )

    def _record(self, step: _Step) -> None:
        """A new undo step. Made after undoing past the last Save, it is not before that
        Save; the steps still below it are."""
        self._saved_depth = min(self._saved_depth, len(self._undo))
        self._undo.append(step)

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
        self._saved_depth = 0
        self.end_typing()

    def mark_save(self) -> None:
        """The note was saved as it is now: undoing the steps made so far goes back past
        a Save. The next keystroke starts a new step."""
        if self._group_depth:
            raise HistoryError("cannot save inside a group")
        self.end_typing()
        self._saved_depth = len(self._undo)

    def keep(self) -> SavedHistory:
        """The history as it is now, to carry on with later (``resume``)."""
        if self._group_depth:
            raise HistoryError("cannot keep the history inside a group")
        return SavedHistory(
            self._tree, self._title, tuple(self._undo), tuple(self._redo), self._saved_depth
        )

    def resume(self, saved: SavedHistory) -> None:
        """Carry on from a kept history: its tree, title, steps and last Save."""
        if self._group_depth:
            raise HistoryError("cannot resume a history inside a group")
        self._tree, self._title = saved.tree, saved.title
        self._undo, self._redo = list(saved.undo), list(saved.redo)
        self._saved_depth = saved.saved_depth
        self.end_typing()

    def renumber(self, ids: Mapping[int, int]) -> bool:
        """Nodes stored on Save got real ids (old id: new id): follow them in the tree
        and in every step, so undo and redo still apply.

        Storage can give a new node the id of a node it deleted earlier. If the steps
        still know that node, the two could meet in one tree: the steps are forgotten
        then (the tree is kept) and False returned."""
        if self._group_depth:
            raise HistoryError("cannot renumber inside a group")
        self.end_typing()
        if not ids:
            return True
        known = {i for step in (*self._undo, *self._redo) for i in step.node_ids()}
        known |= {n.id for n in self._tree.walk()}
        clash = any(new in known and new not in ids for new in ids.values())
        self._tree = renumbered(self._tree, ids)
        if clash:
            self.clear()
            return False
        self._undo = [step.renumbered(ids) for step in self._undo]
        self._redo = [step.renumbered(ids) for step in self._redo]
        return True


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

    Save keeps the edited tree and title and marks the Save in the history, so undo can
    still go back past it (task 6.10). ``kept`` (``kept`` of an earlier session, saved as ``tree``
    and ``title``) carries on with that session's history. Writing the result to the
    database (and autosaving drafts) is up to the caller.

    There is always somewhere to type: a note with no nodes gets one empty block, and an
    edit pushed through ``push`` that would leave no nodes leaves one empty block instead,
    in the same undo step. The block a note with no nodes starts with is not a change:
    leaving it untouched, the session has nothing to save.

    The title is renamed only by ``rename``; editing any node, a chapter included, leaves
    it as it is.

    New nodes take ids from ``new_id``: negative numbers, so they never meet a stored
    node's id. Storage gives them real ids on Save. ``draft`` (a tree and title autosaved
    earlier) resumes an edit session that was never saved.
    """

    def __init__(
        self,
        tree: Tree,
        *,
        title: str = "",
        note_id: int | None = None,
        draft: tuple[Tree, str] | None = None,
        kept: SavedHistory | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if kept is not None and (draft is not None or kept.tree != tree or kept.title != title):
            raise ValueError("a kept history goes only with the note as it was saved")
        self._snapshot = tree
        self._snapshot_title = title
        self._note_id = note_id if note_id is not None else tree.note_id
        self._kept = kept if kept is not None and len(tree) else None
        self._came_back: dict[int, int] = {}
        # What ``unsave`` goes back to: the history, snapshot, its title, start and kept.
        self._before_save: tuple[SavedHistory, Tree, str, Tree, SavedHistory | None] | None = None
        start_tree, start_title = draft if draft is not None else (tree, title)
        ids = [n.id for n in tree.walk()] + [n.id for n in start_tree.walk()]
        self._last_id = min([0, *ids, self._kept.lowest_id() if self._kept else 0])
        start_tree = self._with_block(start_tree)
        # With a draft, what was saved is the baseline: an empty block of its own would
        # count as a change.
        self._start = start_tree if draft is None else tree
        self.history = History(start_tree, title=start_title, clock=clock)
        if self._kept is not None:
            self.history.resume(self._kept)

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

    def push(self, command: Command) -> Tree:
        """Apply the command as one undo step, keeping one empty block if it would leave
        the note with no nodes. Returns the new tree."""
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
        self.push(Rename(title))
        return self.title != before

    def _blank(self) -> Node:
        if self._note_id is None:
            raise HistoryError("the session needs a note id to add an empty block")
        return blank_block(self.new_id(), self._note_id)

    def _with_block(self, tree: Tree) -> Tree:
        return tree if len(tree) else ops.insert(tree, self._blank())

    @property
    def kept(self) -> SavedHistory | None:
        """The history as it was at the last Save (with the ids storage gave, once
        ``renumber`` has run), to carry on with next time; None before any Save."""
        return self._kept

    def save(self) -> Tree:
        """Keep the edits and mark the Save in the history: undo can still go back past
        it. Returns the tree to store.

        A node an undo brought back after an earlier Save deleted it is not stored any
        more: it takes a new id (as a new node does) so storage inserts it again."""
        self._before_save = (
            self.history.keep(),
            self._snapshot,
            self._snapshot_title,
            self._start,
            self._kept,
        )
        stored = {n.id for n in self._snapshot.walk()}
        back = [n.id for n in self.history.tree.walk() if n.id > 0 and n.id not in stored]
        self._came_back = {old: self.new_id() for old in back}
        if back:
            self.history.renumber(self._came_back)
        self.history.mark_save()
        tree = self.history.tree
        self._snapshot = self._start = tree
        self._snapshot_title = self.history.title
        self._kept = self.history.keep()
        return tree

    @property
    def came_back(self) -> dict[int, int]:
        """The nodes the last ``save`` stores again after an earlier one deleted them: their
        new ids by the ones they had. Boards they were placed on follow (task 8.11)."""
        return dict(self._came_back)

    def unsave(self) -> None:
        """The tree ``save`` returned could not be stored: the edits count as unsaved again,
        with the same undo steps, so nothing is lost and ``save`` can be tried again. Call
        it before ``renumber`` or any other edit."""
        if self._before_save is None:
            raise HistoryError("nothing was saved")
        history, self._snapshot, self._snapshot_title, self._start, self._kept = self._before_save
        self._before_save = None
        self.history.resume(history)

    def renumber(self, ids: Mapping[int, int]) -> None:
        """The saved tree was stored and its new nodes got real ids (old id: new id).
        In the rare case the history cannot follow them (``History.renumber``), it is
        forgotten and only the saved tree goes on."""
        self._before_save = None
        self.history.renumber(ids)
        self._snapshot = renumbered(self._snapshot, ids)
        self._start = renumbered(self._start, ids)
        if self._kept is not None:
            self._kept = self.history.keep() if self.tree == self._snapshot else None
