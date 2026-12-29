"""The diagram pop-up over a note (task 9.25, ``docs/design/Reader — Geometry diagrams.svg``):
what is in the drawing on the left, with the settings of the thing selected, or all of it as
LaTeX; the drawing on the right.

"New diagram" is from Insert or a row's menu; "Edit diagram" is for one in the note.
``finished_diagram(diagram)`` fires with Insert or Update, and the note then changes in one undo
step. Cancel, ✕ and Escape change nothing, but Escape asks once more when something was drawn,
as it is also the key that stops a line half-way. While something in the LaTeX is wrong, Insert
waits and the switch stays on LaTeX, so nothing typed is lost.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Final

from PySide6.QtCore import QEvent, QSize, Qt, Signal, Slot
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core import geometry as geo
from notes_helper.core.geometry import Diagram, Ref, Tool
from notes_helper.core.geometry_edit import DiagramSession
from notes_helper.core.geometry_tikz import Code, from_tikz, to_tikz
from notes_helper.ui import motion
from notes_helper.ui.diagram.area import DiagramArea
from notes_helper.ui.diagram.settings import SettingsPanel
from notes_helper.ui.diagram.things import ThingsList
from notes_helper.ui.graph.latex import LatexPanel, problem_text
from notes_helper.ui.graph.lines import is_redo
from notes_helper.ui.overlay import Popup
from notes_helper.ui.themed import set_icon

SIDE_WIDTH: Final = 320
LATEX_WIDTH: Final = 440
NOTHING_DRAWN: Final = "Draw something first"
FIX_FIRST: Final = "Change or remove the line with the warning first"
LEFT_OUT: Final = "Read past, as the app draws without it: {0}."
ESCAPE_AGAIN: Final = "Esc once more closes without saving"
LOOKS: Final[dict[Tool, tuple[str, type]]] = {
    Tool.LINE: ("line", geo.Line),
    Tool.POLYGON: ("polygon", geo.Polygon),
    Tool.CIRCLE: ("circle", geo.Circle),
    Tool.ARC: ("arc", geo.Arc),
    Tool.ANGLE: ("angle", geo.Angle),
}
LOOK_FIELDS: Final = ("colour", "style", "fill", "arrow", "sign")


class DiagramPopup(Popup):
    finished_diagram = Signal(object)  # a Diagram

    def __init__(self, diagram: Diagram | None = None, parent: QWidget | None = None) -> None:
        """``diagram``: the one in the note, to edit; None for a new one."""
        super().__init__(parent)
        self.setObjectName("graphPopup")
        self._new = diagram is None
        self._before = diagram or Diagram()
        self.session = DiagramSession(self._before)
        self._refs: tuple[Ref, ...] = ()
        self._code: Code | None = None  # what the LaTeX says, while it is shown
        self._written: tuple[str, Diagram] = ("", self._before)  # the LaTeX as the app wrote it
        self._warned = False

        title = QLabel("New diagram" if self._new else "Edit diagram")
        title.setProperty("role", "popupTitle")
        self.close_button = _round_button("close", "Cancel", "Cancel (Esc)")
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.close_button)

        self.area = DiagramArea()
        self.things = ThingsList()
        self.settings = SettingsPanel()
        self.latex = LatexPanel(of="diagram", back="Drawing")
        self.latex.setObjectName("graphClear")
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._build_side())
        body.addWidget(self.area, 1)

        self.cancel_button = _button("Cancel")
        self.done_button = _button("Insert" if self._new else "Update", "primary")
        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer.addStretch()
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.done_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(20)
        layout.addLayout(header)
        layout.addLayout(body, 1)
        layout.addLayout(footer)

        self.close_button.clicked.connect(self.reject)
        self.cancel_button.clicked.connect(self.reject)
        self.done_button.clicked.connect(self._finish)
        self.area.changed.connect(self._draw)
        self.area.step_ended.connect(self.session.end_step)
        self.area.made.connect(self._made)
        self.area.picked.connect(self.select)
        self.area.chosen.connect(self.choose)
        self.area.delete_requested.connect(self.delete)
        self.area.tool_changed.connect(self._tool_changed)
        self.things.picked.connect(self._pick)
        self.things.opened.connect(self.settings.focus_first)
        self.things.delete_requested.connect(self.delete)
        self.settings.changed.connect(self._set_value)
        self.settings.delete_requested.connect(self.delete)
        self.settings.finished.connect(self._to_area)
        self.latex.edited.connect(self._read_code)
        self.latex.history_changed.connect(self._show_history)
        if self._new:
            self.area.pick_tool(Tool.LINE, focus=False)
        self._refresh()

    def _build_side(self) -> QWidget:
        self.mode_switch = QFrame()
        self.mode_switch.setObjectName("graphMode")
        self.mode_switch.setAccessibleName("Drawing or LaTeX")
        self.mode_switch.setFixedSize(176, 40)
        switch = QHBoxLayout(self.mode_switch)
        switch.setContentsMargins(3, 3, 3, 3)
        switch.setSpacing(0)
        self.drawing_button = self._mode_button("Drawing", False)
        self.latex_button = self._mode_button("LaTeX", True)
        self.drawing_button.setChecked(True)
        switch.addWidget(self.drawing_button)
        switch.addWidget(self.latex_button)
        self._pill = motion.SlidingPill(
            self.mode_switch, [self.drawing_button, self.latex_button], design_scale.pill(34)
        )
        undo_keys, redo_keys = (
            QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
            for key in (QKeySequence.StandardKey.Undo, QKeySequence.StandardKey.Redo)
        )
        self.undo_button = _round_button("undo", "Undo", f"Undo ({undo_keys})")
        self.redo_button = _round_button("redo", "Redo", f"Redo ({redo_keys})")
        self.undo_button.clicked.connect(self.undo)
        self.redo_button.clicked.connect(self.redo)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        bar.addWidget(self.mode_switch)
        bar.addStretch()
        bar.addWidget(self.undo_button)
        bar.addWidget(self.redo_button)

        drawing = QWidget()
        drawing.setObjectName("graphClear")
        column = QVBoxLayout(drawing)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        heading = QLabel("In the drawing")
        heading.setObjectName("diagramRow")
        column.addWidget(heading)
        column.addWidget(self.things, 1)
        column.addWidget(self.settings)
        self.sides = QStackedWidget()
        self.sides.setObjectName("graphClear")
        self.sides.addWidget(drawing)
        self.sides.addWidget(self.latex)
        self.side = QWidget()
        self.side.setObjectName("graphClear")
        self.side.setFixedWidth(SIDE_WIDTH)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(16)
        side.addLayout(bar)
        side.addWidget(self.sides, 1)
        return self.side

    def _mode_button(self, text: str, latex: bool) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("graphModeButton")
        button.setCheckable(True)
        button.setAutoDefault(False)
        button.setFixedHeight(34)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self.set_latex(latex))
        return button

    # The diagram

    @property
    def diagram(self) -> Diagram:
        return self.session.diagram

    @property
    def selected(self) -> Ref | None:
        """The one thing selected; None with nothing, or with several."""
        return self._refs[0] if len(self._refs) == 1 else None

    @property
    def selection(self) -> tuple[Ref, ...]:
        """All that is selected."""
        return self._refs

    @property
    def in_latex(self) -> bool:
        return self._code is not None

    def problem(self) -> str:
        """What keeps the LaTeX from being the diagram, "" for nothing."""
        code = self._code
        return problem_text(code.problems) if code is not None and code.problems else ""

    def is_changed(self) -> bool:
        """Whether Cancel would throw something away."""
        return self.diagram != self._before or bool(self.problem())

    def _refresh(self) -> None:
        diagram = self.diagram
        self._refs = tuple(r for r in self._refs if geo.has(diagram, r))
        self.area.set_diagram(diagram, self._refs)
        if not self.in_latex:
            self.things.show_diagram(diagram, self._refs)
            if len(self._refs) > 1:
                self.settings.show_things(diagram, self._refs)
            elif self._refs:
                self.settings.show_thing(diagram, self._refs[0])
            else:
                self.settings.show_tool(self.area.pen)
        self._show_history()
        tip = FIX_FIRST if self.problem() else NOTHING_DRAWN if diagram.is_blank() else ""
        self.done_button.setEnabled(not tip)
        self.done_button.setToolTip(tip)
        self._warned = False

    @Slot()
    def _show_history(self) -> None:
        source = self.latex if self.in_latex else self.session
        self.undo_button.setEnabled(source.can_undo)
        self.redo_button.setEnabled(source.can_redo)

    @Slot(object, str)
    def _draw(self, diagram: object, key: str) -> None:
        if isinstance(diagram, Diagram) and self.session.change(
            diagram, key or None, held=bool(key)
        ):
            self._refresh()

    @Slot(object)
    def select(self, ref: object) -> None:
        self.choose((ref,) if isinstance(ref, Ref) else ())

    @Slot(object)
    def choose(self, refs: object) -> None:
        """Exactly ``refs`` are selected."""
        self._refs = refs if isinstance(refs, tuple) else ()
        self._refresh()

    @Slot(object)
    def _pick(self, refs: object) -> None:
        """Picked in the list: what was half-way in the drawing stops."""
        self.area.stop()
        self.choose(refs)
        if self._refs:
            self.area.go_to(self._refs[0])

    @Slot()
    def select_all(self) -> None:
        """Every point and shape; with a tool that draws, Select takes over."""
        if self.in_latex:
            return
        self.area.stop()
        if self.area.tool.draws:
            self.area.pick_tool(Tool.SELECT, focus=False)
        self.choose(geo.every(self.diagram))

    @Slot(object)
    def _made(self, ref: object) -> None:
        self.select(ref)
        if self.area.tool is Tool.TEXT:  # its words come next
            self.settings.focus_first(select=True)

    @Slot()
    def _tool_changed(self) -> None:
        if self.area.tool.draws:
            self._refs = ()
        self._refresh()

    @Slot()
    def _to_area(self) -> None:
        self.area.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(str, object, bool)
    def _set_value(self, name: str, value: Any, typed: bool) -> None:
        """A setting of the thing selected, or of what the tool draws next."""
        if name in LOOK_FIELDS:
            self._set_look(name, value)
        if len(self._refs) > 1:
            self.session.end_step()
            if self.session.change(geo.with_shared(self.diagram, self._refs, name, value)):
                self._refresh()
            else:
                self.settings.show_things(self.diagram, self._refs)
            return
        ref = self.selected
        if ref is None:
            self.settings.show_tool(self.area.pen)
            self.area.update()
            return
        key = f"{name} {ref}" if typed else None
        if self.session.change(geo.with_value(self.diagram, ref, name, value), key):
            self._refresh()
        elif not typed:
            self.settings.show_thing(self.diagram, ref)

    def _set_look(self, name: str, value: Any) -> None:
        """The next shape of the tool in use looks the same."""
        ref, tool = self.selected, self.area.tool
        if tool not in LOOKS or len(self._refs) > 1 or (name == "sign" and ref is not None):
            return  # after a right angle, the next one is seldom right too
        field, kind = LOOKS[tool]
        if ref is not None and not isinstance(geo.item(self.diagram, ref), kind):
            return
        looks = self.area.pen.looks
        look = replace(getattr(looks, field), **{name: value})
        self.area.pen.looks = replace(looks, **{field: look})

    @Slot()
    def delete(self) -> None:
        """Take out all that is selected; the next thing in the list is then selected."""
        if not self._refs or self.in_latex:
            return
        in_list = self.things.hasFocus()
        self.area.stop()
        refs = self._refs
        row = min(self.things.refs.index(r) if r in self.things.refs else 0 for r in refs)
        self.session.end_step()
        self.session.change(geo.without_all(self.diagram, refs))
        self.session.end_step()
        left = geo.listed(self.diagram)
        self._refs = (left[min(row, len(left) - 1)],) if left else ()
        self._refresh()
        if not in_list or not left:
            self._to_area()

    # LaTeX

    def set_latex(self, on: bool) -> bool:
        """Show the diagram as LaTeX, or go back to the drawing. False if the LaTeX has something
        wrong in it: then it stays, with the cursor where that is."""
        code = self._code
        if on and code is None:
            self.area.stop()
            self.session.end_step()
            text = to_tikz(self.diagram)
            self._written = text, self.diagram
            self._code = Code(self.diagram)
            self._refs = ()
            self.latex.start(text)
            self.latex.say(())
        elif not on and code is not None:
            if code.problems:
                self.latex.box.go_to_line(code.problems[0].line)
                self._show_side()
                self.latex.box.setFocus(Qt.FocusReason.OtherFocusReason)
                return False
            self._code = None
            self.session.end_step()
            self.area.show_if_away()
        self._show_side()
        self._refresh()
        (self.latex.box if self.in_latex else self.area).setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _show_side(self) -> None:
        self.drawing_button.setChecked(not self.in_latex)
        self.latex_button.setChecked(self.in_latex)
        self.sides.setCurrentIndex(1 if self.in_latex else 0)
        self.side.setFixedWidth(LATEX_WIDTH if self.in_latex else SIDE_WIDTH)
        self.area.set_editable(not self.in_latex)

    @Slot(str)
    def _read_code(self, text: str) -> None:
        written, before = self._written
        code = Code(before) if text == written else from_tikz(text)
        self._code = code
        left = LEFT_OUT.format(", ".join(code.remarks)) if code.remarks else ""
        self.latex.say(code.problems, left)
        if self.session.change(code.diagram, "latex") and not code.problems:
            self.area.set_diagram(code.diagram)
            self.area.show_if_away()
        self._refresh()

    # Undo

    @Slot()
    def undo(self) -> None:
        self._go_back(self.latex.box.undo, self.session.undo)

    @Slot()
    def redo(self) -> None:
        self._go_back(self.latex.box.redo, self.session.redo)

    def _go_back(self, in_code: Any, in_drawing: Any) -> None:
        if self.in_latex:
            in_code()
            return
        if self.area.stop():  # a line half-way, or something held: that first
            return
        kinds = [type(geo.item(self.diagram, r)) for r in self._refs]
        if not in_drawing():
            return
        if any(
            not geo.has(self.diagram, r) or type(geo.item(self.diagram, r)) is not kind
            for r, kind in zip(self._refs, kinds, strict=True)
        ):
            self._refs = ()
        self._refresh()
        now = QApplication.focusWidget()
        if now is None or not self.isAncestorOf(now) or not now.isEnabled():
            self._to_area()

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and (
                event.matches(QKeySequence.StandardKey.Undo)
                or event.matches(QKeySequence.StandardKey.SelectAll)
                or is_redo(event)
            )
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo()
        elif is_redo(event):
            self.redo()
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            self.select_all()
        elif event.key() == Qt.Key.Key_Escape and len(self._refs) > 1:
            self.choose(())
        elif event.key() == Qt.Key.Key_Escape and self.is_changed() and not self._warned:
            self.area.say(ESCAPE_AGAIN)
            self._warned = True
        else:
            super().keyPressEvent(event)

    # The pop-up

    @Slot()
    def _finish(self) -> None:
        if self.finished or self.problem() or self.diagram.is_blank():
            return
        self.accept()
        self.finished_diagram.emit(self.diagram)

    def clicked_outside(self) -> None:
        if not self.is_changed():  # a click beside it must not throw a drawing away
            self.reject()

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(1080, 720).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        return self.area


def _button(text: str, role: str | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("graphButton")
    button.setFixedHeight(40)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if role:
        button.setProperty("role", role)
    return button


def _round_button(name: str, said: str, tip: str) -> QToolButton:
    button = QToolButton()
    button.setObjectName("graphRound")
    button.setProperty("role", "iconRound")
    button.setFixedSize(40, 40)
    button.setIconSize(QSize(20, 20))
    button.setToolTip(tip)
    button.setAccessibleName(said)
    set_icon(button, name, "text")
    return button
