"""What the edit bar does to the selected rows: type, move, insert, delete, copy and paste
(tasks 4.2 to 4.7, 6.5 and 6.6), pills and callouts (task 8.13).
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    QByteArray,
    QMimeData,
    Qt,
    Slot,
)
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
)
from PySide6.QtWidgets import (
    QFileDialog,
)

from notes_helper.core import clipboard
from notes_helper.core import toolbar as toolbar_choices
from notes_helper.core.callout import Callout
from notes_helper.core.hoist import in_branch
from notes_helper.core.model import NodeType
from notes_helper.ui.editor.move_picker import MovePickerPopup
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.overlay import (
    ConfirmPopup,
    popup_open,
    show_popup,
)
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import (
    keys,
)

if TYPE_CHECKING:
    pass

# Ctrl is Cmd on macOS. Every key is in the one table, ``ui.shortcuts``.
MOVE_UNDER_KEYS: Final = keys("move_under")
REMOVE_LINE_TITLE: Final = "Remove this line?"
DROP_BLOCK_TITLE: Final = "Drop this block?"
REMOVE_LINE_MESSAGE: Final = (
    "The selected lines are deleted; anything under them moves up a level. Undo brings them back."
)
DROP_BLOCK_MESSAGE: Final = (
    "The selected blocks are deleted with everything under them. Undo brings them back."
)
PICTURE_FILTER: Final = "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;All files (*)"


class EditTools(ReaderPart):
    """The tools for rows, on the selection."""

    # The selection (task 4.3): the rows picked by click, Shift+click and Ctrl/Cmd+click

    def selected_ids(self) -> tuple[int, ...]:
        """The selected nodes in reading order (edit mode only). Toolbar moves carry each
        one's subtree (``core.toolbar.outermost``); text edits act on these alone."""
        editor = self.reader.editor
        if editor is None:
            return ()
        return tuple(i for i in self.reader.note_view.selected_ids if i in editor.tree)

    @Slot()
    def show_selection(self) -> None:
        editor = self.reader.editor
        nodes = [] if editor is None else [editor.tree[i] for i in self.selected_ids()]
        self.reader.toolbar.set_selection([(n.type, n.style) for n in nodes])
        self.reader.selection_count.show_count(len(nodes))

    def on_selection(self, action: Callable[[NoteEditor, tuple[int, ...]], bool]) -> bool:
        editor, ids = self.reader.editor, self.selected_ids()
        if editor is None or not ids or popup_open(self.reader):
            return False
        return action(editor, ids)

    def change_type(self, node_type: NodeType) -> bool:
        """Make the selected text rows ``node_type``, as one undo step (edit mode only).
        False if that changes nothing."""
        return self.on_selection(lambda editor, ids: editor.set_type(ids, node_type))

    @Slot()
    def return_focus_to_note(self) -> None:
        """A toolbar popover or menu closed: the note takes the focus back, so Space,
        Enter and Ctrl/Cmd+Z act there and never on the rail (task 5.9). The editor if a
        row's text is being edited, else the current row, else the page."""
        if self.reader.editor is None or popup_open(self.reader) or not self.reader.isVisible():
            return
        view = self.reader.note_view
        window = self.reader.window()
        focused = window.focusWidget() if window is not None else None
        if focused is not None and (focused is view or view.isAncestorOf(focused)):
            return
        editor, row = view.editor, view.editing_row
        if editor is not None and row is not None:
            editor.setFocus(Qt.FocusReason.PopupFocusReason)
        elif view.current_row is not None and not view.is_hidden(view.current_row.node_id):
            view.current_row.setFocus(Qt.FocusReason.PopupFocusReason)  # selection as it is
        else:
            view.setFocus(Qt.FocusReason.PopupFocusReason)

    @Slot()
    def open_more_tools(self) -> None:
        """The key of "⋯" (task 8.30): every tool of the edit bar as a list."""
        if self.reader.editor is not None and self.reader.edit_bar.isVisible():
            self.reader.toolbar.open_more(every=True)

    @Slot()
    def remove_lines(self) -> ConfirmPopup | bool:
        """Remove line: delete the selected nodes, their children moving up a level. Asks
        first with Confirm before deleting on (returns the question then)."""
        return self._delete_blocks(
            REMOVE_LINE_TITLE, REMOVE_LINE_MESSAGE, "Remove", lambda e, ids: e.remove_lines(ids)
        )

    @Slot()
    def drop_blocks(self) -> ConfirmPopup | bool:
        """Drop block: delete the selected nodes with everything under them. Asks first
        with Confirm before deleting on (returns the question then)."""
        return self._delete_blocks(
            DROP_BLOCK_TITLE, DROP_BLOCK_MESSAGE, "Drop", lambda e, ids: e.drop_blocks(ids)
        )

    def _delete_blocks(
        self,
        title: str,
        message: str,
        label: str,
        action: Callable[[NoteEditor, tuple[int, ...]], bool],
    ) -> ConfirmPopup | bool:
        if self.reader.editor is None or not self.selected_ids() or popup_open(self.reader):
            return False
        if not self.reader.prefs.get(store.CONFIRM_DELETE):
            return self.on_selection(action)
        editor, ids = self.reader.editor, self.selected_ids()
        popup = ConfirmPopup(title, message, label)
        popup.setObjectName("deleteBlocksPopup")

        def confirmed() -> None:  # the pop-up still counts as open while it fades out
            if self.reader.editor is editor and all(i in editor.tree for i in ids):
                action(editor, ids)

        show_popup(self.reader, popup)
        # Connected after the overlay's own slot, so the focus is back on the note when
        # the rows go: the redraw then hands it to the row below, as without the question
        # (deleting first left it on the reader and the page at the note's start).
        popup.accepted.connect(confirmed)
        return popup

    def move_under(self, rows: Collection[int] | None = None) -> MovePickerPopup | None:
        """Move under…: pick a parent for the selection (or for ``rows``, right-clicked
        without being selected) in a searchable list. Picking
        one moves the selection to the end of its children, as one undo step. None if
        nothing is selected or the selection has nowhere to go."""
        editor = self.reader.editor
        ids = self.selected_ids() if rows is None else tuple(rows)
        if editor is None or not ids or popup_open(self.reader):
            return None
        targets = toolbar_choices.move_targets(editor.tree, ids)
        root = self.reader.note_view.hoist
        if root is not None:  # hoisted: only somewhere in the branch (task 6.2)
            targets = [t for t in targets if in_branch(editor.tree, root, t.node_id)]
        if not targets:
            self.reader.edit_status.setText("There is no other node to move the selection under.")
            return None
        count = len(toolbar_choices.outermost(editor.tree, ids))
        popup = MovePickerPopup(targets, count)

        def apply() -> None:
            if popup.chosen_id is not None and self.reader.editor is editor:
                editor.move_under(ids, popup.chosen_id)

        show_popup(self.reader, popup)
        # After the overlay's own handler, which gives the focus back to the row that had
        # it before the move redraws the page; the move then focuses the moved row.
        popup.accepted.connect(apply)
        return popup

    def move_under_key(self) -> None:
        self.move_under()

    def move_up(self) -> bool:
        """Ctrl/Cmd+Shift+Up, dragging's keyboard twin: the selection goes a place up
        among its siblings, as one undo step."""
        return self.on_selection(lambda e, ids: e.move_up(ids))

    def move_down(self) -> bool:
        return self.on_selection(lambda e, ids: e.move_down(ids))

    @Slot(object)
    def insert_node(self, node_type: NodeType) -> bool:
        """Insert > Chapter, Heading, Block, Line or Table, or their keys (task 6.6): a
        new empty node after the selection, the cursor in it. Insert > Image: pick a
        picture file; it is saved as a PNG like a pasted screenshot."""
        if node_type is NodeType.IMAGE:
            return self.pick_picture()
        return self.on_selection(lambda e, ids: e.insert(ids, node_type) is not None)

    def insert_table(self) -> bool:
        """Ctrl/Cmd+Shift+T, or Insert > Table: a new table after the selection (task
        6.9), the cursor in its first cell."""
        return self.insert_node(NodeType.TABLE)

    def insert_equation(self) -> bool:
        """Equation... (Format menu or key, task 7.24): the equation editor under the
        selected row, else the row with the focus (after Esc, undo or a delete a row has
        the focus but is not selected), for a new equation after it; on an equation row,
        its own source. The keyboard goes into the editor's source box."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader):
            return False
        ids = self.selected_ids()
        row = self.reader.note_view.current_row
        if not ids and row is not None and row.node_id in editor.tree:
            ids = (row.node_id,)
        if not ids:
            self.reader.edit_status.setText("Pick a row first: the equation goes after it.")
            return False
        return editor.insert_equation(ids)

    def pick_picture(self) -> bool:
        if self.reader.editor is None or not self.selected_ids():
            return False
        path, _ = QFileDialog.getOpenFileName(self.reader, "Insert image", "", PICTURE_FILTER)
        if not path:
            return False
        image = QImage(path)
        if image.isNull():
            self.reader.edit_status.setText("That file is not a picture the app can read.")
            return False
        return self.insert_picture(image)

    def insert_picture(self, image: QImage) -> bool:
        """A new picture node for the selection, its PNG in the note's images folder:
        pasted or picked (Insert > Image), it goes inside a selected block or parent row,
        as its last child, else after the selected row (task 6.13)."""
        return self.on_selection(lambda e, ids: e.paste_image(ids[-1], image))

    # Copy, cut and paste rows (task 6.5)

    def _rows_in_focus(self) -> bool:
        """The focus is on a row or the page, not typing in a row: the row keys act on
        the selected rows. Typing, the inline editor copies and pastes text itself."""
        view = self.reader.note_view
        window = self.reader.window()
        focused = window.focusWidget() if window is not None else None
        if focused is None or not (focused is view or view.isAncestorOf(focused)):
            return False
        return view.editor is None or focused is not view.editor

    @Slot()
    def copy_rows(self) -> bool:
        """Ctrl/Cmd+C on selected rows: they and their subtrees go on the clipboard, as
        rows for this app and as plain text for others. While reading: the text selected
        with the mouse (task 9.28), which stays selected."""
        selected = self.reader.note_view.text_select
        if self.reader.editor is None and selected.active and not popup_open(self.reader):
            QGuiApplication.clipboard().setText(selected.text())
            self.reader.marks.keep_focus_on_note()
            return True
        return self._copy_rows(cut=False)

    @Slot()
    def cut_rows(self) -> bool:
        """Ctrl/Cmd+X: copy the selected rows, then delete them (one undo step)."""
        return self._copy_rows(cut=True)

    def _copy_rows(self, *, cut: bool) -> bool:
        editor, ids = self.reader.editor, self.selected_ids()
        if editor is None or not ids or popup_open(self.reader) or not self._rows_in_focus():
            return False
        copied = editor.copy_rows(ids, cut=cut)
        if copied is None:
            return False
        data = QMimeData()
        data.setData(clipboard.MIME_TYPE, QByteArray(clipboard.to_json(copied).encode()))
        data.setText(clipboard.plain_text(copied))
        QGuiApplication.clipboard().setMimeData(data)
        return True

    @Slot()
    def paste_rows(self) -> bool:
        """Ctrl/Cmd+V on a selected row: rows copied in this app, else a picture, else
        text from another app (a block per line), after the last selected row."""
        editor, ids = self.reader.editor, self.selected_ids()
        if editor is None or not ids or popup_open(self.reader) or not self._rows_in_focus():
            return False
        after = toolbar_choices.last_selected(editor.tree, ids)
        data = QGuiApplication.clipboard().mimeData()
        if after is None or data is None:
            return False
        if data.hasFormat(clipboard.MIME_TYPE):
            copied = clipboard.from_json(bytes(data.data(clipboard.MIME_TYPE).data()))
            if copied is not None:
                return editor.paste_rows(after, copied)
        if data.hasImage():
            image = QGuiApplication.clipboard().image()
            if not image.isNull():
                return self.insert_picture(image)
        if data.hasText():
            return editor.paste_text(after, data.text())
        return False

    # Hoisting (task 6.2)

    @Slot(object)
    def set_pill(self, ids: tuple[int, ...], pill: bool | None) -> bool:
        """Draw the lines ``ids`` as pills (True), plain text (False) or automatically
        (None), as one undo step (edit mode only)."""
        editor = self.reader.editor
        if editor is None or not ids:
            return False
        return editor.set_pill(ids, pill)

    def callout_state(self, ids: Collection[int]) -> toolbar_choices.CalloutState:
        """What the Callout menu shows for the rows ``ids`` (task 8.13)."""
        editor = self.reader.editor
        if editor is None:
            return toolbar_choices.CalloutState(None, False, False)
        return toolbar_choices.callout_state(editor.tree, ids)

    @Slot(object, object)
    def set_callout(self, ids: tuple[int, ...], preset: Callout | None) -> bool:
        """Box the lines and blocks ``ids`` as ``preset``, or take their box off (None), as
        one undo step (edit mode only). A callout inside a callout is refused: the edit
        bar says why."""
        editor = self.reader.editor
        if editor is None or not ids:
            return False
        refusal = toolbar_choices.callout_refusal(editor.tree, ids, preset)
        self.reader.edit_status.setText(refusal or "")
        if refusal is not None:
            return False
        return editor.set_callout(ids, preset)

    def toggle_pill(self) -> bool:
        """Turn the selected lines into pills, or back into plain text if the first of
        them is a pill now ("Toggle pill" in the block type menu)."""
        ids, pill = self.reader.note_view.menus.pill_toggle(self.selected_ids())
        return self.set_pill(ids, pill)
