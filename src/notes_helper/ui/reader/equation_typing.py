"""Typed equations (task 7.24): an equation is an ``EquationRow``. In edit mode a click
selects it, and a double-click, Enter or F2 opens the ``EquationEditor`` under it (its
row menu too, as "Edit equation..."); "Equation..." in any row's menu opens it under that
row for a new one, and "Type this equation..." on an imported equation picture opens it on
the picture's caption. Enter in the editor hands the source to the editor host
(``equation_confirmed``: one undo step) and Esc closes it; either way the focus goes back
to the row. Anything that redraws the page, or the focus moving to another row, closes it
with no change. Putting the cursor in an equation's text (``edit``) focuses its row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QColor,
)
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
)
from shiboken6 import isValid

from notes_helper.ui.editor.equation_editor import EquationEditor
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.view_part import ViewPart
from notes_helper.ui.text_formats import math_font_file
from notes_helper.ui.theme import current_tokens

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView


class EquationTyping(ViewPart):
    """The equation editor, under the row it was opened on."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self._equation_editor: EquationEditor | None = None  # task 7.24, once opened
        self._equation_row: NodeRow | None = None  # the row it is open under

    @property
    def equation_editor(self) -> EquationEditor | None:
        """The equation editor while it is open."""
        editor = self._equation_editor
        return editor if editor is not None and self._equation_row is not None else None

    def open_equation(self, row: NodeRow) -> None:
        """RowHost: double-click, Enter or F2 on an equation row: its source in the
        editor, under it."""
        if isinstance(row, EquationRow):
            self.open_equation_editor(row.node_id, row.text, node_id=row.node_id)

    def new_equation(self, after_id: int) -> bool:
        """Equation... on a row (menu, toolbar or key): the editor under it, empty; Enter
        inserts the equation after it. On an equation row, its own source instead."""
        row = self.view.row(after_id)
        if isinstance(row, EquationRow):
            return self.open_equation_editor(after_id, row.text, node_id=after_id)
        return self.open_equation_editor(after_id, "", node_id=None)

    def type_picture_equation(self, node_id: int) -> bool:
        """Type this equation... on an imported equation picture: the editor on its
        caption (close to LaTeX, rarely quite it). Enter makes the picture an equation."""
        row = self.view.row(node_id)
        if row is None:
            return False
        return self.open_equation_editor(node_id, row.text, node_id=node_id, picture=True)

    def open_equation_editor(
        self, host_id: int, source: str, *, node_id: int | None, picture: bool = False
    ) -> bool:
        """Open the equation editor under row ``host_id`` on ``source``: changing equation
        ``node_id``, or a new one (None) to go after the row. The keyboard goes into its
        source box. False if not in edit mode or the row is not shown."""
        row = self.view.row(host_id)
        if row is None or not self.view.editing or self.view.editor_host is None:
            return False
        if host_id in self.page.hidden:
            self.view.set_collapsed_ids(self.page.collapsed - self.page.ancestors(host_id))
        self.view.typing.release_editor()
        self.drop_equation_editor()
        editor = self._equation_editor
        if editor is None:
            editor = self._equation_editor = EquationEditor(self.view)
            editor.accepted.connect(self._equation_accepted)
            editor.cancelled.connect(self.cancel_equation_editor)
            editor.resized.connect(self._equation_resized)
            app = QApplication.instance()
            if isinstance(app, QApplication):
                app.focusChanged.connect(self._equation_focus_moved)
        self.view.select_only(row)
        self.view.set_current(row)
        size, colour = self._equation_look(row)
        editor.start(
            source,
            node_id=node_id,
            host_id=host_id,
            size=size,
            colour=colour,
            font_file=math_font_file(),
            picture=picture,
        )
        self._equation_row = row
        chip = row.panel
        if chip is not None:
            row.set_panel(None)
            chip.hide()
            chip.deleteLater()
        row.set_panel(editor)
        self.page.settle()
        row.place_panel()
        editor.focus_source()
        self._show_equation_editor()
        self._show_equation_editor_later()
        return True

    def _show_equation_editor_later(self) -> None:
        """Scroll to the editor again once the page has grown to hold it. A row inside a
        block sits in the block's own frame, which lays itself out only when the event loop
        comes round: before that there may be nothing to scroll to, and an editor under the
        last rows would open out of sight. Twice: the frame, then the page around it."""
        QTimer.singleShot(0, self._show_equation_editor)
        QTimer.singleShot(30, self._show_equation_editor)

    def _show_equation_editor(self) -> None:
        """Scroll so the equation editor shows whole, its row above it where there is
        room."""
        editor, row = self._equation_editor, self._equation_row
        if editor is None or row is None or not isValid(editor) or not editor.isVisible():
            return
        self.page.settle()
        row.place_panel()
        self.view.ensureWidgetVisible(row, 0, 48)
        self.view.ensureWidgetVisible(editor, 0, 24)

    def _equation_look(self, row: NodeRow) -> tuple[int, str]:
        """The preview's size and colour: the equation row's own, else the text's."""
        if isinstance(row, EquationRow):
            return row.text_font.pixelSize(), row.text_colour().name()
        return max(self.view.text_size, 8), QColor(current_tokens().text).name()

    def restyle_equation_editor(self) -> None:
        editor, row = self._equation_editor, self._equation_row
        if editor is not None and row is not None:
            editor.set_look(*self._equation_look(row))

    def _equation_resized(self) -> None:
        row = self._equation_row
        if row is not None:
            row.updateGeometry()
            self.page.settle()
            row.place_panel()
            self._show_equation_editor_later()  # a new line stays in sight

    def _equation_accepted(self, source: str) -> None:
        editor, row, host = self._equation_editor, self._equation_row, self.view.editor_host
        if editor is None or row is None or host is None:
            return
        node_id, host_id, picture = editor.node_id, row.node_id, editor.picture
        self.drop_equation_editor()
        if source.strip() and host.equation_confirmed(node_id, host_id, source, picture=picture):
            return  # the host focused the equation
        self._focus_after_equation(host_id)

    def cancel_equation_editor(self) -> None:
        """Esc in the equation editor: close it with no change; the row keeps the focus."""
        row = self._equation_row
        self.drop_equation_editor()
        if row is not None:
            self._focus_after_equation(row.node_id)

    def _focus_after_equation(self, node_id: int) -> None:
        row = self.view.row(node_id)
        if row is not None and node_id not in self.page.hidden:
            self.view.focus_row(row)
        else:
            self.view.setFocus(Qt.FocusReason.OtherFocusReason)

    def drop_equation_editor(self) -> None:
        """Take the equation editor out of its row (which a redraw may delete), closed."""
        editor, row = self._equation_editor, self._equation_row
        self._equation_row = None
        if editor is None:
            return
        if row is not None and isValid(row):
            row.set_panel(None)
            self.view.links.show_backlinks(row)
        editor.hide()
        editor.setParent(self.view)

    def _equation_focus_moved(self, old: QWidget | None, new: QWidget | None) -> None:
        """The focus went to another part of the note: the editor closes, no change. A
        pop-up (the symbol picker) or another window leaves it open."""
        editor = self._equation_editor
        if editor is None or self._equation_row is None or new is None:
            return
        if not isValid(editor) or not isValid(new):
            return
        if new is editor or editor.isAncestorOf(new):
            return
        if new is self.view or self.view.isAncestorOf(new):
            self.drop_equation_editor()
