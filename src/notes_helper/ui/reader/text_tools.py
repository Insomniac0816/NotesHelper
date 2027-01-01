"""What the edit bar does to text: formats, scripts, symbols, highlights and the eye (tasks 6.4,
7.20, 7.22, 6.16 and 6.17).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Qt,
    Slot,
)

from notes_helper.core import toolbar as toolbar_choices
from notes_helper.core.marks import Format
from notes_helper.core.scripts import LABELS as SCRIPT_LABELS
from notes_helper.core.scripts import NO_FORM_MESSAGES, Script
from notes_helper.core.symbols import read_recent, with_recent
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.symbol_picker import SymbolPickerPopup
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import (
    tip_keys,
)

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen


class TextTools(ReaderPart):
    """The tools for text: of the row typed in, else of the selected rows."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self._symbol_picker: SymbolPickerPopup | None = None  # while open (task 7.22)
        self.highlight_colour = Format.HIGHLIGHT_YELLOW  # Ctrl/Cmd+Shift+H's colour

    @Slot(object)
    def toggle_format(self, fmt: Format) -> bool:
        """Bold, Italic, Code or Formula (key or button): over the text selected in the
        row being typed in (with none, for what is typed next), else over the whole text
        of each selected row. One undo step; the focus stays where it was."""
        if self.reader.editor is None or popup_open(self.reader):
            return False
        view = self.reader.note_view
        editor = view.editor
        if editor is not None and view.editing_row is not None and editor.node_id is not None:
            return editor.toggle_format(fmt)
        return self.reader.tools.on_selection(lambda e, ids: e.set_format(ids, fmt))

    @Slot(object)
    def toggle_script(self, kind: Script) -> bool:
        """Subscript or Superscript (key or menu item, task 7.20) in the row being typed
        in: the selected characters as Unicode scripts, or back, as one undo step; with
        nothing selected, script typing on or off. The focus and selection stay, and the
        status line says what happened when there is something to say."""
        if self.reader.editor is None or popup_open(self.reader):
            return False
        view = self.reader.note_view
        box = view.editor
        name = SCRIPT_LABELS[kind]
        if box is None or view.editing_row is None or box.node_id is None:
            self.reader.edit_status.setText(
                f"{name}s are typed in a row's text: click into it and select digits first."
            )
            return False
        result = box.toggle_script(kind)
        key_text = tip_keys(kind.value)
        if result is None:
            return False
        if not result.text:  # nothing selected: script typing on or off
            self.reader.edit_status.setText(
                f"{name} off."
                if result.back
                else f"{name} on: digits come out as {name.lower()}s until you press "
                f"{key_text} again or move the cursor."
            )
        elif result.no_form:
            self.reader.edit_status.setText(NO_FORM_MESSAGES[kind])
        elif self.reader.edit_status.text() in NO_FORM_MESSAGES.values():
            self.reader.edit_status.clear()
        return True

    @property
    def symbol_picker(self) -> SymbolPickerPopup | None:
        """The symbol picker while it is open."""
        picker = self._symbol_picker
        return picker if picker is not None and picker.isVisible() else None

    def open_symbol_picker(self) -> bool:
        """Symbol... (menu item or key, task 7.22): the symbol picker beside the cursor of
        the row being typed in. Each symbol picked goes in at the cursor as one undo step;
        when the picker closes, the focus goes back to the row, the cursor after what went
        in. False (and a status line hint) with no row being typed in."""
        if self.reader.editor is None or popup_open(self.reader):
            return False
        view = self.reader.note_view
        box = view.editor
        equation = view.equations.equation_editor  # task 7.24: symbols go into its source
        if equation is None and (box is None or view.editing_row is None or box.node_id is None):
            self.reader.edit_status.setText(
                "Symbols go into a row's text: click into it first, then pick a symbol."
            )
            return False
        if self.symbol_picker is not None:
            return True
        recent = read_recent(self.reader.prefs.get(store.RECENT_SYMBOLS))
        if equation is not None:
            font = equation.source.font()
        else:
            font = box.font() if box is not None else self.reader.font()
        picker = SymbolPickerPopup(recent, font, self.reader)
        picker.chosen.connect(self._insert_symbol)
        picker.closed.connect(self._symbol_picker_closed)
        self._symbol_picker = picker
        if equation is not None:
            cursor = equation.source.cursorRect()
            place = equation.source.viewport().mapToGlobal(cursor.bottomLeft())
        elif box is not None:
            cursor = box.cursorRect()
            place = box.mapToGlobal(cursor.bottomLeft())
        picker.show_at(place, cursor.height())
        return True

    def _insert_symbol(self, char: str) -> None:
        equation = self.reader.note_view.equations.equation_editor
        box = self.reader.note_view.editor
        if equation is not None:
            equation.insert_symbol(char)
        elif box is None or not box.insert_symbol(char):
            return
        recent = read_recent(self.reader.prefs.get(store.RECENT_SYMBOLS))
        self.reader.prefs.set(store.RECENT_SYMBOLS, "".join(with_recent(recent, char)))

    def _symbol_picker_closed(self) -> None:
        picker, self._symbol_picker = self._symbol_picker, None
        if picker is not None:
            picker.deleteLater()
        view = self.reader.note_view
        box = view.editor
        equation = view.equations.equation_editor
        if equation is not None:
            equation.focus_source()
        elif box is not None and box.node_id is not None and view.editing_row is not None:
            box.setFocus(Qt.FocusReason.PopupFocusReason)  # the cursor is after the insert
        else:
            view.setFocus()

    def highlight(self, colour: Format | None) -> bool:
        """A Highlight swatch: ``colour`` (None: no highlight) over the text selected in
        the row being typed in (with none, for what is typed next), else over the whole
        text of each selected row. One undo step; the colour becomes the key's."""
        if colour is not None:
            self.highlight_colour = colour
        return self._apply_highlight(colour, toggle=False)

    def toggle_highlight(self) -> bool:
        """Ctrl/Cmd+Shift+H, or Highlight in the Format menu: the last colour used (yellow
        first), or no highlight if what it acts on is highlighted throughout already."""
        return self._apply_highlight(self.highlight_colour, toggle=True)

    def _apply_highlight(self, colour: Format | None, *, toggle: bool) -> bool:
        if self.reader.editor is None or popup_open(self.reader):
            return False
        view = self.reader.note_view
        editor = view.editor
        if editor is not None and view.editing_row is not None and editor.node_id is not None:
            return editor.highlight(colour, toggle_=toggle)
        if toggle and colour is not None:
            return self.reader.tools.on_selection(lambda e, ids: e.toggle_highlight(ids, colour))
        return self.reader.tools.on_selection(lambda e, ids: e.set_highlight(ids, colour))

    def _typing(self) -> InlineEditor | None:
        """The text editor, while typing in a row of the note being edited."""
        view = self.reader.note_view
        editor = view.editor
        if editor is not None and view.editing_row is not None and editor.node_id is not None:
            return editor
        return None

    def hidden_state(self) -> bool | None:
        """The eye toggle's state (task 6.17): whether the highlight at the cursor (or every
        highlight of the selected rows) is hidden in study mode; None if there is none."""
        editor = self.reader.editor
        if editor is None:
            return None
        typing = self._typing()
        if typing is not None:
            return typing.hidden_state()
        return toolbar_choices.rows_hidden_state(editor.tree, self.reader.tools.selected_ids())

    def toggle_hidden(self, ids: Collection[int] | None = None) -> bool:
        """The eye toggle: hide the highlight at the cursor in study mode, or show it
        again; with no typing, every highlight of ``ids`` (default: the selected rows).
        One undo step, the focus kept on the note."""
        if self.reader.editor is None or popup_open(self.reader):
            return False
        typing = self._typing()
        if typing is not None and ids is None:
            return typing.toggle_hidden()
        if ids is not None:
            done = self.reader.editor.toggle_hidden(ids)
            self.reader.tools.return_focus_to_note()
            return done
        return self.reader.tools.on_selection(lambda e, chosen: e.toggle_hidden(chosen))

    @Slot()
    def highlight_key(self) -> None:
        if not self.reader.isVisible() or self.reader.pdf_pane.has_focus_inside():
            return
        if self.reader.editor is not None:
            self.toggle_highlight()
        else:
            self.reader.marks.highlight_reading(self.highlight_colour, toggle=True)
