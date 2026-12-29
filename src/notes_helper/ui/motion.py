"""Interface motion (task 7.8): short animations that show what changed, never ones that
make the student wait.

- The level: the Interface motion setting (Follow system, Full, Reduced, Off). Follow
  system reads Windows' Animation effects setting (on: Full, off: Reduced); other systems
  count as Full until the Mac build reads Reduce motion. ``slides()`` is True on Full
  (sliding, smooth scrolling, lifting, animated icons); ``fades()`` on Full and Reduced
  (fades and the row glow). Tests set ``set_override(Motion.OFF)`` (``tests/conftest.py``).
- ``tween()`` runs one animation, about 120-250 ms, easing out. A key press, a click or the
  wheel finishes every running animation at its end state before the event is handled, so
  keys always act at once on the finished state. Callers move the focus at the start.
- Helpers: ``smooth_scroll``, ``glow`` (a brief accent glow on a row), ``fade_in`` /
  ``fade_out``, and ``Slide``, which makes a change that opens or closes space (a fold, an
  inserted or deleted row) slide open or closed from two pictures of the screen: only what
  is on screen moves, so folding a huge section costs the same as a small one.
- Set ``NOTES_HELPER_FPS=1`` to print each animation's frame rate when it ends.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Sequence
from typing import Final

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QRect,
    QRectF,
    Qt,
    QVariantAnimation,
    Slot,
)
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPaintEvent, QPixmap, QRegion
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QApplication,
    QGraphicsOpacityEffect,
    QScrollBar,
    QWidget,
)
from shiboken6 import getCppPointer, isValid

from notes_helper.core import design_scale
from notes_helper.core.settings_defs import Motion
from notes_helper.ui.theme import current_tokens

SHORT_MS: Final = 150  # drag gap, a dropped row settling, a card lifting
MEDIUM_MS: Final = 200  # folds, inserted and deleted rows, fades
LONG_MS: Final = 250  # smooth scrolls, the grid sliding, the wallpaper crossfade
ICON_MS: Final = 320  # an icon's hover animation, played once
GLOW_MS: Final = 700  # rises at once, then fades: never waited on
GLOW_ALPHA: Final = 70  # of 255, at its brightest
FPS_ENV: Final = "NOTES_HELPER_FPS"
SPI_GETCLIENTAREAANIMATION: Final = 0x1042

_choice: Motion = Motion.SYSTEM
_override: Motion | None = None
_system_full: bool | None = None  # Windows' setting, read when needed


def system_animations_on() -> bool:
    """Whether the operating system wants animations: Windows' "Animation effects"
    (Settings > Accessibility > Visual effects). True where it cannot be read."""
    if sys.platform == "win32":
        import ctypes

        value = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(value), 0
        )
        return bool(value.value) if ok else True
    return True


def set_motion(choice: Motion) -> None:
    """Apply the Interface motion setting."""
    global _choice, _system_full
    _choice = choice
    _system_full = None  # read again: the student may have changed it meanwhile
    _watch_app_state()


def set_override(level: Motion | None) -> None:
    """Tests: force a level (None: follow the setting again)."""
    global _override
    _override = level


def level() -> Motion:
    """The motion in effect: Full, Reduced or Off."""
    global _system_full
    choice = _override if _override is not None else _choice
    if choice is not Motion.SYSTEM:
        return choice
    if _system_full is None:
        _system_full = system_animations_on()
    return Motion.FULL if _system_full else Motion.REDUCED


def slides() -> bool:
    """Sliding, smooth scrolling, lifting and animated icons: Full only."""
    return level() is Motion.FULL


def fades() -> bool:
    """Fades and the row glow: Full and Reduced."""
    return level() in (Motion.FULL, Motion.REDUCED)


class _AppState(QObject):
    """Reads the system setting again when the app comes back to the front."""

    @Slot(Qt.ApplicationState)
    def changed(self, state: Qt.ApplicationState) -> None:
        global _system_full
        if state == Qt.ApplicationState.ApplicationActive:
            _system_full = None


_app_state: _AppState | None = None


def _watch_app_state() -> None:
    global _app_state
    app = QGuiApplication.instance()
    if _app_state is not None or not isinstance(app, QGuiApplication):
        return
    _app_state = _AppState()
    app.applicationStateChanged.connect(_app_state.changed)


# Running animations


_running: dict[int, Tween] = {}  # by id: finished by input
_keyed: dict[tuple[int, str], Tween] = {}  # (owner id, key): one at a time


class _Interrupter(QObject):
    """While animations run: a key, click or wheel finishes them before it is handled.
    Installed on the application only then, so it costs nothing the rest of the time."""

    KINDS: Final = frozenset(
        {
            QEvent.Type.KeyPress,
            QEvent.Type.ShortcutOverride,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.Wheel,
        }
    )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in self.KINDS:
            finish_all()
        return False


_interrupter: _Interrupter | None = None
_installed = False


def _install(on: bool) -> None:
    global _interrupter, _installed
    app = QApplication.instance()
    if on == _installed or app is None:
        return
    if _interrupter is None:
        _interrupter = _Interrupter()
    if on:
        app.installEventFilter(_interrupter)
    elif isValid(_interrupter):  # not while the app is being torn down
        app.removeEventFilter(_interrupter)
    _installed = on


def finish_all() -> None:
    """Finish every running animation at its end state (keys act at once)."""
    for tween in list(_running.values()):
        tween.finish()


def running() -> list[Tween]:
    """The animations running now."""
    return [t for t in _running.values() if isValid(t)]


class Tween(QObject):
    """One animation: ``step(t)`` with ``t`` from 0 to 1 (eased), then ``done()``. Parented
    to ``owner``, the widget it changes, so it goes with it."""

    def __init__(
        self,
        owner: QObject,
        duration: int,
        step: Callable[[float], None],
        done: Callable[[], None] | None = None,
        *,
        key: str = "",
        easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic,
        interruptible: bool = True,
        name: str = "",
    ) -> None:
        super().__init__(owner)
        self._step = step
        self._done = done
        self._interruptible = interruptible
        self._name = name or key or "animation"
        self._token = id(self)
        self._key = (_address(owner), key) if key else None
        self._frames = 0
        self._started = 0.0
        self._active = False
        self._animation = QVariantAnimation(self)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setDuration(duration)
        self._animation.setEasingCurve(easing)
        self._animation.valueChanged.connect(self._on_value)
        self._animation.finished.connect(self._complete)
        self.destroyed.connect(_forgetter(self._token, self._key))

    @property
    def active(self) -> bool:
        return self._active

    @property
    def frames(self) -> int:
        """How many frames it has drawn (steps after the first)."""
        return self._frames

    def start(self) -> Tween:
        if self._key is not None:
            old = _keyed.get(self._key)
            if old is not None and old is not self and isValid(old):
                old.finish()
            _keyed[self._key] = self
        self._active = True
        if self._interruptible:
            _running[self._token] = self
            _install(True)
        self._started = time.perf_counter()
        self._step(0.0)
        self._animation.start()
        return self

    def finish(self) -> None:
        """Jump to the end state now."""
        if not self._active or not isValid(self):
            return
        self._animation.stop()
        self._complete()

    @Slot(object)
    def _on_value(self, value: object) -> None:
        if self._active and isinstance(value, float):
            self._frames += 1
            self._step(value)

    @Slot()
    def _complete(self) -> None:
        if not self._active:
            return
        self._active = False
        _forget(self._token, self._key)
        self._step(1.0)
        if os.environ.get(FPS_ENV):
            seconds = max(time.perf_counter() - self._started, 1e-6)
            sys.stderr.write(
                f"[motion] {self._name}: {self._frames} frames in {seconds * 1000:.0f} ms"
                f" = {self._frames / seconds:.0f} fps\n"
            )
        if self._done is not None:
            self._done()
        self.deleteLater()


def _address(owner: QObject) -> int:
    """The C++ object's address: the same for every Python wrapper of it."""
    return int(getCppPointer(owner)[0])


