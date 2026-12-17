"""The Home wallpaper's rotation (task 7.5): Default, Cycle or Slideshow.

``HomeRotation`` decides which gallery picture the Home (Notebooks) screen shows:

- Default, or a set of fewer than two pictures that still exist: the one chosen
  picture, with its focus point (``current`` is None).
- Cycle: the next picture of the set each time Home opens (``opened()``).
- Slideshow: the next picture every ``HOME_SPEED`` seconds while Home is on screen. The
  ``SlideClock`` runs behind a ``PlaybackGate``, so it pauses (keeping the time left)
  while Home is hidden, the window is minimised or the app is in the background. Play
  animations does not stop it: it changes pictures instantly.

Both draw from a shuffle bag (``core.shuffle_bag``) kept in ``HOME_BAG``, so every picture
comes once before any repeats, across restarts too. A rotating picture shows its centre.
"""

from __future__ import annotations

import random
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QWidget

from notes_helper.core import shuffle_bag
from notes_helper.core.model import CENTRE
from notes_helper.ui.animation import PlaybackGate
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings, Place, Rotation, Wallpaper


class SlideClock(QObject):
    """Fires ``tick`` every ``interval_ms`` while running. Pausing keeps the time left,
    so going back to Home does not start the wait again."""

    tick = Signal()

    def __init__(self, interval_ms: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._interval = interval_ms
        self._left: int | None = None  # time left when paused mid-wait
        self._running = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    @property
    def animated(self) -> bool:
        return True

    @property
    def interval_ms(self) -> int:
        return self._interval

    def is_running(self) -> bool:
        return self._running

    def set_interval(self, interval_ms: int) -> None:
        """A new speed starts the wait again."""
        if interval_ms == self._interval:
            return
        self._interval = interval_ms
        self._left = None
        if self._running:
            self._timer.start(self._interval)

    def restart(self) -> None:
        """Wait the whole interval again (a new picture just showed)."""
        self._left = None
        if self._running:
            self._timer.start(self._interval)

    def set_running(self, running: bool) -> None:
        if running == self._running:
            return
        self._running = running
        if running:
            self._timer.start(self._left if self._left is not None else self._interval)
            self._left = None
        else:
            self._left = max(self._timer.remainingTime(), 0) if self._timer.isActive() else None
            self._timer.stop()

    def show_first_frame(self) -> None:
        self.set_running(False)

    @Slot()
    def _on_timeout(self) -> None:
        if self._running:
            self._timer.start(self._interval)
        self.tick.emit()


class HomeRotation(QObject):
    """Which picture the Home wallpaper shows. ``changed`` fires when it is another one."""

    changed = Signal()

    def __init__(
        self,
        prefs: AppSettings,
        gallery_folder: Path,
        screen: QWidget,
        rng: random.Random | None = None,
    ) -> None:
        super().__init__(screen)
        self._prefs = prefs
        self._folder = gallery_folder
        self._screen = screen
        self._rng = rng or random.Random()
        self._current: str | None = None
        self.clock = SlideClock(prefs.get(store.HOME_SPEED) * 1000, self)
        self.clock.tick.connect(self.next_picture)
        self.gate = PlaybackGate(screen, self.clock, self._slideshow_on, follows_switch=False)
        prefs.changed.connect(self._on_setting)
        self.sync()

    @property
    def current(self) -> str | None:
        """The rotating picture shown now; None when the one chosen picture shows."""
        return self._current

    def mode(self) -> Rotation:
        """The mode in effect: Default when the set has fewer than two pictures."""
        mode = self._prefs.get(store.HOME_ROTATION)
        return Rotation.DEFAULT if len(self.pictures()) < 2 else mode

    def pictures(self) -> tuple[str, ...]:
        """The set's pictures still in the gallery."""
        return tuple(n for n in self._prefs.home_set() if (self._folder / n).is_file())

    def wallpaper(self) -> tuple[str | None, Wallpaper]:
        """The Home wallpaper to show: the gallery file (None for none) and its look."""
        chosen = self._prefs.wallpaper(Place.HOME)
        if self._current is None:
            return chosen.file, chosen
        return self._current, Wallpaper(self._current, CENTRE, chosen.opacity, chosen.dim)

    def opened(self) -> None:
        """Home opened: Cycle shows its next picture; Slideshow its first, if it has none."""
        mode = self.mode()
        if mode is Rotation.CYCLE or (
            mode is Rotation.SLIDESHOW and self._current not in self.pictures()
        ):
            self.next_picture()

    @Slot()
    def next_picture(self) -> None:
        pictures = self.pictures()
        if self.mode() is Rotation.DEFAULT:
            self._show(None)
            return
        state = shuffle_bag.loads(self._prefs.get(store.HOME_BAG))
        picked, state = shuffle_bag.draw(pictures, state, self._rng)
        self._prefs.set(store.HOME_BAG, shuffle_bag.dumps(state))
        self.clock.restart()
        self._show(picked)

    def sync(self) -> None:
        """Follow the settings: Default shows the chosen picture again, and a picture that
        left the set (or the gallery) is replaced. With Cycle and Home hidden, the next
        picture waits for Home to open, so none is drawn that nobody saw."""
        self.clock.set_interval(self._prefs.get(store.HOME_SPEED) * 1000)
        mode = self.mode()
        if mode is Rotation.DEFAULT:
            self._show(None)
        elif self._current not in self.pictures():
            if mode is Rotation.SLIDESHOW or self._screen.isVisible():
                self.next_picture()
            else:
                self._show(None)
        self.gate.refresh()

    def _slideshow_on(self) -> bool:
        return self.mode() is Rotation.SLIDESHOW

    def _show(self, picture: str | None) -> None:
        if picture != self._current:
            self._current = picture
            self.changed.emit()

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in (store.HOME_ROTATION.key, store.HOME_SET.key, store.HOME_SPEED.key):
            self.sync()
