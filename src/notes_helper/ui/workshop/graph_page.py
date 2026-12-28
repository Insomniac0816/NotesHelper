"""The Workshop's graph sketcher (task 8.10): one plane for the whole app, kept as the
student works, so it is there again next time.

``bar`` goes beside the tool switch: the graph's name, Save, Saved graphs and a ⋮ menu.
Save names a new graph once, then updates the saved graph it belongs to; opening another
one asks nothing, as undo brings the earlier plane back. ``insert_requested(graph)`` is
for a graph picked in Saved graphs (the screen's own button calls ``graph_to_insert``).
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication, QHideEvent
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from notes_helper.core.graph import Graph
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.graph_tikz import to_tikz
from notes_helper.core.model import GraphPlane, SavedGraph
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui import full_screen, shortcuts
from notes_helper.ui.graph.saved import (
    UNNAMED,
    SavedGraphsPopup,
    SaveGraphPopup,
    suggested_name,
)
from notes_helper.ui.graph.sketcher import FIX_FIRST, GraphSketcher
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.library.notebooks_screen import PressButton
from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.overlay import popup_open, show_not_saved, show_popup
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.themed import set_icon

KEEP_MS: Final = 400  # after the last change, the plane is written down
NEW, RENAME, SAVE_AS, COPY = "new", "rename", "save_as", "copy"
EDITED_TEXT: Final = "Edited since it was saved"
COPIED_TEXT: Final = "LaTeX copied"
SAVED_TEXT: Final = "Saved graphs"
NAME_ROOM: Final = 100  # px the graph's name keeps before "Saved graphs" is an icon
NOTHING_TIP: Final = "Draw something first"
SAVED_TIP: Final = "Nothing to save"


class GraphPage(QWidget):
    insert_requested = Signal(object)  # a Graph
    changed = Signal()
    full_screen_requested = Signal()

    def __init__(self, repo: Repository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._repo = repo
        self._can_insert = False
        self._saved: SavedGraph | None = None
        self.sketcher = GraphSketcher()
        self.full_button = self.sketcher.plane.add_button(full_screen.NAME, full_screen.ENTER_TEXT)
        full_screen.show_state(self.full_button, False)
        self.full_button.pressed.connect(self.sketcher.undo_press_focus)
        self.full_button.clicked.connect(self.full_screen_requested)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 24)
        layout.addWidget(self.sketcher)
        self.bar = self._build_bar()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(KEEP_MS)
        self._timer.timeout.connect(self.keep)
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(2500)
        self._note_timer.timeout.connect(self._show_state)
        kept = repo.graph_plane()
        if kept is not None:
            self.sketcher.start(Sketch(Graph.from_json(kept.graph), kept.saved_id), kept.latex)
        self._read_saved()
        self.sketcher.changed.connect(self._on_changed)
        self.sketcher.problem_changed.connect(self._show_state)
        shortcuts.bind(self, "save", self.save, guard=lambda: not popup_open(self))
        self._show_state()

    def set_full_screen(self, on: bool) -> None:
        """Only the graph and its lines show (task 9.26): the lines can be folded away."""
        full_screen.show_state(self.full_button, on)
        self.sketcher.set_foldable(on)

    def _build_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("graphBar")
        self.name_label = ElidedLabel()
        self.name_label.setObjectName("graphName")
        self.status_label = QLabel()
        self.status_label.setObjectName("graphStatus")
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addStretch()
        names.addWidget(self.name_label)
        names.addWidget(self.status_label)
        names.addStretch()
        self.save_button = NavButton("Save")
        self.saved_button = NavButton(SAVED_TEXT)
        self.saved_button.setAccessibleName(SAVED_TEXT)
        self.saved_button.setIconSize(QSize(20, 20))
        set_icon(self.saved_button, "folder", "text")
        for button in (self.save_button, self.saved_button):
            button.setObjectName("graphButton")
            button.setFixedHeight(40)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_button = PressButton()
        self.more_button.setObjectName("graphRound")
        self.more_button.setProperty("role", "iconRound")
        self.more_button.setFixedSize(40, 40)
        self.more_button.setIconSize(QSize(20, 20))
        self.more_button.setToolTip("More")
        self.more_button.setAccessibleName("More")
        set_icon(self.more_button, "more", "text")
        self.save_button.clicked.connect(self.save)
        self.saved_button.clicked.connect(self.open_saved)
        self.more_button.clicked.connect(self.open_menu)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addLayout(names, 1)
        row.addWidget(self.save_button)
        row.addWidget(self.saved_button)
        row.addWidget(self.more_button)
        return bar

    def fit_bar(self, room: int) -> None:
        """Fit the bar in ``room`` px: "Saved graphs" is its folder alone when there is no
        room for the words, so the tool names and the graph's own name stay readable (task
        9.3)."""
        self.saved_button.setText(SAVED_TEXT)
        layout = self.bar.layout()
        used = NAME_ROOM + (3 * layout.spacing() if layout is not None else 0)
        for button in (self.save_button, self.saved_button, self.more_button):
            used += button.sizeHint().expandedTo(button.minimumSize()).width()
        whole = used <= room
        self.saved_button.setText(SAVED_TEXT if whole else "")
        self.saved_button.setToolTip("" if whole else SAVED_TEXT)

    # State

    def _read_saved(self) -> None:
        saved_id = self.sketcher.saved_id
        self._saved = self._repo.get_saved_graph(saved_id) if saved_id is not None else None

    @property
    def name(self) -> str:
        return self._saved.name if self._saved is not None else UNNAMED

    def edited(self) -> bool:
        """Whether Save would change something."""
        graph = self.sketcher.graph
        if self._saved is None:
            return not graph.is_blank()
        return graph.to_json() != self._saved.graph

    def set_can_insert(self, on: bool) -> None:
        """Whether there is a note to insert into."""
        self._can_insert = on

    def graph_to_insert(self) -> Graph | None:
        """The graph, or None while nothing is drawn or its LaTeX has something wrong."""
        graph = self.sketcher.graph
        return None if self.sketcher.problem() or graph.is_blank() else graph

    def insert_tip(self) -> str:
        """Why the graph cannot go into a note now, "" if it can."""
        if self.sketcher.problem():
            return FIX_FIRST
        return NOTHING_TIP if self.sketcher.graph.is_blank() else ""

    @Slot()
    def _show_state(self) -> None:
        self.name_label.set_full_text(self.name)
        edited, problem = self.edited(), self.sketcher.problem()
        if not self._note_timer.isActive():
            self.status_label.setText(EDITED_TEXT if self._saved is not None and edited else "")
            self.status_label.setVisible(bool(self.status_label.text()))
        self.save_button.setEnabled(edited and not problem)
        tip = FIX_FIRST if problem else ""
        if not tip and not edited:
            tip = SAVED_TIP if self._saved is not None else NOTHING_TIP
        self.save_button.setToolTip(tip)
        self.changed.emit()

    @Slot()
    def _on_changed(self) -> None:
        self._timer.start()
        if (self._saved.id if self._saved is not None else None) != self.sketcher.saved_id:
            self._read_saved()
        self._show_state()

    @Slot()
    def keep(self) -> None:
        """Write the plane down as it is now."""
        self._timer.stop()
        saved_id = self._saved.id if self._saved is not None else None
        plane = GraphPlane(self.sketcher.graph.to_json(), saved_id, self.sketcher.draft())
        if plane != self._repo.graph_plane():
            self._repo.set_graph_plane(plane)

    def keep_now(self) -> None:
        """Leaving, or closing the app: do not wait for the timer."""
        if self._timer.isActive():
            self.keep()

    def hideEvent(self, event: QHideEvent) -> None:
        self.keep_now()
        super().hideEvent(event)

    def _say(self, text: str) -> None:
        """Say ``text`` under the name for a moment."""
        self.status_label.setText(text)
        self.status_label.show()
        self._note_timer.start()

    def _refocus(self) -> None:
        """A button that was pressed may be greyed out now: the focus goes to the lines."""
        focused = QApplication.focusWidget()
        if focused is None or not focused.isEnabled() or not focused.isVisible():
            self.sketcher.focus_start()

    # Saving

    @Slot()
    def save(self) -> None:
        """Save under the name it has; a graph without one is named first."""
        if self.sketcher.problem() or not self.edited():
            return
        if self._saved is None:
            self.save_as()
            return
        graph = self.sketcher.graph.to_json()
        try:
            self._saved = self._repo.update_saved_graph(self._saved.id, graph)
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self.keep()
        self._show_state()
        self._refocus()

    @Slot()
    def save_as(self) -> None:
        """Save it as a new graph, with a name to type."""
        graph = self.sketcher.graph
        if self.sketcher.problem() or graph.is_blank():
            return
        name = self._saved.name if self._saved is not None else suggested_name(graph)
        popup = SaveGraphPopup(name)

        def take() -> None:
            try:
                saved = self._repo.add_saved_graph(popup.graph_name, graph.to_json())
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self._saved = saved
            self.sketcher.saved_as(saved.id)
            self.keep()

        popup.accepted.connect(take)
        overlay = show_popup(self, popup)
        overlay.closed.connect(self._refocus)

    @Slot()
    def rename(self) -> None:
        saved = self._saved
        if saved is None:
            return
        popup = SaveGraphPopup(saved.name, "Rename graph", "Rename")

        def take() -> None:
            try:
                self._saved = self._repo.rename_saved_graph(saved.id, popup.graph_name)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self._show_state()

        popup.accepted.connect(take)
        show_popup(self, popup)

    @Slot()
    def open_saved(self) -> None:
        self.keep()
        popup = SavedGraphsPopup(
            self._repo,
            open_id=self._saved.id if self._saved is not None else None,
            can_insert=self._can_insert,
        )

        def use(saved: object) -> None:
            if isinstance(saved, SavedGraph):
                self.sketcher.show_sketch(Sketch(Graph.from_json(saved.graph), saved.id))
                self.sketcher.focus_start()

        def insert(saved: object) -> None:
            if isinstance(saved, SavedGraph):
                self.insert_requested.emit(Graph.from_json(saved.graph))

        def library_changed() -> None:
            self._read_saved()
            self.keep()
            self._show_state()

        popup.open_requested.connect(use)
        popup.insert_requested.connect(insert)
        popup.changed.connect(library_changed)
        show_popup(self, popup)

    @Slot()
    def open_menu(self) -> MoreMenu:
        actions = [MenuAction(NEW, "plus", "New graph")]
        if self._saved is not None:
            actions.append(MenuAction(RENAME, "rename", "Rename"))
        if self.graph_to_insert() is not None:
            actions.append(MenuAction(SAVE_AS, "duplicate", "Save as new"))
        actions.append(MenuAction(COPY, "code", "Copy LaTeX"))
        menu = MoreMenu(actions, self)
        menu.closed.connect(lambda: self.more_button.setFocus(Qt.FocusReason.PopupFocusReason))
        menu.chosen.connect(self._on_menu)
        button = self.more_button
        corner = QPoint(button.width() - menu.sizeHint().width(), button.height() + 8)
        menu.popup_at(button.mapToGlobal(corner))
        return menu

    @Slot(str)
    def _on_menu(self, key: str) -> None:
        if key == NEW:
            self.new_graph()
        elif key == RENAME:
            self.rename()
        elif key == SAVE_AS:
            self.save_as()
        elif key == COPY:
            self.copy_latex()

    def new_graph(self) -> None:
        """An empty plane; undo brings this one back."""
        self.sketcher.show_sketch(Sketch())
        self.sketcher.focus_start()

    def copy_latex(self) -> None:
        sketcher = self.sketcher
        text = sketcher.latex.text if sketcher.in_latex else to_tikz(sketcher.graph)
        QGuiApplication.clipboard().setText(text)
        self._say(COPIED_TEXT)
