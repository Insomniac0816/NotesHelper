"""The pieces of the Settings screen (``docs/design/Settings.png`` for the look; the layout
is described in ``screen.py``).

- ``ToggleSwitch``: the pill switch; Space toggles it. Its knob slides across (task 7.8).
- ``SegmentedControl``: a row of choices in one pill (Light, Dark, System); the arrow keys
  move between them. With two choices, any click switches to the other, like a switch.
  The tinted pill behind the chosen one slides to the new choice (task 7.8).
- ``PercentField``: a slider with a field for typing its percentage.
- ``KeyCaps``: a shortcut's keys as caps, joined by "+" on Windows (not on macOS).
- ``ShortcutRecorder``: a shortcut's keys, with Change to record new ones and Reset.
- ``SettingText``: a row's text; a path or word too long for it is shortened in its middle.
- ``SettingRow``: one setting as a tile: icon, title, muted description, control at right.
  Clicking the tile toggles a switch or a two-choice ``SegmentedControl``.
- ``SettingsSection``: a small accent label over a stack of rows with rounded outer corners.
- ``CategoryButton``: a category in the left column: icon and name, a pill when chosen.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePath
from typing import Final, override

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QTextDocumentFragment,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.ui import motion
from notes_helper.ui.icons import icon
from notes_helper.ui.shortcuts import event_keys, is_mac, key_caps
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_container

SWITCH_SIZE: Final = QSize(52, 30)
ROW_ICON_SIZE: Final = 22
CAP_PADDING: Final = QSize(10, 4)  # beside and above a key's name
CAP_PADDING_SMALL: Final = QSize(7, 2)
CAP_GAP: Final = 6  # between two keys
SEGMENT_RADIUS: Final = design_scale.pill(28)  # the chosen option's, as ``QPushButton#segment``


class ToggleSwitch(QAbstractButton):
    """An on/off switch: the accent track with a dark knob at the right when on, a muted
    outline with the knob at the left when off."""

    def __init__(self, name: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(SWITCH_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)
        self._position: float | None = None  # 0 off .. 1 on while the knob slides
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:
        return SWITCH_SIZE

    @property
    def position(self) -> float:
        """Where the knob is: 0 at the left (off), 1 at the right (on), between while it
        slides."""
        if self._position is not None:
            return self._position
        return 1.0 if self.isChecked() else 0.0

    @Slot(bool)
    def _slide(self, on: bool) -> None:
        """The knob slides to its new side and the track's colour follows (Full only);
        the switch's state changed at once."""
        start = 1.0 - float(on) if self._position is None else self._position
        end = float(on)
        if not motion.slides() or not self.isVisible():
            motion.finish(self, "knob")
            self._position = None
            self.update()
            return

        def step(t: float) -> None:
            self._position = motion.lerp(start, end, t)
            self.update()

        def done() -> None:
            self._position = None
            self.update()

        motion.tween(self, motion.SHORT_MS, step, done, key="knob", name="switch knob")

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        radius = track.height() / 2
        on = self.position  # 0 off, 1 on: part way while the knob slides
        dim = 0.5 if not self.isEnabled() else 1.0
        if on < 1:  # the off track: a muted outline
            painter.setOpacity(dim)
            painter.setPen(QPen(QColor(tokens.text_muted), 1.5))
            painter.setBrush(QColor(tokens.surface_raised))
            painter.drawRoundedRect(track, radius, radius)
        if on > 0:  # the accent track, fading in over it
            painter.setOpacity(dim * on)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent))
            painter.drawRoundedRect(track, radius, radius)
        painter.setOpacity(dim)
        knob = track.height() - motion.lerp(10, 8, on)
        x = motion.lerp(track.left() + 5, track.right() - knob - 4, on)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_mix(QColor(tokens.text_muted), QColor(tokens.on_accent), on))
        painter.drawEllipse(QRectF(x, track.center().y() - knob / 2, knob, knob))
        if self.hasFocus():
            painter.setOpacity(1.0)
            painter.setPen(QPen(QColor(tokens.text), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(1, 1, -1, -1), radius + 1, radius + 1
            )
        painter.end()


def _mix(start: QColor, end: QColor, t: float) -> QColor:
    """The colour ``t`` of the way from ``start`` to ``end``."""
    return QColor(
        round(motion.lerp(start.red(), end.red(), t)),
        round(motion.lerp(start.green(), end.green(), t)),
        round(motion.lerp(start.blue(), end.blue(), t)),
        round(motion.lerp(start.alpha(), end.alpha(), t)),
    )


class SegmentedControl(QFrame):
    """One choice out of a few, as buttons in a pill. ``changed(value)`` fires when the
    student picks another."""

    changed = Signal(str)

    def __init__(
        self, options: Sequence[tuple[str, str]], name: str = "", parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setAccessibleName(name)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        self._shown: str | None = None  # the value before a click
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(2)
        for value, label in options:
            button = QPushButton(label)
            button.setObjectName("segment")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"{name}: {label}" if name else label)
            button.clicked.connect(lambda _=False, v=value: self._picked(v))
            self._group.addButton(button)
            self._buttons[value] = button
            row.addWidget(button)
        # The tinted pill behind the chosen option slides to the next one (task 7.8).
        self._pill = motion.SlidingPill(self, list(self._buttons.values()), SEGMENT_RADIUS)

    def pill_rect(self) -> QRectF:
        """Where the pill is now: on the chosen option, or part way while it slides."""
        return self._pill.rect()

    @property
    def value(self) -> str | None:
        return next((v for v, b in self._buttons.items() if b.isChecked()), None)

    def button(self, value: str) -> QPushButton:
        return self._buttons[value]

    def set_value(self, value: str) -> None:
        button = self._buttons.get(value)
        if button is not None:
            button.setChecked(True)
            self._shown = value

    @property
    def values(self) -> list[str]:
        return list(self._buttons)

    def _picked(self, value: str) -> None:
        # Exclusive buttons stay checked when clicked again: with two choices, a click on
        # the chosen one switches to the other, so either half works like a switch.
        if value == self._shown and len(self._buttons) == 2:
            self.flip()
            return
        self._shown = value
        self.changed.emit(value)

    def flip(self) -> None:
        """With two choices: switch to the other one."""
        current = self.value
        if len(self._buttons) != 2 or current is None:
            return
        other = next(v for v in self._buttons if v != current)
        self._buttons[other].setChecked(True)
        self._shown = other
        self.changed.emit(other)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(Qt.Key(event.key()))
        values = list(self._buttons)
        current = self.value
        if step is None or current is None:
            super().keyPressEvent(event)
            return
        index = min(max(values.index(current) + step, 0), len(values) - 1)
        if values[index] != current:
            self._buttons[values[index]].setChecked(True)
            self._buttons[values[index]].setFocus(Qt.FocusReason.TabFocusReason)
            self._shown = values[index]
            self.changed.emit(values[index])


class KeyCaps(QWidget):
    """Key combinations as caps. ``forms`` are Qt key strings ("Ctrl+S"); several forms
    are shown side by side, separated by "/". ``small`` is for the help panels: closer, and filled.

    One painted widget, not a label for each key: styling the hundreds of labels in Keyboard
    shortcuts froze the app for a third of a second (task 9.17)."""

    def __init__(
        self,
        forms: Sequence[str],
        parent: QWidget | None = None,
        *,
        mac: bool | None = None,
        small: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("keyCaps")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self._mac = is_mac() if mac is None else mac
        self._small = small
        self.caps: list[list[str]] = [key_caps(form, mac=self._mac) for form in forms]
        self._measured: tuple[QFont, list[tuple[str, bool, int]]] | None = None
        spoken = " or ".join("+".join(c) for c in self.caps)
        self.setAccessibleName(spoken)

    def _cap_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(design_scale.HINT)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def _pieces(self) -> list[tuple[str, bool, int]]:
        """What is shown, from the left: its text, whether it is a key, and its width."""
        if self._measured is not None and self._measured[0] == self.font():
            return self._measured[1]
        plain, bold = QFontMetrics(self.font()), QFontMetrics(self._cap_font())
        around = 2 * ((CAP_PADDING_SMALL if self._small else CAP_PADDING).width() + 1)
        pieces: list[tuple[str, bool, int]] = []
        for index, caps in enumerate(self.caps):
            if index:
                pieces.append(("/", False, plain.horizontalAdvance("/")))
            for position, cap in enumerate(caps):
                if position and not self._mac:
                    pieces.append(("+", False, plain.horizontalAdvance("+")))
                pieces.append((cap, True, bold.horizontalAdvance(cap) + around))
        self._measured = (QFont(self.font()), pieces)
        return pieces

    def sizeHint(self) -> QSize:
        self.ensurePolished()  # the style sheet gives the font
        widths = [width for _text, _key, width in self._pieces()]
        padding = CAP_PADDING_SMALL if self._small else CAP_PADDING
        cap = QFontMetrics(self._cap_font()).height() + 2 * (padding.height() + 1)
        height = max(cap, QFontMetrics(self.font()).height())
        return QSize(sum(widths) + CAP_GAP * max(len(widths) - 1, 0), height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.updateGeometry()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bold, x = self._cap_font(), 0
        height = self.sizeHint().height()
        top = (self.height() - height) // 2
        for text, key, width in self._pieces():
            box = QRect(x, top, width, height)
            painter.setFont(bold if key else self.font())
            if key:
                painter.setPen(QColor(tokens.border))
                if self._small:
                    painter.setBrush(QColor(tokens.surface_sunken))
                radius = design_scale.SMALL - 0.5
                edge = QRectF(box).adjusted(0.5, 0.5, -0.5, -0.5)
                painter.drawRoundedRect(edge, radius, radius)
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
            x += width + CAP_GAP
        painter.end()

    def text(self) -> str:
        """The caps as shown, for tests and tooltips."""
        joiner = "" if is_mac() else "+"
        return " / ".join(joiner.join(c) for c in self.caps)


class PercentField(QWidget):
    """A slider from 0 to ``top`` with a field for typing the number. Either one moves
    the other; ``changed(value)`` fires once per change."""

    changed = Signal(int)

    def __init__(
        self,
        top: int,
        name: str = "",
        parent: QWidget | None = None,
        *,
        bottom: int = 0,
        suffix: str = "%",
    ) -> None:
        """``bottom`` and ``suffix`` serve other ranges and units (the notemate's size in
        pixels, task 8.20)."""
        super().__init__(parent)
        self.setObjectName("percentField")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("wallpaperSlider")
        self.slider.setRange(bottom, top)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.setFixedWidth(180)
        self.slider.setAccessibleName(name)
        self.field = QSpinBox()
        self.field.setObjectName("percentInput")
        self.field.setRange(bottom, top)
        self.field.setSuffix(suffix)
        self.field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.field.setFixedWidth(68)
        unit = "percent" if suffix == "%" else suffix.strip()
        self.field.setAccessibleName(f"{name}, {unit}" if name else unit.capitalize())
        self.field.setKeyboardTracking(False)  # typing "45" is one change, not "4" then "45"
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(self.slider)
        row.addWidget(self.field)
        self.setFocusProxy(self.slider)
        self.slider.valueChanged.connect(self._moved)
        self.field.valueChanged.connect(self._moved)

    def value(self) -> int:
        return self.slider.value()

    def set_value(self, value: int) -> None:
        """Show ``value`` without firing ``changed``."""
        for widget in (self.slider, self.field):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)

    @Slot(int)
    def _moved(self, value: int) -> None:
        self.set_value(value)  # the other one follows, without a second signal
        self.changed.emit(value)


class ShortcutRecorder(QWidget):
    """A shortcut's keys as caps, with Change and Reset. Change records the next keys
    pressed (``recorded(keys)``, in Qt's portable form); Escape or clicking away stops."""

    recorded = Signal(str)
    reset_clicked = Signal()
    started = Signal()
    stopped = Signal()

    def __init__(self, forms: Sequence[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("shortcutRecorder")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._recording = False
        self._forms = list(forms)  # the keys the caps show
        self.caps = KeyCaps(forms)
        self.prompt = QLabel("Press the new keys…")
        self.prompt.setObjectName("recordPrompt")
        self.prompt.hide()
        self.change_button = QPushButton("Change")
        self.change_button.setObjectName("recordButton")
        self.change_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_button.clicked.connect(self._on_change)
        self.reset_button = QPushButton()
        self.reset_button.setObjectName("recordReset")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        set_icon(self.reset_button, "reset", "text_muted", 16)
        self.reset_button.setToolTip("Back to the original keys")
        self.reset_button.setAccessibleName("Reset to the original keys")
        self.reset_button.clicked.connect(self.reset_clicked)
        self.reset_button.hide()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(10)
        self._row.addWidget(self.caps)
        self._row.addWidget(self.prompt)
        self._row.addWidget(self.reset_button)
        self._row.addWidget(self.change_button)

    @property
    def recording(self) -> bool:
        return self._recording

    def show_keys(self, forms: Sequence[str], *, custom: bool) -> None:
        """Show ``forms``; ``custom`` shows Reset. The caps are made again only when the
        keys changed: Settings refreshes every row after each change."""
        self.reset_button.setVisible(custom)
        if list(forms) == self._forms:
            return
        self._forms = list(forms)
        caps = KeyCaps(forms, self)
        self._row.replaceWidget(self.caps, caps)
        self.caps.hide()
        self.caps.deleteLater()
        self.caps = caps
        caps.setVisible(not self._recording)

    @Slot()
    def _on_change(self) -> None:
        if self._recording:
            self.stop()  # the button says Cancel
        else:
            self.start()

    @Slot()
    def start(self) -> None:
        if self._recording:
            return
        self._recording = True
        self.caps.hide()
        self.prompt.show()
        self.change_button.setText("Cancel")
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.started.emit()

    @Slot()
    def stop(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self.prompt.hide()
        self.caps.show()
        self.change_button.setText("Change")
        self.stopped.emit()

    def event(self, event: QEvent) -> bool:
        # While recording, every key is ours: no shortcut of the app may run.
        if self._recording and event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return
        event.accept()
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            self.stop()
            return
        keys = event_keys(event)
        if keys:  # not a modifier on its own: the screen checks the keys, then stops
            self.recorded.emit(keys)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        # Clicking Cancel moves the focus to it: its click stops the recording then.
        to_cancel = QApplication.focusWidget() is self.change_button
        if self._recording and not to_cancel and event.reason() != Qt.FocusReason.PopupFocusReason:
            self.stop()


class SettingText(QLabel):
    """A row's title or description (task 9.3). A folder's path, or any word too long for
    the row, is shortened in its middle, so it never widens the page; the tooltip and Copy
    give all of it, and so does ``text()``."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.shortened = False
        self.setWordWrap(True)
        self.setMinimumWidth(1)  # else the longest word would set the page's width
        self.setText(text)

    def text(self) -> str:
        return self._full

    def setText(self, text: str) -> None:
        self._full = text
        self._fit()

    @override
    def setTextFormat(self, form: Qt.TextFormat) -> None:
        super().setTextFormat(form)
        self._fit()

    def _fit(self) -> None:
        shown = self._full
        if self.textFormat() is not Qt.TextFormat.RichText:  # rich: a search marks it
            shown = "\n".join(self._fit_line(line) for line in shown.split("\n"))
        if shown != super().text():
            super().setText(shown)
        shortened = shown != self._full
        if shortened or self.shortened:
            self.setToolTip(self._full if shortened else "")
        self.shortened = shortened

    def _fit_line(self, line: str) -> str:
        width = max(self.contentsRect().width() - 2, 1)  # 2: or it could still wrap
        metrics = self.fontMetrics()
        if metrics.horizontalAdvance(line) <= width:
            return line

        def cut(text: str) -> str:
            return metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, width)

        if PurePath(line).is_absolute():
            return cut(line)
        return re.sub(r"\S+", lambda word: cut(word[0]), line)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._fit()

    def _copy(self) -> None:
        QApplication.clipboard().setText(self._full)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.shortened and event.matches(QKeySequence.StandardKey.Copy):
            self._copy()  # what is selected may hold the "…"
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        selectable = self.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
        if not self.shortened or not selectable:
            super().contextMenuEvent(event)
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction("Copy", self._copy)
        menu.popup(event.globalPos())


class SettingRow(QFrame):
    """One setting as a tile. Clicking the tile (not on the control) gives the control
    the focus, or toggles a ``ToggleSwitch``."""

    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str = "",
        control: QWidget | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("settingRow")
        self.control = control
        self.icon_label = QLabel()
        self.icon_label.setObjectName("settingIcon")
        self.icon_label.setFixedSize(ROW_ICON_SIZE + 6, ROW_ICON_SIZE + 6)
        self._icon_name = icon_name
        self.title_label = SettingText(title)
        self.title_label.setObjectName("settingTitle")
        self.title_label.setWordWrap(True)
        self.description_label = SettingText(description)
        self.description_label.setObjectName("settingDescription")
        self.description_label.setWordWrap(True)
        if not description:  # hide only: showing a widget with no parent yet opens a window
            self.description_label.hide()
        text_box = QWidget()
        text_box.setObjectName("settingTexts")
        texts = QVBoxLayout(text_box)
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(3)
        texts.addWidget(self.title_label)
        texts.addWidget(self.description_label)
        outer = QVBoxLayout(self)  # the row, then a panel that can open below it
        outer.setContentsMargins(18, 14, 20, 14)
        outer.setSpacing(12)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        outer.addLayout(row)
        self._outer = outer
        self.details: QWidget | None = None
        row.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(text_box, 1, Qt.AlignmentFlag.AlignVCenter)
        if control is not None:
            row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
            if not control.accessibleName():
                control.setAccessibleName(title)
            if description and not control.accessibleDescription():
                control.setAccessibleDescription(description)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.restyle()

    def add_details(self, panel: QWidget) -> None:
        """A panel below the row, under its texts, closed until ``set_details_open``."""
        panel.setContentsMargins(ROW_ICON_SIZE + 6 + 16, 0, 0, 0)
        self._outer.addWidget(panel)
        panel.hide()
        self.details = panel

    @property
    def details_open(self) -> bool:
        return self.details is not None and not self.details.isHidden()

    def set_details_open(self, open_: bool) -> None:
        if self.details is not None:
            self.details.setVisible(open_)

    @property
    def title(self) -> str:
        """The title as plain text, also while the search highlights a word of it."""
        label = self.title_label
        if label.textFormat() is Qt.TextFormat.RichText:
            return QTextDocumentFragment.fromHtml(label.text()).toPlainText()
        return label.text()

    @Slot()
    def restyle(self) -> None:
        pixmap = _icon_pixmap(self._icon_name, current_tokens().text_muted, ROW_ICON_SIZE)
        self.icon_label.setPixmap(pixmap)

    def mouseReleaseEvent(self, event: object) -> None:
        control = self.control
        if isinstance(control, ToggleSwitch) and control.isEnabled():
            control.click()
            control.setFocus(Qt.FocusReason.MouseFocusReason)
        elif isinstance(control, SegmentedControl) and len(control.values) == 2:
            control.flip()
            value = control.value
            if value is not None:
                control.button(value).setFocus(Qt.FocusReason.MouseFocusReason)
        elif control is not None and control.focusPolicy() != Qt.FocusPolicy.NoFocus:
            control.setFocus(Qt.FocusReason.MouseFocusReason)


def _icon_pixmap(name: str, colour: str, size: int) -> QPixmap:
    return icon(name, colour, size).pixmap(size, size)


GROUP_WIDGETS: Final = 90  # about 50 ms to style
TITLE_GAP: Final = 10  # px under a section's title
ROW_GAP: Final = 3


class _RowGroup(QWidget):
    """Some of a section's rows, styled in one go. Draws nothing of its own."""


class SettingsSection(QWidget):
    """A small accent label, then the rows stacked with a small gap. The first row has
    rounded top corners and the last rounded bottom corners, as one stack.

    The rows sit in groups of up to ``GROUP_WIDGETS`` widgets, each its own part of a theme
    change (``ui/themed.py``): the Editing shortcuts styled in one go froze the app for a
    third of a second (task 9.17)."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsSection")
        self.title_label = QLabel(title)
        self.title_label.setObjectName("sectionLabel")
        theme_container(self)
        self._rows: list[SettingRow] = []
        self._groups = QVBoxLayout(self)
        self._groups.setContentsMargins(0, 0, 0, 0)
        self._groups.setSpacing(ROW_GAP)
        self._stack = self._new_group()
        self._stack.addWidget(self.title_label)
        self._stack.addSpacing(TITLE_GAP - ROW_GAP)
        self._in_group = 0  # widgets in the last group

    @property
    def rows(self) -> list[SettingRow]:
        return list(self._rows)

    def _new_group(self) -> QVBoxLayout:
        group = _RowGroup()
        stack = QVBoxLayout(group)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(ROW_GAP)
        self._groups.addWidget(group)
        return stack

    def add(self, row: SettingRow) -> SettingRow:
        widgets = 1 + len(row.findChildren(QWidget))
        if self._in_group and self._in_group + widgets > GROUP_WIDGETS:
            self._stack = self._new_group()
            self._in_group = 0
        self._in_group += widgets
        self._rows.append(row)
        self._stack.addWidget(row)
        for index, item in enumerate(self._rows):
            place = "only" if len(self._rows) == 1 else "middle"
            if len(self._rows) > 1 and index == 0:
                place = "first"
            elif len(self._rows) > 1 and index == len(self._rows) - 1:
                place = "last"
            if item.property("place") == place:
                continue
            item.setProperty("place", place)
            item.style().unpolish(item)
            item.style().polish(item)
        return row


class CategoryButton(QPushButton):
    """A category in the left column."""

    def __init__(self, key: str, icon_name: str, label: str, parent: QWidget | None = None):
        super().__init__(label, parent)
        self.key = key
        self.setObjectName("settingsNav")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(22, 22))
        set_icon(self, icon_name, "text")
