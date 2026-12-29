"""The edit toolbar (tasks 4.2 and 8.30), as in ``docs/design/Reader — One-row edit bar.svg``.

One row at every width, in one order: Undo and Redo; the block type, Format (task 6.4: Bold,
Italic, Code, Formula; 7.20 Subscript and Superscript; 7.22 Symbol...; 7.24 Equation...;
8.13 Callout) and Size; Text colour and Highlight (6.16); Indent, Outdent and Move under…
(4.4); Insert ("+") and Delete. When the bar is too narrow, Size, Text colour and Move under…
leave it first, then Highlight, then groups from the right (``tool_row.ToolRow``). "⋯" shows
as soon as any tool is hidden, and lists what is not in the bar; its key lists every tool, at
any width. Size, Text colour and Highlight are always in the Format menu too, and Move
under… in the row's right-click menu.

A status message (a recovered draft, a picture that could not be read) shows in a full-width
banner under that row, with a close button to dismiss it; the banner is hidden while there is
no message, so the toolbar stays one row tall. A one-time tip (task 5.3) shows the same way,
in its own banner. The header's ✓ saves (task 8.29).

The toolbar only says what was chosen, through its signals; the reader applies it to the
selection. Every control but Undo and Redo is disabled while nothing is selected. Its
buttons, popover items and swatches never take the focus, so the text being edited keeps it;
closing a popover or a menu emits ``focus_return`` so the reader can hand the focus back to
the note (task 5.9).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QPoint, QSize, Qt, Signal, SignalInstance
from PySide6.QtGui import QAction, QColor, QHideEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core import toolbar as choices
from notes_helper.core.marks import Format
from notes_helper.core.model import NodeType, Style
from notes_helper.core.scripts import LABELS, Script
from notes_helper.ui import motion
from notes_helper.ui.callouts import CalloutMenu
from notes_helper.ui.editor.tool_row import ToolRow
from notes_helper.ui.help.tips import TipBanner
from notes_helper.ui.shortcuts import insert_name, set_tip, tip_keys, type_name
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

SWATCH: Final = 30
TYPE_PADDING: Final = 25  # the block type's text: 12 px at each side, and a little air
MORE_TIP: Final = "More tools"
BLOCK_TYPE_LABEL: Final = "Block type"
COLOUR_LABEL: Final = "Text colour"
SYMBOL_LABEL: Final = "Symbol\u2026"
# Each format's icon in the Format menu, and its shortcut (``ui.shortcuts``).
FORMAT_SHORTCUTS: Final = {
    Format.BOLD: "bold",
    Format.ITALIC: "italic",
    Format.CODE: "code",
    Format.MATH: "formula",
}
FORMAT_ICONS: Final = {
    Format.BOLD: "bold",
    Format.ITALIC: "italic",
    Format.CODE: "code",
    Format.MATH: "formula",
}


LINK_MENU_LABEL: Final = "Link to a heading…"
HIGHLIGHT_TIP: Final = "Highlight"
NO_HIGHLIGHT: Final = "No highlight"
DEFAULT_COLOUR: Final = "Default colour"


class NoColourSwatch(QToolButton):
    """The "no colour" swatch: a hollow rounded square crossed by a diagonal slash, so it
    reads as "none" and not as one more colour. Default in Text colour, No highlight in
    Highlight."""

    def __init__(self, label: str) -> None:
        super().__init__()
        self.setObjectName("swatch")
        self.setProperty("shape", "none")
        self.setFixedSize(SWATCH, SWATCH)
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # repaint as the mouse comes and goes

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hovered = self.underMouse()
        box = self.rect().adjusted(5, 5, -5, -5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(tokens.text if hovered else tokens.text_muted), 1.6))
        painter.drawRoundedRect(box, design_scale.TINY, design_scale.TINY)
        painter.setPen(QPen(QColor(tokens.danger), 1.8))
        painter.drawLine(box.bottomLeft() + QPoint(2, -2), box.topRight() + QPoint(-2, 2))
        painter.end()


def _icon_button(name: str, tip: str, *, colour: str | None = None) -> QToolButton:
    """``colour`` is the icon's theme token ("text" by default)."""
    button = QToolButton()
    button.setProperty("role", "iconSmall")
    set_icon(button, name, colour or "text")
    button.setIconSize(QSize(18, 18))
    button.setFixedSize(36, 36)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return button


