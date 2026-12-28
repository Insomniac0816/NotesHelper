"""The notemate on the notebook screen (task 8.20).

A frameless, transparent child widget of the notebook screen (the reader: its note
sidebar, the note, edit mode and Split), not a window of its own: it cannot leave the app
and never shows in the taskbar. It shows only while that screen does, so not on the
Notebooks screen or in Settings, and it stays put when the student switches note or view.

- Drag it to move it; drag its corner handle (shown on hover), or turn the wheel over it,
  to resize it. Its place and size are kept when the mouse is let go
  (``core.notemate``).
- It never takes the keyboard focus: a click or a drag on it leaves the focus where it was.
- Click-through: it ignores the mouse, so clicks reach the notes under it.
- It plays only while on screen and the app is in front, and shows its first frame when
  Play animated pictures or Interface motion is off.
- Which picture plays (the main idle, now and then a variant: task 8.21; a reaction:
  task 8.22) is its ``NotemateSource``'s to say; every picture is drawn inside the same box.
- Reactions (task 8.22): an ``InputWatcher`` on the app only looks at the input, after
  which the editor still gets every event untouched; a key typed into the note in edit
  mode reaches the source once the event loop comes round again, so a key is never
  delayed. Save and a finished study round come as signals (``main_window``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, Slot
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QWidget

from notes_helper.core import notemate as place
from notes_helper.core.notemate_idle import Chance
from notes_helper.core.settings_defs import Motion
from notes_helper.ui import motion
from notes_helper.ui.animation import PlaybackGate
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.notemate.player import FramePlayer
from notes_helper.ui.notemate.source import NotemateSource
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import current_tokens

HANDLE: Final = 14  # the corner handle's size, in pixels
# Input that wakes the notemate (task 8.22).
INPUT_EVENTS: Final = frozenset(
    {
        QEvent.Type.KeyPress,
        QEvent.Type.InputMethod,
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.HoverMove,
        QEvent.Type.Wheel,
        QEvent.Type.TouchBegin,
        QEvent.Type.TabletPress,
    }
)
# Keys that type into the note though they have no printable text.
TYPING_KEYS: Final = frozenset(
    {
        Qt.Key.Key_Backspace,
        Qt.Key.Key_Delete,
        Qt.Key.Key_Return,
        Qt.Key.Key_Enter,
        Qt.Key.Key_Tab,
    }
)
BROKEN_TEXT: Final = "The notemate's picture can't be read any more. Choose it again."


def may_play() -> bool:
    """Interface motion Off shows the first frame only (Play animated pictures is the
    ``PlaybackGate``'s own switch)."""
    return motion.level() is not Motion.OFF


def is_typing(event: QEvent) -> bool:
    """A key that types (text, or Backspace, Delete, Enter, Tab), or text from an input
    method such as Pinyin: committed, or still being composed."""
    if isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress:
        text = event.text()
        return (bool(text) and text.isprintable()) or Qt.Key(event.key()) in TYPING_KEYS
    if isinstance(event, QInputMethodEvent):
        return bool(event.commitString() or event.preeditString())
    return False


class InputWatcher(QObject):
    """Watches the app's input for the notemate's reactions (task 8.22), and never
    handles, changes or holds up an event: ``eventFilter`` only notes it and returns
    False. Typing into ``screen`` while ``editing`` reaches ``source.typed`` once the
    event loop comes round again, after the editor has handled the key."""

    def __init__(
        self, screen: QWidget, source: NotemateSource, editing: Callable[[], bool]
    ) -> None:
        super().__init__(source)  # it goes with the notemate
        self._screen = screen
        self._source = source
        self._editing = editing
        self._pending = False
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind not in INPUT_EVENTS:
            return False
        self._source.input()
        if (
            kind in (QEvent.Type.KeyPress, QEvent.Type.InputMethod)
            and not self._pending
            and isinstance(watched, QWidget)
            and self._screen.isAncestorOf(watched)
            and is_typing(event)
            and self._editing()
        ):
            self._pending = True
            QTimer.singleShot(0, self._typed)
        return False

    @Slot()
    def _typed(self) -> None:
        self._pending = False
        self._source.typed()


@dataclass
class _Drag:
    resize: bool
    offset: QPoint  # move: where the pointer holds it, from its top-left
    anchor: QPoint  # resize: the corner that stays put, in the screen's coordinates
    sides: tuple[bool, bool]  # resize: (right, bottom) anchored
    longer: int  # resize: the size it has now


class Notemate(QWidget):
    """The notemate of ``screen``, kept in ``prefs`` with its pictures in ``files``.
    ``editing`` says whether the screen is in edit mode, where typing is a reaction
    (task 8.22). ``clock`` and ``chance`` go to its source (tests)."""

    def __init__(
        self,
        screen: QWidget,
        prefs: AppSettings,
        files: NotemateFiles,
        *,
        clock: Callable[[], float] | None = None,
        chance: Chance | None = None,
        editing: Callable[[], bool] = lambda: False,
    ) -> None:
        super().__init__(screen)
        self.setObjectName("notemate")
        self.setAccessibleName("Notemate")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._screen = screen
        self._prefs = prefs
        self._files = files
        self._problem = ""
        self._hover = False
        self._drag: _Drag | None = None
        self._committing = False
        self.hide()
        files.prune(prefs.notemate_files_in_use())  # one left by a Reset, say
        if clock is None:
            self._source = NotemateSource(prefs, files, self, chance=chance)
        else:
            self._source = NotemateSource(prefs, files, self, clock=clock, chance=chance)
        self._source.changed.connect(self.update)
        self._gate = PlaybackGate(self, self._source, may_play)
        self._watcher = InputWatcher(screen, self._source, editing)
        screen.installEventFilter(self)
        prefs.changed.connect(self._on_setting)
        self._check()
        self.apply()

    # State, for Settings and tests

    @property
    def source(self) -> NotemateSource:
        return self._source

    @property
    def player(self) -> FramePlayer | None:
        """The player of the picture showing now."""
        return self._source.player

    @property
    def _player(self) -> FramePlayer | None:
        """The main idle picture's player: its shape is the box's."""
        return self._source.main

    @property
    def gate(self) -> PlaybackGate:
        return self._gate

    @property
    def problem(self) -> str:
        """Why the chosen picture does not show ("" when it does, or none is chosen)."""
        return self._problem

    @property
    def dragging(self) -> bool:
        return self._drag is not None

    def toggle_shown(self) -> bool:
        """Show or hide it (the shortcut). False when there is no notemate to show."""
        if self._player is None:
            return False
        self._prefs.set(store.NOTEMATE_SHOWN, not self._prefs.get(store.NOTEMATE_SHOWN))
        return True

    # Following the settings

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in store.NOTEMATE_PICTURE_KEYS or key == store.NOTEMATE_REACTIONS.key:
            self._source.reload()  # first: the old pictures' files are let go
            self._check()
            self._files.prune(self._prefs.notemate_files_in_use())
        if key == store.NOTEMATE_LIVELINESS.key:
            self._source.follow_liveliness()
        if key.startswith(store.NOTEMATE_PREFIX) and not self._committing:
            self.apply()
        elif key == store.INTERFACE_MOTION.key:
            self._refresh_playback()

    def _check(self) -> None:
        main = self._prefs.get(store.NOTEMATE_FILE)
        self._problem = BROKEN_TEXT if main and self._source.main is None else ""

    def apply(self) -> None:
        """Show it as the settings say, or hide it."""
        player = self._player
        if player is None or not self._prefs.get(store.NOTEMATE_SHOWN):
            self._drag = None
            self.hide()
            return
        area = self._area()
        size = self._shown_size(self._prefs.get(store.NOTEMATE_SIZE))
        x, y = place.position(area, size, self._prefs.notemate_place())
        self.setGeometry(x, y, *size)
        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            self._prefs.get(store.NOTEMATE_CLICK_THROUGH),
        )
        self._source.set_box(QSize(*size), self.devicePixelRatioF(), self._fraction())
        if self.isHidden():
            self.show()  # on screen once its screen is (not on the Notebooks screen)
        self.raise_()
        self.update()
        self._refresh_playback()

    def _refresh_playback(self) -> None:
        if self._player is None:
            return
        if not may_play():
            self._source.show_first_frame()
        self._gate.refresh()

    def _area(self) -> place.Size:
        return (self._screen.width(), self._screen.height())

    def _shown_size(self, longer: int) -> place.Size:
        assert self._player is not None
        picture = self._player.picture_size
        return place.shown_size((picture.width(), picture.height()), longer, self._area())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._screen:
            if event.type() == QEvent.Type.Resize and self._drag is None:
                self.apply()  # the same fraction: still on screen, in the same corner
            elif event.type() == QEvent.Type.Show and self.isVisible():
                self.raise_()
        return False

    # Mouse: move and resize, never the focus

    def _fraction(self) -> place.Fraction:
        return place.fraction_at(self._area(), (self.width(), self.height()), self._point())

    def _point(self) -> place.Point:
        return (self.x(), self.y())

    def handle_rect(self) -> QRect:
        """The corner handle, facing the middle of the screen."""
        right, bottom = place.anchored_sides(self._fraction())
        x = 0 if right else self.width() - HANDLE
        y = 0 if bottom else self.height() - HANDLE
        return QRect(x, y, HANDLE, HANDLE)

    def _handle_cursor(self) -> Qt.CursorShape:
        right, bottom = place.anchored_sides(self._fraction())
        same = right == bottom  # the handle at the top left or the bottom right
        return Qt.CursorShape.SizeFDiagCursor if same else Qt.CursorShape.SizeBDiagCursor

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()  # never passed on: the row under it is not clicked
        if event.button() != Qt.MouseButton.LeftButton or self._player is None:
            return
        at = event.position().toPoint()
        if self.handle_rect().contains(at):
            sides = place.anchored_sides(self._fraction())
            anchor = QPoint(
                self.x() + (self.width() if sides[0] else 0),
                self.y() + (self.height() if sides[1] else 0),
            )
            longer = max(self.width(), self.height())
            self._drag = _Drag(True, QPoint(), anchor, sides, longer)
        else:
            self._drag = _Drag(False, at, QPoint(), (False, False), 0)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()
        drag = self._drag
        at = event.position().toPoint()
        if drag is None:
            handle = self.handle_rect().contains(at)
            self.setCursor(self._handle_cursor() if handle else Qt.CursorShape.OpenHandCursor)
            return
        pointer = self.mapToParent(at)
        area = self._area()
        if not drag.resize:
            top_left = pointer - drag.offset
            size = (self.width(), self.height())
            self.move(*place.clamp_point(area, size, (top_left.x(), top_left.y())))
            return
        assert self._player is not None
        picture = self._player.picture_size
        drag.longer = place.handle_size(
            (picture.width(), picture.height()),
            (drag.anchor.x(), drag.anchor.y()),
            (pointer.x(), pointer.y()),
        )
        width, height = self._shown_size(drag.longer)
        x = drag.anchor.x() - width if drag.sides[0] else drag.anchor.x()
        y = drag.anchor.y() - height if drag.sides[1] else drag.anchor.y()
        x, y = place.clamp_point(area, (width, height), (x, y))
        self.setGeometry(x, y, width, height)
        self._source.set_box(QSize(width, height), self.devicePixelRatioF(), self._fraction())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        drag = self._drag
        if drag is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._commit(drag.longer if drag.resize else None)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.accept()  # not the row under it

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.accept()  # resizes it; the note under it does not scroll
        steps = event.angleDelta().y() / 120
        if not steps or self._player is None or self._drag is not None:
            return
        longer = place.wheel_size(self._prefs.get(store.NOTEMATE_SIZE), steps)
        old = (self.width(), self.height())
        new = self._shown_size(longer)
        point = place.resized_point(self._point(), old, new, self._fraction())
        self.setGeometry(*place.clamp_point(self._area(), new, point), *new)
        self._commit(longer)

    def _commit(self, longer: int | None) -> None:
        """Keep where it is now (and its size), then show it from the settings."""
        self._committing = True
        try:
            if longer is not None:
                self._prefs.set(store.NOTEMATE_SIZE, place.clamp_size(longer))
            self._prefs.set_notemate_place(self._fraction())
        finally:
            self._committing = False
        self.apply()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._player is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(self._prefs.get(store.NOTEMATE_OPACITY) / 100)
        frame = self._source.pixmap()
        if not frame.isNull():
            painter.drawPixmap(self._source.picture_rect(), frame)
        if (self._hover or self._drag is not None) and not self._prefs.get(
            store.NOTEMATE_CLICK_THROUGH
        ):
            painter.setOpacity(1.0)
            accent = QColor(current_tokens().accent)
            pen = QPen(accent, 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
            handle = self.handle_rect().adjusted(2, 2, -2, -2)
            pen = QPen(accent, 2.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            right, bottom = place.anchored_sides(self._fraction())
            corner_x = handle.left() if right else handle.right()
            corner_y = handle.top() if bottom else handle.bottom()
            far_x = handle.right() if right else handle.left()
            far_y = handle.bottom() if bottom else handle.top()
            painter.drawLine(corner_x, corner_y, far_x, corner_y)
            painter.drawLine(corner_x, corner_y, corner_x, far_y)
        painter.end()
