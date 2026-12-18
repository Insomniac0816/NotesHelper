"""The Style and Accent pickers of Settings > Appearance (task 7.6, mockups in
``docs/design/Settings — Appearance styles*.svg``).

- ``StylePicker``: every style as a tile in two columns: a small preview of the version in
  use (sidebar with its selected entry, a title in the accent, note lines and a highlighted
  one), the name, a short description and the scheme it is based on. A click, Enter or
  Space picks a tile; the arrow keys, Home and End move to another and pick it, as the
  Theme buttons do. The chosen tile has the accent outline and a check.
- ``AccentPicker``: a row of round swatches, the style's own accent first. Left and Right
  move; each swatch has its name as a tooltip, and ``name_label`` shows the chosen one.

Both fire ``picked(value)`` and keep the focus on the tile or swatch picked.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.theme_styles import (
    ACCENTS,
    STYLES,
    AccentName,
    Style,
    StyleName,
    style_of,
)
from notes_helper.ui.theme import ThemeTokens, current_tokens

TILE_HEIGHT: Final = 72
PREVIEW_SIZE: Final = QSize(132, 56)
SWATCH: Final = 30  # a swatch's diameter, with room for the ring around the chosen one
COLUMNS: Final = 2


def _check(painter: QPainter, centre: QPointF, size: float, colour: str) -> None:
    """A tick mark centred on ``centre``."""
    path = QPainterPath(QPointF(centre.x() - size * 0.45, centre.y()))
    path.lineTo(centre.x() - size * 0.1, centre.y() + size * 0.35)
    path.lineTo(centre.x() + size * 0.5, centre.y() - size * 0.35)
    pen = QPen(QColor(colour), 2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def paint_preview(painter: QPainter, rect: QRectF, tokens: ThemeTokens) -> None:
    """A tiny window in ``tokens``: sidebar with a selected entry, a title in the accent,
    note lines and a highlighted line."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    painter.setPen(QPen(QColor(tokens.border), 1))
    painter.setBrush(QColor(tokens.surface))
    painter.drawRoundedRect(rect, 8, 8)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(tokens.window_bg))
    side = QRectF(x + 1, y + 1, 34, h - 2)
    painter.drawRoundedRect(side, 7, 7)
    painter.drawRect(QRectF(x + 28, y + 1, 7, h - 2))

    def bar(bx: float, by: float, bw: float, bh: float, colour: str) -> None:
        painter.setBrush(QColor(colour))
        painter.drawRoundedRect(QRectF(x + bx, y + by, bw, bh), bh / 2, bh / 2)

    bar(5, 9, 26, 8, tokens.accent_soft)
    painter.setBrush(QColor(tokens.accent))
    painter.drawEllipse(QPointF(x + 10, y + 13), 2, 2)
    bar(7, 24, 20, 3, tokens.text_muted)
    bar(7, 32, 16, 3, tokens.text_muted)
    bar(44, 9, 46, 5, tokens.accent)
    bar(44, 21, w - 54, 3.5, tokens.text)
    painter.setBrush(QColor(tokens.highlight_yellow))
    painter.drawRoundedRect(QRectF(x + 42, y + 29, w - 62, 9), 2, 2)
    bar(44, 32, w - 70, 3.5, tokens.text)
    bar(44, 43, w - 78, 3.5, tokens.text_muted)


