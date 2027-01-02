"""The graph sketcher (task 8.10, ``docs/design/Workshop — Graph sketcher.svg``): the lines,
or the same graph as LaTeX, beside the plane it is drawn on. The Workshop shows it as a
page, and a note in a pop-up; both keep the graph themselves and hear of every change with
``changed``.

One ``GraphSession`` is behind both sides. LaTeX with something wrong in it keeps the
switch on LaTeX, so nothing typed is lost: ``problem()`` says so, and what can be read is
drawn. Undo and redo (the buttons, Ctrl/Cmd+Z and Ctrl/Cmd+Y) are the lines' or, on that
side, the code's.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.graph import (
    MAX_LINES,
    SLIDER_HIGH,
    SLIDER_LOW,
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    View,
    read_graph,
    slider_text,
)
from notes_helper.core.graph_chance import Preset, with_distribution
from notes_helper.core.graph_edit import GraphSession, Sketch
from notes_helper.core.graph_paste import Columns, with_columns
from notes_helper.core.graph_tikz import Code, from_tikz, to_tikz, with_view
from notes_helper.ui import motion
from notes_helper.ui.graph.latex import LatexPanel, problem_text
from notes_helper.ui.graph.lines import LinesPanel, is_redo
from notes_helper.ui.graph.menus import AxesMenu, DistributionMenu, LineLookMenu
from notes_helper.ui.graph.plane import PlaneView
from notes_helper.ui.themed import set_icon

LINES_WIDTH: Final = 320
LATEX_WIDTH: Final = 440
SPACE: Final = 16
HIDE_LINES: Final = "Hide the lines"
SHOW_LINES: Final = "Show the lines"
FIX_FIRST: Final = "Change or remove the line with the warning first"


def stored(graph: Graph) -> Graph:
    """``graph`` as it is kept: without its empty lines."""
    return graph.arranged([i for i, line in enumerate(graph.lines) if line.text.strip()])


def _shown(graph: Graph) -> Graph:
    """``graph`` with a line to type in."""
    return graph if graph.lines else graph.with_new_line()


def _switches(graph: Graph) -> tuple[bool, ...]:
    """What is on or off under Axes and grid, each a step of its own."""
    unit = graph.degrees, graph.x_angle, graph.y_angle
    return graph.unwanted, graph.corners, graph.complex, *unit


class GraphSketcher(QWidget):
    changed = Signal()  # the graph, its view, or which saved graph it is
    problem_changed = Signal()

    def __init__(self, parent: QWidget | None = None, *, lines_width: int = LINES_WIDTH) -> None:
        super().__init__(parent)
        self._lines_width = lines_width
        self.session = GraphSession(Sketch(_shown(Graph())))
        self._latex = False
        self._code: Code | None = None
        self._before: Graph | None = None  # the graph when LaTeX was opened
        self._last_line: int | None = None  # typed in last
        self._moved_code = False  # the last change to the code was the plane moving
        # What to say about the points pasted last, and the lines it is about.
        self._pasted: tuple[int, str, tuple[GraphLine, ...]] | None = None

        self.panel = QFrame()
        self.panel.setObjectName("graphPanel")
        self.lines = LinesPanel()
        self.latex = LatexPanel()
        self.sides = QStackedWidget()
        self.sides.setObjectName("graphClear")
        self.latex.setObjectName("graphClear")
        self.sides.addWidget(self.lines)
        self.sides.addWidget(self.latex)
        column = QVBoxLayout(self.panel)
        column.setContentsMargins(16, 16, 16, 16)
        column.setSpacing(16)
        column.addLayout(self._build_bar())
        column.addWidget(self.sides, 1)
        self.plane = PlaneView()
        self._focus_left: QWidget | None = None  # what the plane took the keyboard from now
        self._folded = False  # the panel is hidden (task 9.26)
        self.fold_button = self.plane.add_corner_button("sidebar_close", HIDE_LINES)
        self.fold_button.clicked.connect(self._on_fold)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE)
        row.addWidget(self.panel)
        row.addWidget(self.plane, 1)

        lines = self.lines
        lines.text_changed.connect(self._set_text)
        lines.added.connect(self.add_line)
        lines.distribution_requested.connect(self.open_distribution_menu)
        lines.columns_pasted.connect(self.paste_columns)
        lines.removed.connect(self.remove_line)
        lines.look_requested.connect(self.open_look_menu)
        lines.value_changed.connect(self._set_value)
        lines.ends_changed.connect(self._set_ends)
        lines.step_ended.connect(self.session.end_step)
        lines.undo_requested.connect(self.undo)
        lines.redo_requested.connect(self.redo)
        self.latex.edited.connect(self._read_code)
        self.latex.history_changed.connect(self._show_history)
        self.plane.moved.connect(self._move)
        self.plane.axes_requested.connect(self.open_axes_menu)
        self.plane.resized.connect(self._show_meeting)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.focusChanged.connect(self._on_focus)
        self.start(Sketch(Graph()))

    def _build_bar(self) -> QHBoxLayout:
        self.mode_switch = QFrame()
        self.mode_switch.setObjectName("graphMode")
        self.mode_switch.setAccessibleName("Lines or LaTeX")
        self.mode_switch.setFixedSize(176, 40)
        switch = QHBoxLayout(self.mode_switch)
        switch.setContentsMargins(3, 3, 3, 3)
        switch.setSpacing(0)
        self.lines_button = self._mode_button("Lines", False)
        self.latex_button = self._mode_button("LaTeX", True)
        self.lines_button.setChecked(True)
        switch.addWidget(self.lines_button)
        switch.addWidget(self.latex_button)
        self._pill = motion.SlidingPill(
            self.mode_switch, [self.lines_button, self.latex_button], design_scale.pill(34)
        )
        self.undo_button = self._round_button("undo", "Undo", QKeySequence.StandardKey.Undo)
        self.redo_button = self._round_button("redo", "Redo", QKeySequence.StandardKey.Redo)
        self.undo_button.clicked.connect(self.undo)
        self.redo_button.clicked.connect(self.redo)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        bar.addWidget(self.mode_switch)
        bar.addStretch()
        bar.addWidget(self.undo_button)
        bar.addWidget(self.redo_button)
        return bar

    def _mode_button(self, text: str, latex: bool) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("graphModeButton")
        button.setCheckable(True)
        button.setAutoDefault(False)
        button.setFixedHeight(34)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self.set_latex(latex))
        return button

    def _round_button(self, name: str, tip: str, key: QKeySequence.StandardKey) -> QToolButton:
        button = QToolButton()
        button.setObjectName("graphRound")
        button.setProperty("role", "iconRound")
        button.setFixedSize(40, 40)
        button.setIconSize(QSize(20, 20))
        keys = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
        button.setToolTip(f"{tip} ({keys})")
        button.setAccessibleName(tip)
        set_icon(button, name, "text")
        return button

    @property
    def icon_buttons(self) -> tuple[QToolButton, ...]:
        return (self.undo_button, self.redo_button, *self.plane.buttons, self.fold_button)

    # The graph

    @property
    def graph(self) -> Graph:
        """The graph as it is kept: without empty lines."""
        return stored(self.session.graph)

    @property
    def saved_id(self) -> int | None:
        return self.session.sketch.saved_id

    @property
    def in_latex(self) -> bool:
        return self._latex

    def problem(self) -> str:
        """What keeps the LaTeX from being the graph, "" for nothing."""
        code = self._code
        return problem_text(code.problems) if code is not None and code.problems else ""

    def draft(self) -> str | None:
        """The LaTeX typed, while something in it is wrong: to be kept beside the graph."""
        return self.latex.text if self.problem() else None

    def start(self, sketch: Sketch, draft: str | None = None) -> None:
        """Show ``sketch``, with no history. ``draft``: LaTeX that was being typed."""
        self._leave_latex()
        self._last_line = None
        self.session.start(replace(sketch, graph=_shown(sketch.graph)))
        self.plane.set_start(sketch.graph.view)
        self._refresh()
        if draft is not None:
            self.set_latex(True, focus=False)
            self.latex.start(draft)
            self._read_code(draft)

    def show_sketch(self, sketch: Sketch) -> None:
        """Another graph instead of this one: undo brings this one back."""
        self._leave_latex()
        self._last_line = None
        self.session.show(replace(sketch, graph=_shown(sketch.graph)))
        self.plane.set_start(sketch.graph.view)
        self._refresh()
        self.changed.emit()

    def saved_as(self, saved_id: int | None) -> None:
        self.session.saved_as(saved_id)
        self.changed.emit()

    def _change(self, graph: Graph, key: str | None = None) -> None:
        if self.session.change(graph, key):
            self._refresh()
            self.changed.emit()

    def _refresh(self) -> None:
        graph = self.session.graph
        read = read_graph(graph)
        pasted = self._pasted
        if pasted is not None and pasted[2] != graph.lines:
            pasted = self._pasted = None  # something else was done since
        self.lines.set_graph(graph, read, pasted[:2] if pasted is not None else None)
        self.plane.set_graph(graph, read)
        self.plane.set_line(self.lines.current_line())
        self._show_meeting()
        self._show_history()

    @Slot()
    def _show_meeting(self) -> None:
        """Say so where the regions have no overlap, or none in the part shown."""
        self.lines.show_meeting(self.plane.meeting())

    @Slot()
    def _show_history(self) -> None:
        source = self.latex if self._latex else self.session
        self.undo_button.setEnabled(source.can_undo)
        self.redo_button.setEnabled(source.can_redo)

    # Lines

    @Slot(int, str)
    def _set_text(self, index: int, text: str) -> None:
        self._change(self.session.graph.with_text(index, text), f"line {index}")

    @Slot(int)
    def add_line(self, index: int) -> None:
        """A new line at ``index``, with the cursor in it."""
        graph = self.session.graph
        if len(graph.lines) >= MAX_LINES:
            return
        empty = next(
            (i for i in (index, index - 1) if i < len(graph.lines) and not graph.lines[i].text),
            None,
        )
        if empty is not None:  # there is an empty line already
            self.lines.focus_line(empty)
            return
        self._change(graph.with_new_line(index))
        self.lines.focus_line(index)

    @Slot()
    def open_distribution_menu(self) -> DistributionMenu:
        """The list of distributions to add, under its button."""
        button = self.lines.distribution_button
        menu = DistributionMenu(self)
        menu.picked.connect(self.add_distribution)

        def closed() -> None:
            button.show_open(False)
            button.setFocus(Qt.FocusReason.PopupFocusReason)

        menu.closed.connect(closed)
        button.show_open(True)
        menu.popup_at(button.mapToGlobal(QPoint(0, button.height() + 4)))
        return menu

    @Slot(object)
    def add_distribution(self, preset: object) -> None:
        """A distribution with its sliders, and the plane on it; the cursor in its line."""
        if not isinstance(preset, Preset):
            return
        graph, index = with_distribution(self.session.graph, preset)
        if len(graph.lines) > MAX_LINES:
            return
        self._change(graph)
        self.plane.set_start(graph.view)
        self.lines.focus_line(index, end=True)

    @Slot(int, object)
    def paste_columns(self, index: int, columns: object) -> None:
        """Two columns pasted into line ``index``: points there or in a line below."""
        if not isinstance(columns, Columns):
            return
        before = self.session.graph
        done = with_columns(before, index, columns)
        self._pasted = done.line, done.note, done.graph.lines
        if done.graph == before:
            self._refresh()
        else:
            self._change(done.graph)
        if done.graph.view != before.view:
            self.plane.set_start(done.graph.view)
        self.lines.focus_line(done.line, end=True)

    @Slot(int)
    def remove_line(self, index: int) -> None:
        """Take line ``index`` out; the cursor goes to the one in its place, or above."""
        graph = self.session.graph
        if index >= len(graph.lines):
            return
        above = not graph.lines[index].text  # Backspace in an empty line: up
        self._change(_shown(graph.without_line(index)))
        self.lines.focus_line(index - 1 if above and index else index, end=True)

    @Slot(int, float)
    def _set_value(self, index: int, value: float) -> None:
        graph = self.session.graph
        name = read_graph(graph).lines[index].name
        self._change(graph.with_text(index, slider_text(name, value)), f"slider {index}")

    @Slot(int, float, float)
    def _set_ends(self, index: int, low: float, high: float) -> None:
        graph = self.session.graph
        if low >= high:
            low, high = SLIDER_LOW, SLIDER_HIGH
        self._change(graph.with_line(index, replace(graph.lines[index], low=low, high=high)))

    @Slot(int)
    def open_look_menu(self, index: int) -> LineLookMenu:
        """The pop-up for a line's colour and style, under its key."""
        graph = self.session.graph
        button = self.lines.rows[index].key_button
        read = read_graph(graph)
        lines = read.lines
        kind, alone = lines[index].kind, lines[index].distribution is not None
        curves = {
            i: (graph.lines[i], said.latex())
            for i, said in enumerate(lines)
            if said.kind is LineKind.CURVE and i != index
        }
        menu = LineLookMenu(
            graph.lines[index],
            points=kind is LineKind.POINTS,
            region=kind is LineKind.REGION,
            bars=kind is LineKind.BARS,
            number=kind is LineKind.NUMBER,
            roots=kind is LineKind.ROOTS,
            part=alone and bool(lines[index].limits),
            others=curves if kind is LineKind.CURVE and not alone else None,
            parent=self,
        )

        def look(**change: object) -> None:
            graph = self.session.graph
            line = replace(graph.lines[index], **change)  # type: ignore[arg-type]
            self._change(graph.with_line(index, line))

        def pick_style(style: LineStyle) -> None:
            look(style=style)

        menu.colour_picked.connect(lambda colour: look(colour=colour))
        menu.style_picked.connect(pick_style)
        menu.shade_picked.connect(lambda shade: look(shade=shade))
        menu.fit_picked.connect(lambda fit, curve: look(fit=fit, fit_curve=curve))
        menu.number_picked.connect(lambda on: look(number=on))
        menu.polar_picked.connect(lambda on: look(polar=on))
        menu.hide_toggled.connect(lambda: look(hidden=not self.session.graph.lines[index].hidden))
        menu.closed.connect(lambda: button.setFocus(Qt.FocusReason.PopupFocusReason))
        menu.popup_at(button.mapToGlobal(QPoint(-6, button.height() + 10)))
        return menu

    # The plane

    @Slot(object)
    def _move(self, view: object) -> None:
        if not isinstance(view, View):
            return
        old = self.session.graph.as_drawn().view
        if not self.session.move(view):
            return
        view = self.session.graph.as_drawn().view
        self.plane.set_graph(self.session.graph)
        self._show_meeting()
        if self._latex:
            self.latex.put(with_view(self.latex.text, old, view), join=self._moved_code)
            self._moved_code = True
        self.changed.emit()

    @Slot()
    def open_axes_menu(self) -> AxesMenu | None:
        """The pop-up for the axes and the grid, beside its button."""
        if self.problem():
            return None
        menu = AxesMenu(self.session.graph, self)
        menu.changed.connect(self._set_axes)
        button = self.plane.axes_button
        menu.closed.connect(lambda: button.setFocus(Qt.FocusReason.PopupFocusReason))
        size = menu.sizeHint()
        menu.popup_at(button.mapToGlobal(QPoint(-size.width() - 10, 0)))
        return menu

    @Slot(object)
    def _set_axes(self, graph: object) -> None:
        if not isinstance(graph, Graph):
            return
        now = self.session.graph
        switched = _switches(now) != _switches(graph)
        turned = now.degrees != graph.degrees  # its numbers are in the other unit now
        new_plane = now.complex != graph.complex
        self._change(
            replace(
                now,
                lines=graph.lines if turned else now.lines,
                view=graph.view,
                x_label=graph.x_label,
                y_label=graph.y_label,
                grid=graph.grid,
                unwanted=graph.unwanted,
                corners=graph.corners,
                degrees=graph.degrees,
                x_angle=graph.x_angle,
                y_angle=graph.y_angle,
                complex=graph.complex,
            ),
            None if switched else "axes",
        )
        self.plane.set_start(graph.view)
        if self._latex:
            if turned or new_plane:
                self._before = self.session.graph
            self.latex.put(to_tikz(self.session.graph))
            self._moved_code = False
            self._read_code(self.latex.text)

    # LaTeX

    def set_latex(self, on: bool, *, focus: bool = True) -> bool:
        """Show the graph as LaTeX, or go back to its lines. False if the LaTeX has
        something wrong in it: then it stays, with the cursor where that is."""
        code = self._code
        if on and not self._latex:
            self._latex = True
            self._before = self.session.graph
            text = to_tikz(self.graph)
            self.latex.start(text)
            self._code = from_tikz(text, self._before)
            self.latex.show_code(self._code)
            self._moved_code = False
        elif not on and self._latex:
            if code is not None and code.problems:
                self.latex.box.go_to_line(code.problems[0].line)
                self._show_side()
                self.latex.box.setFocus(Qt.FocusReason.OtherFocusReason)
                return False
            self._leave_latex()
            self._refresh()
        self._show_side()
        self._show_history()
        if focus:
            if self._latex:
                self.latex.box.setFocus(Qt.FocusReason.OtherFocusReason)
            else:
                self.lines.focus_line(0, end=True)
        return True

    def _leave_latex(self) -> None:
        had = bool(self.problem())
        self._latex = False
        self._code = None
        self._before = None
        self.session.end_step()
        self._show_side()
        if had:
            self.problem_changed.emit()

    def _show_side(self) -> None:
        self.lines_button.setChecked(not self._latex)
        self.latex_button.setChecked(self._latex)
        self.sides.setCurrentWidget(self.latex if self._latex else self.lines)
        self.panel.setFixedWidth(LATEX_WIDTH if self._latex else self._lines_width)
        self._show_axes_button()

    def _show_axes_button(self) -> None:
        wrong = bool(self.problem())
        self.plane.axes_button.setEnabled(not wrong)
        self.plane.axes_button.setToolTip(FIX_FIRST if wrong else "Axes and grid")

    @Slot(str)
    def _read_code(self, text: str) -> None:
        had = bool(self.problem())
        code = from_tikz(text, self._before)
        self._code = code
        self._moved_code = False
        self.latex.show_code(code)
        self._show_axes_button()
        view = self.session.graph.view
        if self.session.change(_shown(code.graph), "latex"):
            if code.graph.view != view:
                self.plane.set_start(code.graph.view)
            self._refresh()
        self._show_history()
        if had != bool(code.problems):
            self.problem_changed.emit()
        self.changed.emit()

    # Undo

    @Slot()
    def undo(self) -> bool:
        if self._latex:
            self.latex.box.undo()
            return True
        return self._after_history(self.session.undo())

    @Slot()
    def redo(self) -> bool:
        if self._latex:
            self.latex.box.redo()
            return True
        return self._after_history(self.session.redo())

    def _after_history(self, done: bool) -> bool:
        if not done:
            return False
        focused = QApplication.focusWidget()
        inside = focused is not None and self.isAncestorOf(focused)
        line = self.lines.line_in_use()
        self._refresh()
        self.changed.emit()
        now = QApplication.focusWidget()
        if self._folded:
            return True  # the plane has the keyboard, and keeps it
        if line is not None and line >= len(self.lines.rows):  # its line is gone
            self.lines.focus_line(line, end=True)
        elif inside and (now is None or not self.isAncestorOf(now) or not now.isEnabled()):
            self.lines.focus_line(len(self.lines.rows) - 1, end=True)
        return True

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and (event.matches(QKeySequence.StandardKey.Undo) or is_redo(event))
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo()
        elif is_redo(event):
            self.redo()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = QApplication.focusWidget()  # Enter presses a button, as Space does
            if isinstance(focused, QAbstractButton) and self.isAncestorOf(focused):
                focused.click()
            else:
                event.ignore()
        else:
            super().keyPressEvent(event)

    # Its lines, folded away (task 9.26)

    @property
    def folded(self) -> bool:
        return self._folded

    def set_foldable(self, on: bool) -> None:
        """Whether a button on the plane folds the panel with the lines away. Off: the
        panel shows."""
        self.plane.show_corner_button(on)
        if not on:
            self.set_folded(False)

    @Slot()
    def _on_fold(self) -> None:
        self.set_folded(not self._folded)

    def set_folded(self, folded: bool) -> None:
        """Only the plane, which takes the keyboard; or the lines beside it again, with the
        keyboard where the student types."""
        if folded == self._folded:
            return
        focused = self.window().focusWidget()
        inside = focused is not None and (focused is self or self.isAncestorOf(focused))
        self._folded = folded
        if folded and inside:
            self.plane.setFocus(Qt.FocusReason.OtherFocusReason)  # before its line is hidden
        self.panel.setVisible(not folded)
        text = SHOW_LINES if folded else HIDE_LINES
        set_icon(self.fold_button, "sidebar_open" if folded else "sidebar_close", "text")
        self.fold_button.setToolTip(text)
        self.fold_button.setAccessibleName(text)
        if not folded and inside:
            self.focus_start()

    # Focus

    def start_widget(self) -> QWidget:
        """Where the student types: the line typed in last, else the first empty line, or
        the first, with the cursor at its end. The plane while the lines are folded away."""
        if self._folded:
            return self.plane
        if self._latex:
            return self.latex.box
        lines = self.session.graph.lines
        at = self._last_line
        if at is None or at >= len(lines):
            at = next((i for i, line in enumerate(lines) if not line.text), 0)
        field = self.lines.rows[at].field
        field.end(False)
        return field

    def focus_start(self) -> None:
        self.start_widget().setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(QWidget, QWidget)
    def _on_focus(self, old: QWidget | None, new: QWidget | None) -> None:
        """The line in use is drawn thicker, also while its colour is being picked."""
        self.lines.show_focus()
        if new is not None and self.isAncestorOf(new):
            line = self.lines.current_line()
            self.plane.set_line(line)
            self._last_line = line if line is not None else self._last_line
        if new is self.plane and old is not None and self.panel.isAncestorOf(old):
            self._focus_left = old
            QTimer.singleShot(0, self, self._forget_focus)

    @Slot()
    def _forget_focus(self) -> None:
        self._focus_left = None

    @Slot()
    def undo_press_focus(self) -> None:
        """A button on the plane was pressed: Qt gave the plane the keyboard just before, as
        the button takes none. Back to the line it was on."""
        if self._focus_left is not None:
            self._focus_left.setFocus(Qt.FocusReason.OtherFocusReason)