def _forget(token: int, key: tuple[int, str] | None) -> None:
    _running.pop(token, None)
    held = _keyed.get(key) if key is not None else None
    if key is not None and held is not None and (not isValid(held) or id(held) == token):
        _keyed.pop(key, None)
    if not _running:
        _install(False)


def _forgetter(token: int, key: tuple[int, str] | None) -> Callable[[], None]:
    """A slot for ``destroyed`` that holds no reference to the tween."""
    return lambda: _forget(token, key)


def tween(
    owner: QObject,
    duration: int,
    step: Callable[[float], None],
    done: Callable[[], None] | None = None,
    *,
    key: str = "",
    easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic,
    interruptible: bool = True,
    name: str = "",
) -> Tween:
    """Start an animation (see ``Tween``). With ``key``, one running for the same owner
    and key is finished first."""
    return Tween(
        owner,
        duration,
        step,
        done,
        key=key,
        easing=easing,
        interruptible=interruptible,
        name=name,
    ).start()


def finish(owner: QObject, key: str) -> None:
    """Finish ``owner``'s running animation with ``key``, if any."""
    tween_ = _keyed.get((_address(owner), key))
    if tween_ is not None and isValid(tween_):
        tween_.finish()


def is_running(owner: QObject, key: str) -> bool:
    """True while ``owner``'s animation with ``key`` runs."""
    tween_ = _keyed.get((_address(owner), key))
    return tween_ is not None and isValid(tween_) and tween_.active


