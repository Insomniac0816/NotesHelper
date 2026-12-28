"""Animated icons (task 7.8): an icon plays a short animation once when the pointer comes
onto its button. The side rail, the toolbars, the Notebooks screen's filter (sort) and
Appearance buttons have them.

Each animation moves the icon's own SVG drawing (all of it, or some parts, such as the
bin's lid) by an SVG transform that changes with time. The Appearance brush tilts and paint
fills its tip with a settling wave (about 300 ms, easing out); it stays so while the pointer
is on it and drains back when it leaves. Frames are drawn once per icon,
colour and size and kept, so playing is only swapping cached pictures: well above 24
frames a second. The animation never changes what a click does or where the focus goes,
plays on Interface motion Full only, and stops if the button gets another icon meanwhile
(a theme change, a checked state); otherwise the icon it had comes back at the end.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import Final

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QAbstractButton
from shiboken6 import isValid

from notes_helper.ui import motion
from notes_helper.ui.icons import body, render, spec_of, svg
from notes_helper.ui.theme import current_tokens

FRAMES: Final = 20  # per animation: one every 16 ms over ICON_MS
_ELEMENT = re.compile(r"<[^>]+/>")


def _wave(t: float) -> float:
    """0 -> 1 -> 0: out and back."""
    return math.sin(math.pi * t)


def _wobble(t: float) -> float:
    """A swing to one side, then the other, settling: -1..1."""
    return math.sin(2 * math.pi * t) * (1 - t)


def _rotate(degrees: float, x: float = 12, y: float = 12) -> str:
    return f"rotate({degrees:.2f} {x} {y})"


def _move(dx: float, dy: float) -> str:
    return f"translate({dx:.2f} {dy:.2f})"


def _scale(sx: float, sy: float, x: float = 12, y: float = 12) -> str:
    return f"translate({x} {y}) scale({sx:.3f} {sy:.3f}) translate({-x} {-y})"


@dataclass(frozen=True)
class IconMotion:
    """How an icon moves: ``transform(t)`` (an SVG transform, t from 0 to 1) applied to
    the elements ``parts`` (indexes in the icon's SVG; None: all of them). ``under(t)``
    adds elements drawn first, moving with them (the brush's paint); ``ink(t)`` gives
    drops painted on top in the accent colour, only while it plays forward (they should
    not rise back as it returns), with ``room`` units above and below the icon to fall
    into. A ``hold`` motion goes to its end while the pointer stays and back when it
    leaves, instead of playing once. ``easing`` maps the time to ``t``."""

    transform: Callable[[float], str]
    parts: tuple[int, ...] | None = None
    under: Callable[[float], str] | None = None
    ink: Callable[[float], list[InkDrop]] | None = None
    room: float = 0.0
    hold: bool = False
    duration: int = motion.ICON_MS
    easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic


@dataclass(frozen=True)
class InkDrop:
    """A drop of ink, in the icon's 24-unit grid: ``top`` is its pointed top (a
    ``tear``) or the top of a round droplet; ``alpha`` its opacity."""

    x: float
    top: float
    width: float
    height: float
    alpha: float
    tear: bool


BRUSH_MS: Final = 350  # the whole brush motion, drops included
TILT_MS: Final = 300  # the tilt and the paint filling, easing out
BRUSH_LIFT: Final = 1.0  # the brush rises this much as it tilts
# The ink drops at the brush's tip, one after another: (sideways from its middle,
# start in ms, width in units, a teardrop or a round droplet, how far it falls).
INK_DROPS: Final = (
    (0.4, 110, 3.7, True, 3.2),  # the main teardrop, about 3.4 px wide
    (-2.9, 160, 2.0, False, 2.6),  # trailing droplets, about 1.8 and 1.6 px
    (3.1, 210, 1.75, False, 2.4),
)
DROP_MS: Final = 140  # each drop's life: forming, then falling
FORM_MS: Final = 40  # swelling at the tip
FADE_FROM: Final = 0.8  # it fades out over the last 20% of its fall
STRETCH: Final = 0.3  # it grows this much taller as it falls
INK_ROOM: Final = 5.5  # units above and below the icon while it plays (in the padding)
SOFT_EDGE: Final = 1.5  # units at the bottom of that room where the ink fades out
TIP_Y: Final = 20.4  # the drops' tops, just inside the bristles' outer edge


def _brush_ease(t: float) -> float:
    """The tilt and the fill: easing out over ``TILT_MS``, then still."""
    u = min(t * BRUSH_MS / TILT_MS, 1.0)
    return 1 - (1 - u) ** 3


def _tip(side: float, t: float) -> tuple[float, float]:
    """The point at the brush's tip ``side`` units from its middle, at time ``t``."""
    eased = _brush_ease(t)
    angle = math.radians(-10 * eased)  # the brush's tilt, about the icon's centre
    dx, dy = side, TIP_Y - 12
    x = 12 + dx * math.cos(angle) - dy * math.sin(angle)
    y = 12 + dx * math.sin(angle) + dy * math.cos(angle) - BRUSH_LIFT * eased
    return x, y


def brush_ink(t: float) -> list[InkDrop]:
    """The drops at time ``t`` of the brush's motion: each swells hanging from the tip,
    then falls with gravity (easing in), stretching a little, fading only at the end."""
    ms = t * BRUSH_MS
    drops = []
    for side, start, width, tear, fall in INK_DROPS:
        age = ms - start
        if not 0 < age < DROP_MS:
            continue
        height = width * (1.35 if tear else 1.0)
        if age < FORM_MS:  # forming: it swells, hanging from the tip as it moves
            grow = age / FORM_MS
            x, top = _tip(side, t)
            drops.append(InkDrop(x, top, width * grow, height * grow, 1.0, tear))
            continue
        x, top = _tip(side, (start + FORM_MS) / BRUSH_MS)  # where it let go
        gone = (age - FORM_MS) / (DROP_MS - FORM_MS)
        alpha = 1.0 if gone < FADE_FROM else (1 - gone) / (1 - FADE_FROM)
        drops.append(
            InkDrop(
                x,
                top + fall * gone * gone,  # gravity: easing in
                width * (1 - 0.1 * gone),
                height * (1 + STRETCH * gone),
                alpha,
                tear,
            )
        )
    return drops


def _drop_path(drop: InkDrop) -> QPainterPath:
    path = QPainterPath()
    x, top, w, h = drop.x, drop.top, drop.width, drop.height
    if not drop.tear:
        path.addEllipse(QRectF(x - w / 2, top, w, h))
        return path
    r = w / 2  # a pointed top, a round bottom
    centre = top + h - r
    path.moveTo(x, top)
    path.quadTo(x + r * 0.9, top + (h - r) * 0.55, x + r, centre)
    path.arcTo(QRectF(x - r, centre - r, w, w), 0, -180)
    path.quadTo(x - r * 0.9, top + (h - r) * 0.55, x, top)
    return path


def _paint_ink(picture: QPixmap, drops: list[InkDrop], accent: str, size: int, extra: int) -> None:
    """Paint ``drops`` on ``picture``: the icon ``size`` wide, ``extra`` pixels of room
    above and below it. The ink fades softly over the last ``SOFT_EDGE`` units of the
    room, so a drop never ends at a hard edge."""
    ink = QPixmap(picture.size())
    ink.setDevicePixelRatio(picture.devicePixelRatio())
    ink.fill(Qt.GlobalColor.transparent)
    painter = QPainter(ink)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.translate(0, extra)
    painter.scale(size / 24, size / 24)
    for drop in drops:
        painter.setOpacity(drop.alpha)
        painter.fillPath(_drop_path(drop), QColor(accent))
    painter.resetTransform()
    painter.setOpacity(1.0)
    height = size + 2 * extra
    soft = SOFT_EDGE * size / 24
    edge = QLinearGradient(0, height - soft, 0, height)
    edge.setColorAt(0, QColor(0, 0, 0, 255))
    edge.setColorAt(1, QColor(0, 0, 0, 0))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.fillRect(QRectF(0, height - soft, size, soft), edge)
    painter.end()
    painter = QPainter(picture)
    painter.drawPixmap(0, 0, ink)
    painter.end()


def _brush_paint(t: float) -> str:
    """Paint rising in the brush's bristles, its surface a wave that settles as it fills
    (t from 0, empty, to 1, about three quarters full)."""
    if t <= 0:
        return ""
    left, right, bottom, top = 7.4, 16.6, 19.6, 13.4  # inside the bristles' outline
    level = bottom - 4.8 * t
    height = 0.35 + 0.8 * (1 - t)  # the wave calms as the paint settles
    phase = 3 * math.pi * t
    steps = 12
    points = []
    for i in range(steps + 1):
        x = left + (right - left) * i / steps
        y = level + height * math.sin(phase + 2 * math.pi * i / steps)
        points.append(f"{x:.2f} {min(max(y, top), bottom):.2f}")
    return (
        f'<path d="M{left} {bottom} L{" L".join(points)} L{right} {bottom} Z"'
        ' fill="C" fill-opacity="0.6" stroke="none"/>'
    )


def _pop(t: float) -> str:
    grow = 1 + 0.14 * _wave(t)
    return _scale(grow, grow)


POP: Final = IconMotion(_pop)  # any icon without one of its own

MOTIONS: Final[dict[str, IconMotion]] = {
    # Side rail
    "home": IconMotion(lambda t: _move(0, -2.6 * _wave(t))),  # a small hop
    "settings": IconMotion(lambda t: _rotate(45 * t)),  # one tooth on: ends as it began
    "workshop": IconMotion(lambda t: _rotate(-18 * _wave(t), 6, 18)),  # one knock
    "help": IconMotion(lambda t: _rotate(14 * _wobble(t))),
    # Notebooks screen
    "filter": IconMotion(lambda t: _rotate(12 * _wobble(t), 12, 5)),  # the funnel tips
    # The brush lifts and tilts a little and paint fills its tip, held while the pointer
    # stays; three drops of ink fall from the tip, one after another.
    "brush": IconMotion(
        lambda t: (
            f"translate(0 {-BRUSH_LIFT * _brush_ease(t):.3f}) " + _rotate(-10 * _brush_ease(t))
        ),
        under=lambda t: _brush_paint(_brush_ease(t)),
        ink=brush_ink,
        room=INK_ROOM,
        hold=True,
        duration=BRUSH_MS,
        easing=QEasingCurve.Type.Linear,  # each part eases its own way
    ),
    # Toolbars
    "search": IconMotion(lambda t: _rotate(-16 * _wave(t), 11, 11)),  # the glass tilts
    "plus": IconMotion(lambda t: _rotate(90 * t)),  # a quarter turn
    "close": IconMotion(lambda t: _rotate(90 * t)),
    "delete": IconMotion(  # the lid lifts and tips
        lambda t: f"{_move(0, -2.4 * _wave(t))} {_rotate(-14 * _wave(t), 4.5, 6.5)}", (0, 1)
    ),
    "undo": IconMotion(lambda t: _rotate(-28 * _wave(t))),
    "redo": IconMotion(lambda t: _rotate(28 * _wave(t))),
    "edit": IconMotion(lambda t: _move(1.6 * _wobble(t), -0.8 * _wave(t))),  # writing
    "check": IconMotion(_pop),
    "palette": IconMotion(lambda t: _rotate(14 * _wobble(t))),
    "highlight": IconMotion(lambda t: _move(2.2 * _wobble(t), 0), (0, 1)),  # the pen strokes
    "indent": IconMotion(lambda t: _move(2.4 * _wave(t), 0), (0, 1)),
    "outdent": IconMotion(lambda t: _move(-2.4 * _wave(t), 0), (0, 1)),
    "move_under": IconMotion(lambda t: _move(2.2 * _wave(t), 0)),
    "hoist": IconMotion(lambda t: _move(1.6 * _wave(t), -1.6 * _wave(t)), (1, 2)),
    "full_screen": IconMotion(lambda t: _scale(1 + 0.14 * _wave(t), 1 + 0.14 * _wave(t))),
    "full_screen_exit": IconMotion(lambda t: _scale(1 - 0.14 * _wave(t), 1 - 0.14 * _wave(t))),
    "eye": IconMotion(lambda t: _scale(1, 1 - 0.85 * _wave(t))),  # a blink
    "eye_off": IconMotion(lambda t: _scale(1, 1 - 0.85 * _wave(t))),
    "history": IconMotion(lambda t: _rotate(-40 * _wave(t))),
    "restore": IconMotion(lambda t: _rotate(-40 * _wave(t))),
    "reset": IconMotion(lambda t: _rotate(-40 * _wave(t))),
    "export": IconMotion(lambda t: _move(0, 2.4 * _wave(t)), (0, 1)),
    "upload": IconMotion(lambda t: _move(0, -2.4 * _wave(t)), (0, 1)),
    "sidebar_close": IconMotion(lambda t: _move(-2 * _wave(t), 0), (2,)),
    "sidebar_open": IconMotion(lambda t: _move(2 * _wave(t), 0), (2,)),
    "collapse_all": IconMotion(lambda t: _scale(1, 1 - 0.3 * _wave(t))),
    "expand_all": IconMotion(lambda t: _scale(1, 1 + 0.18 * _wave(t))),
    "locate": IconMotion(_pop),
    "more": IconMotion(lambda t: _move(0, -1.6 * _wave(t))),
    "more_tools": IconMotion(lambda t: _move(0, -1.6 * _wave(t))),
    "note_previous": IconMotion(lambda t: _move(-2.2 * _wave(t), 0)),
    "note_next": IconMotion(lambda t: _move(2.2 * _wave(t), 0)),
    "chevron_left": IconMotion(lambda t: _move(-2.2 * _wave(t), 0)),
    "chevron_right": IconMotion(lambda t: _move(2.2 * _wave(t), 0)),
    "zoom_in": IconMotion(_pop),
    "zoom_out": IconMotion(lambda t: _scale(1 - 0.12 * _wave(t), 1 - 0.12 * _wave(t))),
}


def motion_for(name: str) -> IconMotion:
    return MOTIONS.get(name, POP)


def frame_shapes(name: str, t: float) -> str:
    """Icon ``name``'s SVG elements at time ``t`` of its animation."""
    how = motion_for(name)
    elements = _ELEMENT.findall(body(name))
    moving = range(len(elements)) if how.parts is None else how.parts
    transform = how.transform(t)
    under = how.under(t) if how.under is not None else ""
    shapes = "".join(
        f'<g transform="{transform}">{element}</g>' if index in moving else element
        for index, element in enumerate(elements)
    )
    return (f'<g transform="{transform}">{under}</g>' if under else "") + shapes


def room_px(name: str, size: int) -> int:
    """The pixels above and below an icon ``size`` wide while it plays (its ink falls)."""
    return round(motion_for(name).room * size / 24)


@cache
def frame(
    name: str,
    colour: str,
    size: int,
    ratio: float,
    index: int,
    forward: bool = True,
    accent: str = "",
) -> QPixmap:
    """Frame ``index`` (0..FRAMES) of icon ``name``'s animation, drawn once and kept:
    playing only swaps these cached pictures, on Qt's shared animation timer (about
    60 Hz). With ``room``, the picture is that much taller above and below, the icon
    in the middle; its ``ink`` is painted in ``accent``, playing ``forward`` only."""
    how = motion_for(name)
    t = index / FRAMES
    icon_picture = render(svg(name, colour, shapes=frame_shapes(name, t)), size, ratio)
    extra = room_px(name, size)
    if not extra and how.ink is None:
        return icon_picture
    picture = QPixmap(round(size * ratio), round((size + 2 * extra) * ratio))
    picture.setDevicePixelRatio(ratio)  # before painting: the brush keeps its size
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.drawPixmap(0, extra, icon_picture)
    painter.end()
    if how.ink is not None and forward:
        drops = how.ink(t)
        if drops:
            _paint_ink(picture, drops, accent, size, extra)
    return picture


class _Player(QObject):
    """Plays a button's icon animation on hover (see the module notes)."""

    def __init__(self, button: QAbstractButton) -> None:
        super().__init__(button)
        self._button = button
        self._original: QIcon | None = None  # the icon to come back to
        self._spec: tuple[str, str] = ("", "")  # its name and colour
        self._shown_key = 0  # the cacheKey of the frame set last
        self._frame = -1
        self._progress = 0.0  # 0 at rest, 1 at the end (a hold motion stays there)
        self._rest_size: QSize | None = None  # the icon size, while it is taller
        button.installEventFilter(self)

    @property
    def playing(self) -> bool:
        """True while the icon is animated: playing, or held at its end."""
        return self._original is not None

    @property
    def progress(self) -> float:
        return self._progress

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._button:
            if event.type() == QEvent.Type.Enter:
                self.play()
            elif event.type() == QEvent.Type.Leave:
                self.release()
        return False

    def play(self) -> bool:
        """Start the animation, if the button may play one now. True if it started."""
        button = self._button
        if not motion.slides() or not button.isEnabled():
            return False
        if self._original is None:
            shown = button.icon()
            spec = spec_of(shown)
            if spec is None:
                return False
            self._original, self._spec = shown, spec
            self._frame, self._progress = -1, 0.0
        elif not motion_for(self._spec[0]).hold:
            return False  # playing once already
        self._run(1.0, restore=not motion_for(self._spec[0]).hold)
        return True

    def release(self) -> None:
        """The pointer left: a hold motion goes back to rest."""
        if self._original is not None and motion_for(self._spec[0]).hold:
            self._run(0.0, restore=True)

    def _run(self, end: float, *, restore: bool) -> None:
        button = self._button
        name, colour = self._spec
        how = motion_for(name)
        start = self._progress
        forward = end >= start
        size = button.iconSize().width()
        ratio = button.devicePixelRatioF()
        accent = current_tokens().accent if how.ink is not None else ""
        extra = room_px(name, size)
        if extra and self._rest_size is None:  # taller, the icon where it was
            self._rest_size = QSize(button.iconSize())
            button.setIconSize(QSize(size, size + 2 * extra))

        def step(t: float) -> None:
            if self._original is None or not isValid(button):
                return
            if self._frame >= 0 and button.icon().cacheKey() != self._shown_key:
                self._original = None  # the button got another icon: leave it be
                self._rest()
                return
            self._progress = motion.lerp(start, end, t)
            index = min(max(round(self._progress * FRAMES), 0), FRAMES)
            if index != self._frame:
                self._frame = index
                picture = QIcon(frame(name, colour, size, ratio, index, forward, accent))
                self._shown_key = picture.cacheKey()
                button.setIcon(picture)

        def done() -> None:
            if not restore:
                return
            original, self._original = self._original, None
            self._progress, self._frame = 0.0, -1
            mine = isValid(button) and button.icon().cacheKey() == self._shown_key
            if original is not None and mine:
                button.setIcon(original)
            self._rest()

        duration = max(round(how.duration * abs(end - start)), 1) if how.hold else how.duration
        motion.tween(
            button, duration, step, done, key="icon", name=f"icon {name}", easing=how.easing
        )

    def _rest(self) -> None:
        """Back to the icon size it had at rest."""
        if self._rest_size is not None and isValid(self._button):
            self._button.setIconSize(self._rest_size)
        self._rest_size = None


def animate_icons(*buttons: QAbstractButton) -> None:
    """Give ``buttons`` a hover animation of their icon (once each)."""
    for button in buttons:
        if button.findChild(_Player) is None:
            _Player(button)


def player(button: QAbstractButton) -> _Player | None:
    """The button's icon animation, if it has one (tests)."""
    return button.findChild(_Player)


@cache
def _turned_chevron(colour: str, size: int, ratio: float, index: int) -> QPixmap:
    """The right-pointing chevron turned ``index / FRAMES`` of a quarter turn (all the way:
    pointing down, as ``chevron_down``)."""
    shapes = f'<g transform="rotate({90 * index / FRAMES:.2f} 12 12)">{body("chevron_right")}</g>'
    return render(svg("chevron_right", colour, shapes=shapes), size, ratio)


def turn_chevron(button: QAbstractButton, *, opening: bool) -> bool:
    """A fold button's chevron turns from right to down (``opening``) or back, after its
    final icon was set (task 7.8, Full only). True if it plays."""
    final = button.icon()
    spec = spec_of(final)
    if spec is None or not motion.slides():
        return False
    colour = spec[1]
    size = button.iconSize().width()
    ratio = button.devicePixelRatioF()
    shown = [0]

    def step(t: float) -> None:
        if not isValid(button):
            return
        if shown[0] and button.icon().cacheKey() != shown[0]:
            return  # the button got another icon meanwhile
        index = min(round((t if opening else 1 - t) * FRAMES), FRAMES)
        picture = QIcon(_turned_chevron(colour, size, ratio, index))
        shown[0] = picture.cacheKey()
        button.setIcon(picture)

    def done() -> None:
        if isValid(button) and button.icon().cacheKey() == shown[0]:
            button.setIcon(final)

    motion.tween(button, motion.MEDIUM_MS, step, done, key="icon", name="fold chevron")
    return True
