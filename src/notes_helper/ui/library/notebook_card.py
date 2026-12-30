"""A notebook card on the Notebooks screen: cover, name, three-dot menu, how many notes it
has and when it changed, and tags.

The cover is a gallery picture that fills the cover area cropped to fit (an animated one
plays, see ``ui.animation``), or the notebook's initials on a plain colour: its own, else
one picked by its name (task 9.6, ``core.cover_colours``). A card
opens its notebook on a click, Enter or Space; its menu opens from the three-dot button, a
right-click, the Menu key or Shift+F10.

A card with a colour of its own (task 7.9, Colour in its menu) is tinted with it over the
style, as strongly as its text stays readable (``core.customise.card_tint``); hovered, it
keeps the tint and shows an outline.

Task 8.15: under that line, the notebook's tags as coloured pills, the first two and then
"+n" (its tooltip lists the rest). A notebook with no tags shows nothing there.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpacerItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.cover_colours import cover_fill, ink_on
from notes_helper.core.customise import card_tint
from notes_helper.core.library import changed_day, count_label, shown_initials
from notes_helper.core.model import CENTRE, Notebook, NotebookSummary, Tag
from notes_helper.core.settings_defs import CardSize
from notes_helper.core.tags import card_tags, tag_colour
from notes_helper.core.theme_styles import GLASS_ALPHA, mix
from notes_helper.ui import motion
from notes_helper.ui.animation import CoverArt, Focus, PlaybackGate, paint_rounded
from notes_helper.ui.library.cover_gallery import is_animated
from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

CARD_BORDER: Final = 2  # the focus ring's, in the style sheet


@dataclass(frozen=True)
class CardShape:
    """How big a card is, and the space in it (Settings > Appearance > Card size)."""

    size: QSize  # the full size; the grid narrows a card to fit one more
    min_width: int  # the narrowest the grid makes a card (see NotebooksScreen)
    cover_height: int
    margin: int
    bottom: int  # the margin under the tags
    gaps: tuple[int, int, int]  # cover, name, note count, tags
    initials_px: int

    @property
    def cover_area(self) -> QSize:
        """The cover in a full-size card."""
        return QSize(self.size.width() - 2 * (self.margin + CARD_BORDER), self.cover_height)


CARD_SHAPES: Final[dict[CardSize, CardShape]] = {
    # Task 9.6: two rows of five fit on a 1536 x 816 window, and rows of three at 960 px.
    CardSize.COMPACT: CardShape(QSize(300, 316), 255, 188, 14, 10, (12, 2, 10), 46),
    # Task 9.18: the size of version 1.3, four on a row at 1536 px.
    CardSize.LARGE: CardShape(QSize(334, 452), 280, 278, 24, 24, (16, 10, 12), 68),
}
COVER_RADIUS: Final = float(design_scale.LARGE)
PILL_GAP: Final = 8
LIFT_PX: Final = 4  # how far a card rises on hover (task 7.8)
SHADOW_PX: Final = 10  # how far its shadow spreads below it

# Menu actions, as ``NotebookCard.action_chosen`` sends them.
RENAME: Final = "rename"
CHANGE_COVER: Final = "cover"
COLOUR: Final = "colour"  # task 7.9: the card's own colour
FONT: Final = "font"  # task 9.8: the font of its notes
TAGS: Final = "tags"  # task 8.15: Edit tags…
BOOKMARK: Final = "bookmark"  # task 8.14: bookmark the notebook, or remove its bookmark
DUPLICATE: Final = "duplicate"
DELETE: Final = "delete"
CARD_ACTIONS: Final = (
    MenuAction(RENAME, "rename", "Rename and initials…"),
    MenuAction(CHANGE_COVER, "image", "Change cover"),
    MenuAction(COLOUR, "droplet", "Colour"),
    MenuAction(FONT, "font", "Font…"),
    MenuAction(TAGS, "tag", "Edit tags…"),
    MenuAction(DUPLICATE, "duplicate", "Duplicate"),
    MenuAction(DELETE, "delete", "Delete notebook", danger=True),
)


class CoverView(QWidget):
    """Paints a notebook's cover: a picture cropped to fill, or the initials on a colour.
    ``covers_dir`` holds the gallery files."""

    def __init__(self, covers_dir: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._covers_dir = covers_dir
        self._initials = ""
        self.initials_px = CARD_SHAPES[CardSize.COMPACT].initials_px
        self._name = ""
        self._colour: str | None = None
        self._card_colour: str | None = None
        self._file: str | None = None
        self._focus: Focus = CENTRE
        self._art: CoverArt | None = None
        self._gate: PlaybackGate | None = None
        self.corner: QWidget | None = None  # kept in the top-right corner (task 8.14)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    @property
    def art(self) -> CoverArt | None:
        return self._art

    @property
    def gate(self) -> PlaybackGate | None:
        return self._gate

    @property
    def shown_initials(self) -> str:
        return self._initials

    def plain_colour(self) -> str:
        """The colour of the cover where no picture is, in the style now in use."""
        return self._colour or cover_fill(current_tokens(), self._name, self._card_colour)

    def set_notebook(self, notebook: Notebook) -> None:
        self._initials = shown_initials(notebook)
        self._name = notebook.name
        self._colour = notebook.cover_colour
        self._card_colour = notebook.card_colour
        self._focus = notebook.cover_focus
        cover_file = notebook.cover_image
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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.corner is not None:
            margin = 10
            x = max(self.width() - self.corner.width() - margin, margin)
            self.corner.move(x, margin)
            self.corner.raise_()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        area = self.rect()
        # Behind a picture that is still loading: the sunken surface, as in the gallery.
        plain = current_tokens().surface_sunken if self.shows_picture() else self.plain_colour()
        painted = [False]

        def draw() -> None:
            painter.fillRect(area, QColor(plain))
            if self._art is not None:
                painted[0] = self._art.paint(painter, QRectF(area), self._focus)

        paint_rounded(painter, area, COVER_RADIUS, draw)
        if not painted[0]:
            self._paint_initials(painter, plain)

    def _paint_initials(self, painter: QPainter, fill: str) -> None:
        font = QFont(self.font())
        font.setPixelSize(self.initials_px)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(ink_on(current_tokens(), fill)))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._initials)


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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = QFontMetrics(self.font())
        shown = metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, max(self.width(), 1))
        super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


def tag_pill_style(tag: Tag) -> str:
    """The pill's colours for this tag in the current theme (Dark or Light)."""
    colour = tag_colour(tag.colour)
    dark = QColor(current_tokens().surface).lightnessF() < 0.5
    fill, text = (
        (colour.dark_fill, colour.dark_text) if dark else (colour.light_fill, colour.light_text)
    )
    return f"background-color: {fill}; color: {text};"


