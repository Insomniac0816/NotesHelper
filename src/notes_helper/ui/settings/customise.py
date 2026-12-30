"""Settings > Appearance > Customise (task 7.9, ``docs/design/Settings — Customise,
Papermint Dark.svg``): the student's own panel colours and text colour, drawn over the
style (``core.customise``).

``CustomisePopup`` lists every panel with a colour chip (it opens the colour pop-up), an
opacity slider that stops where text would get hard to read (the stop is marked), and a
Reset; then the text colour as a row of swatches, the style's own first, with Custom…;
then a preview that redraws on every change. Nothing changes in the app until Done:
the caller keeps ``popup.choice`` (``AppSettings.set_customisation``). Cancel, Escape
or a click outside leave everything as it was. Reset to style defaults clears every
change in the pop-up.

``theme_for(prefs)`` gives the tokens the app is styled with: the Theme, Style, Accent
and True black settings, and the student's colours over them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.customise import (
    MAX_OPACITY,
    MIN_OPACITY,
    PANEL_SWATCHES,
    SLOT_LABELS,
    Customisation,
    Customised,
    Slot,
    Tint,
    customise,
    max_opacity,
    panel_colour,
    readable_ratio,
    readable_text,
    readable_tint_colour,
    swatch_label,
    text_problems,
    text_swatches,
)
from notes_helper.core.theme_styles import StyleName, style_of
from notes_helper.ui.colour_menu import AskColour, ColourDot, ColourMenu, ask_colour
from notes_helper.ui.overlay import Popup
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import ThemeTokens, current_tokens
from notes_helper.ui.themed import is_light, set_icon, tokens_for

CHIP: Final = 30
PREVIEW: Final = QSize(400, 280)
NARROW_PREVIEW: Final = 200  # px wide, in the smallest window (text is wider on macOS)
OWN_TEXT: Final = "Style's own"
INTRO: Final = (
    "Only what you change is kept. Everything else follows the style, even after you switch styles."
)
OPACITY_NOTE: Final = (
    f"Opacity goes up to {MAX_OPACITY} %, and stops sooner (marked) if text would get hard to read."
)
TEXT_NOTE: Final = "Notes and the interface. Colours you give text in the editor stay as they are."


def base_tokens(prefs: AppSettings) -> ThemeTokens:
    """The tokens of the Theme, Style, Accent and True black settings, before the
    student's own colours."""
    return tokens_for(
        prefs.get(store.THEME).value,
        prefs.get(store.STYLE),
        prefs.get(store.ACCENT),
        true_black=prefs.get(store.TRUE_BLACK),
    )


def is_high_contrast(prefs: AppSettings) -> bool:
    return style_of(prefs.get(store.STYLE)).name is StyleName.HIGH_CONTRAST


def theme_for(prefs: AppSettings) -> Customised:
    """The tokens the app is styled with, and what of the student's colours could not be
    drawn in this style."""
    return customise(
        base_tokens(prefs), prefs.customisation(), high_contrast=is_high_contrast(prefs)
    )


class ColourChip(QAbstractButton):
    """A panel's colour as a rounded square: opens the colour pop-up."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colour = "#000000"
        self.setObjectName("colourChip")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(CHIP + 8, CHIP + 8)
        self.setAccessibleName(f"{label} colour")
        self.setToolTip(f"Choose the {label.lower()} colour")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(4, 4, CHIP, CHIP)
        if self.hasFocus():
            painter.setPen(QPen(QColor(tokens.accent), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            corner = design_scale.SMALL + 3
            painter.drawRoundedRect(box.adjusted(-3, -3, 3, 3), corner, corner)
        painter.setPen(QPen(QColor(tokens.border), 1))
        painter.setBrush(QColor(self.colour))
        painter.drawRoundedRect(box, design_scale.SMALL, design_scale.SMALL)
        painter.end()


class CapSlider(QSlider):
    """The opacity slider: it cannot go past ``cap``, marked by a short line."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("tintSlider")
        self.setRange(MIN_OPACITY, MAX_OPACITY)
        self.setSingleStep(1)
        self.setPageStep(5)
        self.setFixedWidth(150)
        self.setMinimumHeight(20)  # its handle was cut off at the top and bottom
        self.cap = MAX_OPACITY
        self.valueChanged.connect(self._hold)

    def set_cap(self, cap: int) -> None:
        self.cap = max(MIN_OPACITY, min(cap, MAX_OPACITY))
        self._hold(self.value())
        self.update()

    def _hold(self, value: int) -> None:
        if value > self.cap:
            self.setValue(self.cap)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.cap >= MAX_OPACITY or not self.isEnabled():
            return
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self
        )
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self
        )
        span = groove.width() - handle.width()
        x = (
            groove.x()
            + handle.width() / 2
            + span * (self.cap - MIN_OPACITY) / (MAX_OPACITY - MIN_OPACITY)
        )
        painter = QPainter(self)
        painter.setPen(QPen(QColor(current_tokens().match_current_bg), 2))
        middle = self.height() / 2
        painter.drawLine(QPointF(x, middle - 9), QPointF(x, middle + 9))
        painter.end()


