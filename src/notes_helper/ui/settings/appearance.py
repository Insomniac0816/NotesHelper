"""The Style and Accent pickers of Settings > Appearance (task 7.6, mockups in
``docs/design/Settings — Appearance styles*.svg``).

- ``StylePicker``: every style as a tile in two columns: a small preview of the version in
  use (sidebar with its selected entry, a title in the accent, note lines and a highlighted
  one), the name, a short description and the scheme it is based on. A click, Enter or
  Space picks a tile; the arrow keys, Home and End move to another and pick it, as the
  Theme buttons do. The chosen tile has the accent outline and a check.
  Task 7.19: imported styles follow the built-in ones, with their file, author and licence
  in place of "Based on", and an Import theme tile comes last (click, Enter or Space opens
  the file picker; the arrow keys reach it without opening it). Each tile has a ⋮ button,
  also opened with Shift+F10 or the Menu key: Export… on every style, and Rename… and
  Remove on an imported one.
- ``AccentPicker``: a row of round swatches, the style's own accent first. Left and Right
  move; each swatch has its name as a tooltip, and ``name_label`` shows the chosen one.

Both fire ``picked(value)`` and keep the focus on the tile or swatch picked.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.theme_styles import (
    ACCENTS,
    STYLES,
    AccentName,
    Style,
    StyleName,
    all_styles,
    style_of,
)
from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.theme import ThemeTokens, current_tokens
from notes_helper.ui.themed import set_icon

TILE_HEIGHT: Final = 72
PREVIEW_SIZE: Final = QSize(132, 56)
SWATCH: Final = 30  # a swatch's diameter, with room for the ring around the chosen one
COLUMNS: Final = 2
TILE_MIN: Final = 370  # a narrower tile cuts its description short: one column then (9.3)
LINE_HEIGHT: Final = 17  # what a second line of the description adds to every tile
MENU_BUTTON: Final = 26  # the ⋮ button on a tile
TICK_SIZE: Final = 22  # the chosen tile's tick, above the ⋮ button
IMPORT_TEXT: Final = "Import theme…"
IMPORT_DETAIL: Final = (
    "A VS Code theme, a base16 or base24 scheme, a Zevarix palette or a shared style"
)
EXPORT_TEXT: Final = "Export…"
RENAME_TEXT: Final = "Rename…"
REMOVE_TEXT: Final = "Remove"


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


def two_lines(text: str, metrics: QFontMetrics, width: int) -> list[str]:
    """``text`` on one line if it fits ``width``, else on two, the second ending in "…" if
    there is still more."""
    if metrics.horizontalAdvance(text) <= width:
        return [text]
    first, words = "", text.split()
    while words and metrics.horizontalAdvance(f"{first} {words[0]}".strip()) <= width:
        first = f"{first} {words.pop(0)}".strip()
    rest = metrics.elidedText(" ".join(words), Qt.TextElideMode.ElideRight, width)
    return [first, rest] if first else [rest]


def _small(font: QFont) -> QFont:
    small = QFont(font)
    small.setPixelSize(design_scale.HINT)
    return small


def paint_preview(painter: QPainter, rect: QRectF, tokens: ThemeTokens) -> None:
    """A tiny window in ``tokens``: sidebar with a selected entry, a title in the accent,
    note lines and a highlighted line."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    painter.setPen(QPen(QColor(tokens.border), 1))
    painter.setBrush(QColor(tokens.surface))
    painter.drawRoundedRect(rect, design_scale.SMALL, design_scale.SMALL)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(tokens.window_bg))
    side = QRectF(x + 1, y + 1, 34, h - 2)
    painter.drawRoundedRect(side, design_scale.SMALL - 1, design_scale.SMALL - 1)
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
    painter.drawRoundedRect(QRectF(x + 42, y + 29, w - 62, 9), design_scale.TINY, design_scale.TINY)
    bar(44, 32, w - 70, 3.5, tokens.text)
    bar(44, 43, w - 78, 3.5, tokens.text_muted)


