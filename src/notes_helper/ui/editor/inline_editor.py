"""The text box that edits one node in place (task 4.1).

There is one, moved from row to row: it covers the row's text with the same font, width,
wrapping and line spacing, so the text does not shift when editing starts. The keys that
make a tree of nodes type like one document are passed to its host:

- Enter splits the node at the cursor; Shift+Enter breaks the line inside the node;
- Backspace at the very start joins the node onto the one above;
- Up on the first line and Down on the last move into the node above or below;
- pasting several lines makes one node per line;
- Ctrl/Cmd+Z, Shift+Ctrl/Cmd+Z (or Ctrl+Y) and Ctrl/Cmd+S are the note's undo, redo and
  Save, never the text box's own: every edit is a command in the note's history;
- Escape stops editing and leaves the row focused;
- typing "# " at the very start makes the node a heading (task 6.6), one undo step after
  the typing, so undo brings the "# " back.

The quick insert keys (Ctrl/Cmd+Alt and a digit, task 6.6) are the note's, unless the key
types a character: on Windows AltGr is Ctrl+Alt, and on a French keyboard AltGr+3 is "#".

Inline formatting (task 6.4): the text shows its marks, and ``toggle_format`` turns bold,
italic, code or formula on or off over the selection, as one undo step of the note's
(``EditorHost.marks_changed``). With nothing selected it sets the format of what is typed
next, as word processors do. Typed text takes the format of the text before it; each
keystroke reports the text with its marks. A picture's caption stays plain text.
``highlight`` does the same for a highlight colour (task 6.16), and ``toggle_hidden``
hides the highlight the cursor is in from study mode, or shows it again (task 6.17).
Subscripts and superscripts (task 7.20): ``toggle_script`` turns the selected characters
into Unicode scripts, or back, as one undo step (``EditorHost.text_replaced``); a caption
takes them too, as they are plain characters. With nothing selected it starts or stops
script typing, as in Word: typed digits (and + - ( ), n) come out as scripts until the key
is pressed again or the cursor moves elsewhere.
Symbols (task 7.22): ``insert_symbol`` puts a symbol from the picker at the cursor, in
place of any selection, as one undo step, taking the format of the text before it as a
typed character does. A LaTeX name typed after a backslash (``\\sigma``) becomes its symbol
when a space or punctuation follows (``core.symbols.typed_name``), as an undo step of its
own after the typing, so Ctrl+Z straight after puts the name back. Never inside a code
mark, and not at all while ``symbol_names`` is off (a setting).
Formulas (task 7.23): a ``$`` typed to close ``$...$`` on the row turns the text between into
a formula and drops both dollar signs (``core.formula.typed_formula``), as an undo step of its
own, so Ctrl+Z straight after puts the dollars back. The same setting turns it off; never in
a code mark or a caption. While typing, each formula's letters stay italic and the rest
upright (``_restyle_formulas``). Each language's characters are drawn in its font
(``_restyle_languages``, task 9.7), captions and table cells too. Text an input method
commits (Microsoft Pinyin) converts as typed text does.
Links (task 9.9): ``[[`` (or ``【【``, as Microsoft Pinyin types it), or ``open_links``, opens the
list of rows to link to under the cursor (``LinkPicker``). What is typed next narrows it; Up and
Down move in it, Enter or a click puts the link in place of what was typed, as one undo step, and
Escape leaves the text as it is. A link is one piece: the cursor does not stop inside it,
Backspace after it or Delete before it takes all of it, and what is typed beside it is not part
of it. Ctrl/Cmd+click follows it.
Its context menu holds the text box's own actions, then what ``extend_menu`` adds.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from itertools import groupby
from typing import Final, Protocol

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFocusEvent,
    QFont,
    QHelpEvent,
    QImage,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextOption,
)
from PySide6.QtWidgets import QFrame, QMenu, QTextEdit, QToolTip, QWidget

from notes_helper.core.editing import is_multiline, pasted_lines
from notes_helper.core.equation import typed_equation
from notes_helper.core.formula import apply_typed, pieces, typed_formula
from notes_helper.core.links import LINK_LABEL, OPENERS, LinkTarget, typed_opener, with_link
from notes_helper.core.marks import (
    HIGHLIGHTS,
    Format,
    Marks,
    hidden_state,
    highlight_of,
    highlighted,
    link_marks,
    link_of,
    set_highlight,
    toggle,
    toggle_hidden,
    with_format,
)
from notes_helper.core.scripts import LABELS, Converted, Script, convert, script_of
from notes_helper.core.symbols import ends_name, typed_name
from notes_helper.core.toolbar import (
    FORMATS,
    HIDE_LABEL,
    HIGHLIGHT_LABEL,
    INSERT_KEYS,
    SHOW_LABEL,
)
from notes_helper.ui.editor.link_picker import Group, LinkPicker
from notes_helper.ui.note_font import NoteFonts, language_ranges
from notes_helper.ui.shortcuts import insert_name, matches
from notes_helper.ui.text_formats import (
    char_format,
    format_ranges,
    formats_of,
    from_qt,
    math_look,
    read_marks,
    to_qt,
)
from notes_helper.ui.theme import current_tokens

_NOTE_KEYS: Final = ("undo", "redo", "save")  # the note's, not the text box's
MAX_QUERY: Final = 60  # characters after "[[": more is no title being looked for
SYMBOL_LABEL: Final = "Symbol"  # the undo step of a picked or typed symbol
FORMULA_LABEL: Final = "Formula"  # the undo step of a typed $...$
# Room right of the wrap width: the text wraps exactly where the row's does, but a glyph's
# ink or the cursor after a full line may run a little past it and must not be clipped.
RIGHT_SLACK: Final = 4


class EditorHost(Protocol):
    """What the inline editor asks of the note being edited."""

    def text_edited(self, node_id: int, text: str, marks: Marks) -> None: ...

    def marks_changed(self, node_id: int, marks: Marks, label: str) -> None: ...

    def text_replaced(self, node_id: int, text: str, marks: Marks, label: str) -> None: ...

    def split_node(self, node_id: int, at: int) -> None: ...

    def heading_typed(self, node_id: int) -> None: ...

    def equation_typed(self, node_id: int) -> None: ...

    def merge_back(self, node_id: int) -> None: ...

    def move_vertical(self, node_id: int, step: int, x: int) -> bool: ...

    def paste_lines(self, node_id: int, lines: list[str]) -> None: ...

    def paste_image(self, node_id: int, image: QImage) -> bool: ...

    def undo(self) -> None: ...

    def redo(self) -> None: ...

    def save(self) -> None: ...

    def stop_editing(self) -> None: ...

    def typing_paused(self) -> None: ...


def is_redo(event: QKeyEvent) -> bool:
    """Redo's keys: Shift+Ctrl/Cmd+Z everywhere and Ctrl+Y on Windows and Linux, or the
    keys the student recorded."""
    return matches("redo", event)


def types_character(event: QKeyEvent) -> bool:
    """True if ``event`` is a quick insert key (Ctrl+Alt and a digit) that the keyboard
    layout turns into a character: AltGr, which Windows reports as Ctrl+Alt, types "#",
    "{" or "²" with a digit on many layouts. That character is typed, not the insert."""
    if not any(matches(insert_name(t), event) for t in INSERT_KEYS):
        return False
    text = event.text()
    return len(text) == 1 and text.isprintable() and text != chr(event.key())


def is_move_key(event: QKeyEvent) -> bool:
    """Move up or Move down's keys (Ctrl/Cmd+Shift+Up or Down unless recorded)."""
    return matches("move_up", event) or matches("move_down", event)