def _steady_width(button: QToolButton, texts: list[str]) -> None:
    """Keep ``button`` wide enough for the longest of ``texts`` (the block types), so
    changing its text never moves the tools after it."""
    button.ensurePolished()
    longest = max(button.fontMetrics().horizontalAdvance(text) for text in texts)
    button.setFixedWidth(longest + TYPE_PADDING)


class Popover(QFrame):
    """A small titled pop-up under a toolbar button, with a close button: Insert,
    Delete and Text colour in the mockups. Choosing anything closes it. ``closed`` is
    emitted whenever it hides, chosen or not."""

    closed = Signal()

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("popover")
        self.setAccessibleName(title)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(6)
        top = QHBoxLayout()
        label = QLabel(title)
        label.setObjectName("popoverTitle")
        self.close_button = _icon_button("close", "Close")
        self.close_button.clicked.connect(self.close)
        top.addWidget(label, 1)
        top.addWidget(self.close_button)
        layout.addLayout(top)
        self.body = layout

    def add_item(self, text: str, slot: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("popoverItem")
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(self.close)
        button.clicked.connect(slot)
        self.body.addWidget(button)
        return button

    def show_under(self, anchor: QWidget) -> None:
        self.adjustSize()
        self.move(anchor.mapToGlobal(QPoint(0, anchor.height() + 6)))
        self.show()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.closed.emit()

    def buttons(self) -> list[QAbstractButton]:
        return [b for b in self.findChildren(QAbstractButton) if b is not self.close_button]


class StatusBanner(QFrame):
    """A full-width message under the toolbar's controls, with a dismiss button. Hidden
    while its text is empty: ``setText("")`` and ``clear`` hide it. It fades in and out
    (task 7.8)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editStatusBanner")
        self._text = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 4, 6)
        layout.setSpacing(8)
        self.label = QLabel()
        self.label.setObjectName("editStatus")
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.dismiss_button = _icon_button("close", "Dismiss")
        self.dismiss_button.setFixedSize(28, 28)
        self.dismiss_button.clicked.connect(self.clear)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.dismiss_button, 0, Qt.AlignmentFlag.AlignTop)
        self.hide()

    def text(self) -> str:
        """The message; "" while it is hidden or fading out."""
        return self._text

    def setText(self, text: str) -> None:
        self._text = text
        self.setAccessibleDescription(text)
        if text:
            self.label.setText(text)
            motion.fade_in(self)
        else:
            motion.fade_out(self)  # the old words stay while it fades
            if not self.isVisible():
                self.label.setText("")

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if not self._text:
            self.label.setText("")

    def clear(self) -> None:
        self.setText("")


@dataclass(frozen=True)
class _Tool:
    """A tool as the "⋯" list shows it: the button it stands for, and what choosing it does:
    ``act``, or opening ``menu``."""

    button: QToolButton
    icon: str
    label: str
    act: Callable[[], None] | None = None
    menu: QMenu | None = None
    key: str | None = None  # its name in the shortcut table
    colour: str = "text"


class EditToolbar(QFrame):
    undo_clicked = Signal()
    redo_clicked = Signal()
    type_chosen = Signal(object)  # NodeType
    format_chosen = Signal(object)  # core.marks.Format
    script_chosen = Signal(object)  # core.scripts.Script: Subscript or Superscript
    link_clicked = Signal()  # Link to a heading... in the Format menu (9.9)
    symbol_clicked = Signal()  # Symbol... in the Format menu: the symbol picker (7.22)
    equation_clicked = Signal()  # Equation... in the Format menu: the equation editor (7.24)
    highlight_chosen = Signal(object)  # a core.marks.HIGHLIGHTS format, or None
    highlight_toggled = Signal()  # Highlight in the Format menu: the last colour, or off
    hidden_toggled = Signal()  # the eye toggle (task 6.17): hide or show in study mode
    callout_chosen = Signal(object)  # a core.callout.Callout, or None: no callout (8.13)
    pill_toggled = Signal()  # "Toggle pill" in the block type menu
    size_chosen = Signal(object)  # str | None
    colour_chosen = Signal(object)  # str | None
    indent_clicked = Signal()
    outdent_clicked = Signal()
    move_under_clicked = Signal()
    insert_chosen = Signal(object)  # NodeType
    graph_clicked = Signal()  # Insert > Graph...: the graph sketcher (task 8.10)
    chart_clicked = Signal()  # Insert > Chart...: the chart pop-up (task 9.21)
    diagram_clicked = Signal()  # Insert > Diagram...: the diagram pop-up (task 9.25)
    remove_line_clicked = Signal()
    drop_block_clicked = Signal()
    focus_return = Signal()  # a popover or dropdown menu closed: the note takes the focus

    def __init__(
        self,
        undo_tip: str,
        redo_tip: str,
        move_under_tip: str = choices.MOVE_UNDER_LABEL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("editBar")
        tokens = current_tokens()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 10, 8)  # Split at 1536 px has 5 px to spare
        outer.setSpacing(6)
        self.undo_button = _icon_button("undo", undo_tip)
        self.undo_button.clicked.connect(self.undo_clicked)
        self.redo_button = _icon_button("redo", redo_tip)
        self.redo_button.clicked.connect(self.redo_clicked)

        self.type_button = self._dropdown("Normal Block", BLOCK_TYPE_LABEL)
        type_menu = QMenu(BLOCK_TYPE_LABEL, self.type_button)
        for node_type, label in choices.BLOCK_TYPES:
            type_menu.addAction(label, self._emitter(self.type_chosen, node_type))
        type_menu.addSeparator()
        self.pill_action = type_menu.addAction("Toggle pill", self.pill_toggled.emit)
        self.pill_action.setObjectName("togglePill")
        type_menu.aboutToShow.connect(lambda: self._show_type_keys(type_menu))
        self.type_button.setMenu(type_menu)
        type_menu.aboutToHide.connect(self.focus_return)

        # One dropdown, not four buttons: the toolbar has little room. Its keys
        # (Ctrl/Cmd+B, I, Shift+C, Shift+E) are the one-press way.
        self.format_button = self._dropdown("Format", "Bold, italic, code or formula")
        self.format_menu = QMenu("Format", self.format_button)
        self.format_actions: dict[Format, QAction] = {}
        for fmt, label in choices.FORMATS:
            action = self.format_menu.addAction(label, self._emitter(self.format_chosen, fmt))
            action.setObjectName(f"format_{fmt.value}")
            set_icon(action, FORMAT_ICONS[fmt], "text")
            self.format_actions[fmt] = action
        self.format_menu.addSeparator()
        self.script_actions: dict[Script, QAction] = {}
        for kind in (Script.SUB, Script.SUPER):
            action = self.format_menu.addAction(
                LABELS[kind], self._emitter(self.script_chosen, kind)
            )
            action.setObjectName(f"format_{kind.value}")
            set_icon(action, kind.value, "text")
            self.script_actions[kind] = action
        self.symbol_action = self.format_menu.addAction(SYMBOL_LABEL, self.symbol_clicked.emit)
        self.symbol_action.setObjectName("format_symbol")
        set_icon(self.symbol_action, "symbol", "text")
        self.link_action = self.format_menu.addAction(LINK_MENU_LABEL, self.link_clicked.emit)
        self.link_action.setObjectName("format_link")
        set_icon(self.link_action, "link", "text")
        self.equation_action = self.format_menu.addAction(
            choices.EQUATION_LABEL, self.equation_clicked.emit
        )
        self.equation_action.setObjectName("format_equation")
        set_icon(self.equation_action, "equation", "text")
        self.format_menu.addSeparator()
        # Here at every width: the bar has no room for their buttons in Split (task 8.30).
        self.format_menu.addMenu(self._size_menu(self.format_menu))
        self.format_menu.addMenu(self._colour_menu(self.format_menu))
        self.format_menu.addSeparator()
        self.highlight_action = self.format_menu.addAction(
            choices.HIGHLIGHT_LABEL, self.highlight_toggled.emit
        )
        self.highlight_action.setObjectName("format_highlight")
        set_icon(self.highlight_action, "highlight", "text")
        # Whether the highlight at hand is hidden in study mode (None: no highlight there):
        # the reader's answer, asked as the menu or the popover opens.
        self.hidden_state: Callable[[], bool | None] = lambda: None
        self.hide_action = self.format_menu.addAction(choices.HIDE_LABEL, self.hidden_toggled.emit)
        self.hide_action.setObjectName("format_hidden")
        self.format_menu.addSeparator()
        # What the selection is now, asked as the menu opens, as for ``hidden_state``.
        self.callout_state: Callable[[], choices.CalloutState] = lambda: choices.CalloutState(
            None, False, False
        )
        self.callout_menu = CalloutMenu(self.callout_chosen.emit, self.format_menu)
        self.format_menu.addMenu(self.callout_menu)
        self.format_menu.aboutToShow.connect(self._show_format_keys)
        self.format_button.setMenu(self.format_menu)
        self.format_menu.aboutToHide.connect(self.focus_return)

        self.size_button = self._dropdown("Size", "Text size")
        size_menu = self._size_menu(self.size_button)
        self.size_button.setMenu(size_menu)
        size_menu.aboutToHide.connect(self.focus_return)

        self.colour_button = _icon_button("palette", COLOUR_LABEL)
        self.colour_popover = Popover(COLOUR_LABEL, self)
        swatches = QHBoxLayout()
        swatches.setSpacing(10)
        self.swatches: dict[str | None, QToolButton] = {}
        for colour, label in choices.COLOURS:
            value = getattr(tokens, f"note_{colour}")
            swatches.addWidget(self._swatch(colour, label, value, round_=True))
        default = NoColourSwatch(DEFAULT_COLOUR)
        default.clicked.connect(self.colour_popover.close)
        default.clicked.connect(self._emitter(self.colour_chosen, None))
        self.swatches[None] = default
        swatches.addWidget(default)
        self.colour_popover.body.addLayout(swatches)
        self.colour_popover.closed.connect(self.focus_return)
        self.colour_button.clicked.connect(
            lambda: self.colour_popover.show_under(self.colour_button)
        )

        self.highlight_button = _icon_button("highlight", HIGHLIGHT_TIP)
        set_tip(self.highlight_button, "highlight", f"{HIGHLIGHT_TIP} ({{keys}})")
        self.highlight_popover = Popover(HIGHLIGHT_TIP, self)
        marks_row = QHBoxLayout()
        marks_row.setSpacing(10)
        self.highlight_swatches: dict[Format | None, QToolButton] = {}
        for colour, label in choices.HIGHLIGHT_COLOURS:
            value = getattr(tokens, colour.value)
            button = self._swatch_button(label, value, round_=True)
            button.clicked.connect(self.highlight_popover.close)
            button.clicked.connect(self._emitter(self.highlight_chosen, colour))
            self.highlight_swatches[colour] = button
            marks_row.addWidget(button)
        none = NoColourSwatch(NO_HIGHLIGHT)
        none.clicked.connect(self.highlight_popover.close)
        none.clicked.connect(self._emitter(self.highlight_chosen, None))
        self.highlight_swatches[None] = none
        marks_row.addWidget(none)
        line = QFrame()
        line.setObjectName("popoverDivider")
        line.setFrameShape(QFrame.Shape.VLine)
        marks_row.addWidget(line)
        self.hide_button = QToolButton()
        self.hide_button.setObjectName("hideToggle")
        self.hide_button.setFixedSize(SWATCH, SWATCH)
        self.hide_button.setIconSize(QSize(20, 20))
        self.hide_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide_button.setAutoRaise(True)
        self.hide_button.clicked.connect(self.highlight_popover.close)
        self.hide_button.clicked.connect(self.hidden_toggled.emit)
        marks_row.addWidget(self.hide_button)
        self.highlight_popover.body.addLayout(marks_row)
        self.highlight_popover.closed.connect(self.focus_return)
        self.highlight_button.clicked.connect(self._show_highlight_popover)

        self.indent_button = _icon_button("indent", "Indent")
        self.indent_button.clicked.connect(self.indent_clicked)
        self.outdent_button = _icon_button("outdent", "Outdent")
        self.outdent_button.clicked.connect(self.outdent_clicked)
        self.move_under_button = _icon_button("move_under", move_under_tip)
        self.move_under_button.clicked.connect(self.move_under_clicked)

        # A grey "+", like the other tools that open a list; the sidebar's blue one adds a note.
        self.insert_button = _icon_button("plus", "Insert")
        self.insert_button.setObjectName("toolbarInsert")
        self.insert_popover = Popover("Insert", self)
        for node_type, label in choices.INSERT_TYPES:
            item = self.insert_popover.add_item(
                f"+ {label}", self._emitter(self.insert_chosen, node_type)
            )
            article = "an" if label[0] in "AEIOU" else "a"
            tip = f"Insert {article} {label.lower()}"
            if node_type in choices.INSERT_KEYS or node_type is NodeType.TABLE:
                set_tip(item, insert_name(node_type), f"{tip} ({{keys}})")  # follows recorded keys
        self.graph_item = self.insert_popover.add_item(
            f"+ {choices.GRAPH_LABEL}", self.graph_clicked.emit
        )
        self.graph_item.setToolTip("Draw a graph and insert it")
        self.chart_item = self.insert_popover.add_item(
            f"+ {choices.CHART_LABEL}", self.chart_clicked.emit
        )
        self.chart_item.setToolTip("Make a bar, line or pie chart and insert it")
        self.diagram_item = self.insert_popover.add_item(
            f"+ {choices.DIAGRAM_LABEL}", self.diagram_clicked.emit
        )
        self.diagram_item.setToolTip("Draw a geometry diagram and insert it")
        self.insert_popover.closed.connect(self.focus_return)
        self.insert_button.clicked.connect(
            lambda: self.insert_popover.show_under(self.insert_button)
        )

        self.delete_button = _icon_button("delete", "Delete", colour="danger")
        self.delete_popover = Popover("Delete", self)
        self.delete_popover.add_item("Remove Line", self.remove_line_clicked.emit)
        self.delete_popover.add_item("Drop Block", self.drop_block_clicked.emit)
        self.delete_popover.closed.connect(self.focus_return)
        self.delete_button.clicked.connect(
            lambda: self.delete_popover.show_under(self.delete_button)
        )

        self.status = StatusBanner(self)
        self.tip_banner = TipBanner(self)

        self.more_button = _icon_button("more_tools", MORE_TIP)
        self.more_button.setObjectName("moreTools")
        set_tip(self.more_button, "more_tools", f"{MORE_TIP} ({{keys}})")
        self.more_button.clicked.connect(lambda: self.open_more())
        self.more_menu = QMenu(self)
        self.more_menu.setObjectName("moreToolsMenu")
        self.more_menu.aboutToHide.connect(self.focus_return)
        self._tools = self._tool_list()

        _steady_width(
            self.type_button, [BLOCK_TYPE_LABEL, *(label for _, label in choices.BLOCK_TYPES)]
        )
        self.row = ToolRow(
            [[tool.button for tool in group] for group in self._tools],
            (
                (self.size_button, self.colour_button, self.move_under_button),
                (self.highlight_button,),
            ),
            self.more_button,
        )
        outer.addWidget(self.row)
        outer.addWidget(self.status)
        outer.addWidget(self.tip_banner)
        self.set_selection([])

    # The "⋯" list (task 8.30)

    def _tool_list(self) -> tuple[tuple[_Tool, ...], ...]:
        """The tools in the bar's order, a group at a time, as "⋯" lists them."""
        lists = self.more_menu
        insert_menu = QMenu("Insert", lists)
        for node_type, label in choices.INSERT_TYPES:
            action = insert_menu.addAction(label, self._emitter(self.insert_chosen, node_type))
            action.setObjectName(f"more_insert_{node_type.value}")
        graph = insert_menu.addAction(choices.GRAPH_LABEL, self.graph_clicked.emit)
        graph.setObjectName("more_insert_graph")
        chart = insert_menu.addAction(choices.CHART_LABEL, self.chart_clicked.emit)
        chart.setObjectName("more_insert_chart")
        diagram = insert_menu.addAction(choices.DIAGRAM_LABEL, self.diagram_clicked.emit)
        diagram.setObjectName("more_insert_diagram")
        insert_menu.aboutToShow.connect(lambda: self._show_insert_keys(insert_menu))
        delete_menu = QMenu("Delete", lists)
        delete_menu.addAction("Remove Line", self.remove_line_clicked.emit)
        delete_menu.addAction("Drop Block", self.drop_block_clicked.emit)
        return (
            (
                _Tool(self.undo_button, "undo", "Undo", self.undo_clicked.emit, key="undo"),
                _Tool(self.redo_button, "redo", "Redo", self.redo_clicked.emit, key="redo"),
            ),
            (
                _Tool(self.type_button, "outline", BLOCK_TYPE_LABEL, menu=self.type_button.menu()),
                _Tool(self.format_button, "bold", "Format", menu=self.format_menu),
                _Tool(self.size_button, "text_size", "Size", menu=self._size_menu(lists)),
            ),
            (
                _Tool(self.colour_button, "palette", COLOUR_LABEL, menu=self._colour_menu(lists)),
                _Tool(
                    self.highlight_button,
                    "highlight",
                    HIGHLIGHT_TIP,
                    menu=self._highlight_menu(lists),
                    key="highlight",
                ),
            ),
            (
                _Tool(self.indent_button, "indent", "Indent", self.indent_clicked.emit),
                _Tool(self.outdent_button, "outdent", "Outdent", self.outdent_clicked.emit),
                _Tool(
                    self.move_under_button,
                    "move_under",
                    choices.MOVE_UNDER_LABEL,
                    self.move_under_clicked.emit,
                    key="move_under",
                ),
            ),
            (
                _Tool(self.insert_button, "plus", "Insert", menu=insert_menu),
                _Tool(self.delete_button, "delete", "Delete", menu=delete_menu, colour="danger"),
            ),
        )

    def _size_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu("Size", parent)
        set_icon(menu.menuAction(), "text_size", "text")
        for size, label in choices.SIZES:
            menu.addAction(label, self._emitter(self.size_chosen, size))
        return menu

    def _colour_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(COLOUR_LABEL, parent)
        set_icon(menu.menuAction(), "palette", "text")
        for colour, label in choices.COLOURS:
            action = menu.addAction(label, self._emitter(self.colour_chosen, colour))
            set_icon(action, "dot", f"note_{colour}")
        none = menu.addAction(DEFAULT_COLOUR, self._emitter(self.colour_chosen, None))
        set_icon(none, "no_colour", "text_muted")
        return menu

    def _highlight_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(HIGHLIGHT_TIP, parent)
        for colour, label in choices.HIGHLIGHT_COLOURS:
            action = menu.addAction(label, self._emitter(self.highlight_chosen, colour))
            set_icon(action, "dot", colour.value)
        none = menu.addAction(NO_HIGHLIGHT, self._emitter(self.highlight_chosen, None))
        set_icon(none, "no_colour", "text_muted")
        menu.addSeparator()
        self.more_hide_action = menu.addAction(choices.HIDE_LABEL, self.hidden_toggled.emit)
        menu.aboutToShow.connect(self.show_hidden_state)
        return menu

    def _show_type_keys(self, menu: QMenu) -> None:
        """Each type's keys beside it in the menu, as recorded now (task 8.3)."""
        for (node_type, label), action in zip(choices.BLOCK_TYPES, menu.actions(), strict=False):
            action.setText(f"{label}\t{tip_keys(type_name(node_type))}")

    def _show_insert_keys(self, menu: QMenu) -> None:
        for (node_type, label), action in zip(choices.INSERT_TYPES, menu.actions(), strict=False):
            action.setText(f"{label}\t{tip_keys(insert_name(node_type))}")

    def open_more(self, *, every: bool = False) -> None:
        """Open "⋯": the tools that are not in the bar now or, for its key, ``every`` tool,
        with the first one chosen, so the arrow keys and Enter reach them all."""
        hidden = self.row.hidden_tools()
        menu = self.more_menu
        menu.clear()
        for group in self._tools:
            listed = [tool for tool in group if every or tool.button in hidden]
            if listed and not menu.isEmpty():
                menu.addSeparator()
            for tool in listed:
                self._list_tool(menu, tool)
        corner = self.row.mapToGlobal(QPoint(self.row.width(), self.row.height() + 6))
        menu.popup(corner - QPoint(menu.sizeHint().width(), 0))
        if every:
            first = next((a for a in menu.actions() if a.isEnabled() and a.text()), None)
            if first is not None:
                menu.setActiveAction(first)

    @staticmethod
    def _list_tool(menu: QMenu, tool: _Tool) -> None:
        text = f"{tool.label}\t{tip_keys(tool.key)}" if tool.key else tool.label
        if tool.menu is not None:
            action = menu.addMenu(tool.menu)
            action.setText(text)
        else:
            assert tool.act is not None
            action = menu.addAction(text, tool.act)
        action.setObjectName(f"more_{tool.icon}")
        set_icon(action, tool.icon, tool.colour)
        action.setEnabled(tool.button.isEnabled())

    def _show_highlight_popover(self) -> None:
        self.show_hidden_state()
        self.highlight_popover.show_under(self.highlight_button)

    def show_hidden_state(self) -> None:
        """The eye toggle as things are now. Icon and tooltip both show what a click
        does (eye-off: hide it, eye: show it again), disabled with no highlight at hand."""
        state = self.hidden_state()
        text = choices.SHOW_LABEL if state else choices.HIDE_LABEL
        icon = "eye" if state else "eye_off"
        for item in (self.hide_button, self.hide_action, self.more_hide_action):
            item.setEnabled(state is not None)
            set_icon(item, icon, "text")
        self.hide_button.setToolTip(text)
        self.hide_button.setAccessibleName(text)
        self.hide_action.setText(text)
        self.more_hide_action.setText(text)

    def _show_format_keys(self) -> None:
        """Each format's keys beside it in the menu, as recorded now."""
        self.show_hidden_state()
        self.callout_menu.show_state(self.callout_state())
        for fmt, label in choices.FORMATS:
            self.format_actions[fmt].setText(f"{label}\t{tip_keys(FORMAT_SHORTCUTS[fmt])}")
        for kind, action in self.script_actions.items():
            action.setText(f"{LABELS[kind]}\t{tip_keys(kind.value)}")
        self.link_action.setText(f"{LINK_MENU_LABEL}\t{tip_keys('link')}")
        self.symbol_action.setText(f"{SYMBOL_LABEL}\t{tip_keys('symbol')}")
        self.equation_action.setText(f"{choices.EQUATION_LABEL}\t{tip_keys('equation')}")
        self.highlight_action.setText(f"{choices.HIGHLIGHT_LABEL}\t{tip_keys('highlight')}")

    @staticmethod
    def _emitter(signal: SignalInstance, value: object) -> Callable[[], None]:
        return lambda: signal.emit(value)

    def _dropdown(self, text: str, tip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("toolbarDropdown")
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return button

    def _swatch(self, colour: str | None, label: str, value: str, *, round_: bool) -> QToolButton:
        button = self._swatch_button(label, value, round_=round_)
        button.clicked.connect(self.colour_popover.close)
        button.clicked.connect(self._emitter(self.colour_chosen, colour))
        self.swatches[colour] = button
        return button

    @staticmethod
    def _swatch_button(label: str, value: str, *, round_: bool) -> QToolButton:
        button = QToolButton()
        button.setObjectName("swatch")
        button.setProperty("shape", "round" if round_ else "square")
        button.setFixedSize(SWATCH + (12 if not round_ else 0), SWATCH)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setStyleSheet(f"QToolButton#swatch {{ background-color: {value}; }}")
        return button

    @property
    def selection_controls(self) -> list[QAbstractButton]:
        """The controls that act on the selection."""
        return [
            self.type_button,
            self.format_button,
            self.size_button,
            self.colour_button,
            self.highlight_button,
            self.indent_button,
            self.outdent_button,
            self.move_under_button,
            self.insert_button,
            self.delete_button,
        ]

    def set_selection(self, nodes: list[tuple[NodeType, Style]]) -> None:
        """Show the type of what is selected when all of it has one. Controls that act on
        the selection are disabled while it is empty."""
        for control in self.selection_controls:
            control.setEnabled(bool(nodes))
        plain = (NodeType.IMAGE, NodeType.TABLE, NodeType.EQUATION)
        text_types = {t for t, _ in nodes if t not in plain}
        equations = any(t is NodeType.EQUATION for t, _ in nodes)
        self.type_button.setEnabled(bool(text_types))
        # A caption stays plain text, and so do table cells; an equation takes only a
        # highlight, over all of it. Equation... is there for any row (task 7.24).
        for action in (*self.format_actions.values(), *self.script_actions.values()):
            action.setEnabled(bool(text_types))
        self.highlight_action.setEnabled(bool(text_types) or equations)
        self.highlight_button.setEnabled(bool(text_types) or equations)
        labels = dict(choices.BLOCK_TYPES)
        only = next(iter(text_types)) if len(text_types) == 1 else None
        self.type_button.setText(labels.get(only, BLOCK_TYPE_LABEL) if only else BLOCK_TYPE_LABEL)
        if not nodes:
            self.colour_popover.close()
            self.highlight_popover.close()
            self.insert_popover.close()
            self.delete_popover.close()

    def set_history(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_button.setEnabled(can_undo)
        self.redo_button.setEnabled(can_redo)
