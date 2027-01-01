"""From the PDF into the note: the crop tool (task 8.2) and links to a page (task 8.16)."""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Qt,
    Slot,
)

from notes_helper.core import toolbar as toolbar_choices
from notes_helper.importer.crop import crop_png
from notes_helper.ui.editor.page_link import PageLinkPopup
from notes_helper.ui.overlay import (
    popup_open,
    show_popup,
)
from notes_helper.ui.reader.pdf_crop import (
    END_OF_BRANCH_TEXT,
    END_OF_NOTE_TEXT,
    CropAction,
    CropChoice,
)
from notes_helper.ui.reader.pdf_pages import Load
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_part import ReaderPart

if TYPE_CHECKING:
    pass


class PageTools(ReaderPart):
    """Crops into the note, and its rows' links to pages."""

    # The crop tool (task 8.2)

    @Slot()
    def toggle_crop(self) -> bool:
        """Ctrl/Cmd+Shift+R: start or leave the PDF pane's crop mode. In Notes only the
        PDF comes into view (Split) first. False for a note with no PDF to show."""
        pane = self.reader.pdf_pane
        if pane.crop_mode:
            return pane.set_crop_mode(False)
        if self.reader.pdf.pdf_path() is None or not self.reader.pdf.pdf_usable():
            return False
        if (
            self.reader.pdf.effective_pdf_mode() is PdfMode.NOTES
            and not self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        ):
            return False
        return pane.set_crop_mode(True)

    @Slot(object)
    def insert_crop(self, choice: object) -> bool:
        """A crop box's action was picked: its picture or its text goes into the note
        as one undo step, with its page as ``source_page``. From PDF only the note comes
        back (Split), and edit mode starts if it is off, so the insert is its first undo
        step and Cancel takes it back. It goes after the selected row, else the row in
        focus, else at the end of the note (or the hoisted node); the focus ends on it."""
        path = self.reader.pdf.pdf_path()
        if not isinstance(choice, CropChoice) or path is None or self.reader.note is None:
            return False
        png = None
        if choice.action is CropAction.IMAGE:
            png = crop_png(path, choice.page, choice.box)
            if png is None:
                return False
        elif not choice.lines:
            return False
        row = self.crop_row()  # before edit mode starts, which moves the focus
        switched = self.reader.pdf.effective_pdf_mode() is PdfMode.PDF
        if switched:
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        if self.reader.editor is None and not self.reader.enter_edit_mode():
            return False
        editor = self.reader.editor
        if editor is None:
            return False
        if row is not None and row not in editor.tree:
            row = None
        if png is not None:
            done = editor.insert_cropped_picture(row, png, choice.page)
        else:
            done = editor.insert_cropped_lines(row, choice.lines, choice.page)
        self.reader.linked_scroll.rebase()  # the pane stays on the page being cropped
        current = self.reader.note_view.current_row
        if done and switched and current is not None:
            # The note scrolls to the new row now; from PDF only, again once the note has
            # settled, as that goes back to the place the note was left at.
            self.reader.pdf.reveal_on_settle = current.node_id
        return done

    def crop_destination(self) -> str | None:
        """In PDF only, where the note cannot be seen: a warning for the crop menu when
        the crop will go at the end of the note (or the hoisted section), no row being
        picked. None otherwise."""
        if self.reader.pdf.effective_pdf_mode() is not PdfMode.PDF or self.crop_row() is not None:
            return None
        return END_OF_BRANCH_TEXT if self.reader.note_view.hoist is not None else END_OF_NOTE_TEXT

    def crop_row(self) -> int | None:
        """The row a crop goes after: the last selected (edit mode), else the one in
        focus (reading too), else None (the end)."""
        editor, ids = self.reader.editor, self.reader.tools.selected_ids()
        if editor is not None and ids:
            return toolbar_choices.last_selected(editor.tree, ids)
        row = self.reader.note_view.current_row
        if row is None or self.reader.note_view.is_hidden(row.node_id):
            row = self.reader.note_view.last_focused_row()
        return row.node_id if row is not None else None

    # Links to a page of the PDF (task 8.16)

    def can_link_pages(self) -> bool:
        """Rows can be linked to a page: in edit mode, in a note whose PDF is there and
        open (so its page count is known)."""
        path = self.reader.pdf.pdf_path()
        if (
            self.reader.editor is None
            or path is None
            or self.reader.pdf.pdf_pages.load is not Load.READY
        ):
            return False
        return path.is_file()

    def link_page(self, ids: Collection[int], node_id: int) -> PageLinkPopup | None:
        """Link to PDF page... or Change page... in the menu of row ``node_id``: asks for the
        page, then links the rows ``ids`` to it as one undo step. It starts at the row's own
        page, else the one the PDF pane is at. The focus goes back to the row."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or not self.can_link_pages():
            return None
        rows = [i for i in ids if i in editor.tree]
        if node_id not in rows:
            return None
        self.focus_menu_row(node_id)  # the pop-up gives the focus back to it
        count = self.reader.pdf.pdf_pages.page_count
        pages = [editor.tree[i].source_page for i in rows]
        page = editor.tree[node_id].source_page or min(self.reader.pdf_pane.page, count)
        popup = PageLinkPopup(page, count, rows=len(rows), change=None not in pages)

        def apply() -> None:
            if popup.page is not None and self.reader.editor is editor:
                editor.set_page(rows, popup.page)

        show_popup(self.reader, popup)
        popup.accepted.connect(apply)  # after the overlay's own: the row has the focus again
        return popup

    def unlink_page(self, ids: Collection[int], node_id: int) -> bool:
        """Unlink in the menu of row ``node_id``: the rows ``ids`` have no page any more, as
        one undo step. The focus stays on the row."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or node_id not in editor.tree:
            return False
        self.focus_menu_row(node_id)
        return editor.set_page(ids, None)

    def focus_menu_row(self, node_id: int) -> None:
        """The row a menu was opened on takes the focus, keeping the selection if it is in
        it: a right-click can land on a row other than the one in use. Typing in that row
        goes on."""
        view = self.reader.note_view
        row = view.row(node_id)
        if row is None:
            return
        if view.editor is not None and view.editing_row is row:
            view.editor.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if view.editing_row is not None:
            view.close_editor()
        view.focus_row(row)
