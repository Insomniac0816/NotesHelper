"""The bin (task 10.2, ``docs/design/Notebooks — Bin.svg``): a pop-up over the Notebooks screen
with the notes, notebooks and concept maps the student deleted, the last one first.

Up and Down go from item to item, Enter restores one and Delete deletes it for good; Tab goes to
the buttons. The focus goes to the nearest item after each, or to the close button when none is
left. Restoring opens nothing: a line at the bottom says where the item went.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal, Slot
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.bin import (
    SOON,
    BinItem,
    BinKind,
    days_left,
    empty_text,
    for_good_text,
    left_text,
    restore_both_text,
    restored_text,
    where_text,
)
from notes_helper.db.files import empty_bin
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.overlay import ConfirmPopup, Popup, show_not_saved, show_popup
from notes_helper.ui.themed import set_icon

WIDTH: Final = 720
HEIGHT: Final = 500
ROW_HEIGHT: Final = 64
ICONS: Final = {BinKind.NOTE: "list", BinKind.BOARD: "concept_map", BinKind.NOTEBOOK: "notebook"}
NEVER_TEXT: Final = "Kept until you empty the bin."
EMPTY_TITLE: Final = "Nothing in the bin."
EMPTY_HINT: Final = "Notes, notebooks and concept maps you delete go here first."


def kept_text(days: int) -> str:
    return f"Kept for {days} days, then deleted for good." if days else NEVER_TEXT


class BinRow(QFrame):
    """An item of the bin."""

    restore_requested = Signal()
    delete_requested = Signal()
    step_requested = Signal(int)  # to the row so many down, or up if it is negative

    def __init__(self, item: BinItem, days: int, now: datetime) -> None:
        super().__init__()
        self.item = item
        self.setObjectName("binRow")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(ROW_HEIGHT)
        where, left = where_text(item, now), days_left(item, days, now)
        self.setAccessibleName(", ".join(t for t in (item.name, where, left_text(left)) if t))
        picture = QToolButton()  # an icon that follows the theme
        picture.setObjectName("binIcon")
        picture.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        set_icon(picture, ICONS[item.kind], "text_muted")
        picture.setIconSize(QSize(20, 20))
        picture.setFixedSize(24, 24)
        self.name_label = ElidedLabel(item.name)
        self.name_label.setObjectName("binName")
        self.where_label = ElidedLabel(where)
        self.where_label.setProperty("role", "muted")
        for label in (self.name_label, self.where_label):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.left_label = QLabel(left_text(left))
        self.left_label.setProperty("role", "muted")
        self.left_label.setProperty("soon", left is not None and left <= SOON)
        self.restore_button = QPushButton("Restore")
        self.restore_button.setAccessibleName(f"Restore {item.name}")
        self.restore_button.clicked.connect(self.restore_requested)
        self.delete_button = QToolButton()
        self.delete_button.setProperty("role", "iconRound")
        set_icon(self.delete_button, "delete", "text_muted")
        self.delete_button.setIconSize(QSize(18, 18))
        self.delete_button.setFixedSize(36, 36)
        self.delete_button.setToolTip("Delete for good")
        self.delete_button.setAccessibleName(f"Delete {item.name} for good")
        self.delete_button.clicked.connect(self.delete_requested)
        for button in (self.restore_button, self.delete_button):
            button.installEventFilter(self)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addStretch()
        texts.addWidget(self.name_label)
        texts.addWidget(self.where_label)
        texts.addStretch()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(12)
        layout.addWidget(picture)
        layout.addLayout(texts, 1)
        layout.addWidget(self.left_label)
        layout.addWidget(self.restore_button)
        layout.addWidget(self.delete_button)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Up, Down and Delete do the same on the row's buttons. Qt's own Up and Down on a
        button go to the next one."""
        if isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress:
            return self._took(event.key())
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.restore_requested.emit()
        elif not self._took(event.key()):
            super().keyPressEvent(event)

    def _took(self, key: int) -> bool:
        if key == Qt.Key.Key_Down:
            self.step_requested.emit(1)
        elif key == Qt.Key.Key_Up:
            self.step_requested.emit(-1)
        elif key == Qt.Key.Key_Delete:
            self.delete_requested.emit()
        else:
            return False
        return True

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._mark(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._mark(False)

    def _mark(self, here: bool) -> None:
        """A style sheet cannot tell a button that the row it is in has the focus."""
        self.setProperty("here", here)
        for part in (self, self.restore_button):
            part.style().unpolish(part)
            part.style().polish(part)


class BinPopup(Popup):
    """``restored`` and ``gone`` come after each change: ``gone`` with the ids of the notes and
    boards that were deleted for good. ``settings_requested``: Change, which closes the pop-up."""

    restored = Signal()
    gone = Signal(object)  # set[int]
    settings_requested = Signal()

    def __init__(
        self, repo: Repository, library_dir: Path, days: int, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("binPopup")
        self.setAccessibleName("Bin")
        self._repo, self._library_dir, self._days = repo, library_dir, days
        self.rows: list[BinRow] = []
        self._at = 0  # the row that has the focus, or had it last
        title = QLabel("Bin")
        title.setProperty("role", "popupTitle")
        self.count_label = QLabel()
        self.count_label.setObjectName("binCount")
        self.empty_button = QPushButton("Empty bin…")
        self.empty_button.setObjectName("emptyBin")
        self.empty_button.clicked.connect(self.ask_empty)
        self.close_button = QToolButton()
        self.close_button.setObjectName("graphRound")  # round at 40 px
        self.close_button.setProperty("role", "iconRound")
        set_icon(self.close_button, "close", "text")
        self.close_button.setFixedSize(40, 40)
        self.close_button.setToolTip("Close")
        self.close_button.setAccessibleName("Close")
        self.close_button.clicked.connect(self.reject)
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(title)
        header.addWidget(self.count_label)
        header.addStretch()
        header.addWidget(self.empty_button)
        header.addWidget(self.close_button)
        kept = QLabel(kept_text(days))
        kept.setProperty("role", "muted")
        self.change_button = QPushButton("Change")
        self.change_button.setObjectName("binChange")
        self.change_button.setAccessibleName("Change how long the bin keeps things")
        self.change_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_button.clicked.connect(self._change)
        about = QHBoxLayout()
        about.setSpacing(4)
        about.addWidget(kept)
        about.addWidget(self.change_button)
        about.addStretch()
        content = QWidget()
        content.setObjectName("binList")
        self._list = QVBoxLayout(content)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(0)
        self._list.addStretch()
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("binScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(content)
        self.nothing = QWidget()
        self.nothing.setObjectName("binNothing")
        nothing_title, hint = QLabel(EMPTY_TITLE), QLabel(EMPTY_HINT)
        nothing_title.setObjectName("binNothingTitle")
        hint.setProperty("role", "muted")
        nothing = QVBoxLayout(self.nothing)
        nothing.setSpacing(6)
        nothing.addStretch()
        for label in (nothing_title, hint):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            nothing.addWidget(label)
        nothing.addStretch()
        self.notice = QLabel()
        self.notice.setObjectName("binNotice")
        self.notice.setWordWrap(True)
        self.notice.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 16, 20)
        layout.setSpacing(0)
        layout.addLayout(header)
        layout.addLayout(about)
        layout.addSpacing(12)
        layout.addWidget(self.scroll_area, 1)
        layout.addWidget(self.nothing, 1)
        layout.addWidget(self.notice)
        self.reload()

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(WIDTH, HEIGHT).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        """The row in use: also where the keyboard goes back to from a question."""
        return self.rows[self._at] if self.rows else self.close_button

    # Showing

    def reload(self) -> None:
        """Read the bin again. The row in use stays at its place in the list."""
        now = datetime.now(UTC)
        for row in self.rows:
            self._list.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []
        previous: QWidget = self.change_button
        for index, item in enumerate(self._repo.list_bin()):
            row = BinRow(item, self._days, now)
            row.restore_requested.connect(lambda r=row: self.restore(r))
            row.delete_requested.connect(lambda r=row: self.ask_delete(r))
            row.step_requested.connect(lambda step, r=row: self._step(r, step))
            row.installEventFilter(self)
            self._list.insertWidget(index, row)
            row.show()
            for part in (row, row.restore_button, row.delete_button):
                QWidget.setTabOrder(previous, part)
                previous = part
            self.rows.append(row)
        self._at = min(self._at, max(len(self.rows) - 1, 0))
        some = bool(self.rows)
        count = len(self.rows)
        self.count_label.setText(f"{count} item" if count == 1 else f"{count} items")
        for widget in (self.count_label, self.empty_button, self.scroll_area):
            widget.setVisible(some)
        self.nothing.setVisible(not some)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FocusIn and watched in self.rows:
            assert isinstance(watched, BinRow)
            self._at = self.rows.index(watched)
            self.scroll_area.ensureWidgetVisible(watched, 0, 0)
        return super().eventFilter(watched, event)

    def _step(self, row: BinRow, step: int) -> None:
        index = self.rows.index(row) + step
        if 0 <= index < len(self.rows):
            self.rows[index].setFocus(Qt.FocusReason.OtherFocusReason)

    def _say(self, text: str) -> None:
        self.notice.setText(f"✓  {text}" if text else "")
        self.notice.setVisible(bool(text))

    def _show_change(self, text: str) -> None:
        """After an item left the bin: the list as it is now, the focus on the nearest one."""
        self.reload()
        self._say(text)
        layout = self.layout()
        if layout is not None:
            layout.activate()
        self.initial_focus().setFocus(Qt.FocusReason.OtherFocusReason)

    # What the rows ask for

    def restore(self, row: BinRow) -> ConfirmPopup | None:
        """Restore the item. One whose notebook is in the bin too asks first, as the notebook
        comes back with it."""
        item = row.item
        self._at = self.rows.index(row)
        if not item.notebook_gone:
            self._restore(item)
            return None
        popup = ConfirmPopup(
            "Restore the notebook too?", restore_both_text(item), "Restore both", danger=False
        )
        popup.accepted.connect(lambda: self._restore(item))  # first: the focus goes to a row
        show_popup(self, popup)
        return popup

    def _restore(self, item: BinItem) -> None:
        try:
            if item.kind is BinKind.NOTEBOOK:
                self._repo.restore_notebook(item.id)
            else:
                self._repo.restore_note(item.id)
        except SAVE_ERRORS as error:
            self._failed(error)
            return
        self._show_change(restored_text(item))
        self.restored.emit()

    def ask_delete(self, row: BinRow) -> ConfirmPopup:
        self._at = self.rows.index(row)
        return self._ask("Delete for good?", for_good_text(row.item), [row.item], "Delete for good")

    @Slot()
    def ask_empty(self) -> ConfirmPopup:
        items = [row.item for row in self.rows]
        return self._ask("Empty the bin?", empty_text(items), items, "Empty bin")

    def _ask(self, title: str, text: str, items: list[BinItem], button: str) -> ConfirmPopup:
        popup = ConfirmPopup(title, text, button)
        popup.accepted.connect(lambda: self._delete(items))  # first: the focus goes to a row
        show_popup(self, popup)
        return popup

    def _delete(self, items: list[BinItem]) -> None:
        try:
            gone = empty_bin(self._repo, items, self._library_dir)
        except SAVE_ERRORS as error:  # a picture a board still shows could not be copied
            self._failed(error)
            return
        self._show_change("")
        self.gone.emit(gone)

    def _failed(self, error: Exception) -> None:
        """Nothing changed, or another copy of the app did it: show what there is now."""
        self.reload()
        self._say("")
        show_not_saved(self, error)

    @Slot()
    def _change(self) -> None:
        self.reject()
        self.settings_requested.emit()