class TagPill(QLabel):
    """A tag's name in its colour, elided if very long."""

    MOST: Final = 120  # pixels of text

    def __init__(self, tag: Tag, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "pill")
        self.tag = tag
        self.setStyleSheet(tag_pill_style(tag))
        self.fit(self.MOST)

    def fit(self, most: int) -> None:
        """Show as much of the name as fits in ``most`` pixels of text."""
        self.ensurePolished()  # measured in the font of the style sheet
        metrics = QFontMetrics(self.font())
        shown = metrics.elidedText(self.tag.name, Qt.TextElideMode.ElideRight, most)
        self.setText(shown)
        self.setToolTip(self.tag.name if shown != self.tag.name else "")


class CardMenu(MoreMenu):
    """The card's three-dot menu: Rename and initials…, Change cover, Colour, Font…, Edit tags…,
    Duplicate, then Delete notebook in red. ``chosen(action)`` fires with one of RENAME,
    CHANGE_COVER, COLOUR, FONT, TAGS, DUPLICATE, DELETE."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(CARD_ACTIONS, parent)


class NotebookCard(QFrame):
    """One notebook. ``open_requested(id)`` and ``action_chosen(action, id)``."""

    open_requested = Signal(int)
    action_chosen = Signal(str, int)

    def __init__(
        self,
        summary: NotebookSummary,
        covers_dir: Path,
        parent: QWidget | None = None,
        *,
        size: CardSize = CardSize.COMPACT,
    ) -> None:
        super().__init__(parent)
        self.setProperty("role", "notebookCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._summary = summary
        self._menu: CardMenu | None = None
        self._pressed = False
        self.lift_px = 0  # pixels above its place in the grid (``FlowLayout``)
        self._lift = 0.0  # 0 resting, 1 lifted: the pointer is on it

        self.cover = CoverView(covers_dir)
        self.name_label = ElidedLabel()
        self.name_label.setProperty("role", "cardTitle")
        self.menu_button = QToolButton()
        self.menu_button.setProperty("role", "cardMenu")
        set_icon(self.menu_button, "more", "text")
        self.menu_button.setIconSize(QSize(18, 18))
        self.menu_button.setFixedSize(28, 28)
        self.menu_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_button.clicked.connect(lambda: self.open_menu())
        # Task 8.14: the bookmark toggle in the cover's top-right corner, outlined when off
        # and filled when on; Tab reaches it and Space presses it.
        self.bookmark_button = QToolButton(self.cover)
        self.bookmark_button.setProperty("role", "cardMenu")
        self.bookmark_button.setIconSize(QSize(20, 20))
        self.bookmark_button.setFixedSize(32, 32)
        self.bookmark_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.bookmark_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cover.corner = self.bookmark_button
        self.bookmark_button.clicked.connect(
            lambda: self.action_chosen.emit(BOOKMARK, self.notebook_id)
        )
        self.about_label = ElidedLabel()  # "12 notes  ·  Changed 23 Dec"
        self.about_label.setProperty("role", "muted")
        self.more_tags_pill = QLabel()  # "+n"
        self.more_tags_pill.setProperty("role", "pill")
        self.tag_pills: list[TagPill] = []

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(self.name_label, 1)
        name_row.addWidget(self.menu_button)
        pills = QHBoxLayout()
        pills.setSpacing(PILL_GAP)
        pills.addWidget(self.more_tags_pill)
        pills.addStretch()
        self._pills = pills
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        self._gaps = tuple(QSpacerItem(0, 0) for _ in range(3))
        layout.addWidget(self.cover)
        layout.addSpacerItem(self._gaps[0])
        layout.addLayout(name_row)
        layout.addSpacerItem(self._gaps[1])
        layout.addWidget(self.about_label)
        layout.addSpacerItem(self._gaps[2])
        layout.addLayout(pills)
        layout.addStretch()
        self.set_size(size)
        self.set_summary(summary)
        theme_signal().changed.connect(self.refresh_theme)

    def set_size(self, size: CardSize) -> None:
        """Compact or Large (task 9.18). The height is fixed; the Notebooks grid sets the
        width, from the shape's ``min_width`` to its full width."""
        shape = self.shape_now = CARD_SHAPES[size]
        self.setFixedHeight(shape.size.height())
        self.setMinimumWidth(shape.min_width)
        self.setMaximumWidth(shape.size.width())
        self.cover.setFixedHeight(shape.cover_height)  # as wide as the card allows
        self.cover.initials_px = shape.initials_px
        fixed = QSizePolicy.Policy.Fixed
        for item, gap in zip(self._gaps, shape.gaps, strict=True):
            item.changeSize(0, gap, QSizePolicy.Policy.Minimum, fixed)
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(shape.margin, shape.margin, shape.margin, shape.bottom)
            layout.invalidate()
        self.resize(shape.size)
        self.cover.update()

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

    def tint_colour(self) -> str | None:
        """The colour the card's body is drawn in now: its own colour mixed over the
        style's surface, or None for the style's own."""
        tokens = current_tokens()
        tint = card_tint(tokens, self._summary.notebook.card_colour)
        if tint is None:
            return None
        return mix(tint.colour, tokens.surface, tint.opacity / 100)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        colour = self.tint_colour()
        if colour is None:
            return
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(colour)
        if self._on_wallpaper():
            fill.setAlphaF(GLASS_ALPHA)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        box = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        corner = design_scale.PANEL - 2
        painter.drawRoundedRect(box, corner, corner)
        if self.underMouse() and not self.hasFocus():
            painter.setPen(QPen(QColor(tokens.text_muted), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), corner, corner)
        painter.end()

    def _on_wallpaper(self) -> bool:
        widget: QWidget | None = self.parentWidget()
        while widget is not None:
            if widget.property("wallpaper") is True:
                return True
            widget = widget.parentWidget()
        return False

    def set_summary(self, summary: NotebookSummary) -> None:
        self._summary = summary
        notebook = summary.notebook
        self.name_label.set_full_text(notebook.name)
        notes, day = count_label(summary.notes, "note"), changed_day(summary.last_changed)
        self.about_label.set_full_text(f"{notes}  ·  Changed {day}")
        self._show_tags(summary.tags)
        self.cover.set_notebook(notebook)
        if notebook.pinned:
            set_icon(self.bookmark_button, "bookmark_filled", "accent")
            self.bookmark_button.setToolTip("Remove bookmark")
            self.bookmark_button.setAccessibleName(f"Remove bookmark from {notebook.name}")
        else:
            set_icon(self.bookmark_button, "bookmark", "text_muted")
            self.bookmark_button.setToolTip("Bookmark")
            self.bookmark_button.setAccessibleName(f"Bookmark {notebook.name}")
        self.menu_button.setToolTip(f"More for {notebook.name}")
        self.menu_button.setAccessibleName(f"More for {notebook.name}")
        tags = ", ".join(tag.name for tag in summary.tags)
        self.setAccessibleName(
            f"{notebook.name}, {notes}, changed {day}" + (f", tags {tags}" if tags else "")
        )

    def _show_tags(self, tags: tuple[Tag, ...]) -> None:
        for pill in self.tag_pills:
            self._pills.removeWidget(pill)
            pill.deleteLater()
        shown, more = card_tags(tags)
        self.tag_pills = [TagPill(tag, self) for tag in shown]
        for index, pill in enumerate(self.tag_pills):
            self._pills.insertWidget(index, pill)
        self.more_tags_pill.setText(f"+{more}")
        self.more_tags_pill.setToolTip(", ".join(t.name for t in tags[len(shown) :]))
        self.more_tags_pill.setVisible(more > 0)
        self._fit_tags()

    def _fit_tags(self) -> None:
        """Shorten the longest tag names until the pills fit on the card's one line."""
        room = self.width() - 2 * (self.shape_now.margin + CARD_BORDER)
        if not self.more_tags_pill.isHidden():
            self.more_tags_pill.ensurePolished()
            room -= self.more_tags_pill.sizeHint().width() + PILL_GAP
        room -= PILL_GAP * (len(self.tag_pills) - 1)
        for pill in self.tag_pills:
            pill.fit(TagPill.MOST)
        wide = [pill.sizeHint().width() for pill in self.tag_pills]
        if sum(wide) <= room:
            return
        half = room // len(wide)
        for index, pill in enumerate(self.tag_pills):
            if wide[index] > half:  # it may take what the other does not need
                most = max(half, room - (sum(wide) - wide[index]))
                around = wide[index] - QFontMetrics(pill.font()).horizontalAdvance(pill.text())
                pill.fit(max(most - around - 1, 0))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_tags()

    def refresh_theme(self) -> None:
        """Redraw the tag pills in the colours of the theme now in use."""
        for pill in self.tag_pills:
            pill.setStyleSheet(tag_pill_style(pill.tag))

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

    @property
    def lift(self) -> float:
        """0 resting, 1 lifted (hovered), part way while it moves."""
        return self._lift

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self._lift_to(1.0)

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._lift_to(0.0)

    def _lift_to(self, target: float) -> None:
        """Rise slightly while the pointer is on the card, and settle back after (task
        7.8, Full only: on Reduced and Off it stays down)."""
        if target > 0 and not motion.slides():
            target = 0.0
        start = self._lift
        if start == target:
            return

        def step(t: float) -> None:
            self._set_lift(motion.lerp(start, target, t))

        motion.tween(self, motion.SHORT_MS, step, key="lift", name="card lift")

    def _set_lift(self, lift: float) -> None:
        old = self.lift_px
        self._lift = lift
        self.lift_px = round(LIFT_PX * lift)
        if self.lift_px != old:
            self.move(self.x(), self.y() + old - self.lift_px)
        parent = self.parentWidget()
        if parent is not None:  # the shadow under it
            parent.update(self.geometry().adjusted(-SHADOW_PX, 0, SHADOW_PX, 2 * SHADOW_PX))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        inside = self.rect().contains(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and self._pressed and inside:
            self._pressed = False
            self.open_requested.emit(self.notebook_id)
            event.accept()
            return
        self._pressed = False
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.open_requested.emit(self.notebook_id)
        elif key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and shift):
            self.open_menu()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        mouse = event.reason() == QContextMenuEvent.Reason.Mouse
        self.open_menu(event.globalPos() if mouse else None)  # a right-click: at the pointer
        event.accept()


class LiftShadows(QObject):
    """Paints a soft shadow under each lifted card of ``grid`` (task 7.8), behind the
    cards: the grid paints before its children."""

    def __init__(self, grid: QWidget) -> None:
        super().__init__(grid)
        self._grid = grid
        grid.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._grid and event.type() == QEvent.Type.Paint:
            lifted = [
                c for c in self._grid.findChildren(NotebookCard) if c.lift > 0 and c.isVisible()
            ]
            if lifted:
                painter = QPainter(self._grid)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                for card in lifted:
                    paint_lift_shadow(painter, QRectF(card.geometry()), card.lift)
                painter.end()
        return False


def paint_lift_shadow(painter: QPainter, card: QRectF, lift: float) -> None:
    """A soft shadow below ``card``, as strong as ``lift`` (0..1): rounded layers that
    widen and fade."""
    layers = 5
    for layer in range(layers):
        spread = SHADOW_PX * (layer + 1) / layers
        colour = QColor(0, 0, 0, round(22 * lift * (1 - layer / layers)))
        painter.setBrush(colour)
        rect = card.adjusted(-spread / 2, spread, spread / 2, spread)
        corner = design_scale.LARGE + spread
        painter.drawRoundedRect(rect, corner, corner)