def lerp(start: float, end: float, t: float) -> float:
    return start + (end - start) * t


# Helpers


def smooth_scroll(bar: QScrollBar, target: int, *, name: str = "smooth scroll") -> bool:
    """Scroll ``bar`` to ``target``: smoothly on Full, else at once. True if animated."""
    finish(bar, "scroll")
    start = bar.value()
    target = min(max(target, bar.minimum()), bar.maximum())
    if not slides() or start == target or not bar.isVisible():
        bar.setValue(target)
        return False

    def step(t: float) -> None:
        bar.setValue(round(lerp(start, target, t)))

    tween(bar, LONG_MS, step, key="scroll", name=name)
    return True


class _Glow(QWidget):
    """A soft accent tint over a row, fading away; mouse events pass through."""

    def __init__(self, parent: QWidget, area: QRect) -> None:
        super().__init__(parent)
        self.setObjectName("motionGlow")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(area)
        self.strength = 0.0

    def paintEvent(self, event: QPaintEvent) -> None:
        colour = QColor(current_tokens().accent)
        colour.setAlpha(round(GLOW_ALPHA * self.strength))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(QRectF(self.rect()), design_scale.SMALL, design_scale.SMALL)
        painter.end()


def glow(widget: QWidget, area: QRect | None = None) -> _Glow | None:
    """A brief glow over ``widget`` (or ``area`` of it): where a jump landed. Full and
    Reduced; the focus is not touched."""
    if not fades() or not widget.isVisible():
        return None
    for old in widget.findChildren(_Glow, options=Qt.FindChildOption.FindDirectChildrenOnly):
        old.hide()
        old.deleteLater()
    shine = _Glow(widget, area if area is not None else widget.rect())
    shine.show()
    shine.raise_()

    def step(t: float) -> None:
        if isValid(shine):
            shine.strength = t / 0.12 if t < 0.12 else max(0.0, (1.0 - t) / 0.88)
            shine.update()

    def done() -> None:
        if isValid(shine):
            shine.hide()
            shine.deleteLater()

    tween(shine, GLOW_MS, step, done, easing=QEasingCurve.Type.Linear, name="glow")
    return shine


def _opacity(widget: QWidget) -> QGraphicsOpacityEffect | None:
    """A fade's effect on ``widget``: its own, or a new one if it has no effect."""
    effect = widget.graphicsEffect()
    if isinstance(effect, QGraphicsOpacityEffect) and effect.objectName() == "motionFade":
        return effect
    if effect is not None:
        return None  # another effect: no fade
    effect = QGraphicsOpacityEffect(widget)
    effect.setObjectName("motionFade")
    widget.setGraphicsEffect(effect)
    return effect