class PreviewCard(QWidget):
    """A small window in the customised tokens: sidebar, edit bar, page and PDF pane."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("customisePreview")
        self.tokens = current_tokens()
        self.setFixedHeight(PREVIEW.height())
        self.setMinimumWidth(NARROW_PREVIEW)
        self.setMaximumWidth(PREVIEW.width())
        self.setAccessibleName("Preview")

    def sizeHint(self) -> QSize:
        return PREVIEW

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.tokens = tokens
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        t = self.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = PREVIEW.width(), PREVIEW.height()
        painter.scale(self.width() / w, 1)  # all of it, also in a narrow window
        painter.setPen(QPen(QColor(t.border), 1))
        painter.setBrush(QColor(t.window_bg))
        corner = design_scale.MEDIUM
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), corner, corner)
        painter.setPen(Qt.PenStyle.NoPen)

        def box(x: float, y: float, bw: float, bh: float, colour: str, r: float = 8) -> None:
            painter.setBrush(QColor(colour))
            painter.drawRoundedRect(QRectF(x, y, bw, bh), r, r)

        def line(x: float, y: float, bw: float, colour: str) -> None:
            box(x, y, bw, 5, colour, 2.5)

        box(1, 1, 24, h - 2, panel_colour(t, Slot.RAIL), 13)  # the side rail
        sidebar = panel_colour(t, Slot.SIDEBAR)
        box(32, 12, 108, h - 24, sidebar, 10)
        box(40, 24, 92, 18, t.accent_soft, 9)
        line(48, 31, 54, t.accent)
        for i, width in enumerate((60, 48, 66)):
            line(48, 54 + 18 * i, width, t.text)
        line(48, 54 + 18 * 3, 40, t.text_muted)
        page = panel_colour(t, Slot.PAGE)
        box(148, 12, 160, h - 24, page, 10)
        painter.setPen(QPen(QColor(t.toolbar_border), 1))
        box(156, 20, 144, 24, t.toolbar_bg, 9)
        painter.setPen(Qt.PenStyle.NoPen)
        for i, width in enumerate((14, 14, 40)):
            line(166 + i * 24 + (12 if i == 2 else 0), 30, width, t.text)
        line(160, 60, 70, t.accent)
        line(160, 76, 124, t.text)
        line(160, 90, 136, t.text)
        box(156, 100, 124, 15, t.highlight_yellow, 3)
        line(160, 105, 110, t.text)
        line(160, 124, 96, t.text_muted)
        line(160, 138, 126, t.note_blue)
        line(160, 152, 112, t.text)
        pdf = panel_colour(t, Slot.PDF)
        box(316, 12, 76, h - 24, pdf, 10)
        box(322, 20, 64, h - 40, t.panel("pdf_area") or t.surface_sunken, 6)
        for top in (28, 28 + (h - 56) / 2 + 4):
            box(330, top, 48, (h - 72) / 2, "#ffffff", 1)
        painter.end()


class CustomisePopup(Popup):
    """The Customise pop-up for the style in use. ``choice`` is what the student set."""

    changed = Signal()  # the choice changed in the pop-up (not yet kept)

    def __init__(self, prefs: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("customisePopup")
        self.ask_colour: AskColour = ask_colour
        self.choice: Customisation = prefs.customisation()
        self._base = base_tokens(prefs)
        self._high_contrast = is_high_contrast(prefs)
        self._ratio = readable_ratio(high_contrast=self._high_contrast)
        self._light = is_light(prefs.get(store.THEME).value)
        self.result = customise(self._base, self.choice, high_contrast=self._high_contrast)
        self.menu: ColourMenu | None = None  # the colour pop-up, while open
        self._custom_note = ""
        style = style_of(prefs.get(store.STYLE))
        version = "Light" if self._light else "Dark"
        title = QLabel(f"Customise {style.label} {version}")
        title.setProperty("role", "popupTitle")
        intro = QLabel(INTRO)
        intro.setProperty("role", "muted")
        intro.setWordWrap(True)

        self.chips: dict[Slot, ColourChip] = {}
        self.value_labels: dict[Slot, QLabel] = {}
        self.sliders: dict[Slot, CapSlider] = {}
        self.percent_labels: dict[Slot, QLabel] = {}
        self.reset_buttons: dict[Slot, QPushButton] = {}
        panels = QGridLayout()
        panels.setHorizontalSpacing(12)
        panels.setVerticalSpacing(10)
        for column, text in enumerate(("PANELS", "COLOUR", "", "OPACITY")):
            head = QLabel(text)
            head.setObjectName("customiseHead")
            panels.addWidget(head, 0, column)
        for row, slot in enumerate(Slot, start=1):
            label = SLOT_LABELS[slot]
            name = QLabel(label)
            chip = ColourChip(label)
            chip.clicked.connect(lambda _=False, s=slot: self.open_colours(s))
            value = QLabel()
            value.setProperty("role", "muted")
            value.setMinimumWidth(90)
            slider = CapSlider()
            slider.setAccessibleName(f"{label} opacity")
            slider.valueChanged.connect(lambda v, s=slot: self._set_opacity(s, v))
            percent = QLabel()
            percent.setMinimumWidth(40)
            reset = QPushButton("Reset")
            reset.setObjectName("slotReset")
            reset.setAccessibleName(f"Reset the {label.lower()} colour")
            reset.setAutoDefault(False)
            reset.clicked.connect(lambda _=False, s=slot: self.reset_slot(s))
            for column, widget in enumerate((name, chip, value, slider, percent, reset)):
                panels.addWidget(widget, row, column)
            self.chips[slot] = chip
            self.value_labels[slot] = value
            self.sliders[slot] = slider
            self.percent_labels[slot] = percent
            self.reset_buttons[slot] = reset
        opacity_note = QLabel(OPACITY_NOTE)
        opacity_note.setProperty("role", "muted")
        opacity_note.setWordWrap(True)

        text_head = QLabel("TEXT")
        text_head.setObjectName("customiseHead")
        self.text_reset = QPushButton("Reset")
        self.text_reset.setObjectName("slotReset")
        self.text_reset.setAccessibleName("Reset the text colour")
        self.text_reset.setAutoDefault(False)
        self.text_reset.clicked.connect(self.reset_text)
        text_title = QHBoxLayout()
        text_title.addWidget(QLabel("Text colour"), 1)
        text_title.addWidget(self.text_reset)
        text_note = QLabel(TEXT_NOTE)
        text_note.setProperty("role", "muted")
        text_note.setWordWrap(True)
        own = self._base.text
        self.text_dots: list[ColourDot] = [ColourDot(own, f"{OWN_TEXT} ({style.label})")]
        self.text_dots += [ColourDot(s.colour, s.label) for s in text_swatches(light=self._light)]
        dots = QHBoxLayout()
        dots.setSpacing(0)
        for index, dot in enumerate(self.text_dots):
            colour = "" if index == 0 else dot.colour
            dot.clicked.connect(lambda _=False, c=colour: self.set_text(c))
            dots.addWidget(dot)
        self.custom_text_button = QPushButton("Custom…")
        self.custom_text_button.setObjectName("customText")
        self.custom_text_button.setAutoDefault(False)
        self.custom_text_button.clicked.connect(self.custom_text)
        dots.addSpacing(10)
        dots.addWidget(self.custom_text_button)
        dots.addStretch()
        self.text_name = QLabel()
        self.text_name.setObjectName("textColourName")
        self.notice = QLabel()
        self.notice.setObjectName("customiseNotice")
        self.notice.setWordWrap(True)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addLayout(panels)
        left.addWidget(opacity_note)
        left.addSpacing(8)
        left.addWidget(text_head)
        left.addLayout(text_title)
        left.addWidget(text_note)
        left.addLayout(dots)
        left.addWidget(self.text_name)
        left.addWidget(self.notice)
        left.addStretch()

        preview_head = QLabel("PREVIEW")
        preview_head.setObjectName("customiseHead")
        self.preview = PreviewCard()
        preview_note = QLabel("Redraws as you change things. The app changes when you press Done.")
        preview_note.setProperty("role", "muted")
        preview_note.setWordWrap(True)
        preview_note.setMaximumWidth(PREVIEW.width())
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(preview_head)
        right.addWidget(self.preview)
        right.addWidget(preview_note)
        right.addStretch()

        # In a low window the columns scroll: squeezed, the rows were over each other (task 9.17).
        body = QWidget()
        body.setObjectName("customiseBody")
        columns = QHBoxLayout(body)
        columns.setContentsMargins(0, 0, 10, 0)  # clear of the scroll bar
        columns.setSpacing(32)
        columns.addLayout(left, 1)
        columns.addLayout(right)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("customiseScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(body)
        self.reset_all_button = QPushButton("Reset to style defaults")
        self.reset_all_button.setObjectName("resetButton")
        set_icon(self.reset_all_button, "reset", "danger", 18)
        self.reset_all_button.setAutoDefault(False)
        self.reset_all_button.clicked.connect(self.reset_all)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.done_button = QPushButton("Done")
        self.done_button.setProperty("role", "primary")
        self.done_button.setAutoDefault(False)
        self.done_button.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addWidget(self.reset_all_button)
        footer.addStretch()
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.done_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 26, 32, 22)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addSpacing(6)
        layout.addWidget(self.scroll_area, 1)
        layout.addSpacing(6)
        layout.addLayout(footer)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self._refresh()

    # The pop-up

    def preferred_size(self, window: QSize) -> QSize:
        body = self.scroll_area.widget()
        assert body is not None
        body.ensurePolished()
        around = self.sizeHint() - self.scroll_area.sizeHint()
        bar = self.scroll_area.verticalScrollBar().sizeHint().width()
        whole = body.sizeHint().expandedTo(body.minimumSizeHint()) + around + QSize(bar, 0)
        return whole.expandedTo(QSize(1040, 0)).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        return self.chips[next(iter(Slot))]  # the first panel's chip

    def enter_pressed(self) -> None:
        self.accept()

    # Panels

    def _text_tokens(self) -> ThemeTokens:
        """The style's tokens with the chosen text colour, if it reads: what the opacity
        caps are worked out against."""
        only_text = Customisation(text=self.choice.text)
        return customise(self._base, only_text, high_contrast=self._high_contrast).tokens

    def cap(self, slot: Slot, colour: str) -> int:
        return max_opacity(self._text_tokens(), slot, colour, self._ratio)

    def _reason(self, slot: Slot) -> Callable[[str], str | None]:
        def reason(colour: str) -> str | None:
            if self.cap(slot, colour) >= MIN_OPACITY:
                return None
            return "text would be hard to read on it in this style"

        return reason

    def open_colours(self, slot: Slot) -> ColourMenu:
        """The colour pop-up under ``slot``'s chip."""
        chip = self.chips[slot]
        tint = self.choice.tint(slot)
        menu = ColourMenu(
            PANEL_SWATCHES, tint.colour if tint else None, self._reason(slot), parent=self
        )
        menu.picked.connect(lambda colour: self._pick(slot, colour))
        menu.custom_requested.connect(lambda: self.custom_tint(slot))
        menu.cleared.connect(lambda: self.reset_slot(slot))
        menu.closed.connect(lambda: self._menu_closed(slot))
        self.menu = menu
        menu.popup_at(chip.mapToGlobal(QPoint(0, chip.height() + 6)))
        return menu

    def _menu_closed(self, slot: Slot) -> None:
        self.menu = None
        self.chips[slot].setFocus(Qt.FocusReason.PopupFocusReason)

    def _pick(self, slot: Slot, colour: str) -> None:
        old = self.choice.tint(slot)
        opacity = old.opacity if old is not None else Tint(colour).opacity
        opacity = min(opacity, self.cap(slot, colour))
        self._change(self.choice.with_tint(slot, Tint(colour.lower(), opacity)))
        self.chips[slot].setFocus(Qt.FocusReason.OtherFocusReason)

    def custom_tint(self, slot: Slot) -> None:
        """Custom… for a panel: the picker, then the nearest colour that can tint it."""
        tint = self.choice.tint(slot)
        start = tint.colour if tint else panel_colour(self.result.tokens, slot)
        picked = self.ask_colour(start, f"{SLOT_LABELS[slot]} colour")
        if picked is not None:
            readable = readable_tint_colour(self._text_tokens(), slot, picked, self._ratio)
            self._custom_note = (
                f"Custom colour adjusted to {readable} so text stays readable."
                if readable.lower() != picked.lower()
                else ""
            )
            self._pick(slot, readable)
        self.chips[slot].setFocus(Qt.FocusReason.OtherFocusReason)

    def _set_opacity(self, slot: Slot, value: int) -> None:
        value = min(value, self.sliders[slot].cap)  # the slider is held there too
        tint = self.choice.tint(slot)
        if tint is None or tint.opacity == value:
            return
        self._change(self.choice.with_tint(slot, Tint(tint.colour, value)))

    def reset_slot(self, slot: Slot) -> None:
        """Back to the style's own colour for ``slot``; the focus goes to its chip."""
        self._change(self.choice.with_tint(slot, None))
        self.chips[slot].setFocus(Qt.FocusReason.OtherFocusReason)

    # Text

    def set_text(self, colour: str) -> None:
        """The text colour ("" for the style's own)."""
        self._custom_note = ""
        self._change(self.choice.with_text(colour.lower()))

    def custom_text(self) -> None:
        """Custom…: the picker, then the nearest shade that reads everywhere."""
        picked = self.ask_colour(self.choice.text or self._base.text, "Text colour")
        if picked is not None:
            readable = readable_text(self._base, picked, self._ratio, self._panel_colours())
            if readable is None:
                note = "No shade of that colour reads in this style, so nothing changed."
            elif readable.lower() != picked.lower():
                note = f"Custom colour adjusted to {readable} so text stays readable."
            else:
                note = ""
            if readable is not None:
                self._change(self.choice.with_text(readable.lower()))
            self._custom_note = note
            self._refresh()
        self.custom_text_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def reset_text(self) -> None:
        self.set_text("")
        self.text_dots[0].setFocus(Qt.FocusReason.OtherFocusReason)

    def _panel_colours(self) -> tuple[str, ...]:
        """The colours of the panels the student tinted, as drawn now."""
        tokens = self.result.tokens
        return tuple(panel_colour(tokens, slot) for slot, _ in self.result.opacities) + tuple(
            colour for name, colour in tokens.panels if name == "pdf_area"
        )

    def text_reason(self, colour: str) -> str | None:
        """Why text in ``colour`` would be hard to read (None: it reads)."""
        places = text_problems(self._base, colour, self._ratio, self._panel_colours())
        return f"hard to read on {places[0]}" if places else None

    # Everything

    def reset_all(self) -> None:
        """Reset to style defaults: every panel and the text in the style's own colours."""
        self._custom_note = ""
        self._change(Customisation())
        self.done_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def _change(self, choice: Customisation) -> None:
        if choice != self.choice:
            self.choice = choice
            self._refresh()
            self.changed.emit()

    def _refresh(self) -> None:
        self.result = customise(self._base, self.choice, high_contrast=self._high_contrast)
        tokens = self.result.tokens
        drawn = dict(self.result.opacities)
        for slot in Slot:
            tint = self.choice.tint(slot)
            chip = self.chips[slot]
            chip.colour = panel_colour(tokens, slot)
            chip.update()
            self.value_labels[slot].setText(swatch_label(tint.colour) if tint else OWN_TEXT)
            slider = self.sliders[slot]
            slider.blockSignals(True)
            slider.setEnabled(tint is not None)
            if tint is not None:
                slider.set_cap(self.cap(slot, tint.colour))
                slider.setValue(min(tint.opacity, slider.cap))
            else:
                slider.set_cap(MAX_OPACITY)
                slider.setValue(MIN_OPACITY)
            slider.blockSignals(False)
            shown = drawn.get(slot)
            self.percent_labels[slot].setText(f"{shown} %" if shown else "—")
            self.reset_buttons[slot].setEnabled(tint is not None)
        text = self.choice.text
        for index, dot in enumerate(self.text_dots):
            dot.setChecked(dot.colour.lower() == text if index else not text)
            dot.set_reason(None if index == 0 else self.text_reason(dot.colour))
            dot.update()
        chosen = next((d for d in self.text_dots if d.isChecked()), None)
        self.text_name.setText(chosen.label if chosen else f"Custom ({text})")
        self.text_reset.setEnabled(bool(text))
        notices = [*self.result.notices, *([self._custom_note] if self._custom_note else [])]
        self.notice.setText("\n".join(notices))
        self.notice.setVisible(bool(notices))
        self.reset_all_button.setEnabled(self.choice.changes > 0)
        self.preview.set_tokens(tokens)


def describe(prefs: AppSettings) -> tuple[str, bool]:
    """The Customise row's description, and whether it warns (something could not be
    drawn in this style)."""
    style = style_of(prefs.get(store.STYLE)).label
    choice = prefs.customisation()
    count = choice.changes
    text = f"Your own panel and text colours on top of {style}."
    if count:
        text += f" {count} change{'s' if count != 1 else ''}."
    notices = theme_for(prefs).notices
    if notices:
        text += " " + " ".join(notices)
    return text, bool(notices)
