"""A notebook card on the Notebooks screen: cover, name, three-dot menu, date and pills.

The cover is the initials tile from the mockup, a plain colour, or a gallery picture that
fills the cover area cropped to fit (an animated one plays, see ``ui.animation``). A card
opens its notebook on a click, Enter or Space; its menu opens from the three-dot button, a
right-click, the Menu key or Shift+F10.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.library import count_label, initials, local_date
from notes_helper.core.model import CENTRE, NotebookSummary
from notes_helper.ui.animation import CoverArt, Focus, PlaybackGate, paint_rounded
from notes_helper.ui.library.cover_gallery import is_animated
from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

CARD_SIZE: Final = QSize(334, 452)  # the full size; the grid narrows a card to fit four
CARD_MIN_WIDTH: Final = 280  # the narrowest the grid makes a card (see NotebooksScreen)
COVER_AREA: Final = QSize(CARD_SIZE.width() - 48, 278)  # the cover inside a full-size card
COVER_RADIUS: Final = 16.0
BADGE_SIZE: Final = 52

# Menu actions, as ``NotebookCard.action_chosen`` sends them.
RENAME: Final = "rename"
CHANGE_COVER: Final = "cover"
DUPLICATE: Final = "duplicate"
DELETE: Final = "delete"
CARD_ACTIONS: Final = (
    MenuAction(RENAME, "rename", "Rename"),
    MenuAction(CHANGE_COVER, "image", "Change cover"),
    MenuAction(DUPLICATE, "duplicate", "Duplicate"),
    MenuAction(DELETE, "delete", "Delete notebook", danger=True),
)


class CoverView(QWidget):
    """Paints a notebook's cover: a picture cropped to fill, a colour, or the initials tile.
    ``covers_dir`` holds the gallery files."""

    def __init__(self, covers_dir: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._covers_dir = covers_dir
        self._initials = ""
        self._colour: str | None = None
        self._file: str | None = None
        self._focus: Focus = CENTRE
        self._art: CoverArt | None = None
        self._gate: PlaybackGate | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    @property
    def art(self) -> CoverArt | None:
        return self._art

    @property
    def gate(self) -> PlaybackGate | None:
        return self._gate

    def set_cover(
        self,
        name: str,
        cover_file: str | None,
        colour: str | None,
        focus: Focus = CENTRE,
    ) -> None:
        self._initials = initials(name)
        self._colour = colour
        self._focus = focus
        if cover_file != self._file:
            self._file = cover_file
            if self._gate is not None:
                self._gate.deleteLater()
                self._gate = None
            if self._art is not None:
                self._art.set_running(False)
                self._art.deleteLater()
                self._art = None
            path = self._covers_dir / cover_file if cover_file else None
            if path is not None and path.is_file():
                self._art = CoverArt(path, is_animated(path.name), self)
                self._art.changed.connect(self.update)
                if self._art.animated:
                    self._gate = PlaybackGate(self, self._art)
                    self._gate.refresh()
        self.update()

    def shows_picture(self) -> bool:
        return self._art is not None

    @property
    def focus_point(self) -> Focus:
        return self._focus

    def refresh_playback(self) -> None:
        if self._gate is not None:
            self._gate.refresh()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt name)
        painter = QPainter(self)
        tokens = current_tokens()
        area = self.rect()
        painted = [False]

        def draw() -> None:
            painter.fillRect(area, QColor(self._colour or tokens.surface_sunken))
            if self._art is not None:
                painted[0] = self._art.paint(painter, QRectF(area), self._focus)

        paint_rounded(painter, area, COVER_RADIUS, draw)
        if not painted[0]:
            self._paint_badge(painter)

    def _paint_badge(self, painter: QPainter) -> None:
        tokens = current_tokens()
        badge = QRect(0, 0, BADGE_SIZE, BADGE_SIZE)

        def draw() -> None:
            painter.fillRect(badge, QColor(tokens.accent_soft))

        paint_rounded(painter, badge, 12, draw)
        font = QFont(self.font())
        font.setPixelSize(19)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(tokens.accent))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, self._initials)


class ElidedLabel(QLabel):
    """A one-line label that ends in "…" when the text does not fit; the tooltip shows it all."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_full_text(text)

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = text
        self._elide()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = QFontMetrics(self.font())
        shown = metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, max(self.width(), 1))
        super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