class StyleTile(QAbstractButton):
    """One style in the list, with a ⋮ button for its menu (task 7.19)."""

    menu_requested = Signal(QPoint)  # where to open the menu, in global coordinates

    def __init__(self, style: Style, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.style_ = style
        self.light = False
        self.setObjectName("styleTile")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(TILE_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.menu_button = QToolButton(self)
        self.menu_button.setObjectName("styleMenuButton")
        self.menu_button.setProperty("role", "cardMenu")  # as on the notebook cards
        self.menu_button.setFixedSize(MENU_BUTTON, MENU_BUTTON)
        self.menu_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Shift+F10 on the tile
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        set_icon(self.menu_button, "more", "text")
        self.menu_button.setIconSize(QSize(16, 16))
        self.menu_button.clicked.connect(self._menu_from_button)
        self.set_style(style)

    def set_style(self, style: Style) -> None:
        """Show ``style`` (an imported one renamed, say)."""
        self.style_ = style
        self.setAccessibleName(f"Style: {style.label}")
        self.setAccessibleDescription(style.description)
        self.setToolTip(f"{style.description}\nShift+F10: more")
        self.menu_button.setToolTip(f"More for {style.label}")
        self.menu_button.setAccessibleName(f"More for {style.label}")
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(360, self.minimumHeight())

    def lines(self, width: int | None = None) -> list[str]:
        """The description as drawn in a tile ``width`` px wide (as wide as it is)."""
        wide = self.width() if width is None else width
        room = wide - 44 - 9 - PREVIEW_SIZE.width() - 16  # the ⋮ button, and the preview
        return two_lines(self.style_.description, QFontMetrics(_small(self.font())), room)

    def resizeEvent(self, event: object) -> None:
        self.menu_button.move(self.width() - MENU_BUTTON - 8, self.height() - MENU_BUTTON - 6)

    def set_menu_open(self, is_open: bool) -> None:
        """The ⋮ button stays lit while its menu is open."""
        self.menu_button.setProperty("open", is_open)
        self.menu_button.style().unpolish(self.menu_button)
        self.menu_button.style().polish(self.menu_button)

    def _menu_from_button(self) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        button = self.menu_button
        self.menu_requested.emit(button.mapToGlobal(QPoint(0, button.height())))

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.menu_requested.emit(event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        shift_f10 = event.key() == Qt.Key.Key_F10 and (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        )
        if event.key() == Qt.Key.Key_Menu or shift_f10:
            self.menu_requested.emit(self.mapToGlobal(QPoint(self.width() - 40, self.height())))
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
        painter.drawRoundedRect(box, design_scale.MEDIUM, design_scale.MEDIUM)
        if chosen and self.hasFocus():  # the focus also shows on the chosen tile
            painter.setPen(QPen(QColor(tokens.text), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            corner = design_scale.MEDIUM - 3
            painter.drawRoundedRect(box.adjusted(3, 3, -3, -3), corner, corner)
        preview = QRectF(QPointF(9, (self.height() - PREVIEW_SIZE.height()) / 2), PREVIEW_SIZE)
        paint_preview(painter, preview, self.style_.tokens(light=self.light))
        left = preview.right() + 16
        right = self.width() - 44  # room for the check and the ⋮ button
        name = QFont(self.font())
        name.setPixelSize(design_scale.BODY)
        name.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name)
        painter.setPen(QColor(tokens.accent if chosen else tokens.text))
        label = painter.fontMetrics().elidedText(
            self.style_.label, Qt.TextElideMode.ElideRight, int(right - left)
        )
        lines = self.lines()
        extra = LINE_HEIGHT * (len(lines) - 1)
        top = (self.height() - TILE_HEIGHT - extra) / 2  # one line in a tile made for two
        painter.drawText(QRectF(left, top + 10, right - left, 22), Qt.AlignmentFlag.AlignVCenter,
                         label)  # fmt: skip
        small = _small(self.font())
        painter.setFont(small)
        painter.setPen(QColor(tokens.text_muted))
        for number, line in enumerate(lines):
            painter.drawText(QRectF(left, top + 32 + number * LINE_HEIGHT, right - left, 18),
                             Qt.AlignmentFlag.AlignVCenter, line)  # fmt: skip
        credit = self.credit_text()
        if credit:
            credit = painter.fontMetrics().elidedText(
                credit, Qt.TextElideMode.ElideRight, int(right - left)
            )
            painter.drawText(QRectF(left, top + 50 + extra, right - left, 18),
                             Qt.AlignmentFlag.AlignVCenter, credit)  # fmt: skip
        if chosen:
            centre = QPointF(self.menu_button.geometry().center().x() + 0.5, 20)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent))
            painter.drawEllipse(centre, TICK_SIZE / 2, TICK_SIZE / 2)
            _check(painter, centre, TICK_SIZE / 2, tokens.on_accent)
        painter.end()

    def credit_text(self) -> str:
        """The third line: the scheme a built-in style is based on, or where an imported
        one came from (its file, author and licence)."""
        if self.style_.source is not None:
            return self.style_.source.credit_line()
        credit = self.style_.credit
        return f"Based on {credit.scheme}" if credit is not None else ""


_MOVE_KEYS: Final = (
    Qt.Key.Key_Left,
    Qt.Key.Key_Right,
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_Home,
    Qt.Key.Key_End,
)


class ImportTile(QAbstractButton):
    """The last tile: Import theme… (task 7.19)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("importThemeTile")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(TILE_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(IMPORT_TEXT)
        self.setAccessibleDescription(IMPORT_DETAIL)
        self.setToolTip(IMPORT_DETAIL)

    def sizeHint(self) -> QSize:
        return QSize(360, self.minimumHeight())

    def lines(self, width: int | None = None) -> list[str]:
        """What can be imported, as drawn in a tile ``width`` px wide (as wide as it is)."""
        room = (self.width() if width is None else width) - 64 - 14
        return two_lines(IMPORT_DETAIL, QFontMetrics(_small(self.font())), room)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        if event.key() in _MOVE_KEYS:  # the picker moves between the tiles
            event.ignore()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        focus = self.hasFocus()
        pen = QPen(QColor(tokens.text_muted if focus else tokens.border), 2 if focus else 1)
        pen.setStyle(Qt.PenStyle.SolidLine if focus else Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(box, design_scale.MEDIUM, design_scale.MEDIUM)
        centre = QPointF(9 + 20, self.height() / 2)
        painter.setPen(QPen(QColor(tokens.accent), 2))
        painter.drawEllipse(centre, 13, 13)
        painter.drawLine(QPointF(centre.x() - 6, centre.y()), QPointF(centre.x() + 6, centre.y()))
        painter.drawLine(QPointF(centre.x(), centre.y() - 6), QPointF(centre.x(), centre.y() + 6))
        left, right = 64.0, self.width() - 14.0
        name = QFont(self.font())
        name.setPixelSize(design_scale.BODY)
        name.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name)
        painter.setPen(QColor(tokens.accent))
        lines = self.lines()
        top = (self.height() - 44 - LINE_HEIGHT * (len(lines) - 1)) / 2
        painter.drawText(QRectF(left, top, right - left, 22), Qt.AlignmentFlag.AlignVCenter,
                         IMPORT_TEXT)  # fmt: skip
        painter.setFont(_small(self.font()))
        painter.setPen(QColor(tokens.text_muted))
        for number, line in enumerate(lines):
            painter.drawText(QRectF(left, top + 22 + number * LINE_HEIGHT, right - left, 18),
                             Qt.AlignmentFlag.AlignVCenter, line)  # fmt: skip
        painter.end()


class StylePicker(QFrame):
    """Every style as a tile, two to a row (one in a narrow window), then Import theme….
    ``picked(name)`` fires on a new choice; the other signals ask the Settings screen to act
    on a style."""

    picked = Signal(str)
    import_requested = Signal()
    export_requested = Signal(str)
    rename_requested = Signal(str)
    remove_requested = Signal(str)
    columns_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("stylePicker")
        self.setAccessibleName("Style")
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.tiles: dict[str, StyleTile] = {}
        self.menu: MoreMenu | None = None  # a tile's menu, while open
        self._light = False
        self.columns = COLUMNS
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(8)
        self._grid.setVerticalSpacing(8)
        self.import_tile = ImportTile()
        self.import_tile.clicked.connect(self._import_clicked)
        self.set_styles(all_styles())

    def set_styles(self, styles: tuple[Style, ...]) -> None:
        """Show ``styles`` (built-in, then imported). Tiles of styles still shown are kept,
        so the focus stays where it was."""
        chosen = self.value
        wanted = {style.name: style for style in styles}
        for name in [n for n in self.tiles if n not in wanted]:
            gone = self.tiles.pop(name)
            self._group.removeButton(gone)
            self._grid.removeWidget(gone)
            gone.hide()
            gone.deleteLater()
        for style in styles:
            kept = self.tiles.get(style.name)
            if kept is None:
                tile = StyleTile(style)
                tile.light = self._light
                tile.clicked.connect(lambda _=False, name=style.name: self._chosen(name))
                tile.menu_requested.connect(
                    lambda point, name=style.name: self.open_menu(name, point)
                )
                self._group.addButton(tile)
                self.tiles[style.name] = tile
            elif kept.style_ != style:
                kept.set_style(style)
        self.tiles = {name: self.tiles[name] for name in wanted}  # in the order given
        self._place_tiles()
        self._fit_heights()
        if chosen in self.tiles:
            self.tiles[chosen].setChecked(True)

    def _place_tiles(self) -> None:
        widgets: list[QWidget] = [*self.tiles.values(), self.import_tile]
        for widget in widgets:
            self._grid.removeWidget(widget)
        for index, widget in enumerate(widgets):
            self._grid.addWidget(widget, index // self.columns, index % self.columns)
            if self.isVisible():
                widget.show()  # now, not when the layout gets to it: it may take the focus

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        two = COLUMNS * TILE_MIN + self._grid.horizontalSpacing()
        columns = COLUMNS if self.contentsRect().width() >= two else 1  # without the indent
        if columns != self.columns:
            self.columns = columns
            self._place_tiles()
            self.columns_changed.emit(columns)
        self._fit_heights()

    def _fit_heights(self) -> None:
        """Every tile as tall as two lines of description need, if one needs them."""
        gaps = self._grid.horizontalSpacing() * (self.columns - 1)
        width = (self.contentsRect().width() - gaps) // self.columns
        tiles: list[StyleTile | ImportTile] = [*self.tiles.values(), self.import_tile]
        two = any(len(tile.lines(width)) > 1 for tile in tiles)
        for tile in tiles:
            tile.setMinimumHeight(TILE_HEIGHT + (LINE_HEIGHT if two else 0))

    @property
    def value(self) -> str | None:
        return next((name for name, tile in self.tiles.items() if tile.isChecked()), None)

    def set_value(self, name: str) -> None:
        self.tiles[style_of(name).name].setChecked(True)

    def set_light(self, light: bool) -> None:
        """Show the previews in the light or the dark version."""
        self._light = light
        for tile in self.tiles.values():
            tile.light = light
            tile.update()

    def focus_style(self, name: str) -> None:
        """Put the keyboard focus on ``name``'s tile, or Default's if it is gone."""
        tile = self.tiles.get(name) or self.tiles[StyleName.DEFAULT]
        tile.setFocus(Qt.FocusReason.OtherFocusReason)

    def _chosen(self, name: str) -> None:
        self.tiles[name].setFocus(Qt.FocusReason.MouseFocusReason)
        self.picked.emit(name)

    def _import_clicked(self) -> None:
        self.import_tile.setFocus(Qt.FocusReason.MouseFocusReason)
        self.import_requested.emit()

    def open_menu(self, name: str, point: QPoint) -> MoreMenu:
        """The menu of ``name``'s tile at ``point``: Export…, and for an imported style
        Rename… and Remove. Returns it, open. Closed without a choice, the focus goes back
        to the tile."""
        if self.menu is not None:
            self.menu.close()
        tile = self.tiles[name]
        actions = [MenuAction("export", "export", EXPORT_TEXT)]
        if tile.style_.imported:
            actions.insert(0, MenuAction("rename", "rename", RENAME_TEXT))
            actions.append(MenuAction("remove", "delete", REMOVE_TEXT, danger=True))
        menu = MoreMenu(actions, self)
        menu.setObjectName("styleMenu")
        signals = {
            "export": self.export_requested,
            "rename": self.rename_requested,
            "remove": self.remove_requested,
        }
        chosen: list[str] = []

        def closed() -> None:
            self.menu = None
            tile.set_menu_open(False)
            if not chosen and name in self.tiles:
                self.tiles[name].setFocus(Qt.FocusReason.PopupFocusReason)

        def choose(key: str) -> None:
            chosen.append(key)
            if name in self.tiles:
                self.tiles[name].setFocus(Qt.FocusReason.PopupFocusReason)
            signals[key].emit(name)

        menu.chosen.connect(choose)
        menu.closed.connect(closed)
        self.menu = menu
        tile.set_menu_open(True)
        menu.popup_at(point)
        return menu

    def keyPressEvent(self, event: QKeyEvent) -> None:
        names: list[str | None] = [*self.tiles, None]  # None: the Import tile
        if self.import_tile.hasFocus():
            focused: str | None = None
        else:
            focused = next((n for n, t in self.tiles.items() if t.hasFocus()), self.value)
            if focused is None:
                super().keyPressEvent(event)
                return
        key = Qt.Key(event.key())
        steps = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -self.columns,
            Qt.Key.Key_Down: self.columns,
        }
        if key not in steps and key not in (Qt.Key.Key_Home, Qt.Key.Key_End):
            super().keyPressEvent(event)
            return
        index = names.index(focused)
        if key is Qt.Key.Key_Home:
            target = 0
        elif key is Qt.Key.Key_End:
            target = len(names) - 2  # the last style: Import theme… opens a file picker
        else:
            target = index + steps[key]
        if not 0 <= target < len(names) or target == index:
            return
        name = names[target]
        if name is None:  # reach Import theme… without opening it
            self.import_tile.setFocus(Qt.FocusReason.TabFocusReason)
            return
        tile = self.tiles[name]
        tile.setChecked(True)
        tile.setFocus(Qt.FocusReason.TabFocusReason)
        self.picked.emit(name)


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
    """The accent swatches, the style's own first; in two lines in a narrow window
    (``set_wrapped``). ``picked(name)`` fires on a new one."""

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
        self.wrapped = False
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(2)
        self._lines = QHBoxLayout(), QHBoxLayout()
        for line in self._lines:
            line.setSpacing(2)
            lines.addLayout(line)
        row = self._lines[0]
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

    def set_wrapped(self, wrapped: bool) -> None:
        """The second half of the swatches on a line of their own, or all on one line."""
        if wrapped == self.wrapped:
            return
        self.wrapped = wrapped
        swatches = list(self.swatches.values())
        first, second = self._lines
        for swatch in swatches[len(swatches) // 2 :]:
            (first if wrapped else second).removeWidget(swatch)
            (second if wrapped else first).addWidget(swatch)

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
