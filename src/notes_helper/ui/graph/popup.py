"""The graph sketcher over a note (task 8.10): "New graph" from Insert or the row menu,
"Edit graph" for a graph in the note. ``finished_graph(graph)`` fires with Insert or
Update; the note then changes in one undo step. Cancel, ✕ and Escape change nothing.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.graph import Graph
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.model import SavedGraph
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui.graph.saved import SavedGraphsPopup, SaveGraphPopup, suggested_name
from notes_helper.ui.graph.sketcher import FIX_FIRST, GraphSketcher, stored
from notes_helper.ui.overlay import Popup, show_not_saved, show_popup
from notes_helper.ui.themed import set_icon

LIST_WIDTH: Final = 300
NOTHING_DRAWN: Final = "Type a line first, such as y = x^2"


class GraphPopup(Popup):
    finished_graph = Signal(object)  # a Graph

    def __init__(
        self, repo: Repository, graph: Graph | None = None, parent: QWidget | None = None
    ) -> None:
        """``graph``: the one in the note, to edit; None for a new one."""
        super().__init__(parent)
        self.setObjectName("graphPopup")
        self._repo = repo
        self._new = graph is None
        self._before = stored(graph or Graph())
        self.sketcher = GraphSketcher(lines_width=LIST_WIDTH)
        self.sketcher.start(Sketch(self._before))
        title = QLabel("New graph" if self._new else "Edit graph")
        title.setProperty("role", "popupTitle")
        self.saved_button = _button("Saved graphs")
        self.saved_button.setIconSize(QSize(20, 20))
        set_icon(self.saved_button, "folder", "text")
        self.close_button = QToolButton()
        self.close_button.setObjectName("graphRound")
        self.close_button.setProperty("role", "iconRound")
        self.close_button.setFixedSize(40, 40)
        self.close_button.setIconSize(QSize(20, 20))
        self.close_button.setToolTip("Cancel (Esc)")
        self.close_button.setAccessibleName("Cancel")
        set_icon(self.close_button, "close", "text")
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.saved_button)
        header.addWidget(self.close_button)
        self.save_button = _button("Save to Saved graphs")
        self.save_button.setIconSize(QSize(20, 20))
        set_icon(self.save_button, "save", "text")
        self.saved_label = QLabel()
        self.saved_label.setProperty("role", "muted")
        self.cancel_button = _button("Cancel")
        self.done_button = _button("Insert" if self._new else "Update", "primary")
        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer.addWidget(self.save_button)
        footer.addWidget(self.saved_label, 1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.done_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(20)
        layout.addLayout(header)
        layout.addWidget(self.sketcher, 1)
        layout.addLayout(footer)
        self.saved_button.clicked.connect(self.open_saved)
        self.save_button.clicked.connect(self.save_graph)
        self.close_button.clicked.connect(self.reject)
        self.cancel_button.clicked.connect(self.reject)
        self.done_button.clicked.connect(self._finish)
        self.sketcher.changed.connect(self._show_state)
        self.sketcher.problem_changed.connect(self._show_state)
        self._focus_back: QWidget | None = None
        self._show_state()

    @Slot()
    def _show_state(self) -> None:
        problem = self.sketcher.problem()
        blank = self.sketcher.graph.is_blank()
        tip = FIX_FIRST if problem else NOTHING_DRAWN if blank else ""
        for button in (self.save_button, self.done_button):
            button.setEnabled(not tip)
            button.setToolTip(tip)
        self.saved_label.setText("")

    @Slot()
    def _finish(self) -> None:
        if self.finished or self.sketcher.problem() or self.sketcher.graph.is_blank():
            return
        self.accept()
        self.finished_graph.emit(self.sketcher.graph)

    def changed(self) -> bool:
        """Whether Cancel would throw something away."""
        return self.sketcher.graph != self._before or bool(self.sketcher.problem())

    def clicked_outside(self) -> None:
        if not self.changed():  # a click beside it must not throw a graph away
            self.reject()

    @Slot()
    def save_graph(self) -> None:
        """Keep a copy under a name, apart from the note."""
        graph = self.sketcher.graph
        popup = SaveGraphPopup(suggested_name(graph))

        def take() -> None:
            try:
                saved = self._repo.add_saved_graph(popup.graph_name, graph.to_json())
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self.saved_label.setText(f"Saved as “{saved.name}”")

        self._focus_back = self.save_button
        popup.accepted.connect(take)
        show_popup(self, popup)

    @Slot()
    def open_saved(self) -> None:
        popup = SavedGraphsPopup(self._repo, in_note=True)

        def use(saved: object) -> None:
            if isinstance(saved, SavedGraph):
                self.sketcher.show_sketch(Sketch(Graph.from_json(saved.graph)))

        self._focus_back = self.saved_button
        popup.open_requested.connect(use)
        show_popup(self, popup)

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(1080, 720).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        """The line to type in; after a pop-up of its own, the button that opened it."""
        back, self._focus_back = self._focus_back, None
        return back or self.sketcher.start_widget()


def _button(text: str, role: str | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("graphButton")
    button.setFixedHeight(40)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if role:
        button.setProperty("role", role)
    return button