class InlineEditor(QTextEdit):
    def __init__(self, host: EditorHost, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineEditor")
        self._host = host
        self._node_id: int | None = None
        self._loading = False
        self._leading = 0
        self._formatting = True  # False for a picture's caption: plain text only
        self._script: Script | None = None  # script typing on (Word's way), or off
        self._script_typing = False  # a typed script moves the cursor, keeping it on
        self.symbol_names = True  # typed LaTeX names become symbols (a setting, task 7.22)
        self.fonts = NoteFonts()  # the languages' fonts (task 9.7); the row gives the font
        self._language_looks = False  # some of the text is in one of them
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)  # undo is the note's, not the text box's
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth)  # see place()
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setTabChangesFocus(True)
        self.setContentsMargins(0, 0, 0, 0)
        self.viewport().setContentsMargins(0, 0, 0, 0)
        self.document().setDocumentMargin(0)
        self.textChanged.connect(self._on_text_changed)
        self.cursorPositionChanged.connect(self._on_cursor_moved)
        # Adds the row's actions to the context menu (``NoteView``).
        self.extend_menu: Callable[[QMenu], None] | None = None
        # Links (task 9.9), the page's to answer: the rows to link to for what was typed, by
        # group, and the open notebook; whether a link's row is gone; what a link's tip says; and
        # going there. None: no list opens.
        self.link_choices: Callable[[int, str], tuple[Sequence[Group], int]] | None = None
        self.link_broken: Callable[[int], bool] = lambda target: False
        self.link_tip: Callable[[int], str] = lambda target: ""
        self.follow_link: Callable[[int], object] = lambda target: None
        self._links: LinkPicker | None = None  # while the list is open
        self._link_from = 0  # where its brackets are in the text
        self._link_pressed: int | None = None
        self._was_at = 0  # the cursor before it moved
        self.viewport().setMouseTracking(True)
        self.hide()

    def set_host(self, host: EditorHost) -> None:
        """Report to ``host`` from now on (a new edit session of the page)."""
        self._host = host

    @property
    def node_id(self) -> int | None:
        """The node being edited, or None when the editor is not in use."""
        return self._node_id

    @property
    def text(self) -> str:
        return self.toPlainText()

    @property
    def marks(self) -> Marks:
        """The text's formatting, by Python index into ``text``."""
        return read_marks(self.document()) if self._formatting else ()

    @property
    def position(self) -> int:
        return self.textCursor().position()

    def start(
        self,
        node_id: int,
        text: str,
        font: QFont,
        colour: QColor,
        leading: int,
        marks: Marks = (),
        *,
        formatting: bool = True,
    ) -> None:
        """Edit ``text`` of ``node_id`` with its ``marks``, drawn like the row: ``font``,
        ``colour`` and ``leading`` pixels between lines. ``formatting`` False: plain text
        only (a picture's caption)."""
        self.close_links()
        self._node_id = node_id
        self._leading = leading
        self._formatting = formatting
        self._script = None
        tokens = current_tokens()
        # Selected text in the strong accent, not the soft row tint: it must be plain at a
        # glance which words a drag took (task 6.16), over a highlight or a colour too.
        self.setStyleSheet(
            f"QTextEdit#inlineEditor {{ color: {colour.name()};"
            f" selection-background-color: {tokens.accent};"
            f" selection-color: {tokens.on_accent}; }}"
        )
        self.setFont(font)
        self.document().setDefaultFont(font)
        self.set_text(text, marks)

    def set_font(self, font: QFont) -> None:
        """Draw the text in ``font``, and ``fonts`` (the row's changed), keeping the text,
        marks and cursor."""
        self.setFont(font)
        self.document().setDefaultFont(font)
        self._change_look(self._restyle_languages)

    def set_text(self, text: str, marks: Marks = ()) -> None:
        """Show ``text`` with ``marks`` without reporting it as an edit. The cursor and
        selection stay where they are if the text is the same."""
        self._loading = True
        try:
            if text != self.toPlainText():
                self.setPlainText(text)
            cursor = QTextCursor(self.document())
            cursor.select(QTextCursor.SelectionType.Document)
            spacing = QTextBlockFormat()
            spacing.setLineHeight(
                float(self._leading), QTextBlockFormat.LineHeightTypes.LineDistanceHeight.value
            )
            cursor.mergeBlockFormat(spacing)
            # The row puts half the leading (whole pixels) above each line: so does the
            # editor, above the first; the block's line height adds the rest after each.
            root = self.document().rootFrame()
            frame = root.frameFormat()
            frame.setTopMargin(self._leading // 2)
            root.setFrameFormat(frame)
            self._show_marks(marks if self._formatting else ())
        finally:
            self._loading = False

    def _show_marks(self, marks: Marks) -> None:
        cursor = QTextCursor(self.document())
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.setCharFormat(char_format(frozenset()))
        for span in format_ranges(self.toPlainText(), marks, broken=self.link_broken):
            cursor.setPosition(span.start)
            cursor.setPosition(span.start + span.length, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(span.format)
        self._restyle_languages()
        # Typing goes on in the format of the text before the cursor.
        here = self.textCursor()
        if not here.hasSelection():
            self.setCurrentCharFormat(here.charFormat())
            self._type_outside_links()

    def restyle_links(self) -> None:
        """A row that a link leads to went or came back: draw the links again."""
        if self._formatting and link_marks(self.marks):
            self.set_text(self.toPlainText(), self.marks)

    def toggle_format(self, fmt: Format) -> bool:
        """The format key or button: ``fmt`` on or off over the selection, as one undo
        step; with no selection, for what is typed next. False for a caption."""
        node_id = self._node_id
        if node_id is None or not self._formatting:
            return False
        cursor = self.textCursor()
        text = self.toPlainText()
        if not cursor.hasSelection():
            now = formats_of(self.currentCharFormat())
            after = now - {fmt} if fmt in now else with_format(now, fmt)
            self.setCurrentCharFormat(char_format(after))
            return True
        start = from_qt(text, cursor.selectionStart())
        end = from_qt(text, cursor.selectionEnd())
        marks = toggle(self.marks, len(text), start, end, fmt)
        self.set_text(text, marks)
        self._host.marks_changed(node_id, marks, dict(FORMATS)[fmt])
        return True

    def toggle_script(self, kind: Script) -> Converted | None:
        """The Subscript or Superscript key or menu item: the selected characters as
        ``kind`` scripts, or back (``core.scripts.convert``), as one undo step, the
        selection kept. With no selection, script typing on or off: the result is then
        the empty text, ``back`` True if it went off. None if no row is being edited, or
        nothing changed."""
        node_id = self._node_id
        if node_id is None:
            return None
        cursor = self.textCursor()
        if not cursor.hasSelection():
            off = self._script is kind
            self._script = None if off else kind
            return Converted("", back=off, no_form=False)
        self._script = None
        text = self.toPlainText()
        start = from_qt(text, cursor.selectionStart())
        end = from_qt(text, cursor.selectionEnd())
        result = convert(text[start:end], kind)
        new = text[:start] + result.text + text[end:]
        if new == text:
            return result if result.no_form else None  # only what has no form
        anchor, position = cursor.anchor(), cursor.position()
        self.set_text(new, self.marks)  # every script is one character: marks stay put
        kept = self.textCursor()
        kept.setPosition(anchor)
        kept.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(kept)
        self._report_replaced(node_id, new, LABELS[kind])
        return result

    def _report_replaced(self, node_id: int, text: str, label: str) -> None:
        """Tell the host the text became ``text`` (shown already), as one undo step."""
        self._host.text_replaced(node_id, text, self.marks, label)

    def _type_script(self, event: QKeyEvent) -> bool:
        """With script typing on, a typed character that has a form comes out as one."""
        kind = self._script
        text = event.text()
        if kind is None or len(text) != 1 or not text.isprintable():
            return False
        held = event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )
        if held:
            return False
        script = script_of(text, kind)
        if script is None:
            return False
        self._script_typing = True
        try:
            self.textCursor().insertText(script)
        finally:
            self._script_typing = False
        return True

    def _on_cursor_moved(self) -> None:
        if not self._script_typing and not self._loading:
            self._script = None  # moved elsewhere: script typing ends, as in Word
        if not self._loading and self._node_id is not None:
            self._keep_links_whole()
            self._narrow_links()

    # Links (task 9.9)

    def _type_outside_links(self) -> None:
        """What is typed after a link is no part of it."""
        now = formats_of(self.currentCharFormat())
        link = link_of(now)
        if link is not None:
            self.setCurrentCharFormat(char_format(now - {link}))

    def _link_places(self) -> list[tuple[int, int, int]]:
        """The links as (start, end, target), in Qt positions."""
        if not self._formatting or self._node_id is None:
            return []
        text = self.toPlainText()
        return [(to_qt(text, s), to_qt(text, e), target) for s, e, target in link_marks(self.marks)]

    def _keep_links_whole(self) -> None:
        """The cursor moved: out of a link, on the side it was going to, and a selection over
        a part of a link takes all of it."""
        cursor = self.textCursor()
        was, self._was_at = self._was_at, cursor.position()
        places = self._link_places()
        if not places:
            return
        anchor, position = cursor.anchor(), cursor.position()
        for start, end, _ in places:
            if start < position < end:
                if was in (start, end):
                    position = end if was == start else start
                elif cursor.hasSelection():
                    position = end if position >= anchor else start
                else:
                    position = start if position - start < end - position else end
            if start < anchor < end:
                anchor = start if position >= end else end
        if (anchor, position) != (cursor.anchor(), cursor.position()):
            if not cursor.hasSelection():
                anchor = position
            self._was_at = position
            cursor.setPosition(anchor)
            cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)
        if not self.textCursor().hasSelection():
            self._type_outside_links()

    def _take_link(self, event: QKeyEvent) -> None:
        """Backspace after a link, or Delete before it, is about to run: all of it."""
        cursor = self.textCursor()
        key = event.key()
        if cursor.hasSelection() or key not in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            return
        for start, end, _ in self._link_places():
            if cursor.position() == (end if key == Qt.Key.Key_Backspace else start):
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(cursor)
                return

    def link_at_cursor(self) -> int | None:
        """The link the cursor touches: the id of the row it leads to."""
        at = self.textCursor().position()
        touched = [target for start, end, target in self._link_places() if start <= at <= end]
        return touched[0] if touched else None

    def _link_under(self, point: QPointF) -> int | None:
        layout = self.document().documentLayout()
        at = layout.hitTest(point, Qt.HitTestAccuracy.ExactHit)
        return next((to for start, end, to in self._link_places() if start <= at < end), None)

    @property
    def links(self) -> LinkPicker | None:
        """The list of rows to link to, while it is open."""
        return self._links

    def open_links(self) -> bool:
        """The key or the menu: the list under the cursor, as typing ``[[`` opens it. Selected
        text is what it looks for. False where no link can go."""
        if self._node_id is None or not self._formatting or self.link_choices is None:
            return False
        if self._links is not None:
            return True
        cursor = self.textCursor()
        chosen = " ".join(cursor.selectedText().split())
        if len(chosen) > MAX_QUERY:
            return False
        text = self.toPlainText()
        at = from_qt(text, cursor.position())
        left = max(text.rfind(opener, 0, at) for opener in OPENERS)
        typed = text[left:at] if left >= 0 and not chosen else ""
        if typed and len(typed) <= MAX_QUERY + 2 and "\n" not in typed and "]" not in typed:
            self._show_links(left)  # brackets typed before, and Escape
            return True
        self._host.typing_paused()
        start = from_qt(text, cursor.selectionStart())
        cursor.insertText(OPENERS[0] + chosen, self.currentCharFormat())
        self.setTextCursor(cursor)
        self._show_links(start)
        return True

    def _show_links(self, start: int) -> None:
        if self.link_choices is None:
            return
        self.close_links()
        self._link_from = start
        self._links = LinkPicker(self.window())
        self._links.chosen.connect(self._choose_link)
        self._narrow_links()

    def _narrow_links(self) -> None:
        """Show what fits the text after the brackets; without them, close the list."""
        if self._links is None or self.link_choices is None or self._node_id is None:
            return
        text = self.toPlainText()
        cursor = self.textCursor()
        start, at = self._link_from, from_qt(text, cursor.position())
        query = text[start + 2 : at]
        gone = text[start : start + 2] not in OPENERS or at < start + 2 or "\n" in query
        if gone or cursor.hasSelection() or len(query) > MAX_QUERY:
            self.close_links()
            return
        groups, notebook_id = self.link_choices(self._node_id, query)
        self._links.show_groups(groups, notebook_id, typed=bool(query.strip()))
        self.place_links()

    def place_links(self) -> None:
        """Keep the list under its brackets as the page moves; close it with them out of view."""
        if self._links is None:
            return
        spot = QTextCursor(self.document())
        spot.setPosition(min(to_qt(self.toPlainText(), self._link_from), self._last_place()))
        rect = self.cursorRect(spot)
        if not self.isVisible() or self.visibleRegion().intersected(rect).isEmpty():
            self.close_links()
            return
        self._links.show_at(QRect(self.viewport().mapToGlobal(rect.topLeft()), rect.size()))

    def _last_place(self) -> int:
        return self.document().characterCount() - 1

    def close_links(self) -> bool:
        """Close the list and leave the text as it is. False if it was not open."""
        picker, self._links = self._links, None
        if picker is None:
            return False
        picker.hide()
        picker.deleteLater()
        return True

    def _choose_link(self, target: LinkTarget) -> None:
        """Put the link in place of the brackets and what was typed after them."""
        node_id = self._node_id
        text = self.toPlainText()
        start, end = self._link_from, from_qt(text, self.textCursor().position())
        self.close_links()
        if node_id is None or not target.title or end < start + 2:
            return
        new, marks = with_link(text, self.marks, start, end, target.node_id, target.title)
        self.set_text(new, marks)
        after = QTextCursor(self.document())
        after.setPosition(to_qt(new, start + len(target.title)))
        self.setTextCursor(after)
        self._type_outside_links()
        self._report_replaced(node_id, new, LINK_LABEL)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _links_key(self, event: QKeyEvent) -> bool:
        """With the list open: move in it, pick, or close it."""
        picker = self._links
        if picker is None or event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            return False
        key = event.key()
        if key == Qt.Key.Key_Escape:
            return self.close_links()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            picker.step(-1 if key == Qt.Key.Key_Up else 1)
            return True
        current = picker.current
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and current is not None:
            self._choose_link(current)
            return True
        return False

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._link_pressed = None
        held = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if held and event.button() == Qt.MouseButton.LeftButton:
            self._link_pressed = self._link_under(event.position())
            if self._link_pressed is not None:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        held = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        over = self._link_under(event.position()) if held else None
        hand = over is not None and bool(self.link_tip(over))
        self.viewport().setCursor(
            Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.IBeamCursor
        )
        if self._link_pressed is None:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pressed, self._link_pressed = self._link_pressed, None
        if pressed is None:
            super().mouseReleaseEvent(event)
            return
        event.accept()
        if self._link_under(event.position()) == pressed:
            self.follow_link(pressed)

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            target = self._link_under(QPointF(event.pos()))
            tip = self.link_tip(target) if target is not None else ""
            if tip:
                QToolTip.showText(event.globalPos(), tip, self)
                return True
        return super().viewportEvent(event)

    def insert_symbol(self, char: str) -> bool:
        """Put ``char`` (from the symbol picker) at the cursor, in place of any selection,
        as one undo step: in the format typing would take, the cursor after it. False if
        no row is being edited."""
        if self._node_id is None or not char:
            return False
        self._host.typing_paused()
        cursor = self.textCursor()
        cursor.insertText(char, self.currentCharFormat())  # reported as typing
        self.setTextCursor(cursor)
        self._host.typing_paused()  # the next pick, or what is typed next, is a new step
        return True

    def _convert_typed_name(self, node_id: int) -> bool:
        """The character just typed ends a backslash name: the name becomes its symbol,
        as an undo step of its own (the typing before it stays a step, so undo brings the
        name back). Not inside a code mark. False if there was nothing to convert."""
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        text = self.toPlainText()
        end = from_qt(text, cursor.position()) - 1  # just before the typed character
        if end <= 0 or not ends_name(text[end]):
            return False
        found = typed_name(text, end)
        if found is None:
            return False
        code = [m for m in self.marks if m.format is Format.CODE]
        if any(m.start < found.end and found.start < m.end for m in code):
            return False
        start_qt, end_qt = to_qt(text, found.start), to_qt(text, found.end)
        typed = cursor.position() - end_qt  # the typed character(s) after the name
        look = QTextCursor(self.document())
        look.setPosition(start_qt + 1)  # the backslash's format
        fmt = look.charFormat()
        self._loading = True  # reported below as one step, not as typing
        try:
            edit = QTextCursor(self.document())
            edit.setPosition(start_qt)
            edit.setPosition(end_qt, QTextCursor.MoveMode.KeepAnchor)
            edit.insertText(found.symbol.char, fmt)
            self._restyle_languages()  # a Greek letter, in its font at once
            after = QTextCursor(self.document())
            after.setPosition(edit.position() + typed)
            self.setTextCursor(after)
        finally:
            self._loading = False
        self._report_replaced(node_id, self.toPlainText(), SYMBOL_LABEL)
        return True

    def _convert_typed_formula(self, node_id: int) -> bool:
        """The ``$`` just typed closes ``$...$``: the text between becomes a formula and
        both dollar signs go, as an undo step of its own. False if there was nothing to
        convert (a price, a lone dollar, code, a caption)."""
        cursor = self.textCursor()
        if cursor.hasSelection() or not self._formatting:
            return False
        text = self.toPlainText()
        close = from_qt(text, cursor.position()) - 1
        found = typed_formula(text, close)
        if found is None:
            return False
        result = apply_typed(text, self.marks, found)
        if result is None:
            return False
        new_text, marks = result
        self.set_text(new_text, marks)
        after = QTextCursor(self.document())
        after.setPosition(to_qt(new_text, close - 1))  # just after the formula
        self.setTextCursor(after)
        self.setCurrentCharFormat(char_format(formats_of(after.charFormat()) - {Format.MATH}))
        self._report_replaced(node_id, new_text, FORMULA_LABEL)
        return True

    def _restyle_formulas(self) -> None:
        """Give each formula's characters their look (italic letters, the rest upright)
        after typing, which takes the look of the character before."""
        text = self.toPlainText()
        for mark in self.marks:
            if mark.format is not Format.MATH:
                continue
            for piece in pieces(text[mark.start : mark.end]):
                cursor = QTextCursor(self.document())
                cursor.setPosition(to_qt(text, mark.start + piece.start))
                cursor.setPosition(
                    to_qt(text, mark.start + piece.end), QTextCursor.MoveMode.KeepAnchor
                )
                look = QTextCharFormat()
                math_look(look, italic=piece.italic)
                cursor.mergeCharFormat(look)

    def _restyle_languages(self) -> None:
        """Draw each language in its font, as the row does (task 9.7), and the rest in the
        row's: typed text took the font of the character before. Code and formulas keep
        theirs. A look only: the marks do not change."""
        if not self.fonts.languages and not self._language_looks:
            return
        self._language_looks = bool(self.fonts.languages)
        text = self.toPlainText()
        fonts: list[str | None] = [None] * to_qt(text, len(text))
        for span in language_ranges(text, self.fonts):
            family = span.format.fontFamilies()[0]
            fonts[span.start : span.start + span.length] = [family] * span.length
        changes: list[tuple[int, int, QTextCharFormat]] = []
        block = self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                it += 1
                look = fragment.charFormat()
                if formats_of(look) & {Format.CODE, Format.MATH}:
                    continue
                shown = look.fontFamilies()
                now = shown[0] if shown else None
                at, end = fragment.position(), fragment.position() + fragment.length()
                for wanted, run in groupby(fonts[at:end]):
                    stop = at + len(list(run))
                    if wanted != now:
                        changed = QTextCharFormat(look)
                        if wanted is None:
                            changed.clearProperty(QTextFormat.Property.FontFamilies.value)
                        else:
                            changed.setFontFamilies([wanted])
                        changes.append((at, stop, changed))
                    at = stop
            block = block.next()
        for start, stop, changed in changes:  # after the walk: they cut its fragments
            cursor = QTextCursor(self.document())
            cursor.setPosition(start)
            cursor.setPosition(stop, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(changed)

    def _change_look(self, *steps: Callable[[], None]) -> None:
        """Run ``steps``, which change only how the text looks: not reported as an edit."""
        before, self._loading = self._loading, True
        try:
            for step in steps:
                step()
        finally:
            self._loading = before

    def highlight(self, colour: Format | None, *, toggle_: bool = False) -> bool:
        """Highlight the selection in ``colour`` (None: take the highlight away), as one
        undo step; with no selection, for what is typed next. ``toggle_`` (the key): take
        it away instead if all of the selection is highlighted. False for a caption, or
        if nothing changes."""
        node_id = self._node_id
        if node_id is None or not self._formatting:
            return False
        cursor = self.textCursor()
        text = self.toPlainText()
        if not cursor.hasSelection():
            now = formats_of(self.currentCharFormat())
            if toggle_ and highlight_of(now) is not None:
                colour = None
            plain = now - set(HIGHLIGHTS) - ({Format.HIDDEN} if colour is None else set())
            self.setCurrentCharFormat(char_format(plain | {colour} if colour else plain))
            return True
        start = from_qt(text, cursor.selectionStart())
        end = from_qt(text, cursor.selectionEnd())
        if toggle_ and highlighted(self.marks, start, end):
            colour = None
        marks = set_highlight(self.marks, len(text), start, end, colour)
        if marks == self.marks:
            return False
        self.set_text(text, marks)
        self._host.marks_changed(node_id, marks, HIGHLIGHT_LABEL)
        return True

    def _hide_range(self) -> tuple[str, int, int]:
        cursor = self.textCursor()
        text = self.toPlainText()
        return text, from_qt(text, cursor.selectionStart()), from_qt(text, cursor.selectionEnd())

    def hidden_state(self) -> bool | None:
        """Whether the highlight the cursor is in (or the selection touches) is hidden in
        study mode; None if there is none, or this is a caption."""
        if self._node_id is None or not self._formatting:
            return None
        text, start, end = self._hide_range()
        return hidden_state(self.marks, len(text), start, end)

    def toggle_hidden(self) -> bool:
        """The eye toggle: hide that highlight in study mode, or show it again, as one undo
        step. False if there is no highlight there."""
        node_id = self._node_id
        state = self.hidden_state()
        if node_id is None or state is None:
            return False
        text, start, end = self._hide_range()
        marks = toggle_hidden(self.marks, len(text), start, end)
        if marks == self.marks:
            return False
        self.set_text(text, marks)  # the cursor and selection stay
        self._host.marks_changed(node_id, marks, SHOW_LABEL if state else HIDE_LABEL)
        return True

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """One menu: the text box's actions, then the row's."""
        menu = self.createStandardContextMenu(event.pos())
        if self.extend_menu is not None:
            self.extend_menu(menu)
        menu.exec(event.globalPos())
        menu.deleteLater()
        event.accept()

    def finish(self) -> None:
        """Stop editing: the editor hides and forgets its node."""
        self.close_links()
        self._node_id = None
        self._script = None
        self.setExtraSelections([])
        self.hide()

    def set_cursor(self, position: int) -> None:
        cursor = self.textCursor()
        cursor.setPosition(min(max(position, 0), len(self.toPlainText())))
        self.setTextCursor(cursor)

    def set_cursor_at(self, point: QPoint) -> None:
        """Put the cursor at ``point`` (editor coordinates)."""
        self.setTextCursor(self.cursorForPosition(point))

    def set_cursor_on_line(self, x: int, *, last: bool) -> None:
        """Put the cursor on the first or last line, as near ``x`` as the text allows."""
        y = 1 if not last else max(round(self.document().size().height()) - 2, 1)
        self.setTextCursor(self.cursorForPosition(QPoint(x, y)))

    def cursor_x(self) -> int:
        return self.cursorRect().center().x()

    def set_highlights(self, spans: Sequence[tuple[int, int]], current: int | None) -> None:
        """Show search matches over the text, as the row would."""
        tokens = current_tokens()
        size = len(self.toPlainText())
        selections = []
        for index, (start, length) in enumerate(spans):
            if start < 0 or start >= size or length <= 0:
                continue
            selection = QTextEdit.ExtraSelection()
            cursor = QTextCursor(self.document())
            cursor.setPosition(start)
            cursor.setPosition(min(start + length, size), QTextCursor.MoveMode.KeepAnchor)
            look = QTextCharFormat()
            if index == current:
                look.setBackground(QColor(tokens.match_current_bg))
                look.setForeground(QColor(tokens.on_match_current))
            else:
                look.setBackground(QColor(tokens.match_bg))
            selection.cursor, selection.format = cursor, look
            selections.append(selection)
        self.setExtraSelections(selections)

    def place(self, rect: QRect) -> None:
        """Cover ``rect``, the row's text area: wrap at its exact width, with
        ``RIGHT_SLACK`` more room so nothing at the right edge is clipped."""
        self.setLineWrapColumnOrWidth(max(rect.width(), 1))
        self.setGeometry(rect.adjusted(0, 0, RIGHT_SLACK, 0))

    def content_height(self) -> int:
        return round(self.document().size().height())

    # Input

    def _on_text_changed(self) -> None:
        if not self._loading and self._node_id is not None:
            if self._formatting:
                self._change_look(self._restyle_formulas)
            self._change_look(self._restyle_languages)
            self._host.text_edited(self._node_id, self.toPlainText(), self.marks)
            self._narrow_links()

    def event(self, event: QEvent) -> bool:
        # Claim the note's own keys before window shortcuts (or the text box) see them.
        if event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            if any(matches(name, event) for name in _NOTE_KEYS):
                event.accept()
                return True
            if types_character(event):
                event.accept()  # the text box types it
                return True
            if is_move_key(event):
                # Moving the node beats the text box's own use (on macOS, Cmd+Shift+Up
                # selects to the top): the window's shortcut gets it.
                event.ignore()
                return False
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        node_id = self._node_id
        if node_id is None:
            super().keyPressEvent(event)
            return
        host = self._host
        if self._links_key(event):
            event.accept()
            return
        self._take_link(event)
        if is_redo(event):
            host.redo()
        elif matches("undo", event):
            host.undo()
        elif matches("save", event):
            host.save()
        elif self._type_script(event):
            pass
        elif not self._edit_key(event, node_id):
            # Typing a character with no script form keeps script typing on.
            self._script_typing = bool(event.text()) and event.text().isprintable()
            try:
                super().keyPressEvent(event)
            finally:
                self._script_typing = False
            self._after_typed(node_id, event.text())
            return
        event.accept()

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        # An input method (Microsoft Pinyin, even in its English mode) sends typed
        # characters here, not as key presses: they convert as typed ones do.
        super().inputMethodEvent(event)
        node_id = self._node_id
        typed = event.commitString()
        if node_id is not None and typed and not event.preeditString():
            self._after_typed(node_id, typed[-1])

    def _after_typed(self, node_id: int, typed: str) -> None:
        """What the character just typed completes: "# " a heading, a backslash name its
        symbol, ``$...$`` a formula."""
        if typed == " " and self._heading_mark_typed():
            self._host.heading_typed(node_id)
        elif typed and typed in "[【" and self._formatting and self._links is None:
            text = self.toPlainText()
            at = typed_opener(text, from_qt(text, self.textCursor().position()))
            if at is not None and not any(
                m.format is Format.CODE and m.start < at + 2 and at < m.end for m in self.marks
            ):
                self._show_links(at)
        elif self.symbol_names and ends_name(typed):
            self._convert_typed_name(node_id)
            if typed == "$" and not self._convert_typed_formula(node_id):
                self._equation_typed(node_id)

    def _equation_typed(self, node_id: int) -> None:
        """The ``$`` just typed ends a row that is all ``$$...$$`` (task 7.24): the row
        becomes an equation. Not in a caption or a table cell, nor inside code."""
        if not self._formatting or typed_equation(self.toPlainText()) is None:
            return
        if any(m.format is Format.CODE for m in self.marks):
            return
        self._host.equation_typed(node_id)

    def _heading_mark_typed(self) -> bool:
        """The space just typed completes "# " at the very start of the text."""
        cursor = self.textCursor()
        return (
            not cursor.hasSelection()
            and cursor.position() == 2
            and self.toPlainText().startswith("# ")
        )

    def _edit_key(self, event: QKeyEvent, node_id: int) -> bool:
        """Handle a key that edits across nodes. False to let the text box have it."""
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        shift = mods == Qt.KeyboardModifier.ShiftModifier
        cursor = self.textCursor()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (not mods or shift):
            if shift:
                cursor.insertText("\n")  # a line break inside the node
            else:
                if cursor.hasSelection():
                    cursor.removeSelectedText()
                self._host.split_node(node_id, cursor.position())
            return True
        if key == Qt.Key.Key_Backspace and not mods:
            if cursor.hasSelection() or cursor.position() > 0:
                return False
            self._host.merge_back(node_id)
            return True
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not mods:
            up = key == Qt.Key.Key_Up
            probe = QTextCursor(cursor)
            move = QTextCursor.MoveOperation.Up if up else QTextCursor.MoveOperation.Down
            if probe.movePosition(move):
                return False  # still inside this node
            return self._host.move_vertical(node_id, -1 if up else 1, self.cursor_x())
        if key == Qt.Key.Key_Escape and not mods:
            self._host.stop_editing()
            return True
        return False

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        """A picture (a screenshot) becomes a picture node: the last child of this row if
        it is a block or has children, else after it (task 6.13); several lines make one
        node each; a single line goes in at the cursor."""
        if source.hasImage() and self._node_id is not None:
            image = source.imageData()
            if isinstance(image, QImage):
                self._host.paste_image(self._node_id, image)
            return
        text = source.text()
        if self._node_id is not None and is_multiline(text):
            self._host.paste_lines(self._node_id, pasted_lines(text))
            return
        self.textCursor().insertText(" ".join(part for part in text.splitlines() if part))

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.ActiveWindowFocusReason:
            self.close_links()
        self._host.typing_paused()