def _clear_fade(widget: QWidget) -> None:
    effect = widget.graphicsEffect()
    if isinstance(effect, QGraphicsOpacityEffect) and effect.objectName() == "motionFade":
        widget.setGraphicsEffect(None)  # type: ignore[arg-type]


def fade_in(widget: QWidget, duration: int = MEDIUM_MS) -> None:
    """Show ``widget``, fading it in on Full and Reduced."""
    finish(widget, "fade")
    shown_before = widget.isVisible()
    widget.show()
    if shown_before or not fades() or not widget.isVisible():
        return
    effect = _opacity(widget)
    if effect is None:
        return

    def step(t: float) -> None:
        if isValid(effect):
            effect.setOpacity(t)

    tween(widget, duration, step, lambda: _clear_fade(widget), key="fade", name="fade in")


def fade_out(widget: QWidget, duration: int = MEDIUM_MS) -> None:
    """Hide ``widget``, fading it out first on Full and Reduced."""
    finish(widget, "fade")
    if not widget.isVisible() or not fades():
        widget.hide()
        return
    effect = _opacity(widget)
    if effect is None:
        widget.hide()
        return

    def step(t: float) -> None:
        if isValid(effect):
            effect.setOpacity(1.0 - t)

    def done() -> None:
        widget.hide()
        _clear_fade(widget)

    tween(widget, duration, step, done, key="fade", name="fade out")


def _canvas(host: QWidget) -> QPixmap:
    ratio = host.devicePixelRatioF()
    picture = QPixmap(round(host.width() * ratio), round(host.height() * ratio))
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    return picture


def background_picture(host: QWidget) -> QPixmap:
    """What shows behind ``host``'s content: the wallpaper and every panel's own
    background down to ``host``'s, without any of their content. It stays still while
    the content slides, so a wallpaper never moves with the rows."""
    picture = _canvas(host)
    chain: list[QWidget] = []
    widget: QWidget | None = host
    while widget is not None:
        chain.append(widget)
        if widget.isWindow():
            break
        widget = widget.parentWidget()
    painter = QPainter(picture)
    for widget in reversed(chain):  # the window first, ``host`` last
        area = QRect(host.mapTo(widget, QPoint(0, 0)), host.size())
        widget.render(painter, QPoint(0, 0), QRegion(area), QWidget.RenderFlag.DrawWindowBackground)
    painter.end()
    return picture


def content_picture(host: QWidget) -> QPixmap:
    """``host``'s content as shown (its own painting, as a tree draws its items, and its
    children), on a see-through background: what slides. Only the part in view."""
    picture = _canvas(host)
    hidden = [
        w
        for w in host.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
        if w.objectName() in ("motionSlide", "motionSettle") and w.isVisible()
    ]
    for overlay in hidden:
        overlay.hide()
    painter = QPainter(picture)
    view = QRegion(QRect(QPoint(0, 0), host.size()))
    host.render(painter, QPoint(0, 0), view, QWidget.RenderFlag.DrawChildren)
    painter.end()
    for overlay in hidden:
        overlay.show()
    return picture


class _SlideOverlay(QWidget):
    """Over ``host`` while space opens or closes at ``top``: above ``top`` the live page
    shows through (a rotating chevron, a glow); below it, pictures of the content taken
    before and after the change slide over the still ``background``. Mouse events pass
    through."""

    def __init__(
        self,
        host: QWidget,
        background: QPixmap,
        before: QPixmap,
        after: QPixmap,
        top: int,
        delta: int,
    ) -> None:
        super().__init__(host)
        self.setObjectName("motionSlide")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(host.rect())
        self._background, self._before, self._after = background, before, after
        self._top = top
        room = max(host.height() - top, 0)
        self._delta = max(min(delta, room), -room)  # only what is on screen moves
        self.progress = 0.0

    def _draw(
        self, painter: QPainter, picture: QPixmap, y: float, src_top: float, h: float
    ) -> None:
        if h <= 0:
            return
        ratio = picture.devicePixelRatio()
        width = self.width()
        target = QRectF(0, y, width, h)
        source = QRectF(0, src_top * ratio, width * ratio, h * ratio)
        painter.drawPixmap(target, picture, source)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        top, height = self._top, self.height()
        rest = height - top
        self._draw(painter, self._background, top, top, rest)  # still: wallpaper, panels
        if self._delta > 0:  # opening: the new rows are revealed, the rest pushed down
            opened = self.progress * self._delta
            self._draw(painter, self._after, top, top, opened)
            self._draw(painter, self._before, top + opened, top, rest - opened)
        else:  # closing: the rows going away shrink, the rest comes up
            left = (1.0 - self.progress) * -self._delta
            self._draw(painter, self._before, top, top, left)
            self._draw(painter, self._after, top + left, top, rest - left)
        painter.end()


