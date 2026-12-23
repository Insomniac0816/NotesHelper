"""The ink blot that brings in a new look (task 8.33).

Picking a style, Light / Dark / System or an accent in Settings lets the new colours spread
from the button picked, like ink soaking into paper: an uneven edge, with drops landing just
ahead of it. ``InkBlot.cover()`` is called before the theme changes and hides the window
under a picture of itself, so the change is never seen half done; once the click is dealt
with, a picture of the new look spreads over it. Only the two pictures are drawn, so a
frame costs the same whatever the screen holds.

Full motion plays the blot, Reduced a short crossfade, Off nothing. A key, a click or the
wheel ends it at once (``ui.motion``), and it passes mouse events through and never takes
the focus. Parts of the window out of view are styled after it ends (``ui.themed``).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPointF, Qt, QTimer, Slot
from PySide6.QtGui import QBrush, QPainter, QPainterPath, QPaintEvent, QPixmap, QTransform
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from notes_helper.ui import motion
from notes_helper.ui.themed import hold_restyle

INK_MS: Final = 500
POINTS: Final = 120  # around the edge
DROPS: Final = 26
# The edge's waves: how many lobes, and how far each goes in and out (share of the radius).
WAVES: Final = ((3, 0.050), (5, 0.045), (8, 0.032), (13, 0.020), (21, 0.010))
DEEPEST: Final = sum(depth for _, depth in WAVES)  # the furthest the edge can dip in
DROP_LEAD: Final = 0.13  # how far ahead of the edge a drop lands (share of the reach)
DROP_GROWS: Final = 0.04  # and how much further the edge gets while it grows to its size


@dataclass(frozen=True)
class Drop:
    """One drop: where it lands (``distance`` as a share of the reach), its size in pixels
    and its uneven outline (``bumps``: the radius at even steps around it)."""

    angle: float
    distance: float
    size: float
    bumps: tuple[float, ...]


def _closed_curve(points: list[QPointF]) -> QPainterPath:
    """A smooth closed curve near ``points``."""
    path = QPainterPath((points[-1] + points[0]) / 2)
    for index, point in enumerate(points):
        path.quadTo(point, (point + points[(index + 1) % len(points)]) / 2)
    path.closeSubpath()
    return path


class InkShape:
    """The outline of one blot as it spreads from ``centre`` until it covers a window of
    ``width`` x ``height``. No two look the same, unless given the same ``seed``."""

    def __init__(
        self, centre: QPointF, width: float, height: float, seed: int | None = None
    ) -> None:
        rnd = random.Random(seed)
        self.centre = centre
        corners = ((0.0, 0.0), (width, 0.0), (0.0, height), (width, height))
        far = max(math.dist((centre.x(), centre.y()), corner) for corner in corners)
        self.reach = far / (1 - DEEPEST) + 2  # the deepest dip passes the last corner too
        self._edge: list[tuple[float, float, float]] = []  # (cos, sin, share of radius)
        waves = [(n, depth * rnd.uniform(0.5, 1), rnd.uniform(0, math.tau)) for n, depth in WAVES]
        for index in range(POINTS):
            angle = math.tau * index / POINTS
            share = 1 + sum(depth * math.sin(n * angle + at) for n, depth, at in waves)
            self._edge.append((math.cos(angle), math.sin(angle), share))
        drops: list[Drop] = []
        for _ in range(DROPS):
            to = (rnd.uniform(0, width) - centre.x(), rnd.uniform(0, height) - centre.y())
            drops.append(  # somewhere in the window
                Drop(
                    angle=math.atan2(to[1], to[0]),
                    distance=max(math.hypot(*to) / self.reach, DROP_LEAD),
                    size=rnd.choice((4, 6, 8, 11, 15, 22)) * rnd.uniform(0.8, 1.2),
                    bumps=tuple(rnd.uniform(0.72, 1.25) for _ in range(9)),
                )
            )
        self.drops = tuple(drops)

    def path(self, progress: float) -> QPainterPath:
        """The ink at ``progress``, from 0 (nothing) to 1 (the whole window)."""
        radius = self.reach * progress
        x, y = self.centre.x(), self.centre.y()
        path = _closed_curve(
            [QPointF(x + c * radius * s, y + n * radius * s) for c, n, s in self._edge]
        )
        path.setFillRule(Qt.FillRule.WindingFill)
        for drop in self.drops:
            grown = min((progress - drop.distance + DROP_LEAD) / DROP_GROWS, 1.0)
            if grown > 0:
                path.addPath(self._drop(drop, drop.size * grown))
        return path

    def _drop(self, drop: Drop, size: float) -> QPainterPath:
        away = self.reach * drop.distance
        x = self.centre.x() + away * math.cos(drop.angle)
        y = self.centre.y() + away * math.sin(drop.angle)
        step = math.tau / len(drop.bumps)
        return _closed_curve(
            [
                QPointF(x + size * bump * math.cos(i * step), y + size * bump * math.sin(i * step))
                for i, bump in enumerate(drop.bumps)
            ]
        )


class InkBlot(QWidget):
    """Covers ``window`` with the old look, then lets the new one spread. Made by
    ``cover()``; deletes itself at the end."""

    def __init__(self, window: QWidget, centre: QPointF, seed: int | None = None) -> None:
        super().__init__(window)
        self.setObjectName("inkBlot")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._window = window
        self._spreads = motion.slides()
        self._shape = InkShape(centre, window.width(), window.height(), seed)
        self._before = window.grab()
        self._after: QPixmap | None = None
        self._brush = QBrush()
        self.progress = 0.0
        hold_restyle(True)
        self.destroyed.connect(_let_go)  # also if the window goes first
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        window.installEventFilter(self)
        self._start = QTimer(self)  # once the click, and all it changes, is dealt with
        self._start.setSingleShot(True)
        self._start.setInterval(0)
        self._start.timeout.connect(self.play)
        self._start.start()

    @staticmethod
    def cover(window: QWidget, source: QWidget) -> InkBlot | None:
        """Call before the look changes: the new one will spread from the middle of
        ``source``, the button picked. None if motion is off or nothing is on screen."""
        old = current(window)
        if old is not None:
            old.end()
        if not motion.fades() or not window.isVisible() or not source.isVisible():
            return None
        return InkBlot(window, QPointF(source.mapTo(window, source.rect().center())))

    @property
    def spreads(self) -> bool:
        """True for the blot, False for the crossfade (Reduced)."""
        return self._spreads

    @property
    def shape(self) -> InkShape:
        return self._shape

    @Slot()
    def play(self) -> None:
        if self._after is not None:
            return
        self.hide()  # not in the picture; nothing is painted in between
        self._after = self._window.grab()
        self.show()
        ratio = self._after.devicePixelRatio()
        plain = QPixmap(self._after)
        plain.setDevicePixelRatio(1.0)
        self._brush = QBrush(plain)
        self._brush.setTransform(QTransform.fromScale(1 / ratio, 1 / ratio))
        motion.tween(
            self,
            INK_MS if self._spreads else motion.MEDIUM_MS,
            self._step,
            self.end,
            key="ink",
            easing=QEasingCurve.Type.OutQuad,  # bursts out, then soaks on slower
            name="ink blot" if self._spreads else "look crossfade",
        )

    def _step(self, progress: float) -> None:
        self.progress = progress
        self.update()

    @Slot()
    def end(self) -> None:
        """Show the window itself again, in its new look."""
        if not isValid(self) or self.isHidden():
            return
        self._start.stop()
        self._window.removeEventFilter(self)
        self.hide()
        self.setObjectName("")  # ended: not the current one while it waits to be deleted
        self.destroyed.disconnect(_let_go)  # the next blot may be holding it by then
        hold_restyle(False)
        motion.finish(self, "ink")
        self.deleteLater()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._window and event.type() == QEvent.Type.Resize:
            self.end()  # the pictures no longer fit
        return False

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._before)
        if self._after is not None and self._spreads:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillPath(self._shape.path(self.progress), self._brush)
        elif self._after is not None:
            painter.setOpacity(self.progress)
            painter.drawPixmap(0, 0, self._after)
        painter.end()


def current(window: QWidget) -> InkBlot | None:
    """The blot over ``window`` now, if any."""
    found = window.findChild(InkBlot, "inkBlot", Qt.FindChildOption.FindDirectChildrenOnly)
    return found if isinstance(found, InkBlot) else None


def _let_go() -> None:
    hold_restyle(False)