class CardMenu(MoreMenu):
    """The card's three-dot menu: Rename, Change cover, Duplicate, then Delete notebook in
    red. ``chosen(action)`` fires with one of RENAME, CHANGE_COVER, DUPLICATE, DELETE."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(CARD_ACTIONS, parent)


class NotebookCard(QFrame):
    """One notebook. ``open_requested(id)`` and ``action_chosen(action, id)``."""

    open_requested = Signal(int)
    action_chosen = Signal(str, int)

    def __init__(
        self, summary: NotebookSummary, covers_dir: Path, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setProperty("role", "notebookCard")
        # The height is fixed; the Notebooks grid sets the width, CARD_MIN_WIDTH to full.
        self.setFixedHeight(CARD_SIZE.height())
        self.setMinimumWidth(CARD_MIN_WIDTH)
        self.setMaximumWidth(CARD_SIZE.width())
        self.resize(CARD_SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._summary = summary
        self._menu: CardMenu | None = None
        self._pressed = False

        self.cover = CoverView(covers_dir)
        self.cover.setFixedHeight(COVER_AREA.height())  # as wide as the card allows
        self.name_label = ElidedLabel()
        self.name_label.setProperty("role", "cardTitle")
        self.menu_button = QToolButton()
        self.menu_button.setProperty("role", "cardMenu")
        set_icon(self.menu_button, "more", "text")
        self.menu_button.setIconSize(QSize(20, 20))
        self.menu_button.setFixedSize(32, 32)
        self.menu_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_button.clicked.connect(lambda: self.open_menu())
        self.date_label = QLabel()
        self.date_label.setProperty("role", "muted")
        self.notes_pill = QLabel()
        self.notes_pill.setProperty("role", "pill")
        self.figures_pill = QLabel()
        self.figures_pill.setProperty("role", "pill")

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(self.name_label, 1)
        name_row.addWidget(self.menu_button)
        pills = QHBoxLayout()
        pills.setSpacing(10)
        pills.addWidget(self.notes_pill)
        pills.addWidget(self.figures_pill)
        pills.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(0)
        layout.addWidget(self.cover)
        layout.addSpacing(16)
        layout.addLayout(name_row)
        layout.addSpacing(10)
        layout.addWidget(self.date_label)
        layout.addSpacing(12)
        layout.addLayout(pills)
        layout.addStretch()
        self.set_summary(summary)

    @property
    def notebook_id(self) -> int:
        return self._summary.notebook.id

    @property
    def summary(self) -> NotebookSummary:
        return self._summary

    @property
    def menu(self) -> CardMenu | None:
        """The menu, while it is open."""
        return self._menu

    def set_summary(self, summary: NotebookSummary) -> None:
        self._summary = summary
        notebook = summary.notebook
        self.name_label.set_full_text(notebook.name)
        self.date_label.setText(local_date(summary.last_changed))
        self.notes_pill.setText(count_label(summary.notes, "note"))
        self.figures_pill.setText(count_label(summary.figures, "figure"))
        self.figures_pill.setVisible(summary.figures > 0)
        self.cover.set_cover(
            notebook.name, notebook.cover_image, notebook.cover_colour, notebook.cover_focus
        )
        self.menu_button.setToolTip(f"More for {notebook.name}")
        self.menu_button.setAccessibleName(f"More for {notebook.name}")
        self.setAccessibleName(
            f"{notebook.name}, {self.notes_pill.text()}, changed {self.date_label.text()}"
        )

    @Slot()
    def open_menu(self, at: QPoint | None = None) -> None:
        """Open the menu at global point ``at`` (a right-click), else under the button."""
        if self._menu is not None:
            return
        menu = CardMenu(self)
        menu.chosen.connect(lambda action: self.action_chosen.emit(action, self.notebook_id))
        menu.closed.connect(self._on_menu_closed)
        self._menu = menu
        self._set_menu_open(True)
        if at is None:
            at = self.menu_button.mapToGlobal(QPoint(0, self.menu_button.height() + 8))
        menu.popup_at(at)

    @Slot()
    def _on_menu_closed(self) -> None:
        self._menu = None
        self._set_menu_open(False)
        if self.isVisible():
            self.menu_button.setFocus(Qt.FocusReason.PopupFocusReason)

    def _set_menu_open(self, is_open: bool) -> None:
        self.menu_button.setProperty("open", is_open)
        self.menu_button.style().unpolish(self.menu_button)
        self.menu_button.style().polish(self.menu_button)

    # Opening the notebook

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        inside = self.rect().contains(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and self._pressed and inside:
            self._pressed = False
            self.open_requested.emit(self.notebook_id)
            event.accept()
            return
        self._pressed = False
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        key = event.key()
        shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.open_requested.emit(self.notebook_id)
        elif key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and shift):
            self.open_menu()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (Qt name)
        mouse = event.reason() == QContextMenuEvent.Reason.Mouse
        self.open_menu(event.globalPos() if mouse else None)  # a right-click: at the pointer
        event.accept()