class Slide:
    """Makes a change that opens or closes space in ``host`` slide (Full only). Make it
    before the change, which takes the picture before; after the change call ``play(top,
    delta)`` with where the space opened (``host`` coordinates) and by how much (negative:
    closed). The change itself is done at once: the overlay only shows it."""

    def __init__(self, host: QWidget, *, duration: int = MEDIUM_MS, name: str = "slide"):
        self._host = host
        self._duration = duration
        self._name = name
        finish(host, "slide")
        self._before: QPixmap | None = None
        if slides() and host.isVisible() and host.width() > 0 and host.height() > 0:
            self._before = content_picture(host)

    @property
    def armed(self) -> bool:
        """True if a picture was taken, so the change can slide."""
        return self._before is not None

    def play(self, top: int, delta: int) -> bool:
        """Slide the space at ``top`` open (``delta`` > 0) or closed. False if nothing
        moves on screen."""
        host, before = self._host, self._before
        self._before = None
        if before is None or delta == 0 or not 0 <= top < host.height() or not isValid(host):
            return False
        if not host.isVisible() or before.deviceIndependentSize().toSize() != host.size():
            return False  # resized meanwhile: the pictures would not line up
        after = content_picture(host)
        overlay = _SlideOverlay(host, background_picture(host), before, after, top, delta)
        overlay.show()
        overlay.raise_()

        def step(t: float) -> None:
            if isValid(overlay):
                overlay.progress = t
                overlay.update()

        # The pictures are of the page where it was: if the page scrolls meanwhile (the
        # editor showing a new last row), they would show the new rows a second time, a
        # ghost row that goes when the slide ends. Scrolling ends the slide at once.
        area = host.parentWidget()
        bar = area.verticalScrollBar() if isinstance(area, QAbstractScrollArea) else None

        def scrolled() -> None:
            finish(host, "slide")

        def done() -> None:
            if bar is not None and isValid(bar):
                bar.valueChanged.disconnect(scrolled)
            if isValid(overlay):
                overlay.hide()
                overlay.deleteLater()

        if bar is not None:
            bar.valueChanged.connect(scrolled)
        tween(host, self._duration, step, done, key="slide", name=self._name)
        return True


class _Flyer(QWidget):
    """A picture of a widget gliding over ``host``; mouse events pass through."""

    def __init__(self, host: QWidget, picture: QPixmap) -> None:
        super().__init__(host)
        self.setObjectName("motionSettle")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._picture = picture
        self.resize(picture.deviceIndependentSize().toSize())
        self.opacity = 1.0

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setOpacity(self.opacity)
        painter.drawPixmap(0, 0, self._picture)
        painter.end()


def settle(host: QWidget, widget: QWidget, start: QPoint, end: QPoint) -> bool:
    """``widget`` (a dropped row, already in its place) settles there: a picture of it
    glides from ``start`` to ``end`` (``host`` coordinates) while the widget itself is
    hidden, about 150 ms (Full only). True if it plays."""
    if not slides() or start == end or not widget.isVisible() or widget.graphicsEffect():
        return False
    flyer = _Flyer(host, widget.grab())
    flyer.move(start)
    flyer.show()
    flyer.raise_()
    hidden = QGraphicsOpacityEffect(widget)
    hidden.setObjectName("motionFade")
    hidden.setOpacity(0.0)
    widget.setGraphicsEffect(hidden)

    def step(t: float) -> None:
        if isValid(flyer):
            flyer.move(round(lerp(start.x(), end.x(), t)), round(lerp(start.y(), end.y(), t)))
            flyer.opacity = lerp(0.6, 1.0, t)
            flyer.update()

    def done() -> None:
        if isValid(flyer):
            flyer.hide()
            flyer.deleteLater()
        if isValid(widget):
            _clear_fade(widget)

    tween(host, SHORT_MS, step, done, key="settle", name="drop settle")
    return True