class StyleTile(QAbstractButton):
    """One style in the list."""

    def __init__(self, style: Style, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.style_ = style
        self.light = False
        self.setObjectName("styleTile")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"Style: {style.label}")
        self.setAccessibleDescription(style.description)
        self.setToolTip(style.description)
        self.setMinimumHeight(TILE_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(360, TILE_HEIGHT)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        chosen = self.isChecked()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if chosen:
            painter.setPen(QPen(QColor(tokens.accent), 2))
            painter.setBrush(QColor(tokens.accent_soft))
        else:
            outline = tokens.text_muted if self.hasFocus() else tokens.border
            painter.setPen(QPen(QColor(outline), 2 if self.hasFocus() else 1))
            painter.setBrush(QColor(tokens.surface_sunken))
        painter.drawRoundedRect(box, 14, 14)
        if chosen and self.hasFocus():  # the focus also shows on the chosen tile
            painter.setPen(QPen(QColor(tokens.text), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(3, 3, -3, -3), 11, 11)
        preview = QRectF(QPointF(9, (self.height() - PREVIEW_SIZE.height()) / 2), PREVIEW_SIZE)
        paint_preview(painter, preview, self.style_.tokens(light=self.light))
        left = preview.right() + 16
        right = self.width() - (44 if chosen else 14)
        name = QFont(self.font())
        name.setPixelSize(15)
        name.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name)
        painter.setPen(QColor(tokens.accent if chosen else tokens.text))
        painter.drawText(QRectF(left, 10, right - left, 22), Qt.AlignmentFlag.AlignVCenter,
                         self.style_.label)  # fmt: skip
        small = QFont(self.font())
        small.setPixelSize(13)
        painter.setFont(small)
        painter.setPen(QColor(tokens.text_muted))
        metrics = painter.fontMetrics()
        description = metrics.elidedText(
            self.style_.description, Qt.TextElideMode.ElideRight, int(right - left)
        )
        painter.drawText(QRectF(left, 32, right - left, 18), Qt.AlignmentFlag.AlignVCenter,
                         description)  # fmt: skip
        credit = self.style_.credit
        if credit is not None:
            small.setPixelSize(11)
            painter.setFont(small)
            painter.drawText(QRectF(left, 50, right - left, 14), Qt.AlignmentFlag.AlignVCenter,
                             f"Based on {credit.scheme}")  # fmt: skip
        if chosen:
            centre = QPointF(self.width() - 26, 24)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent))
            painter.drawEllipse(centre, 11, 11)
            _check(painter, centre, 11, tokens.on_accent)
        painter.end()


class StylePicker(QFrame):
    """Every style as a tile, two to a row. ``picked(name)`` fires on a new choice."""

    picked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("stylePicker")
        self.setAccessibleName("Style")
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.tiles: dict[StyleName, StyleTile] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for index, style in enumerate(STYLES.values()):
            tile = StyleTile(style)
            tile.clicked.connect(lambda _=False, name=style.name: self._chosen(name))
            self._group.addButton(tile)
            self.tiles[style.name] = tile
            grid.addWidget(tile, index // COLUMNS, index % COLUMNS)

    @property
    def value(self) -> StyleName | None:
        return next((name for name, tile in self.tiles.items() if tile.isChecked()), None)

    def set_value(self, name: StyleName) -> None:
        self.tiles[style_of(name).name].setChecked(True)

    def set_light(self, light: bool) -> None:
        """Show the previews in the light or the dark version."""
        for tile in self.tiles.values():
            tile.light = light
            tile.update()

    def _chosen(self, name: StyleName) -> None:
        self.tiles[name].setFocus(Qt.FocusReason.MouseFocusReason)
        self.picked.emit(name.value)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        names = list(self.tiles)
        focused = next((n for n, t in self.tiles.items() if t.hasFocus()), self.value)
        key = Qt.Key(event.key())
        steps = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -COLUMNS,
            Qt.Key.Key_Down: COLUMNS,
        }
        if focused is None or (key not in steps and key not in (Qt.Key.Key_Home, Qt.Key.Key_End)):
            super().keyPressEvent(event)
            return
        index = names.index(focused)
        if key is Qt.Key.Key_Home:
            target = 0
        elif key is Qt.Key.Key_End:
            target = len(names) - 1
        else:
            target = index + steps[key]
        if not 0 <= target < len(names) or target == index:
            return
        tile = self.tiles[names[target]]
        tile.setChecked(True)
        tile.setFocus(Qt.FocusReason.TabFocusReason)
        self.picked.emit(names[target].value)


