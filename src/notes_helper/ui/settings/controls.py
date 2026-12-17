"""The pieces of the Settings screen (``docs/design/Settings.png`` for the look; the layout
is described in ``screen.py``).

- ``ToggleSwitch``: the pill switch; Space toggles it.
- ``SegmentedControl``: a row of choices in one pill (Light, Dark, System); the arrow keys
  move between them. With two choices, any click switches to the other, like a switch.
- ``PercentField``: a slider with a field for typing its percentage.
- ``KeyCaps``: a shortcut's keys as caps, joined by "+" on Windows (not on macOS).
- ``ShortcutRecorder``: a shortcut's keys, with Change to record new ones and Reset.
- ``SettingRow``: one setting as a tile: icon, title, muted description, control at right.
  Clicking the tile toggles a switch or a two-choice ``SegmentedControl``.
- ``SettingsSection``: a small accent label over a stack of rows with rounded outer corners.
- ``CategoryButton``: a category in the left column: icon and name, a pill when chosen.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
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
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.icons import icon
from notes_helper.ui.shortcuts import event_keys, is_mac, key_caps
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

SWITCH_SIZE: Final = QSize(52, 30)
ROW_ICON_SIZE: Final = 22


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
        self.toggled.connect(lambda _on: self.update())

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return SWITCH_SIZE

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt name)
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        radius = track.height() / 2
        on = self.isChecked()
        if on:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent))
        else:
            painter.setPen(QPen(QColor(tokens.text_muted), 1.5))
            painter.setBrush(QColor(tokens.surface_raised))
        if not self.isEnabled():
            painter.setOpacity(0.5)
        painter.drawRoundedRect(track, radius, radius)
        knob = track.height() - (8 if on else 10)
        x = track.right() - knob - 4 if on else track.left() + 5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.on_accent if on else tokens.text_muted))
        painter.drawEllipse(QRectF(x, track.center().y() - knob / 2, knob, knob))
        if self.hasFocus():
            painter.setOpacity(1.0)
            painter.setPen(QPen(QColor(tokens.text), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(1, 1, -1, -1), radius + 1, radius + 1
            )
        painter.end()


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

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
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
    are shown side by side, separated by "/"."""

    def __init__(
        self, forms: Sequence[str], parent: QWidget | None = None, *, mac: bool | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("keyCaps")
        mac = is_mac() if mac is None else mac
        self.caps: list[list[str]] = [key_caps(form, mac=mac) for form in forms]
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for index, caps in enumerate(self.caps):
            if index:
                row.addWidget(_joiner("/"))
            for position, cap in enumerate(caps):
                if position and not mac:
                    row.addWidget(_joiner("+"))
                label = QLabel(cap)
                label.setObjectName("keyCap")
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                row.addWidget(label)
        spoken = " or ".join("+".join(c) for c in self.caps)
        self.setAccessibleName(spoken)

    def text(self) -> str:
        """The caps as shown, for tests and tooltips."""
        joiner = "" if is_mac() else "+"
        return " / ".join(joiner.join(c) for c in self.caps)


class PercentField(QWidget):
    """A slider from 0 to ``top`` with a field for typing the number. Either one moves
    the other; ``changed(value)`` fires once per change."""

    changed = Signal(int)

    def __init__(self, top: int, name: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("percentField")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("wallpaperSlider")
        self.slider.setRange(0, top)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.setFixedWidth(180)
        self.slider.setAccessibleName(name)
        self.field = QSpinBox()
        self.field.setObjectName("percentInput")
        self.field.setRange(0, top)
        self.field.setSuffix("%")
        self.field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.field.setFixedWidth(68)
        self.field.setAccessibleName(f"{name}, percent" if name else "Percent")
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

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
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

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
        super().focusOutEvent(event)
        # Clicking Cancel moves the focus to it: its click stops the recording then.
        to_cancel = QApplication.focusWidget() is self.change_button
        if self._recording and not to_cancel and event.reason() != Qt.FocusReason.PopupFocusReason:
            self.stop()


def _joiner(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("keyJoiner")
    return label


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
        self.title_label = QLabel(title)
        self.title_label.setObjectName("settingTitle")
        self.title_label.setWordWrap(True)
        self.description_label = QLabel(description)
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

    def mouseReleaseEvent(self, event: object) -> None:  # noqa: N802 (Qt name)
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


class SettingsSection(QWidget):
    """A small accent label, then the rows stacked with a small gap. The first row has
    rounded top corners and the last rounded bottom corners, as one stack."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsSection")
        self.title_label = QLabel(title)
        self.title_label.setObjectName("sectionLabel")
        self._rows: list[SettingRow] = []
        self._stack = QVBoxLayout()
        self._stack.setSpacing(3)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.title_label)
        layout.addLayout(self._stack)

    @property
    def rows(self) -> list[SettingRow]:
        return list(self._rows)

    def add(self, row: SettingRow) -> SettingRow:
        self._rows.append(row)
        self._stack.addWidget(row)
        for index, item in enumerate(self._rows):
            place = "only" if len(self._rows) == 1 else "middle"
            if len(self._rows) > 1 and index == 0:
                place = "first"
            elif len(self._rows) > 1 and index == len(self._rows) - 1:
                place = "last"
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
