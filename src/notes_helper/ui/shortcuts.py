"""Every keyboard shortcut, in one table (task 5.2).

The screens bind their keys from here (``bind()``, or a widget's key handling reading
``keys``), and the Settings screen lists this table, so the list cannot drift from what the
keys do. Task 5.3 reuses it for tooltips, the shortcuts overlay and the editing guide.

Task 5.3 added Help (F1), Edit (Ctrl+E) and the typing keys of edit mode, which the
inline editor handles itself (``widget``), so the editing guide can show them too.

Task 5.11 added Settings (Ctrl+,), which opens Settings and leaves it again.

Task 5.8 added the Original PDF group: Ctrl+\\ steps through Notes only, Split and PDF
only, and the PDF pane handles its own paging and zoom keys while it has the focus.

Task 8.2 added Crop (Ctrl+Shift+R), which starts or leaves the PDF pane's crop mode.

Task 8.6 added Link (Ctrl+Shift+L), which links the note's and the PDF's scrolling in Split.

Task 8.20 added Notemate (Ctrl+Shift+P, P for picture), which shows or hides the notemate
inside a notebook.

Task 9.26 added Full screen (F11; Control+Cmd+F on macOS, where F11 shows the desktop), for
a note and for the graph sketcher.

Task 6.8 added Previous note and Next note (Ctrl+PgUp, Ctrl+PgDown).

Task 6.4 added Bold, Italic, Code and Formula (Ctrl+B, Ctrl+I, Ctrl+Shift+C, Ctrl+Shift+E).

Task 7.20 added Subscript and Superscript (Ctrl+=, Ctrl+Shift+=), bound on the note
only, so the PDF pane's own Ctrl+= (zoom in) still works while it has the focus.

Task 7.22 added Symbol (Ctrl+Shift+G, G for Greek), which opens the symbol picker beside
the cursor while typing in a row.

Task 8.18 added the Workshop group: the plain keys of a review, a concept map and a graph,
which their widgets handle themselves, so they are fixed.

Task 8.23 added Find (Ctrl+F) and Search all notes (Ctrl+Shift+F).

Task 9.9 added Link to a heading (Ctrl+K, as most apps have it) and Follow a link
(Ctrl+Enter), both on the note only.

Task 6.9 added Insert table (Ctrl+Shift+T).

Task 7.24 added Equation (Ctrl+Shift+Q, free on every layout: Ctrl+Alt+E is AltGr+E, the
euro sign, on many), which opens the equation editor for a new equation or the one on
the current row.

Task 6.5 added Copy rows, Cut rows and Paste (Ctrl+C, Ctrl+X, Ctrl+V on selected rows;
Paste took over Paste a picture) and Row menu (Ctrl+Shift+F10, for while typing).

Task 8.30 added More tools (Ctrl+Shift+K), every tool of the edit bar as a list.

Task 6.15 put in the keys v1.1 tasks had bound on their own: Focus mode and Step out
(Alt+Right, Alt+Left, 6.2; Option+Cmd+arrows on macOS, where Option+arrows move
by word), Outline (Ctrl+Shift+O, 6.3), Highlight (Ctrl+Shift+H, 6.16) and
the quick insert keys (Ctrl+Alt+1 to 5, 6.6), so each is on the Shortcuts card and can be
recorded. ``default_clashes()`` checks that no two actions share a key.

Task 8.3 added the quick type switch (Ctrl+Shift+1 to 4; Control+Shift on macOS, where
Cmd+Shift+3 and 4 take screenshots). ``event_keys()`` reads a digit key pressed with Shift
as its digit, not as the "!" or "@" it types, so a recorded key and the table agree.

Keys are written in Qt's portable form: "Ctrl" means Cmd on macOS. ``key_caps()`` gives the
caps to show, with the platform's own names (Ctrl on Windows, ⌘ on macOS).

``standard`` adds the platform's own keys for the action (Undo on macOS is Cmd+Z, Redo
also Cmd+Shift+Z, and so on). An action marked ``widget`` is handled in a widget's own
key handling (Enter in the search field, Space on a row) rather than by a ``QShortcut``.

The student can record their own keys for any action not marked ``widget``
(``set_custom()``, from the Settings screen). Recorded keys replace all of the action's
keys, standard ones included; bound shortcuts, ``matches()`` and tooltips set with
``set_tip()`` follow at once.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from PySide6.QtCore import QKeyCombination, QObject, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QWidget

from notes_helper.core.model import NodeType
from notes_helper.core.toolbar import INSERT_KEYS, MAC_TYPE_KEYS, TYPE_KEYS


class Group(StrEnum):
    GENERAL = "General"
    LIBRARY = "Library"
    READING = "Reading"
    SEARCH = "Search"
    EDITING = "Editing"
    PDF = "Original PDF"
    WORKSHOP = "Workshop"


@dataclass(frozen=True)
class Shortcut:
    name: str  # short id, used by code
    group: Group
    label: str  # what the Settings screen calls it
    description: str
    default_keys: tuple[str, ...]  # every form bound; the first is the one shown
    standard: QKeySequence.StandardKey | None = None
    widget: bool = False  # handled by a widget's key handling, not a QShortcut
    mac_keys: tuple[str, ...] | None = None  # in place of default_keys on macOS

    @property
    def keys(self) -> tuple[str, ...]:
        """The keys on this computer: ``mac_keys`` on macOS if it has them."""
        return self.mac_keys if self.mac_keys is not None and is_mac() else self.default_keys


SHORTCUTS: Final[tuple[Shortcut, ...]] = (
    Shortcut(
        "help",
        Group.GENERAL,
        "Help",
        "Open the Help menu; in edit mode, the editing guide.",
        ("F1",),
    ),
    Shortcut(
        "settings",
        Group.GENERAL,
        "Settings",
        "Open Settings; again to go back to where you were.",
        ("Ctrl+,",),
        QKeySequence.StandardKey.Preferences,
    ),
    Shortcut(
        "full_screen",
        Group.GENERAL,
        "Full screen",
        "Fill the screen with the note, or with the graph in the graph sketcher; again to leave.",
        ("F11",),
        mac_keys=("Meta+Ctrl+F",),  # Control+Cmd+F: F11 shows the desktop there
    ),
    Shortcut(
        "new_notebook",
        Group.LIBRARY,
        "New notebook",
        "Create a notebook from the Notebooks screen.",
        ("Ctrl+N",),
        QKeySequence.StandardKey.New,
    ),
    Shortcut(
        "collapse_all",
        Group.READING,
        "Collapse all",
        "Fold every section of the note.",
        # Shift+[ types "{" on most layouts, so both forms are bound.
        ("Ctrl+Shift+[", "Ctrl+{", "Ctrl+Shift+{"),
    ),
    Shortcut(
        "expand_all",
        Group.READING,
        "Expand all",
        "Open every section of the note.",
        ("Ctrl+Shift+]", "Ctrl+}", "Ctrl+Shift+}"),
    ),
    Shortcut(
        "toggle_row",
        Group.READING,
        "Fold or unfold",
        "Fold or unfold the section of the focused row.",
        ("Space",),
        widget=True,
    ),
    Shortcut(
        "row_moves",
        Group.READING,
        "Move between rows",
        "Go to the row above or below.",
        ("Up", "Down"),
        widget=True,
    ),
    Shortcut(
        "scroll_table",
        Group.READING,
        "Scroll a wide table",
        "With a table in focus that does not fit: scroll it sideways.",
        ("Shift+Left", "Shift+Right"),
        widget=True,
    ),
    Shortcut(
        "open_page",
        Group.READING,
        "Show the page",
        "Show the original page of the focused row.",
        ("Return",),
        widget=True,
    ),
    Shortcut(
        "find",
        Group.SEARCH,
        "Find",
        "Put the cursor in the search bar of the note, the Notebooks screen or Settings.",
        ("Ctrl+F",),
    ),
    Shortcut(
        "search_notes",
        Group.SEARCH,
        "Search all notes",
        "From any screen: find text in every note, from the Notebooks screen's search bar.",
        ("Ctrl+Shift+F",),
    ),
    Shortcut(
        "next_match",
        Group.SEARCH,
        "Next match",
        "Jump to the next result while searching.",
        ("Return",),
        widget=True,
    ),
    Shortcut(
        "previous_match",
        Group.SEARCH,
        "Previous match",
        "Jump back to the previous search result.",
        ("Shift+Return",),
        widget=True,
    ),
    Shortcut(
        "pdf_mode",
        Group.PDF,
        "Notes, Split or PDF",
        "Step through Notes only, Split and PDF only, for a note with a PDF.",
        ("Ctrl+\\",),
    ),
    Shortcut(
        "pdf_focus",
        Group.PDF,
        "Note or PDF",
        "In Split, move between the note and the PDF beside it.",
        ("Tab", "Shift+Tab"),
        widget=True,
    ),
    Shortcut(
        "pdf_page_previous",
        Group.PDF,
        "Previous page",
        "With the PDF in focus: the page before.",
        ("Left", "PgUp"),
        widget=True,
    ),
    Shortcut(
        "pdf_page_next",
        Group.PDF,
        "Next page",
        "With the PDF in focus: the page after.",
        ("Right", "PgDown"),
        widget=True,
    ),
    Shortcut(
        "pdf_first_page",
        Group.PDF,
        "First page",
        "With the PDF in focus: go to its first page.",
        ("Home",),
        widget=True,
    ),
    Shortcut(
        "pdf_last_page",
        Group.PDF,
        "Last page",
        "With the PDF in focus: go to its last page.",
        ("End",),
        widget=True,
    ),
    Shortcut(
        "pdf_zoom_in",
        Group.PDF,
        "Zoom in",
        "With the PDF in focus; Ctrl/Cmd+wheel zooms too.",
        # Ctrl and the = key, or the + key: Shift+= on most layouts, or the keypad's.
        ("Ctrl+=", "Ctrl++", "Ctrl+Shift++"),
        widget=True,
    ),
    Shortcut(
        "pdf_zoom_out",
        Group.PDF,
        "Zoom out",
        "With the PDF in focus; Ctrl/Cmd+wheel zooms too.",
        ("Ctrl+-",),
        widget=True,
    ),
    Shortcut(
        "pdf_fit_width",
        Group.PDF,
        "Fit width",
        "With the PDF in focus: the page as wide as the pane.",
        ("Ctrl+0",),
        widget=True,
    ),
    Shortcut(
        "pdf_crop",
        Group.PDF,
        "Crop",
        "Box part of a PDF page to insert it as a picture or as text; Esc leaves crop mode.",
        ("Ctrl+Shift+R",),
    ),
    Shortcut(
        "pdf_link",
        Group.PDF,
        "Link scrolling",
        "In Split: the note and the PDF follow each other as you scroll; again to stop.",
        ("Ctrl+Shift+L",),
    ),
    Shortcut(
        "note_previous",
        Group.READING,
        "Previous note",
        "Open the note before this one in the sidebar.",
        ("Ctrl+PgUp",),
    ),
    Shortcut(
        "note_next",
        Group.READING,
        "Next note",
        "Open the note after this one in the sidebar.",
        ("Ctrl+PgDown",),
    ),
    Shortcut(
        "hoist",
        Group.READING,
        "Focus mode",
        "Show only the row you are on and what is under it.",
        ("Alt+Right",),
        # Option+arrow moves one word while typing on macOS: Option+Cmd+arrow there.
        mac_keys=("Ctrl+Alt+Right",),
    ),
    Shortcut(
        "step_out",
        Group.READING,
        "Step out of focus mode",
        "Show one level more, up to the whole note.",
        ("Alt+Left",),
        mac_keys=("Ctrl+Alt+Left",),
    ),
    Shortcut(
        "outline",
        Group.READING,
        "Outline",
        "Show the note's chapters and headings in the sidebar and go to them; again to hide them.",
        ("Ctrl+Shift+O",),
    ),
    Shortcut(
        "notemate",
        Group.READING,
        "Show or hide the notemate",
        "Inside a notebook: show or hide the notemate picture (Settings > Notemate).",
        ("Ctrl+Shift+P",),
    ),
    Shortcut(
        "edit",
        Group.EDITING,
        "Edit this note",
        "Start editing the open note; again to save and stop.",
        ("Ctrl+E",),
    ),
    Shortcut(
        "save",
        Group.EDITING,
        "Done editing",
        "Save the changes and return to the note.",
        ("Ctrl+S",),
        QKeySequence.StandardKey.Save,
    ),
    Shortcut(
        "undo",
        Group.EDITING,
        "Undo",
        "Take back the last change.",
        ("Ctrl+Z",),
        QKeySequence.StandardKey.Undo,
    ),
    Shortcut(
        "redo",
        Group.EDITING,
        "Redo",
        "Make the change you took back again.",
        ("Ctrl+Shift+Z", "Ctrl+Y"),
        QKeySequence.StandardKey.Redo,
    ),
    Shortcut(
        "bold",
        Group.EDITING,
        "Bold",
        "The selected text, or the selected rows, bold; again to undo it.",
        ("Ctrl+B",),
    ),
    Shortcut(
        "italic",
        Group.EDITING,
        "Italic",
        "The selected text, or the selected rows, in italics; again to undo it.",
        ("Ctrl+I",),
    ),
    Shortcut(
        "code",
        Group.EDITING,
        "Code",
        "The selected text, or the selected rows, as code; again to undo it.",
        ("Ctrl+Shift+C",),
    ),
    Shortcut(
        "formula",
        Group.EDITING,
        "Formula",
        "The selected text, or the selected rows, as a formula; again to undo it.",
        ("Ctrl+Shift+E",),
    ),
    Shortcut(
        "subscript",
        Group.EDITING,
        "Subscript",
        "While typing: the selected digits, + \u2212 ( ) as subscripts (H₂O); again to undo it. "
        "With nothing selected, for what is typed next.",
        ("Ctrl+=",),
    ),
    Shortcut(
        "superscript",
        Group.EDITING,
        "Superscript",
        "While typing: the selected digits, + \u2212 ( ) and n as superscripts (x²); again to "
        "undo it. With nothing selected, for what is typed next.",
        # Shift+= is reported as the + key on most layouts.
        ("Ctrl+Shift+=", "Ctrl+Shift++"),
    ),
    Shortcut(
        "symbol",
        Group.EDITING,
        "Symbol",
        "While typing: pick a Greek letter, maths symbol or arrow to put at the cursor. "
        "Typing a LaTeX name such as \\sigma and a space works too.",
        ("Ctrl+Shift+G",),
    ),
    Shortcut(
        "link",
        Group.EDITING,
        "Link to a heading",
        "While typing: pick a heading or block of any note to link to. Typing [[ works too.",
        ("Ctrl+K",),
    ),
    Shortcut(
        "follow_link",
        Group.READING,
        "Follow a link",
        "Go to the heading the row's link leads to. On a heading with links to it, show them.",
        ("Ctrl+Return", "Ctrl+Enter"),
    ),
    Shortcut(
        "copy_rows",
        Group.EDITING,
        "Copy rows",
        "Copy the selected rows with everything under them. While typing: copy the text.",
        ("Ctrl+C",),
        QKeySequence.StandardKey.Copy,
    ),
    Shortcut(
        "cut_rows",
        Group.EDITING,
        "Cut rows",
        "Copy the selected rows with everything under them, then delete them.",
        ("Ctrl+X",),
        QKeySequence.StandardKey.Cut,
    ),
    Shortcut(
        "paste_rows",
        Group.EDITING,
        "Paste",
        "Below the selected row: the rows you copied, a picture, or text (a block per line).",
        ("Ctrl+V",),
        QKeySequence.StandardKey.Paste,
    ),
    Shortcut(
        "row_menu",
        Group.EDITING,
        "Row menu",
        "While typing in a row: open its menu (the Menu key opens the text menu there).",
        ("Ctrl+Shift+F10",),
    ),
    Shortcut(
        "more_tools",
        Group.EDITING,
        "More tools",
        "Open every tool of the edit bar as a list, to use with the arrow keys and Enter.",
        ("Ctrl+Shift+K",),
    ),
    Shortcut(
        "paste_lines",
        Group.EDITING,
        "Paste lines",
        "Pasting several lines makes one row for each line.",
        ("Ctrl+V",),
        widget=True,
    ),
    Shortcut(
        "split_row",
        Group.EDITING,
        "Split the row",
        "While typing: the text after the cursor becomes a new row.",
        ("Return",),
        widget=True,
    ),
    Shortcut(
        "line_break",
        Group.EDITING,
        "New line in the row",
        "While typing: a line break that stays inside the row or the table cell.",
        ("Shift+Return",),
        widget=True,
    ),
    Shortcut(
        "join_rows",
        Group.EDITING,
        "Join with the row above",
        "At the start of a row: join it to the end of the row above.",
        ("Backspace",),
        widget=True,
    ),
    Shortcut(
        "edit_row",
        Group.EDITING,
        "Edit the row",
        "Start typing in the focused row.",
        ("Return", "F2"),
        widget=True,
    ),
    Shortcut(
        "stop_typing",
        Group.EDITING,
        "Stop typing",
        "Then again to clear the selection.",
        ("Escape",),
        widget=True,
    ),
    Shortcut(
        "extend_selection",
        Group.EDITING,
        "Select rows",
        "Add the row above or below to the selection.",
        ("Shift+Up", "Shift+Down"),
        widget=True,
    ),
    Shortcut(
        "move_up",
        Group.EDITING,
        "Move up",
        "Move the selected blocks above the one before.",
        ("Ctrl+Shift+Up",),
    ),
    Shortcut(
        "move_down",
        Group.EDITING,
        "Move down",
        "Move the selected blocks below the one after.",
        ("Ctrl+Shift+Down",),
    ),
    Shortcut(
        "move_under",
        Group.EDITING,
        "Move under…",
        "Choose a new parent for the selected blocks.",
        ("Ctrl+Shift+M",),
    ),
    *(
        Shortcut(
            f"insert_{node_type.value}",
            Group.EDITING,
            f"Insert {label}",
            f"Insert {'an' if label[0] in 'aeiou' else 'a'} {label} after the selected row.",
            (keys_,),
        )
        for node_type, label, keys_ in (
            (t, t.value, INSERT_KEYS[t])
            for t in (
                NodeType.CHAPTER,
                NodeType.HEADING,
                NodeType.BLOCK,
                NodeType.LINE,
                NodeType.IMAGE,
            )
        )
    ),
    *(
        Shortcut(
            f"type_{node_type.value}",
            Group.EDITING,
            f"Change to {node_type.value}",
            f"Make the selected rows {node_type.value}s. Pictures, tables and equations stay "
            "as they are.",
            (keys_,),
            mac_keys=(MAC_TYPE_KEYS[node_type],),
        )
        for node_type, keys_ in TYPE_KEYS.items()
    ),
    Shortcut(
        "insert_table",
        Group.EDITING,
        "Insert table",
        "Insert a table after the selected row.",
        ("Ctrl+Shift+T",),
    ),
    Shortcut(
        "equation",
        Group.EDITING,
        "Equation",
        "Write an equation in LaTeX, drawn on its own row (\\frac{a}{b}). On an equation "
        "row: change it.",
        ("Ctrl+Shift+Q",),
    ),
    Shortcut(
        "highlight",
        Group.EDITING,
        "Highlight",
        "Highlight the selected text in the last colour used; again to take it off. While "
        "reading, with nothing selected: the row in use.",
        ("Ctrl+Shift+H",),
    ),
    Shortcut(
        "flashcard",
        Group.EDITING,
        "Flashcard",
        "Make the row a flashcard, or stop it being one: the row is the question and the rows "
        "under it are the answer. Works while reading too.",
        ("Ctrl+Shift+D",),
    ),
    Shortcut(
        "review_show",
        Group.WORKSHOP,
        "Show the answer",
        "In a flashcard review. It never grades, so pressing it twice does no harm.",
        ("Space",),
        widget=True,
    ),
    Shortcut(
        "review_grade",
        Group.WORKSHOP,
        "Grade the card",
        "Once the answer shows: Missed, Hard, Good or Easy.",
        ("1", "2", "3", "4"),
        widget=True,
    ),
    Shortcut(
        "review_open",
        Group.WORKSHOP,
        "Open the card in its note",
        "Once the answer shows. The review waits for you in the Workshop.",
        ("O",),
        widget=True,
    ),
    Shortcut(
        "board_new",
        Group.WORKSHOP,
        "New card",
        "On a concept map: a card joined to the chosen one.",
        ("N",),
        widget=True,
    ),
    Shortcut(
        "board_connect",
        Group.WORKSHOP,
        "Connect cards",
        "On a concept map: draw a line from the chosen card to another.",
        ("C",),
        widget=True,
    ),
    Shortcut(
        "board_line",
        Group.WORKSHOP,
        "Next line",
        "On a concept map: go through the lines, to label or remove them.",
        ("L",),
        widget=True,
    ),
    Shortcut(
        "view_zoom",
        Group.WORKSHOP,
        "Zoom in or out",
        "On a concept map or a graph.",
        ("+", "-"),
        widget=True,
    ),
    Shortcut(
        "view_reset",
        Group.WORKSHOP,
        "Show it all",
        "The whole concept map, or the graph as it was at the start.",
        ("0",),
        widget=True,
    ),
)

_BY_NAME: Final = {s.name: s for s in SHORTCUTS}


def shortcut(name: str) -> Shortcut:
    return _BY_NAME[name]


def keys(name: str) -> tuple[str, ...]:
    """Every form of the keys of shortcut ``name``: the recorded keys if the student
    recorded some, else its own."""
    custom = _custom.get(name)
    return (custom,) if custom else _BY_NAME[name].keys


# Recorded keys

_custom: dict[str, str] = {}
PORTABLE: Final = QKeySequence.SequenceFormat.PortableText
TIP_PROPERTY: Final = "shortcutTip"  # "<shortcut name>|<tooltip with {keys}>"
# Keys every text box needs: recording them for an action would break typing.
RESERVED: Final = {"Ctrl+C": "Copy", "Ctrl+X": "Cut", "Ctrl+A": "Select all"}
_COMMAND_MODIFIERS: Final = (
    Qt.KeyboardModifier.ControlModifier,
    Qt.KeyboardModifier.AltModifier,
    Qt.KeyboardModifier.MetaModifier,
)
_FUNCTION_KEYS: Final = {getattr(Qt.Key, f"Key_F{n}") for n in range(1, 13)}
_MODIFIER_KEYS: Final = {
    Qt.Key.Key_Control,
    Qt.Key.Key_Shift,
    Qt.Key.Key_Alt,
    Qt.Key.Key_Meta,
    Qt.Key.Key_AltGr,
    Qt.Key.Key_CapsLock,
}
# The digit keys 0 to 9 as the platform numbers them, on every layout.
_WINDOWS_DIGITS: Final = {0x30 + n: n for n in range(10)}
_MAC_DIGITS: Final = {
    code: n for n, code in enumerate((0x1D, 0x12, 0x13, 0x14, 0x15, 0x17, 0x16, 0x1A, 0x1C, 0x19))
}


def can_record(name: str) -> bool:
    """True if the student may record keys for ``name`` (widget keys are fixed)."""
    return not _BY_NAME[name].widget


def is_custom(name: str) -> bool:
    return name in _custom


def set_custom(custom: Mapping[str, str]) -> None:
    """Use the recorded keys in ``custom`` (name -> portable keys) from now on: rebinds
    every live shortcut and redraws every tooltip set with ``set_tip()``. Nothing if they are
    in use already: Settings asks at each change, and this goes through the whole app."""
    wanted = {k: v for k, v in custom.items() if k in _BY_NAME and can_record(k) and v}
    if wanted == _custom:
        return
    _custom.clear()
    _custom.update(wanted)
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    for top in app.topLevelWidgets():
        for item in top.findChildren(QShortcut):
            name = item.objectName().removeprefix("shortcut_")
            if item.objectName().startswith("shortcut_") and name in _BY_NAME:
                item.setKeys(sequences(name))
    for widget in app.allWidgets():
        _draw_tip(widget)


def sequences(name: str) -> list[QKeySequence]:
    """Every key sequence that runs ``name``."""
    item = _BY_NAME[name]
    found = [QKeySequence(text) for text in keys(name)]
    if item.standard is not None and name not in _custom:
        found += [k for k in QKeySequence.keyBindings(item.standard) if k not in found]
    return found


def _shifted_digit(event: QKeyEvent) -> Qt.Key | None:
    """The digit key of a shortcut pressed with Shift, which is otherwise reported as the
    character it types: "!" for Shift+1, or another one on another layout."""
    held = event.modifiers()
    if not held & Qt.KeyboardModifier.ShiftModifier or not any(
        held & m for m in _COMMAND_MODIFIERS
    ):
        return None
    digit = (_MAC_DIGITS if is_mac() else _WINDOWS_DIGITS).get(event.nativeVirtualKey())
    return None if digit is None else Qt.Key(Qt.Key.Key_0 + digit)


def event_keys(event: QKeyEvent) -> str:
    """The keys of a key press in portable form ("Ctrl+Shift+S"), or "" for a press of a
    modifier on its own."""
    key = Qt.Key(event.key())
    if key in _MODIFIER_KEYS or key == Qt.Key.Key_unknown:
        return ""
    key = _shifted_digit(event) or key
    mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    return QKeySequence(QKeyCombination(mods, key)).toString(PORTABLE)


def matches(name: str, event: QKeyEvent) -> bool:
    """True if ``event`` is one of the keys of shortcut ``name``."""
    text = event_keys(event)
    if not text:
        return False
    pressed = QKeySequence(text)
    return any(pressed.matches(k) == QKeySequence.SequenceMatch.ExactMatch for k in sequences(name))


def check_keys(name: str, text: str) -> str | None:
    """Why ``text`` cannot be recorded for ``name``, or None if it can."""
    sequence = QKeySequence(text)
    if sequence.isEmpty():
        return "Press a key with Ctrl, Alt or a function key."
    combo = sequence[0]  # type: ignore[index]  # QKeySequence supports [] at runtime
    held = combo.keyboardModifiers()
    command = any(held & m for m in _COMMAND_MODIFIERS)  # Shift alone still types text
    if not command and combo.key() not in _FUNCTION_KEYS:
        return "Add Ctrl or Alt, so the keys don't type text. Function keys work alone."
    reserved = RESERVED.get(sequence.toString(PORTABLE))
    if reserved:
        return f"{tip_text(text)} is kept for {reserved}."
    for other in SHORTCUTS:
        if other.name != name and any(k == sequence for k in sequences(other.name)):
            return f"{tip_text(text)} is already used by “{other.label}”."
    return None


def tip_text(text: str, *, mac: bool | None = None) -> str:
    """Keys as tooltip text: "Ctrl+S" on Windows, "⌘S" on macOS."""
    mac = is_mac() if mac is None else mac
    caps = key_caps(text, mac=mac)
    return "".join(caps) if mac else "+".join(caps)


def set_tip(widget: QWidget, name: str, template: str) -> None:
    """Give ``widget`` the tooltip ``template`` with ``{keys}`` replaced by the keys of
    shortcut ``name``; it follows recorded keys."""
    widget.setProperty(TIP_PROPERTY, f"{name}|{template}")
    _draw_tip(widget)


def _draw_tip(widget: QWidget) -> None:
    spec = widget.property(TIP_PROPERTY)
    if isinstance(spec, str) and "|" in spec:
        name, template = spec.split("|", 1)
        widget.setToolTip(template.format(keys=tip_keys(name)))


def is_mac() -> bool:
    return sys.platform == "darwin"


_MAC_MODIFIERS: Final = {"Ctrl": "⌘", "Meta": "⌃", "Alt": "⌥", "Shift": "⇧"}
_MAC_ORDER: Final = "⌃⌥⇧⌘"
_KEY_NAMES: Final = {
    "Return": "Enter",
    "Escape": "Esc",
    "Up": "↑",
    "Down": "↓",
    "Left": "←",
    "Right": "→",
}


def key_caps(keys_text: str, *, mac: bool | None = None) -> list[str]:
    """The caps to show for one key combination, such as ["Ctrl", "S"] on Windows and
    ["⌘", "S"] on macOS for "Ctrl+S"."""
    mac = is_mac() if mac is None else mac
    parts = keys_text.split("+") if keys_text != "+" else ["+"]
    if keys_text.endswith("++"):
        parts = [*keys_text[:-2].split("+"), "+"]
    caps = []
    for part in parts:
        if mac and part in _MAC_MODIFIERS:
            caps.append(_MAC_MODIFIERS[part])
        else:
            caps.append(_KEY_NAMES.get(part, part))
    if mac:  # Apple writes the modifiers in one order, ⌃⌥⇧⌘, as macOS menus show them
        mods = sorted((c for c in caps[:-1] if c in _MAC_ORDER), key=_MAC_ORDER.index)
        caps = [*mods, *(c for c in caps[:-1] if c not in _MAC_ORDER), caps[-1]]
    return caps


def tip_keys(name: str, *, mac: bool | None = None) -> str:
    """The first form of a shortcut's keys as text for a tooltip: "Ctrl+S", or "⌘S"."""
    return tip_text(keys(name)[0], mac=mac)