class Swatch(QAbstractButton):
    """One accent as a round swatch."""

    def __init__(self, name: AccentName, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.name = name
        self.colour = "#000000"
        self.mark = "#ffffff"  # the tick, in the accent's on_accent colour
        self.setObjectName("accentSwatch")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(SWATCH + 10, SWATCH + 10)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QRectF(self.rect()).center()
        radius = SWATCH / 2 - 5
        if self.isChecked() or self.hasFocus():
            style = Qt.PenStyle.SolidLine if self.isChecked() else Qt.PenStyle.DashLine
            painter.setPen(QPen(QColor(tokens.text), 2, style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(centre, radius + 5, radius + 5)
        painter.setPen(QPen(QColor(tokens.border), 1))
        painter.setBrush(QColor(self.colour))
        painter.drawEllipse(centre, radius, radius)
        if self.isChecked():
            _check(painter, centre, radius * 0.9, self.mark)
        painter.end()


class AccentPicker(QWidget):
    """The accent swatches, the style's own first. ``picked(name)`` fires on a new one."""

    picked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("accentPicker")
        self.setAccessibleName("Accent")
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._style = STYLES[StyleName.DEFAULT]
        self._light = False
        self.swatches: dict[AccentName, Swatch] = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        for name in AccentName:
            swatch = Swatch(name)
            swatch.clicked.connect(lambda _=False, n=name: self._chosen(n))
            self._group.addButton(swatch)
            self.swatches[name] = swatch
            row.addWidget(swatch)
            if name is AccentName.OWN:  # the style's own stands apart from the named ones
                gap = QFrame()
                gap.setObjectName("accentGap")
                gap.setFixedSize(9, SWATCH)
                row.addWidget(gap)
        self.name_label = QLabel()
        self.name_label.setObjectName("accentName")
        self._show_colours()

    @property
    def value(self) -> AccentName | None:
        return next((name for name, swatch in self.swatches.items() if swatch.isChecked()), None)

    def set_value(self, name: AccentName) -> None:
        self.swatches[name if name in self.swatches else AccentName.OWN].setChecked(True)
        self._show_name()

    def set_style(self, style: Style, *, light: bool) -> None:
        """Show the colours of ``style``'s version in use."""
        self._style = style
        self._light = light
        self._show_colours()

    def label(self, name: AccentName) -> str:
        if name is AccentName.OWN:
            own = self._style.accent_label(light=self._light)
            return f"{own} ({self._style.label}'s own)"
        return ACCENTS[name].label

    def _show_colours(self) -> None:
        for name, swatch in self.swatches.items():
            if name is AccentName.OWN:
                tokens = self._style.tokens(light=self._light)
                swatch.colour, swatch.mark = tokens.accent, tokens.on_accent
            else:
                colours = ACCENTS[name].tokens(light=self._light)
                swatch.colour, swatch.mark = colours.accent, colours.on_accent
            text = self.label(name)
            swatch.setToolTip(text)
            swatch.setAccessibleName(f"Accent: {text}")
            swatch.update()
        self._show_name()

    def _show_name(self) -> None:
        value = self.value
        self.name_label.setText(self.label(value) if value is not None else "")

    def _chosen(self, name: AccentName) -> None:
        self.swatches[name].setFocus(Qt.FocusReason.MouseFocusReason)
        self._show_name()
        self.picked.emit(name.value)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(Qt.Key(event.key()))
        names = list(self.swatches)
        focused = next((n for n, s in self.swatches.items() if s.hasFocus()), self.value)
        if step is None or focused is None:
            super().keyPressEvent(event)
            return
        target = names.index(focused) + step
        if not 0 <= target < len(names):
            return
        swatch = self.swatches[names[target]]
        swatch.setChecked(True)
        swatch.setFocus(Qt.FocusReason.TabFocusReason)
        self._show_name()
        self.picked.emit(names[target].value)


def name_panel(label: QLabel) -> QWidget:
    """A panel for a row's details holding ``label``."""
    panel = QWidget()
    panel.setObjectName("accentNamePanel")
    column = QVBoxLayout(panel)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(label)
    return panel
