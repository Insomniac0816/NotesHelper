"""Edit tags… (task 8.15, ``docs/design/Notebooks — Tags and filter.svg``, frame 3).

A pop-up from a notebook card's ⋮ menu. The field at the top filters the list of tags as
the student types; Enter picks the tag of that name, or the only one found, else creates a
tag with that name ("Create …" does that too); either way it goes on the notebook. Each
row is a checkbox (on this notebook or not) and a ⋯ button with Rename (F2), Colour and
Delete tag… (Del). Up and Down move between the field and the rows; Space ticks or
unticks. Every change is stored at once; Done or Esc closes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QPoint, QSignalBlocker, QSize, Qt, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.model import Tag
from notes_helper.core.tags import TAG_COLOURS, find_tag, next_colour, tag_colour, tag_name
from notes_helper.db.repository import SAVE_ERRORS, DuplicateTagError, Repository
from notes_helper.ui.overlay import ConfirmPopup, NamePopup, Popup, show_not_saved, show_popup
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

FIELD_PLACEHOLDER: Final = "Type to find or create a tag"


def colour_dot(name: str, size: int = 14) -> QIcon:
    """A round swatch of the tag colour ``name`` (its text colour in this theme)."""
    colour = tag_colour(name)
    dark = QColor(current_tokens().surface).lightnessF() < 0.5
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colour.dark_text if dark else colour.light_fill))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    if not dark:  # a light fill needs its edge on a white menu
        painter.setPen(QColor(colour.light_text))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return QIcon(pixmap)


def delete_tag_message(name: str, count: int) -> str:
    if count == 0:
        return f"“{name}” is on no notebook. No notebook is deleted."
    notebooks = "1 notebook" if count == 1 else f"{count} notebooks"
    return f"“{name}” is removed from {notebooks}. No notebook is deleted."


ROW_HEIGHT: Final = 38
LIST_LEAST: Final = 120
AROUND_LIST: Final = 224  # the title, the field, Create and Done


class TagRow(QCheckBox):
    """One tag: ticked if it is on the notebook. F2 renames, Del deletes, the Menu key or
    Shift+F10 opens its ⋯ menu; Up and Down move to the row above or below."""

    move_requested = Signal(int)  # -1 up, +1 down
    rename_requested = Signal()
    delete_requested = Signal()
    menu_requested = Signal()

    def __init__(self, tag: Tag, on: bool, parent: QWidget | None = None) -> None:
        super().__init__(tag.name, parent)
        self.tag = tag
        self.setChecked(on)
        self.setIcon(colour_dot(tag.colour))
        self.setObjectName("tagRow")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802 (Qt's name)
        """The whole row ticks, not only the box and the name: a check box reacts only to
        those, and the row is as wide as the pop-up."""
        return self.rect().contains(pos)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if key == Qt.Key.Key_Up:
            self.move_requested.emit(-1)
        elif key == Qt.Key.Key_Down:
            self.move_requested.emit(1)
        elif key == Qt.Key.Key_F2:
            self.rename_requested.emit()
        elif key == Qt.Key.Key_Delete:
            self.delete_requested.emit()
        elif key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and shift):
            self.menu_requested.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class RenameTagPopup(NamePopup):
    """Rename tag: a name another tag has (ignoring case) is refused in place, with a
    line saying so, and the pop-up stays open."""

    def __init__(self, repo: Repository, tag: Tag, parent: QWidget | None = None) -> None:
        super().__init__("Rename tag", tag.name, "Rename", parent)
        self._repo = repo
        self._tag = tag
        self.name_edit.setMaxLength(80)
        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout = self.layout()
        if isinstance(layout, QVBoxLayout):
            layout.insertWidget(layout.indexOf(self.name_edit) + 1, self.error_label)
        self.name_edit.textChanged.connect(lambda: self.error_label.hide())

    @Slot()
    def accept(self) -> None:
        if self.finished:
            return
        name = tag_name(self.name)
        if not name:
            self.error_label.setText("A tag needs a name.")
            self.error_label.show()
            return
        try:
            self._repo.rename_tag(self._tag.id, name)
        except DuplicateTagError:
            self.error_label.setText(f"There is already a tag called “{name}”.")
            self.error_label.show()
            self.name_edit.selectAll()
            return
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        super().accept()


class TagsPopup(Popup):
    """Edit the tags of one notebook, and the tags themselves. ``changed`` fires after
    every stored change."""

    changed = Signal()

    def __init__(
        self,
        repo: Repository,
        notebook_id: int,
        notebook_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("tagsPopup")
        self._repo = repo
        self._notebook_id = notebook_id
        self._focus_tag: int | None = None  # the row to focus after a rebuild
        self.rows: list[TagRow] = []
        self.row_menu: QMenu | None = None  # while open
        title = QLabel(f"Tags for “{notebook_name}”")
        title.setProperty("role", "popupTitle")
        self.field = QLineEdit()
        self.field.setProperty("role", "field")
        self.field.setPlaceholderText(FIELD_PLACEHOLDER)
        self.field.setAccessibleName("Find or create a tag")
        self.field.setMaxLength(80)
        self.field.textChanged.connect(self._rebuild)
        self.field.installEventFilter(self)
        self.create_button = QPushButton()
        self.create_button.setObjectName("createTag")
        self.create_button.setFlat(True)
        self.create_button.clicked.connect(self._create_typed)
        self.empty_label = QLabel("No tags yet. Type a name and press Enter.")
        self.empty_label.setProperty("role", "muted")
        self._list = QWidget()
        self._list.setObjectName("tagList")
        self._list_layout = QVBoxLayout(self._list)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        scroll = QScrollArea()
        scroll.setObjectName("tagScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self._list)
        scroll.setMinimumHeight(LIST_LEAST)
        self.done_button = QPushButton("Done")
        self.done_button.setProperty("role", "primary")
        self.done_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.done_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(self.field)
        layout.addWidget(self.create_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.empty_label)
        layout.addWidget(scroll, 1)
        layout.addLayout(buttons)
        self._rebuild()

    # Pop-up

    def preferred_size(self, window: QSize) -> QSize:
        """As tall as the tags there are, with some room for new ones."""
        rows = min(max(len(self.rows) + 1, 4), 9) * ROW_HEIGHT
        return QSize(460, min(AROUND_LIST + rows, window.height() - 32))

    def initial_focus(self) -> QWidget:
        row = self._row(self._focus_tag)
        return row if row is not None else self.field

    def eventFilter(self, watched: object, event: object) -> bool:
        if (
            watched is self.field
            and isinstance(event, QKeyEvent)
            and event.type() == QKeyEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Down
            and self.rows
        ):
            self.rows[0].setFocus(Qt.FocusReason.TabFocusReason)
            return True
        return False

    # The list

    def tags_on_notebook(self) -> set[int]:
        return {tag.id for tag in self._repo.notebook_tags(self._notebook_id)}

    def _row(self, tag_id: int | None) -> TagRow | None:
        return next((r for r in self.rows if r.tag.id == tag_id), None)

    @Slot()
    def _rebuild(self) -> None:
        typed = tag_name(self.field.text())
        tags = self._repo.list_tags()
        on = self.tags_on_notebook()
        shown = [t for t in tags if typed.casefold() in t.name.casefold()]
        for row in self.rows:
            row.setParent(None)
            row.deleteLater()
        for i in reversed(range(self._list_layout.count())):
            item = self._list_layout.takeAt(i)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self.rows = []
        for tag in shown:
            row = TagRow(tag, tag.id in on)
            row.toggled.connect(lambda checked, t=tag.id: self._set_on(t, checked))
            row.move_requested.connect(lambda step, t=tag.id: self._move(t, step))
            row.rename_requested.connect(lambda t=tag.id: self.rename(t))
            row.delete_requested.connect(lambda t=tag.id: self.delete(t))
            row.menu_requested.connect(lambda t=tag.id: self.open_row_menu(t))
            more = QToolButton()
            set_icon(more, "more", "text", 18)
            more.setProperty("role", "iconSmall")
            more.setFixedSize(32, 32)
            more.setAccessibleName(f"More for tag {tag.name}")
            more.setToolTip(f"Rename, recolour or delete “{tag.name}”")
            more.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            more.clicked.connect(lambda _=False, t=tag.id: self.open_row_menu(t))
            line = QWidget()
            box = QHBoxLayout(line)
            box.setContentsMargins(4, 2, 4, 2)
            box.addWidget(row, 1)
            box.addWidget(more)
            self._list_layout.addWidget(line)
            line.show()  # now, so a row can take the focus at once
            self.rows.append(row)
        self._list_layout.addStretch()
        exact = find_tag(tags, typed) if typed else None
        self.create_button.setText(f"+  Create “{typed}”")
        self.create_button.setVisible(bool(typed) and exact is None)
        self.empty_label.setVisible(not tags and not typed)

    def _move(self, tag_id: int, step: int) -> None:
        index = next((i for i, r in enumerate(self.rows) if r.tag.id == tag_id), 0) + step
        if index < 0:
            self.field.setFocus(Qt.FocusReason.TabFocusReason)
        elif index < len(self.rows):
            self.rows[index].setFocus(Qt.FocusReason.TabFocusReason)

    def _refocus(self, tag_id: int | None) -> None:
        """Rebuild, then focus the row of ``tag_id``, else the field."""
        self._focus_tag = tag_id
        self._rebuild()
        self.initial_focus().setFocus(Qt.FocusReason.OtherFocusReason)

    # Changes

    def _set_on(self, tag_id: int, on: bool) -> None:
        self._focus_tag = tag_id
        try:
            self._repo.set_notebook_tag(self._notebook_id, tag_id, on)
        except SAVE_ERRORS as error:
            row = self._row(tag_id)
            if row is not None:  # the tick says what is stored
                with QSignalBlocker(row):
                    row.setChecked(not on)
            show_not_saved(self, error)
            return
        self.changed.emit()

    def enter_pressed(self) -> None:
        if self.field.hasFocus():
            self._pick_typed()

    def _pick_typed(self) -> None:
        """Enter in the field: the tag with this name, else the only tag the field finds,
        else a new tag with this name; put on the notebook."""
        typed = tag_name(self.field.text())
        tags = self._repo.list_tags()
        if typed and find_tag(tags, typed) is None and len(self.rows) == 1:
            self._put_on(lambda: self.rows[0].tag)
        else:
            self._create_typed()

    @Slot()
    def _create_typed(self) -> None:
        """Create: put the tag with this name on the notebook, making it first if there
        is none."""
        typed = tag_name(self.field.text())
        if not typed:
            return
        tags = self._repo.list_tags()
        self._put_on(
            lambda: find_tag(tags, typed) or self._repo.create_tag(typed, next_colour(tags))
        )

    def _put_on(self, get_tag: Callable[[], Tag]) -> None:
        """Put the tag on the notebook. If that cannot be stored no new tag is left behind,
        and what was typed stays."""
        try:
            with self._repo.transaction():
                self._repo.set_notebook_tag(self._notebook_id, get_tag().id, True)
        except SAVE_ERRORS as error:
            self._focus_tag = None
            show_not_saved(self, error)
            return
        self.changed.emit()
        self.field.blockSignals(True)
        self.field.clear()
        self.field.blockSignals(False)
        self._focus_tag = None
        self._rebuild()
        self.field.setFocus(Qt.FocusReason.OtherFocusReason)

    def open_row_menu(self, tag_id: int) -> QMenu | None:
        row = self._row(tag_id)
        if row is None:
            return None
        self._focus_tag = tag_id
        menu = QMenu(self)
        menu.setObjectName("tagMenu")
        menu.addAction("Rename\tF2", lambda: self.rename(tag_id))
        colours = menu.addMenu("Colour")
        colours.setObjectName("tagColourMenu")
        for colour in TAG_COLOURS:
            action = colours.addAction(colour_dot(colour.name), colour.label)
            action.setCheckable(True)
            action.setChecked(colour.name == row.tag.colour)
            action.triggered.connect(lambda _=False, c=colour.name: self.recolour(tag_id, c))
        menu.addSeparator()
        menu.addAction("Delete tag…\tDel", lambda: self.delete(tag_id))
        menu.aboutToHide.connect(lambda: self._row_menu_closed(tag_id))
        self.row_menu = menu
        menu.popup(row.mapToGlobal(row.rect().bottomLeft()))
        return menu

    def _row_menu_closed(self, tag_id: int) -> None:
        self.row_menu = None
        row = self._row(tag_id)
        if row is not None:
            row.setFocus(Qt.FocusReason.PopupFocusReason)

    def recolour(self, tag_id: int, colour: str) -> None:
        try:
            self._repo.recolour_tag(tag_id, colour)
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self.changed.emit()
        self._refocus(tag_id)

    def rename(self, tag_id: int) -> RenameTagPopup | None:
        row = self._row(tag_id)
        if row is None:
            return None
        self._focus_tag = tag_id
        popup = RenameTagPopup(self._repo, row.tag)

        def apply() -> None:
            self.changed.emit()
            self._refocus(tag_id)

        popup.accepted.connect(apply)
        popup.rejected.connect(lambda: self._refocus(tag_id))
        show_popup(self, popup)
        return popup

    def delete(self, tag_id: int) -> ConfirmPopup | None:
        row = self._row(tag_id)
        if row is None:
            return None
        index = self.rows.index(row)
        neighbours = self.rows[index + 1 : index + 2] or self.rows[index - 1 : index]
        after = neighbours[0].tag.id if neighbours and neighbours[0] is not row else None
        self._focus_tag = tag_id
        count = self._repo.tag_notebook_count(tag_id)
        popup = ConfirmPopup("Delete tag?", delete_tag_message(row.tag.name, count), "Delete tag")

        def apply() -> None:
            try:
                self._repo.delete_tag(tag_id)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self.changed.emit()
            self._refocus(after)

        popup.accepted.connect(apply)
        popup.rejected.connect(lambda: self._refocus(tag_id))
        show_popup(self, popup)
        return popup