def shown_forms(item: Shortcut) -> list[str]:
    """The key combinations listed for ``item``: its first form, plus the other forms
    that are not just another way to type the same keys (Up and Down are both shown;
    Ctrl+{ for Ctrl+Shift+[ is not, nor Ctrl+Shift++ for Ctrl++, nor the Enter of the number
    pad, which reads the same as the other one)."""
    first, *others = keys(item.name)
    rest = [k for k in others if "{" not in k and "}" not in k and "Shift++" not in k]
    forms = [first, *rest]
    names = [tip_text(form) for form in forms]
    return [form for i, form in enumerate(forms) if names[i] not in names[:i]]


def bind(
    owner: QWidget,
    name: str,
    slot: Callable[[], object],
    *,
    context: Qt.ShortcutContext = Qt.ShortcutContext.WidgetWithChildrenShortcut,
    guard: Callable[[], bool] | None = None,
) -> QShortcut:
    """A ``QShortcut`` on ``owner`` holding every form of shortcut ``name``'s keys, plus
    the platform's standard keys for it. Windows reports Ctrl+Shift+[ as Ctrl+Shift+{,
    which matches two forms; Qt calls that ambiguous and runs nothing, so an ambiguous
    match runs the slot too: every form means the same action. ``guard`` returning False
    skips the slot (a pop-up is open, say)."""
    shortcut_ = QShortcut(owner)
    shortcut_.setKeys(sequences(name))
    shortcut_.setContext(context)

    def run() -> None:
        if guard is None or guard():
            slot()

    shortcut_.activated.connect(run)
    shortcut_.activatedAmbiguously.connect(run)
    shortcut_.setObjectName(f"shortcut_{name}")
    return shortcut_


def insert_name(node_type: NodeType) -> str:
    """The shortcut that inserts a ``node_type`` row (task 6.6)."""
    return f"insert_{node_type.value}"


def type_name(node_type: NodeType) -> str:
    """The shortcut that changes the selected rows to ``node_type`` (task 8.3)."""
    return f"type_{node_type.value}"


def default_clashes() -> list[tuple[str, str, str]]:
    """Pairs of recordable actions whose own keys are the same, as (keys, name, name).
    Empty: the table is clash-free. Widget keys are left out: they work only inside their
    own widget (Enter in the search field, on a row or while typing), so they may share."""
    seen: dict[str, str] = {}
    found: list[tuple[str, str, str]] = []
    for item in SHORTCUTS:
        if item.widget:
            continue
        for text in item.keys:
            canonical = QKeySequence(text).toString(PORTABLE)
            other = seen.setdefault(canonical, item.name)
            if other != item.name:
                found.append((canonical, other, item.name))
    return found


def bound_names(root: QObject) -> set[str]:
    """The names of the table's shortcuts bound under ``root`` (for tests)."""
    return {
        s.objectName().removeprefix("shortcut_")
        for s in root.findChildren(QShortcut)
        if s.objectName().startswith("shortcut_")
    }
