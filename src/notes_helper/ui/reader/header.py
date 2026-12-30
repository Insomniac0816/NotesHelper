"""The reader's header (task 8.27), as in ``docs/design/Reader — Header.svg``.

``ReaderHeader`` lays its widgets out by hand. The notebook's name, the reading time and the
search box stand at the left; the rest keeps to the right edge, so the view buttons, ⋮ and
Edit stay in place while reading, searching and editing. When the search box would get
narrower than ``SEARCH_MIN``, things give way one at a time, in this order: the reading time
goes, Reset and Reveal all go into ⋮ (and the study count is shortened), Focus mode and then
Full screen (task 9.26) go into ⋮, the name is shortened, Edit becomes an icon. Nothing ever
overlaps. When the search box has its full width, what is left over goes to a name longer
than ``NAME_MAX`` (task 8.28).

``HeaderSearch`` holds the match count and the Previous and Next buttons inside the box, only
while there is a search, so starting one moves nothing. ``EditButton`` says Edit, Done or, for
a moment, Saved, always at one width.
"""

from __future__ import annotations

from enum import Enum, auto
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QMouseEvent, QPaintEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolButton,
    QWidget,
)

from notes_helper.ui.search_field import SearchField
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import CLEAR_ACTION, set_icon

HEIGHT: Final = 48
SPACE: Final = 8  # between two widgets
LEFT: Final = 4  # before the name
SEARCH_MIN: Final = 216
SEARCH_MAX: Final = 460
NAME_MIN: Final = 120
NAME_MAX: Final = 420  # a longer name gets only what the search box leaves over
FIELD_WIDTH: Final = 240  # the name's field is never narrower than this while there is room
PLACEHOLDER: Final = "Find block or keyword (Enter / Shift+Enter)"
SHORT_PLACEHOLDER: Final = "Find block or keyword"
TYPING_ROOM: Final = 190  # with less left for the text, "1 of 8" becomes "1/8"
STEP_SIZE: Final = 26  # Previous and Next match
TAIL_MARGIN: Final = 10  # after Next match, inside the box


class CountLabel(QLabel):
    """A count with a shorter form for when there is little room."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self._short = ""
        self._shortened = False
        self.setProperty("role", "muted")

    def set_texts(self, full: str, short: str) -> None:
        self._full, self._short = full, short
        self.setAccessibleDescription(full)
        self._show()

    def shorten(self, short: bool) -> None:
        self._shortened = short
        self._show()

    def _show(self) -> None:
        text = self._short if self._shortened else self._full
        if text != self.text():
            self.setText(text)


class HeaderSearch(SearchField):
    """The search box, with ``match_count``, ``previous_button`` and ``next_button`` inside
    its right end while there is a search (``set_searching``)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(PLACEHOLDER)
        self._tail = QWidget(self)
        self._tail.setObjectName("searchTail")
        self._tail.setCursor(Qt.CursorShape.ArrowCursor)
        self.match_count = CountLabel()
        self.match_count.setObjectName("searchCount")
        self.match_count.setAccessibleName("Matches")
        self.previous_button = self._step_button("match_previous")
        self.next_button = self._step_button("match_next")
        row = QHBoxLayout(self._tail)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addWidget(self.match_count)
        row.addSpacing(4)
        row.addWidget(self.previous_button)
        row.addWidget(self.next_button)
        self._tail.hide()
        self._clear_from_right = 0  # where Qt puts the clear button

    @staticmethod
    def _step_button(name: str) -> QToolButton:
        button = QToolButton()
        button.setProperty("role", "searchStep")
        set_icon(button, name, "text")
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(STEP_SIZE, STEP_SIZE)
        return button

    def set_searching(self, searching: bool, full: str = "", short: str = "") -> None:
        """Show the count (``full``, or ``short`` in a narrow box) and the two buttons, or
        hide them. The keyboard goes to the box if it was on one of them."""
        self.match_count.set_texts(full, short)
        focused = QApplication.focusWidget()
        if not searching and focused is not None and self._tail.isAncestorOf(focused):
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._tail.setVisible(searching)
        self._place()

    def _clear_button(self) -> QToolButton | None:
        direct = Qt.FindChildOption.FindDirectChildrenOnly
        action = self.findChild(QAction, CLEAR_ACTION)
        for button in self.findChildren(QToolButton, options=direct):
            if action is not None and button.defaultAction() is action:
                return button
        return None

    def _place(self) -> None:
        """The count and its buttons at the right end, the clear button before them, and the
        text before that."""
        long_fits = self.fontMetrics().horizontalAdvance(PLACEHOLDER) <= self.width() - 64
        self.setPlaceholderText(PLACEHOLDER if long_fits else SHORT_PLACEHOLDER)
        taken = 0
        if not self._tail.isHidden():
            self._tail.ensurePolished()
            self.match_count.shorten(False)
            if self.width() - self._tail.sizeHint().width() < TYPING_ROOM:
                self.match_count.shorten(True)
            size = self._tail.sizeHint()
            taken = size.width() + TAIL_MARGIN
            top = (self.height() - size.height()) // 2
            self._tail.setGeometry(self.width() - taken, top, size.width(), size.height())
        clear = self._clear_button()
        if clear is not None and self._clear_from_right:
            clear.move(self.width() - self._clear_from_right - taken, clear.y())
        self.setTextMargins(0, 0, taken, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)  # Qt puts the clear button at the right end
        clear = self._clear_button()
        if clear is not None:
            self._clear_from_right = self.width() - clear.x()
        self._place()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._place()