def scroll_viewport(widget: QWidget) -> QWidget | None:
    """The viewport of the scroll area ``widget`` sits in (not its own), if any: where a
    change in its height slides."""
    here = widget.parentWidget()
    while here is not None:
        parent = here.parentWidget()
        if isinstance(parent, QAbstractScrollArea) and parent.viewport() is here:
            return here
        here = parent
    return None


class _Pill(QWidget):
    """The tinted pill behind the chosen button of a ``SlidingPill``."""

    def __init__(self, parent: QWidget, radius: float) -> None:
        super().__init__(parent)
        self.setObjectName("slidingPill")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._radius = radius

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(current_tokens().accent_soft))
        parent = self.parentWidget()
        if parent is not None and not parent.isEnabled():
            painter.setOpacity(0.5)
        painter.drawRoundedRect(QRectF(self.rect()), self._radius, self._radius)
        painter.end()


class SlidingPill(QObject):
    """A tinted pill behind whichever of ``buttons`` (checkable, children of ``host``) is
    checked, which slides to the next one checked (Full only, task 7.8): the segmented
    controls of Settings and the reader's Notes / Split / PDF only switch. The buttons'
    own checked background must be transparent; the pill takes its place."""

    def __init__(self, host: QWidget, buttons: Sequence[QAbstractButton], radius: float) -> None:
        super().__init__(host)
        self._host = host
        self._buttons = list(buttons)
        self.pill = _Pill(host, radius)
        self._sliding = False
        for button in self._buttons:
            button.toggled.connect(self._toggler(button))
            button.installEventFilter(self)
        host.installEventFilter(self)
        self.sync()

    def rect(self) -> QRectF:
        """Where the pill is now (empty if no button is checked)."""
        return QRectF(self.pill.geometry()) if self.pill.isVisibleTo(self._host) else QRectF()

    def _chosen(self) -> QAbstractButton | None:
        return next((b for b in self._buttons if b.isChecked() and not b.isHidden()), None)

    def sync(self) -> None:
        """Put the pill on the checked button now (not while it slides)."""
        if self._sliding:
            return
        chosen = self._chosen()
        if chosen is None:
            self.pill.hide()
            return
        self.pill.setGeometry(chosen.geometry())
        self.pill.show()
        self.pill.lower()

    def _toggler(self, button: QAbstractButton) -> Callable[[bool], None]:
        return lambda checked: self._on_toggled(button, checked)

    def _on_toggled(self, chosen: QAbstractButton, checked: bool) -> None:
        """``chosen`` was checked: the pill slides to it. (Buttons not in an exclusive
        group may all be checked for a moment, so it goes by the one just checked.)"""
        if not checked:
            return  # the pill waits for the one checked next
        shown = self.pill.isVisibleTo(self._host)
        start = QRect(self.pill.geometry())
        finish(self._host, "pill")
        end = QRect(chosen.geometry())
        if not shown or not slides() or not self._host.isVisible() or start == end:
            self.pill.setGeometry(end)
            self.pill.show()
            self.pill.lower()
            return
        self._sliding = True

        def step(t: float) -> None:
            if isValid(self.pill):
                self.pill.setGeometry(
                    round(lerp(start.x(), end.x(), t)),
                    round(lerp(start.y(), end.y(), t)),
                    round(lerp(start.width(), end.width(), t)),
                    round(lerp(start.height(), end.height(), t)),
                )

        def done() -> None:
            self._sliding = False
            if isValid(self.pill) and isValid(chosen):
                self.pill.setGeometry(chosen.geometry())

        tween(self._host, MEDIUM_MS, step, done, key="pill", name="sliding pill")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.LayoutRequest,
        ):
            self.sync()
        return False
