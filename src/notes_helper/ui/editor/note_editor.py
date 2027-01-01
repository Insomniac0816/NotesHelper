"""One note in edit mode (task 4.1): its ``EditSession``, autosave, and what the inline
editor's keys do to the tree.

Every edit is a command pushed on the session, so it can be undone. Typing changes the
row in place; an edit that changes the tree's shape (split, merge, paste, undo, redo)
shows the page again. ``edited(title_changed)`` follows every change, for the reader to
find again and, after a rename, show the new title.

Autosave writes a draft ``AUTOSAVE_MS`` after the last change, and at once when the note
is put aside for the Workshop or cannot be saved. A draft is how an edit survives a crash;
saving removes it.

Save keeps the history (task 6.10): ``kept`` gives it, with the pasted pictures it can
bring back, to keep for the next time the note is edited, and ``undone`` says which step an
undo took back, so the reader can tell when it went back past the last Save.

Tables (task 6.9): typing in a cell is typing (``cell_edited``), merged into undo steps
like any; Tab, Enter and the arrows move between cells, and Tab past the last cell adds a
row. Adding or removing a row or column, or turning the header row on or off, is one undo
step, after which the cursor is back in the cell acted on (or the nearest one left).

Typed equations (task 7.24): the equation editor's Enter inserts an equation, changes one,
or turns an imported equation picture into one (``equation_confirmed``), and a row typed
as ``$$...$$`` becomes one (``equation_typed``, after the typing, so Ctrl/Cmd+Z right
after brings the text back). Each is one undo step, then the focus is on the equation row.

It is also the view's drop host (task 4.5): a dragged selection lands where it is dropped
as one undo step, and Ctrl/Cmd+Shift+Up/Down move it a place up or down.

While the view is hoisted (task 6.2) an edit that would take a node of the branch, or a
new one, outside it is refused (``core.hoist.keeps_branch``): outdenting the hoisted
node's children past it, moving a block up past it. Enter in the hoisted node's own text,
and a multi-line paste there, make its first children instead of siblings no one would
see.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PySide6.QtCore import QBuffer, QIODevice, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QImage

from notes_helper.core import clipboard, crop, page_link, toolbar
from notes_helper.core.callout import Callout
from notes_helper.core.editing import heading_mark
from notes_helper.core.equation import typed_equation
from notes_helper.core.history import (
    ChangeType,
    Command,
    DropBlock,
    EditSession,
    InsertMany,
    InsertTree,
    Merge,
    Move,
    SavedHistory,
    SetContent,
    SetMarks,
    Split,
)
from notes_helper.core.hoist import keeps_branch
from notes_helper.core.links import sound_links
from notes_helper.core.marks import Format, Marks
from notes_helper.core.model import Node, NodeType, Note, Style, TreeNode
from notes_helper.core.table import Table, Widths, node_text
from notes_helper.core.tree import Tree, TreeError, diff
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui.editor.inline_editor import SYMBOL_LABEL
from notes_helper.ui.reader.note_view import NoteView

AUTOSAVE_MS: Final = 1000
TEXT_TYPES: Final = (NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK, NodeType.LINE)


@dataclass(frozen=True)
class KeptEdit:
    """A note's undo history kept after Save (task 6.10), and the bytes of the pictures
    pasted in it that its undo or redo can bring back (no node shows them, so their
    files are gone)."""

    history: SavedHistory
    pictures: Mapping[str, bytes]


def _common_prefix(a: str, b: str) -> int:
    size = min(len(a), len(b))
    index = 0
    while index < size and a[index] == b[index]:
        index += 1
    return index


def _change_end(old: str, new: str) -> int:
    """Where the change from ``old`` to ``new`` ends in ``new``."""
    start = _common_prefix(old, new)
    end = 0
    while end < min(len(old), len(new)) - start and old[-1 - end] == new[-1 - end]:
        end += 1
    return len(new) - end


class NoteEditor(QObject):
    edited = Signal(bool)  # True if the note's title changed
    save_requested = Signal()
    draft_failed = Signal(str)  # the timed draft could not be stored, and why
    draft_stored = Signal()
    undone = Signal(str)  # the label of the step undone, "(before last Save)" included

    def __init__(
        self,
        repo: Repository,
        note: Note,
        tree: Tree,
        view: NoteView,
        *,
        draft: tuple[Tree, str] | None = None,
        kept: KeptEdit | None = None,
        library_dir: Path | None = None,
        autosave_ms: int = AUTOSAVE_MS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._note_id = note.id
        self._view = view
        self._library_dir = library_dir
        self.session = EditSession(
            tree,
            title=note.title,
            note_id=note.id,
            draft=draft,
            kept=kept.history if kept is not None else None,
        )
        self._forest: list[TreeNode] = self.session.tree.to_forest()
        self.pictures: toolbar.PastedPictures | None = None
        if library_dir is not None:
            self.pictures = toolbar.PastedPictures(library_dir, note.id)
            if draft is not None:
                self.pictures.adopt(draft[0], tree)
            if kept is not None:
                self.pictures.track(kept.pictures)
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(autosave_ms)
        self._autosave.timeout.connect(self.keep_draft)
        view.editor_host = self
        view.drop_host = self
        view.set_changed_ids(self.session.summary().marked)

    # State

    @property
    def note_id(self) -> int:
        return self._note_id

    @property
    def tree(self) -> Tree:
        return self.session.tree

    @property
    def title(self) -> str:
        return self.session.title

    @property
    def forest(self) -> list[TreeNode]:
        """The tree as shown on the page (the same objects the rows show)."""
        return self._forest

    @property
    def can_undo(self) -> bool:
        return self.session.history.can_undo

    @property
    def can_redo(self) -> bool:
        return self.session.history.can_redo

    def show(self, marked: frozenset[int] | None = None) -> None:
        """Draw the page from the session's tree, changing only the rows that differ
        (task 7.18). ``marked``: the session's changed nodes, if the caller has them
        already (the diff walks the whole tree)."""
        self._forest = self.session.tree.to_forest()
        if marked is None:
            marked = self.session.summary().marked
        self._view.set_changed_ids(marked)
        self._view.refresh(self._forest)

    # Autosave

    def _changed(
        self, *, title_changed: bool = False, marked: frozenset[int] | None = None
    ) -> None:
        if marked is None:
            marked = self.session.summary().marked
        self._view.set_changed_ids(marked)
        self._autosave.start()
        self.edited.emit(title_changed)

    @Slot()
    def autosave_now(self) -> None:
        """Write the draft now (or remove it if nothing differs from the saved note)."""
        self._autosave.stop()
        if self.session.changed:
            self._repo.save_draft(self._note_id, self.session.title, self.session.tree)
        else:
            self._repo.delete_draft(self._note_id)

    @Slot()
    def keep_draft(self) -> bool:
        """``autosave_now`` while the student works: a draft that cannot be stored is told by
        ``draft_failed``, and the edit goes on (task 9.1)."""
        try:
            self.autosave_now()
        except SAVE_ERRORS as error:
            self.draft_failed.emit(str(error))
            return False
        self.draft_stored.emit()
        return True

    def stop(self) -> None:
        """Edit mode ends: no more autosaves, and the page is no longer ours."""
        self._autosave.stop()
        self._view.set_changed_ids(frozenset())
        if self._view.editor_host is self:
            self._view.editor_host = None
        if self._view.drop_host is self:
            self._view.drop_host = None

    # Edits

    def push(self, command: Command, *, focus: tuple[int, int | None] | None = None) -> bool:
        """Apply a command that changes the tree's shape and show the page again, with
        the cursor in ``focus`` (node id, position; None: the end). False if it does not
        apply."""
        return self.push_all(command.label, [command], focus=focus)

    def push_all(
        self,
        label: str,
        commands: list[Command],
        *,
        focus: tuple[int, int | None] | None = None,
    ) -> bool:
        """``push`` for several commands as one undo step. False if there are none, or
        any does not apply (then none does)."""
        if not commands:
            return False
        title, before = self.session.title, self.session.tree
        if not self._stays_in_branch(before, commands):
            return False
        try:
            self.session.push_all(label, commands)
        except TreeError:
            return False
        if self.session.tree == before and self.session.title == title:
            return False
        self._sync_pictures()
        marked = self.session.summary().marked  # once per command (CLEANUP_v1.md item 2)
        self.show(marked)
        if focus is not None:
            self._view.edit(*focus)
        self._changed(title_changed=self.session.title != title, marked=marked)
        return True

    def _stays_in_branch(self, before: Tree, commands: list[Command]) -> bool:
        """False if the commands would take part of the hoisted branch outside it."""
        root = self._view.hoist
        if root is None:
            return True
        after = before
        try:
            for command in commands:
                after = command.apply(after)
        except TreeError:
            return True  # the session refuses it anyway
        return keeps_branch(before, after, root)

    def rename(self, title: str) -> bool:
        """Rename the note (one undo step). False for a blank or unchanged title. The
        title is the note's alone: no row on the page changes."""
        if not self.session.rename(title):
            return False
        self._changed(title_changed=True)
        return True

    # EditorHost

    def text_edited(self, node_id: int, text: str, marks: Marks = ()) -> None:
        if node_id not in self.session.tree:
            return
        # Never the title, even in a chapter.
        before = self.session.tree
        self.session.push(SetContent(node_id, text, marks=marks))
        self._show_row(node_id, before)

    def heading_typed(self, node_id: int) -> None:
        """ "# " was just typed at the start of the node: it becomes a heading without the
        mark, as one undo step after the typing, so undo brings the "# " back (task 6.6)."""
        if node_id not in self.session.tree:
            return
        node = self.session.tree[node_id]
        rest = heading_mark(node.content, node.type)
        if rest is None:
            return
        self.session.history.end_typing()
        commands: list[Command] = [
            ChangeType(node_id, NodeType.HEADING),
            SetContent(node_id, rest),
        ]
        self.push_all("Heading", commands, focus=(node_id, 0))

    def marks_changed(self, node_id: int, marks: Marks, label: str) -> None:
        """A format key or button over the text selected in the editor: one undo step.
        The editor shows it already; the row (under it) follows."""
        if node_id not in self.session.tree:
            return
        before = self.session.tree
        self.session.push(SetMarks(node_id, marks, label=label))
        if self.session.tree is not before:
            self._show_row(node_id)

    def text_replaced(self, node_id: int, text: str, marks: Marks, label: str) -> None:
        """Characters of the editor's text turned into subscripts or superscripts, or back
        (task 7.20): one undo step of its own, never merged with the typing around it."""
        if node_id not in self.session.tree:
            return
        history = self.session.history
        history.end_typing()
        before = self.session.tree
        self.session.push(SetContent(node_id, text, label=label, marks=marks))
        history.end_typing()  # what is typed next is a step of its own
        self._show_row(node_id, before)

    def _show_row(self, node_id: int, before: Tree | None = None) -> None:
        """The row's text changed, from what it was in ``before``: other rows may link to it, and
        show its new title (task 9.9)."""
        tree = self.session.tree
        node = tree[node_id]
        row = self._view.row(node_id)
        if row is not None:
            row.set_node(node)
        editor = self._view.editor
        if (  # a link changed inside is none now
            editor is not None
            and editor.node_id == node_id
            and node.type in TEXT_TYPES
            and editor.text == node.content
            and editor.marks != node.marks
        ):
            editor.set_text(node.content, node.marks)
        if before is not None:
            others = [n for i, n in diff(before, tree).items() if n is not None and i != node_id]
            if others:
                self._view.update_nodes(others)
        self._view.sync_editor()
        self._changed()

    def split_node(self, node_id: int, at: int) -> None:
        new_id = self.session.new_id()
        if node_id == self._view.hoist:  # a sibling would leave the branch: a first child
            split = [Split(node_id, at, new_id), Move(new_id, node_id, 0)]
            self.push_all("Split", split, focus=(new_id, 0))
            return
        self.push(Split(node_id, at, new_id), focus=(new_id, 0))

    def merge_back(self, node_id: int) -> None:
        """Backspace at the start: join onto the node above, as shown. Pictures neither
        merge nor take a merge: the cursor only moves up. At the first node, nothing."""
        above = self._view.neighbour(node_id, -1)
        if above is None:
            return
        tree = self.session.tree
        if {tree[node_id].type, tree[above.node_id].type} & {
            NodeType.IMAGE,
            NodeType.TABLE,
            NodeType.EQUATION,
        }:
            self._view.edit(above.node_id)
            return
        end = len(tree[above.node_id].content)
        self.push(Merge(node_id, above.node_id), focus=(above.node_id, end))

    def move_vertical(self, node_id: int, step: int, x: int) -> bool:
        row = self._view.neighbour(node_id, step)
        if row is None:
            return False
        self.session.history.end_typing()
        here = self._view.row(node_id)
        if here is not None:  # rows indent differently: keep the same place on screen
            x += here.mapToGlobal(here.editor_rect().topLeft().toPoint()).x()
            x -= row.mapToGlobal(row.editor_rect().topLeft().toPoint()).x()
        return self._view.edit(row.node_id, x=x, last_line=step < 0)

    # Typed equations (task 7.24)

    def is_equation_picture(self, node_id: int) -> bool:
        return toolbar.is_equation_picture(self.tree, node_id)

    def equation_confirmed(
        self, node_id: int | None, host_id: int, source: str, *, picture: bool
    ) -> bool:
        """NoteHost: Enter in the equation editor. One undo step, then the focus on the
        equation row. False if nothing changed (the same source, a node gone)."""
        tree = self.tree
        self.session.history.end_typing()
        if node_id is None:
            if host_id not in tree:
                return False
            new_id = self.session.new_id()
            insert = toolbar.new_equation(tree, host_id, new_id, source)
            return self.push(insert, focus=(new_id, None))
        if picture:
            commands = toolbar.make_equation(tree, node_id, source, toolbar.TYPE_EQUATION_LABEL)
            label = "Type equation"
        else:
            commands = toolbar.edit_equation(tree, node_id, source)
            label = "Edit equation"
        return self.push_all(label, commands, focus=(node_id, None))

    def equation_typed(self, node_id: int) -> None:
        """A row was just typed as ``$$...$$``: it becomes an equation, as one undo step
        after the typing (Ctrl/Cmd+Z right after brings the text back). A row with
        children stays text: an equation never has any."""
        tree = self.tree
        if node_id not in tree:
            return
        source = typed_equation(tree[node_id].content)
        if source is None:
            return
        commands = toolbar.make_equation(tree, node_id, source, "Equation")
        if not commands:
            return
        self.session.history.end_typing()
        self.push_all("Equation", commands, focus=(node_id, None))

    def insert_equation(self, ids: Collection[int]) -> bool:
        """Equation... (toolbar or key): the editor under the last selected row, or on the
        selected equation's source."""
        after = toolbar.last_selected(self.tree, ids)
        return after is not None and self._view.equations.new_equation(after)

    # Tables (task 6.9)

    def _table(self, node_id: int) -> Table | None:
        tree = self.session.tree
        if node_id not in tree or tree[node_id].type is not NodeType.TABLE:
            return None
        return Table.from_json(tree[node_id].content)

    def cell_edited(self, node_id: int, row: int, column: int, text: str) -> None:
        """CellHost: a keystroke in a cell. Merged into undo steps like any typing."""
        table = self._table(node_id)
        if table is None or row >= table.row_count or column >= table.column_count:
            return
        self.session.push(SetContent(node_id, table.with_cell(row, column, text).to_json()))
        self._show_row(node_id)

    def cell_tab(self, node_id: int, row: int, column: int, *, forward: bool) -> None:
        """CellHost: Tab or Shift+Tab, to the next or previous cell, row by row. Tab in the
        last cell adds a row (one undo step); Shift+Tab in the first stays there."""
        table = self._table(node_id)
        if table is None:
            return
        index = row * table.column_count + column + (1 if forward else -1)
        if index < 0:
            return
        if index >= table.row_count * table.column_count:
            self.insert_table_row(node_id, table.row_count, (table.row_count, 0))
            return
        self.session.history.end_typing()
        self._view.edit_cell(node_id, *divmod(index, table.column_count))

    def cell_vertical(self, node_id: int, row: int, column: int, step: int, x: int) -> bool:
        """CellHost: Up, Down or Enter out of a cell: the cell above or below, and past
        the table's edge the row above or below it."""
        table = self._table(node_id)
        if table is None:
            return False
        if 0 <= row + step < table.row_count:
            self.session.history.end_typing()
            return self._view.edit_cell(node_id, row + step, column, 0)
        return self.move_vertical(node_id, step, x)

    def _table_change(self, node_id: int, commands: list[Command], cell: tuple[int, int]) -> bool:
        """A structural change of a table, as one undo step, then the cursor in ``cell``
        (or the nearest one left)."""
        if not commands or not self.push_all(commands[0].label, commands):
            return False
        self._view.edit_cell(node_id, *cell)
        return True

    def insert_table_row(self, node_id: int, index: int, cell: tuple[int, int]) -> bool:
        return self._table_change(
            node_id, toolbar.insert_table_row(self.tree, node_id, index), cell
        )

    def remove_table_row(self, node_id: int, index: int) -> bool:
        cell = (index, 0)
        return self._table_change(
            node_id, toolbar.remove_table_row(self.tree, node_id, index), cell
        )

    def insert_table_column(self, node_id: int, index: int, cell: tuple[int, int]) -> bool:
        return self._table_change(
            node_id, toolbar.insert_table_column(self.tree, node_id, index), cell
        )

    def remove_table_column(self, node_id: int, index: int, row: int) -> bool:
        return self._table_change(
            node_id, toolbar.remove_table_column(self.tree, node_id, index), (row, index)
        )

    def set_table_header(self, node_id: int, header: bool, cell: tuple[int, int]) -> bool:
        return self._table_change(
            node_id, toolbar.set_table_header(self.tree, node_id, header), cell
        )

    def set_table_widths(self, node_id: int, widths: Widths, cell: tuple[int, int] | None) -> bool:
        commands = toolbar.set_table_widths(self.tree, node_id, widths)
        if cell is not None:
            return self._table_change(node_id, commands, cell)
        return bool(commands) and self.push_all(commands[0].label, commands)

    def paste_lines(self, node_id: int, lines: list[str]) -> None:
        """One new line per pasted line, after the node (and its subtree), as one step."""
        if not lines:
            return
        node = self.session.tree[node_id]
        root = node_id == self._view.hoist  # inside the hoisted node, not beside it
        parent_id = node_id if root else node.parent_id
        nodes = tuple(
            Node(
                id=self.session.new_id(),
                note_id=self._note_id,
                parent_id=parent_id,
                position=0,
                type=NodeType.LINE,
                content=line,
                style=Style(),
                source_page=None,
                image_path=None,
            )
            for line in lines
        )
        index = 0 if root else node.position + 1
        self.push(InsertMany(nodes, parent_id, index), focus=(nodes[-1].id, None))

    def undo(self) -> None:
        self._step(undo=True)

    def redo(self) -> None:
        self._step(undo=False)

    def _step(self, *, undo: bool) -> None:
        history = self.session.history
        if not (history.can_undo if undo else history.can_redo):
            return
        before, title, label = history.tree, history.title, history.undo_label
        after = history.undo() if undo else history.redo()
        self._sync_pictures()
        marked = self.session.summary().marked  # once per step (CLEANUP_v1.md item 2)
        self.show(marked)
        # Undoing a typed symbol name (task 7.22) leaves the cursor after the name and the
        # space or punctuation that ended it, where the student was typing.
        name = undo and label is not None and label.startswith(SYMBOL_LABEL)
        self._focus_change(before, after, typed_name=name)
        self._changed(title_changed=history.title != title, marked=marked)
        if undo and label is not None:
            self.undone.emit(label)

    def _focus_change(self, before: Tree, after: Tree, *, typed_name: bool = False) -> None:
        """Put the cursor where undo or redo changed the text: the first changed node
        still there, at the first changed character. ``typed_name``: a symbol turned back
        into its name, after the name and the character typed after it."""
        changed = diff(before, after)
        for node in after.walk():
            if node.id in changed:
                was = before[node.id].graph if node.id in before else None
                if node.graph is not None and node.graph != was:
                    self._view.select_nodes([node.id])  # the graph or chart, not its caption
                    return
                old = node_text(before[node.id]) if node.id in before else ""
                new = node_text(node)
                if node.type is NodeType.TABLE and old == new:
                    self._view.edit_table(node.id)  # its widths or header: no cell changed
                    return
                at = (
                    min(_change_end(old, new) + 1, len(new))
                    if typed_name
                    else _common_prefix(old, new)
                )
                self._view.edit(node.id, at)
                return

    def save(self) -> None:
        self.save_requested.emit()

    # Pasted pictures

    def _sync_pictures(self) -> None:
        if self.pictures is not None:
            self.pictures.sync(self.session.tree)

    def kept(self) -> KeptEdit | None:
        """The history to keep after Save (call after ``session.save`` and before
        ``saved``), or None if there is nothing to undo or redo."""
        saved = self.session.kept
        if saved is None or not (saved.undo or saved.redo):
            return None
        pictures = self.pictures.unshown(saved.tree) if self.pictures is not None else {}
        return KeptEdit(saved, pictures)

    def saved(self) -> None:
        """The edited tree was stored: its pasted pictures now belong to the note."""
        if self.pictures is not None:
            self.pictures.sync(self.session.tree)
            self.pictures.forget()

    def tidy_pictures(self) -> None:
        """The edit ends with nothing changed: delete the pasted pictures it does not show."""
        if self.pictures is not None:
            self.pictures.sync(self.session.snapshot)
            self.pictures.forget()

    def paste_image(self, node_id: int, image: QImage) -> bool:
        """Save ``image`` as a PNG in the note's images folder and show it in a new
        picture node, as one undo step: the last child of a block or parent row, else
        right after ``node_id`` (``toolbar.picture_place``, task 6.13). A collapsed parent
        opens, and the new picture row is selected with the focus. False if it cannot."""
        if self.pictures is None or image.isNull() or node_id not in self.session.tree:
            return False
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        # PySide accepts only a str format here, though its stubs say bytes.
        if not image.save(buffer, "PNG"):  # type: ignore[call-overload]
            return False
        picture = self.pictures.new(bytes(buffer.data().data()))
        new_id = self.session.new_id()
        command = toolbar.new_picture(
            self.session.tree, node_id, new_id, picture.stored, self._view.hoist
        )
        self.session.history.end_typing()
        if not self.push(command):
            self._sync_pictures()
            return False
        self._view.close_editor()
        self._view.select_nodes([new_id])
        return True

    # Graphs (task 8.10) and charts (task 9.21)

    def insert_graph(self, row_id: int | None, graph: str) -> bool:
        """A new row for the graph or chart ``graph`` (``toolbar.new_graph``), one undo step,
        selected with the focus."""
        new_id = self.session.new_id()
        command = toolbar.new_graph(
            self.session.tree, row_id, new_id, self._note_id, graph, self._view.hoist
        )
        return self._insert_cropped(command, [new_id])

    def edit_graph(self, node_id: int, graph: str) -> bool:
        """The graph or chart of row ``node_id`` is now ``graph``, one undo step; its row has the
        focus. False if nothing changed."""
        self.session.history.end_typing()
        done = self.push_all(
            toolbar.edit_graph_label(graph), toolbar.edit_graph(self.tree, node_id, graph)
        )
        self._view.close_editor()
        self._view.select_nodes([node_id])
        return done

    # The crop tool (task 8.2)

    def insert_cropped_picture(self, row_id: int | None, png: bytes, page: int) -> bool:
        """A box of the original PDF's page ``page``, drawn as ``png``, as a new picture
        row (``core.crop.cropped_picture``), one undo step, selected with the focus."""
        if self.pictures is None or not png:
            return False
        picture = self.pictures.new(png)
        new_id = self.session.new_id()
        command = crop.cropped_picture(
            self.session.tree, row_id, new_id, picture.stored, page, self._note_id, self._view.hoist
        )
        return self._insert_cropped(command, [new_id])

    def insert_cropped_lines(self, row_id: int | None, lines: Sequence[str], page: int) -> bool:
        """The text in a box of the original PDF's page ``page`` as new line rows
        (``core.crop.cropped_lines``), one undo step, selected with the focus on the
        first. False if there is no text."""
        command = crop.cropped_lines(
            self.session.tree, row_id, lines, page, self._note_id, self.session.new_id,
            self._view.hoist,
        )  # fmt: skip
        if command is None:
            return False
        return self._insert_cropped(command, [n.id for n in command.nodes])

    def _insert_cropped(self, command: Command, ids: list[int]) -> bool:
        self.session.history.end_typing()
        if not self.push(command):
            self._sync_pictures()  # forget the picture: no node shows it
            return False
        self._view.close_editor()
        self._view.select_nodes(ids)
        return True

    # Copy, cut and paste rows (task 6.5)

    def copy_rows(self, ids: Collection[int], *, cut: bool = False) -> clipboard.Copied | None:
        """The selected rows with their subtrees, for the clipboard, or None if there
        are none. ``cut`` also deletes them, as one undo step (None if it cannot, as for
        the hoisted node itself); the focus stays on the nearest row still shown."""
        copied = clipboard.copy_rows(self.tree, ids, self._read_picture, cut=cut)
        if copied is None or not cut:
            return copied
        commands: list[Command] = [
            DropBlock(i, label="Cut") for i in toolbar.outermost(self.tree, ids)
        ]
        return copied if self.push_all("Cut", commands) else None

    def _read_picture(self, stored: str) -> bytes | None:
        if self._library_dir is None:
            return None
        try:
            return (self._library_dir / Path(stored)).read_bytes()
        except OSError:
            return None

    def paste_rows(self, after_id: int, copied: clipboard.Copied) -> bool:
        """Copied rows after ``after_id`` (and its subtree), as one undo step, the
        pasted rows selected with the focus on the first. Rows cut from this note and
        still gone keep their ids: a move."""
        if after_id not in self.tree:
            return False
        move = clipboard.is_move(self.tree, copied, self._note_id)
        nodes = clipboard.paste_nodes(
            copied,
            note_id=self._note_id,
            new_id=None if move else self.session.new_id,
            picture=lambda node: self._pasted_picture(node, keep=move),
        )
        nodes = sound_links(nodes, self.tree, same_note=copied.note_id == self._note_id)
        return self._paste(after_id, nodes, "Move" if move else "Paste")

    def paste_text(self, after_id: int, text: str) -> bool:
        """Text from another app after ``after_id``: a block per non-empty line."""
        if after_id not in self.tree:
            return False
        nodes = clipboard.text_rows(text, note_id=self._note_id, new_id=self.session.new_id)
        return self._paste(after_id, nodes, "Paste")

    def _pasted_picture(self, node: clipboard.CopiedNode, *, keep: bool) -> str | None:
        """A pasted picture's path: a new file in this note's images folder holding the
        copied bytes, so undo removes it. A move keeps its file if it is still there; a
        picture whose bytes could not be read keeps its path."""
        stored = node.image_path
        if self.pictures is None or node.image is None:
            return stored
        if keep and stored is not None and self.pictures.path(stored).is_file():
            return stored
        suffix = Path(stored).suffix.lower() if stored else ""
        return self.pictures.new(node.image, suffix or ".png").stored

    def _paste(self, after_id: int, nodes: tuple[Node, ...], label: str) -> bool:
        if not nodes:
            return False
        parent_id, index = clipboard.placement(self.tree, after_id, self._view.hoist)
        self.session.history.end_typing()
        if not self.push(InsertTree(nodes, parent_id, index, label=label)):
            self._sync_pictures()  # forget nothing written: no node shows them
            return False
        self._view.close_editor()
        pasted = {n.id for n in nodes}
        self._view.select_nodes([n.id for n in nodes if n.parent_id not in pasted])
        return True

    # Toolbar: each acts on the selected node ids, as one undo step

    def set_type(self, ids: Collection[int], type: NodeType) -> bool:
        return self.push_all("Change type", toolbar.set_type(self.tree, ids, type))

    def set_size(self, ids: Collection[int], size: str | None) -> bool:
        return self.push_all("Change size", toolbar.set_size(self.tree, ids, size))

    def set_colour(self, ids: Collection[int], colour: str | None) -> bool:
        return self.push_all("Change colour", toolbar.set_colour(self.tree, ids, colour))

    def set_callout(self, ids: Collection[int], preset: Callout | None) -> bool:
        """Lines and blocks boxed as ``preset``, or no box (None): one undo step (8.13)."""
        commands = toolbar.set_callout(self.tree, ids, preset)
        return self.push_all(toolbar.CALLOUT_LABEL if preset else "Remove callout", commands)

    def set_card(self, ids: Collection[int], card: bool) -> bool:
        """The rows as flashcards, or no longer: one undo step (task 8.8)."""
        label = toolbar.CARD_LABEL if card else toolbar.NO_CARD_LABEL
        return self.push_all(label, toolbar.set_card(self.tree, ids, card))

    def set_format(self, ids: Collection[int], fmt: Format) -> bool:
        """Bold, italic, code or formula over the whole text of each selected row (none
        being typed in): one undo step. The row that had the focus keeps it."""
        return self._shift(dict(toolbar.FORMATS)[fmt], toolbar.set_format(self.tree, ids, fmt), ids)

    def set_highlight(self, ids: Collection[int], colour: Format | None) -> bool:
        """The whole text of each selected row highlighted in ``colour`` (None: none), as
        one undo step (task 6.16). The row that had the focus keeps it."""
        commands = toolbar.set_highlight(self.tree, ids, colour)
        return self._shift(toolbar.HIGHLIGHT_LABEL, commands, ids)

    def toggle_highlight(self, ids: Collection[int], colour: Format) -> bool:
        """Ctrl/Cmd+Shift+H on selected rows: ``toolbar.toggle_highlight``, one undo step."""
        commands = toolbar.toggle_highlight(self.tree, ids, colour)
        return self._shift(toolbar.HIGHLIGHT_LABEL, commands, ids)

    def toggle_hidden(self, ids: Collection[int]) -> bool:
        """The eye toggle on selected rows (task 6.17): every highlight in their text
        hidden in study mode, or shown again if all are hidden. One undo step."""
        commands, label = toolbar.toggle_hidden(self.tree, ids)
        return self._shift(label, commands, ids)

    def set_pill(self, ids: Collection[int], pill: bool | None) -> bool:
        """Lines as pills (True), plain text (False) or automatic (None): one undo step."""
        return self.push_all("Change pill", toolbar.set_pill(self.tree, ids, pill))

    def set_page(self, ids: Collection[int], page: int | None) -> bool:
        """The rows ``ids`` (not their children) linked to ``page`` of the original PDF, or
        unlinked (None), as one undo step (task 8.16). The row that had the focus keeps it,
        typing included. False if they all have that page already."""
        commands, label = page_link.set_page(self.tree, ids, page)
        return self._shift(label, commands, ids)

    def indent(self, ids: Collection[int]) -> bool:
        return self.push_all("Indent", toolbar.indent(self.tree, ids), focus=self._focus(ids))

    def outdent(self, ids: Collection[int]) -> bool:
        return self.push_all("Outdent", toolbar.outdent(self.tree, ids), focus=self._focus(ids))

    def move_under(self, ids: Collection[int], parent_id: int) -> bool:
        """Move the selection to the end of ``parent_id``'s children, as one undo step.
        The parent opens if it was collapsed, so the moved nodes show, and the first of
        them takes the focus (the page was drawn again), keeping the selection, so the
        keyboard carries on from there."""
        if not self.push_all("Move under", toolbar.move_under(self.tree, ids, parent_id)):
            return False
        self._focus_moved(ids)
        return True

    def can_drop(self, ids: Collection[int], target_id: int, place: toolbar.DropPlace) -> bool:
        """DropHost: True if dropping the selection there would move it."""
        return toolbar.drop_spot(self.tree, ids, target_id, place) is not None

    def drop_levels(
        self, above: int | None, below: int | None, hoist: int | None
    ) -> list[toolbar.DropLevel]:
        """DropHost: the levels a drop between the rows ``above`` and ``below`` can land
        on (task 6.7), shallowest first."""
        return toolbar.drop_levels(self.tree, above, below, hoist)

    def depth_of(self, node_id: int) -> int:
        """DropHost: how deep the node sits (0: top level)."""
        return toolbar.node_depth(self.tree, node_id)

    def drop(self, ids: Collection[int], target_id: int, place: toolbar.DropPlace) -> bool:
        """DropHost: move the dragged selection where it was dropped, as one undo step,
        then focus it as ``move_under`` does. False (no change) if the drop is refused."""
        if not self.push_all("Move", toolbar.drop(self.tree, ids, target_id, place)):
            return False
        self._focus_moved(ids)
        return True

    def move_up(self, ids: Collection[int]) -> bool:
        """Each selected block swaps with the sibling above, as one undo step."""
        return self._shift("Move up", toolbar.move_up(self.tree, ids), ids)

    def move_down(self, ids: Collection[int]) -> bool:
        return self._shift("Move down", toolbar.move_down(self.tree, ids), ids)

    def _shift(self, label: str, commands: list[Command], ids: Collection[int]) -> bool:
        """Typing in a selected row goes on there; otherwise the row that had the focus
        keeps it, so the keys can be pressed again and again."""
        current = self._view.current_row
        keep = current.node_id if current is not None and current.node_id in ids else None
        focus = self._focus(ids)
        if not self.push_all(label, commands, focus=focus):
            return False
        if focus is None:
            self._focus_moved(ids, prefer=keep)
        return True

    def _focus_moved(self, ids: Collection[int], *, prefer: int | None = None) -> None:
        """After a move the page was drawn again: show the moved nodes (a collapsed new
        parent opens) and focus ``prefer`` or the first of them, keeping the selection,
        so the keyboard carries on from there."""
        moved = toolbar.outermost(self.tree, ids)
        node_id = prefer if prefer in self.tree else (moved[0] if moved else None)
        if node_id is None:
            return
        self._view.reveal(node_id)
        row = self._view.row(node_id)
        if row is not None:
            self._view.focus_row(row)  # selected already: the selection stays

    def remove_lines(self, ids: Collection[int]) -> bool:
        return self.push_all("Remove line", toolbar.remove_lines(self.tree, ids))

    def drop_blocks(self, ids: Collection[int]) -> bool:
        return self.push_all("Drop block", toolbar.drop_blocks(self.tree, ids))

    def insert(self, ids: Collection[int], type: NodeType) -> int | None:
        """A new empty heading, block or table after the selection, with the cursor in it
        (a table's first cell).
        Its id, or None if nothing is selected."""
        after = toolbar.last_selected(self.tree, ids)
        if after is None:
            return None
        new_id = self.session.new_id()
        command = toolbar.new_node(self.tree, after, new_id, type)
        return new_id if self.push(command, focus=(new_id, 0)) else None

    def _focus(self, ids: Collection[int]) -> tuple[int, int | None] | None:
        """Keep editing the row being edited, if it is selected."""
        row, editor = self._view.editing_row, self._view.editor
        if row is None or editor is None or row.node_id not in ids:
            return None
        return row.node_id, editor.position

    def stop_editing(self) -> None:
        self.session.history.end_typing()
        self._view.close_editor()

    def typing_paused(self) -> None:
        self.session.history.end_typing()