class EditState(Enum):
    READING = auto()
    EDITING = auto()
    SAVED = auto()  # reading again, just after a save: the button still starts an edit


EDIT_LOOKS: Final[dict[EditState, tuple[str, str, str]]] = {  # text, icon, colour token
    EditState.READING: ("Edit", "edit", "text"),
    EditState.EDITING: ("Done", "check", "on_accent"),
    EditState.SAVED: ("Saved", "check", "accent"),
}


class EditButton(QToolButton):
    """Edit while reading, Done while editing. All its texts take the same width."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "headerEdit")
        self.setProperty("active", False)
        self.setProperty("saved", False)
        self.setProperty("compact", False)
        self.setIconSize(QSize(20, 20))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._state = EditState.READING
        self._around = 0
        self.show_state(EditState.READING)

    @property
    def state(self) -> EditState:
        return self._state

    def show_state(self, state: EditState) -> None:
        self._state = state
        text, icon, colour = EDIT_LOOKS[state]
        self.setText(text)
        set_icon(self, icon, colour)
        self.setProperty("active", state is EditState.EDITING)
        self.setProperty("saved", state is EditState.SAVED)
        self._restyle()

    def full_width(self) -> int:
        """The width that shows the longest of its texts, whichever it shows now."""
        if not self.property("compact"):
            self._measure()
        return max(self._text_width(text) for text, _, _ in EDIT_LOOKS.values()) + self._around

    def _text_width(self, text: str) -> int:
        return self.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, text).width()

    def _measure(self) -> None:
        """What Qt puts around the text (the icon, spaces, padding): not the same on a Mac."""
        self.ensurePolished()
        self._around = self.sizeHint().width() - self._text_width(self.text())

    def set_compact(self, compact: bool) -> None:
        """Only the icon, or the icon and its text."""
        if self.property("compact") is compact:
            return
        if compact:
            self._measure()  # while its text still shows
        self.setProperty("compact", compact)
        style = Qt.ToolButtonStyle
        self.setToolButtonStyle(
            style.ToolButtonIconOnly if compact else style.ToolButtonTextBesideIcon
        )
        self._restyle()

    def _restyle(self) -> None:
        self.style().unpolish(self)
        self.style().polish(self)

    def paintEvent(self, event: QPaintEvent) -> None:
        """The icon and the text in the middle: Qt puts them at the left, which shows in a
        button as wide as its longest text (task 9.17)."""
        if self.property("compact"):
            super().paintEvent(event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        text, icon = self.text(), self.icon()
        option.text, option.icon = "", QIcon()
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        size, gap = self.iconSize(), 6
        width = self._text_width(text)
        left = (self.width() - size.width() - gap - width) // 2
        mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
        icon.paint(
            painter,
            QRect(left, (self.height() - size.height()) // 2, size.width(), size.height()),
            Qt.AlignmentFlag.AlignCenter,
            mode,
        )
        colour = EDIT_LOOKS[self._state][2] if self.isEnabled() else "text_muted"
        painter.setPen(QColor(current_tokens().colours()[colour]))
        room = QRect(left + size.width() + gap, 0, width + 2, self.height())
        flags = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextShowMnemonic
        painter.drawText(room, int(flags), text)
        painter.end()


class HeaderMenu(QMenu):
    """⋮. A click on its button while it is open closes it, and does not open it again."""

    def __init__(self, button: QToolButton, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("headerMenu")
        self._button = button

    def open(self) -> None:
        """Under the button, their right edges in line."""
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, False)
        corner = self._button.mapToGlobal(QPoint(self._button.width(), HEIGHT + 6))
        self.popup(corner - QPoint(self.sizeHint().width(), 0))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        button = QRect(self._button.mapToGlobal(QPoint(0, 0)), self._button.size())
        if button.contains(event.globalPosition().toPoint()):
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        super().mousePressEvent(event)


class ReaderHeader(QWidget):
    """The header's row. Which widgets apply now is said with ``want``; which of those fit is
    worked out here, and ``crowded_out`` has the ones that ⋮ must list."""

    def __init__(
        self,
        *,
        title: QWidget,
        field: QLineEdit,
        reading: QWidget,
        search: HeaderSearch,
        study_count: CountLabel,
        study_tools: tuple[QWidget, ...],
        study: QWidget,
        focus: QWidget,
        views: QWidget,
        full: QWidget,
        more: QWidget,
        edit: EditButton,
        close: QWidget,
    ) -> None:
        super().__init__()
        self.setObjectName("readerHeader")
        self._title, self._field = title, field
        self._reading, self._search = reading, search
        self._count, self._study_tools = study_count, study_tools
        self._focus, self._full, self._edit = focus, full, edit
        self._right = (study_count, *study_tools, study, focus, views, full, more, edit, close)
        self._unwanted: set[QWidget] = {field, close}
        self._crowded: frozenset[QWidget] = frozenset()
        for widget in (title, field, reading, search, *self._right):
            widget.setParent(self)  # in this order, so Tab goes from left to right
        field.hide()
        close.hide()
        self.setFixedHeight(HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def want(self, widget: QWidget, wanted: bool) -> None:
        """``widget`` applies now (it shows if it fits), or it does not."""
        if wanted:
            self._unwanted.discard(widget)
        else:
            self._unwanted.add(widget)
        self.place()

    def crowded_out(self, widget: QWidget) -> bool:
        """``widget`` applies now, and there is no room for it."""
        return widget in self._crowded

    def widgets(self) -> list[QWidget]:
        """Every widget showing now, from left to right."""
        shown = (self._title, self._field, self._reading, self._search, *self._right)
        return [widget for widget in shown if not widget.isHidden()]

    # Placing

    def _width_of(self, widget: QWidget, compact: bool) -> int:
        if widget is self._edit:
            return HEIGHT if compact else self._edit.full_width()
        widget.ensurePolished()
        size = widget.sizeHint().expandedTo(widget.minimumSize()).boundedTo(widget.maximumSize())
        return size.width()

    def _name(self) -> tuple[QWidget, int]:
        """The name, or its field while renaming, and the width that shows it whole."""
        width = self._width_of(self._title, False)
        if self._field in self._unwanted:
            return self._title, width
        return self._field, max(width, FIELD_WIDTH)

    def place(self) -> None:
        wanted = [widget for widget in self._right if widget not in self._unwanted]
        name, whole = self._name()
        name_width = min(whole, NAME_MAX)
        out: set[QWidget] = set()
        compact = False
        self._count.shorten(False)

        widths: dict[tuple[QWidget, bool], int] = {}

        def width_of(widget: QWidget, compact: bool) -> int:
            """Measured once for each placing: opening a note places the header 15 times."""
            known = widths.get((widget, compact))
            if known is None:
                known = widths[widget, compact] = self._width_of(widget, compact)
            return known

        def room() -> int:
            """What is left for the search box."""
            taken = LEFT + name_width + SPACE
            if self._reading not in out:
                taken += width_of(self._reading, False) + 2 * SPACE
            for widget in wanted:
                if widget not in out:
                    taken += SPACE + width_of(widget, compact)
            return self.width() - taken

        if room() < SEARCH_MIN:
            out.add(self._reading)
        tools = [widget for widget in self._study_tools if widget in wanted]
        if room() < SEARCH_MIN and tools:
            out.update(tools)
            self._count.shorten(True)
            widths.pop((self._count, False), None)
        if room() < SEARCH_MIN and self._focus in wanted:
            out.add(self._focus)
        if room() < SEARCH_MIN and self._full in wanted:
            out.add(self._full)
        if room() < SEARCH_MIN:
            name_width = max(min(name_width, NAME_MIN), name_width - (SEARCH_MIN - room()))
        if room() < SEARCH_MIN:
            compact = True
        if room() > SEARCH_MAX:
            name_width = min(whole, name_width + room() - SEARCH_MAX)
        self._crowded = frozenset(out)

        x = self._put(name, LEFT, name_width) + SPACE
        if self._reading not in out:
            x = self._put(self._reading, x, width_of(self._reading, False)) + 2 * SPACE
        self._put(self._search, x, max(min(room(), SEARCH_MAX), 0), HEIGHT)
        self._edit.set_compact(compact)
        right = self.width()
        for widget in reversed(wanted):
            if widget not in out:
                width = width_of(widget, compact)
                right -= width
                self._put(widget, right, width, HEIGHT if widget is self._edit else None)
                right -= SPACE
        for widget in (self._title, self._field, self._reading, *self._right):
            widget.setVisible(widget not in self._unwanted and widget not in out)

    def _put(self, widget: QWidget, x: int, width: int, height: int | None = None) -> int:
        """``widget`` at ``x``, in the middle of the row's height. Where it ends."""
        if height is None:
            hint = widget.sizeHint().height()
            height = min(max(hint, widget.minimumHeight()), widget.maximumHeight(), HEIGHT)
        widget.setGeometry(x, (HEIGHT - height) // 2, width, height)
        return x + width

    def minimumSizeHint(self) -> QSize:
        return QSize(0, HEIGHT)  # the window's own smallest size decides

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.place()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.place()

    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.LayoutRequest:  # a widget's own size changed
            self.place()
        return super().event(event)
