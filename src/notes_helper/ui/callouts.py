"""How callouts look (task 8.13): their icons, the box, and the menu that picks a preset.

The rules are in ``core.callout`` and ``core.toolbar``; the mockup is
``docs/design/Reader — Callouts.svg``.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QAction, QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QMenu

from notes_helper.core.callout import CALLOUTS, Callout, callout_label, fill, tone, tone_token
from notes_helper.core.toolbar import CALLOUT_LABEL, NO_CALLOUT_LABEL, CalloutState
from notes_helper.ui.theme import ThemeTokens
from notes_helper.ui.themed import set_icon

CALLOUT_ICONS: Final[dict[Callout, str]] = {
    Callout.NOTE: "info",
    Callout.DEFINITION: "book",
    Callout.TIP: "bulb",
    Callout.IMPORTANT: "alert",
    Callout.WARNING: "warning",
}
BAR_WIDTH: Final = 4.0  # the bar at the box's left edge
ICON_SIZE: Final = 20
TICK: Final = "✓"


def paint_box(
    painter: QPainter,
    rect: QRectF,
    preset: Callout,
    tokens: ThemeTokens,
    radius: float,
    scale: float = 1.0,
) -> None:
    """The tinted box with its bar, which follows the round corners. ``scale``: device
    pixels per px (printing)."""
    box = QPainterPath()
    box.addRoundedRect(rect, radius, radius)
    bar = QPainterPath()
    bar.addRect(QRectF(rect.left(), rect.top(), BAR_WIDTH * scale, rect.height()))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(fill(tokens, preset)))
    painter.drawPath(box)
    painter.setBrush(QColor(tone(tokens, preset)))
    painter.drawPath(box.intersected(bar))


class CalloutMenu(QMenu):
    """The presets and "No callout", with a tick on the preset the selection has."""

    def __init__(self, choose: Callable[[Callout | None], None], parent: QMenu) -> None:
        super().__init__(CALLOUT_LABEL, parent)
        self.setObjectName("calloutMenu")
        set_icon(self.menuAction(), "info", "text")
        self.actions_by_preset: dict[Callout | None, QAction] = {}
        for preset, label in CALLOUTS:
            action = self.addAction(label, partial(choose, preset))
            action.setObjectName(f"callout_{preset.value}")
            set_icon(action, CALLOUT_ICONS[preset], tone_token(preset))
            self.actions_by_preset[preset] = action
        self.addSeparator()
        none = self.addAction(NO_CALLOUT_LABEL, partial(choose, None))
        none.setObjectName("callout_none")
        self.actions_by_preset[None] = none

    def show_state(self, state: CalloutState) -> None:
        self.menuAction().setEnabled(state.can_set)
        for preset, action in self.actions_by_preset.items():
            if preset is None:
                action.setEnabled(state.can_clear)
            else:
                label = callout_label(preset)
                action.setText(f"{label}\t{TICK}" if preset is state.preset else label)
