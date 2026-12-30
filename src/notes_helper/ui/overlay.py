"""Pop-ups drawn inside the main window, over a blurred and dimmed copy of it.

``show_popup(anchor, popup)`` covers ``anchor``'s window with a ``PopupOverlay`` and puts
``popup`` in its centre. The overlay is a child widget, not a separate OS window, so it
moves and resizes with the app and looks the same on macOS and Windows.

When it opens, the overlay takes one snapshot of the window, blurs it (``BLUR_RADIUS``) and
paints the theme's ``scrim`` on top. Nothing behind can change while the pop-up is open, so
the snapshot stays right; a resize takes a new one. A click on the dimmed area, or Escape,
does the same as Cancel (a pop-up can keep what is unsaved from a stray click:
``clicked_outside``). Focus stays inside the pop-up. The overlay fades in and out over
``FADE_MS``.

A pop-up is deleted with its overlay, unless it is opened with ``keep=True``: then it is hidden
in the window again, with all it holds, and can be opened again (the import form, task 9.29).

Pop-ups can open on top of one another (a confirmation from inside a dialog): each new
overlay blurs everything below it, the earlier overlay included.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QGraphicsBlurEffect,
    QGraphicsOpacityEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from notes_helper.ui.theme import current_tokens

FADE_MS: Final = 150
BLUR_RADIUS: Final = 8.0  # logical pixels


NOT_SAVED_TITLE: Final = "Could not be saved"
NOT_SAVED_TEXT: Final = "Nothing was changed ({error}). Try again."


def blur(source: QPixmap, radius: float, background: QColor) -> QPixmap:
    """``source`` blurred by ``radius`` logical pixels. Edges blend into ``background``
    instead of fading to transparent."""
    ratio = source.devicePixelRatio()
    plain = QPixmap(source)  # shares the pixels; drawn 1:1 in device pixels
    plain.setDevicePixelRatio(1.0)
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(plain)
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius * ratio)
    effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    area = QRectF(0, 0, plain.width(), plain.height())
    image = QImage(plain.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(background)
    painter = QPainter(image)
    scene.render(painter, area, area)
    painter.end()
    result = QPixmap.fromImage(image)
    result.setDevicePixelRatio(ratio)
    return result


class Popup(QFrame):
    """Base class for anything shown with ``show_popup()``.

    Call ``accept()`` or ``reject()`` to finish; each emits its signal once, at once (the
    fade-out is only visual). Escape rejects; Enter clicks the focused button, or calls
    ``enter_pressed()`` when no button has focus.
    """

    accepted = Signal()
    rejected = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "popup")
        self.setAutoFillBackground(True)
        self._finished = False

    @property
    def finished(self) -> bool:
        return self._finished

    def reopen(self) -> None:
        """Ready to be shown again, after ``accept()`` or ``reject()``."""
        self._finished = False
        self.setEnabled(True)

    @property
    def is_open(self) -> bool:
        """Shown over the window now, and not closing."""
        return isinstance(self.parentWidget(), PopupOverlay) and not self._finished

    @Slot()
    def accept(self) -> None:
        if not self._finished:
            self._finished = True
            self.accepted.emit()

    @Slot()
    def reject(self) -> None:
        if not self._finished:
            self._finished = True
            self.rejected.emit()

    def clicked_outside(self) -> None:
        """A click on the dimmed area: the same as Cancel, unless a pop-up overrides it."""
        self.reject()

    def preferred_size(self, window: QSize) -> QSize:
        """The pop-up's size inside a window of size ``window``."""
        hint = self.sizeHint().expandedTo(self.minimumSizeHint())
        return hint.boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        """The widget to focus when the pop-up opens."""
        return self

    def enter_pressed(self) -> None:
        """Enter with no button focused. Does nothing unless a pop-up overrides it."""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.reject()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = QApplication.focusWidget()
            if isinstance(focused, QAbstractButton) and self.isAncestorOf(focused):
                focused.click()
            else:
                self.enter_pressed()
            return
        super().keyPressEvent(event)


class PopupOverlay(QWidget):
    """A full-window cover holding one ``Popup``. Made by ``show_popup()``; closes itself
    (fading out, then deleting itself) once the pop-up is accepted or rejected. ``keep``: the
    pop-up is not deleted with it."""

    closed = Signal()  # after the fade-out, just before the overlay is deleted

    def __init__(self, host: QWidget, popup: Popup, *, keep: bool = False) -> None:
        super().__init__(host)
        self.setObjectName("popupOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._host = host
        self._popup = popup
        self._keep = keep
        self._backdrop: QPixmap | None = None
        self._closing = False
        self._animation: QPropertyAnimation | None = None
        self._previous_focus = QApplication.focusWidget()
        self._next_focus: QWidget | None = None  # where accepting the pop-up put the focus
        self._regrab_timer = QTimer(self)
        self._regrab_timer.setSingleShot(True)
        self._regrab_timer.timeout.connect(self._on_host_resized)
        popup.setParent(self)
        if keep:
            popup.reopen()
            popup.show()  # it was hidden as it closed the last time
        popup.accepted.connect(self._fade_out)
        popup.rejected.connect(self._fade_out)
        host.installEventFilter(self)
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        app.focusChanged.connect(self._keep_focus_inside)

    @property
    def popup(self) -> Popup:
        return self._popup

    @property
    def backdrop(self) -> QPixmap | None:
        """The blurred snapshot of the window, before the scrim is painted on it."""
        return self._backdrop

    def open(self) -> None:
        self.setGeometry(self._host.rect())
        self._backdrop = self._snapshot()
        self._place_popup()
        self.raise_()
        self.show()
        if self._keep:
            # The style sheet is applied as it is first shown, and changes its size.
            self._place_popup()
        self._fade(0.0, 1.0)
        self._popup.initial_focus().setFocus(Qt.FocusReason.PopupFocusReason)

    # Snapshot

    def _snapshot(self) -> QPixmap:
        """The window as it looks under this overlay (earlier overlays included), blurred."""
        host = self._host
        ratio = host.devicePixelRatioF()
        pixmap = QPixmap(host.size() * ratio)
        pixmap.setDevicePixelRatio(ratio)
        tokens = current_tokens()
        pixmap.fill(QColor(tokens.window_bg))
        painter = QPainter(pixmap)
        for child in host.children():
            if child is self:
                break  # widgets after this one are drawn on top of it
            if isinstance(child, QWidget) and child.isVisible() and not child.isWindow():
                child.render(painter, child.pos())
        painter.end()
        return blur(pixmap, BLUR_RADIUS, QColor(tokens.window_bg))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        tokens = current_tokens()
        if self._backdrop is not None:
            painter.drawPixmap(QPoint(0, 0), self._backdrop)
        else:
            painter.fillRect(self.rect(), QColor(tokens.window_bg))
        scrim = QColor(tokens.scrim)
        scrim.setAlphaF(tokens.scrim_opacity)
        painter.fillRect(self.rect(), scrim)

    # Layout

    def _place_popup(self) -> None:
        size = self._popup.preferred_size(self.size())
        rect = QRect(QPoint(0, 0), size)
        rect.moveCenter(self.rect().center())
        self._popup.setGeometry(rect)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._host and event.type() == QEvent.Type.Resize and not self._closing:
            self.setGeometry(self._host.rect())
            self._place_popup()
            # Take the new snapshot once the window's layouts have caught up.
            self._regrab_timer.start(0)
        return False

    @Slot()
    def _on_host_resized(self) -> None:
        if self._closing:
            return
        self._backdrop = self._snapshot()
        self.update()

    # Input: the dimmed area cancels, and nothing reaches the window behind.

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if not self._popup.geometry().contains(event.position().toPoint()):
            self._popup.clicked_outside()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.accept()

    @Slot(QWidget, QWidget)
    def _keep_focus_inside(self, old: QWidget | None, new: QWidget | None) -> None:
        if self._closing or new is None or not self._is_top():
            return
        if new.window() is self._host.window() and not self.isAncestorOf(new):
            if self._popup.finished:
                self._next_focus = new
            self._popup.initial_focus().setFocus(Qt.FocusReason.PopupFocusReason)

    def _is_top(self) -> bool:
        overlays = [
            child
            for child in self._host.children()
            if isinstance(child, PopupOverlay) and not child._closing
        ]
        return bool(overlays) and overlays[-1] is self

    # Fading

    def _fade(self, start: float, end: float) -> None:
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(start)
        self.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(FADE_MS)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(self._faded_out if end == 0.0 else self._faded_in)
        self._animation = animation
        animation.start()

    @Slot()
    def _faded_in(self) -> None:
        # Draw directly once fully shown: sharper and faster. Qt takes None to remove the
        # effect, but the stubs do not say so.
        self.setGraphicsEffect(None)  # type: ignore[arg-type]

    @Slot()
    def _fade_out(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._host.removeEventFilter(self)
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        app.focusChanged.disconnect(self._keep_focus_inside)
        self._popup.setEnabled(False)  # no second click while it fades
        if self._animation is not None:
            self._animation.stop()
        self._restore_focus()
        self._fade(1.0, 0.0)

    @Slot()
    def _faded_out(self) -> None:
        self.hide()
        if self._keep and self._popup.parentWidget() is self:  # not open again already
            self._popup.hide()
            self._popup.setParent(self._host)
        self.closed.emit()
        self.deleteLater()

    def _restore_focus(self) -> None:
        overlays = [
            child
            for child in self._host.children()
            if isinstance(child, PopupOverlay) and not child._closing
        ]
        for overlay in overlays:  # opened from this pop-up as it closed (``show_not_saved``)
            before = overlay._previous_focus
            if before is not None and isValid(before) and self.isAncestorOf(before):
                overlay._previous_focus = self._previous_focus
        previous = self._previous_focus
        if overlays:
            overlays[-1].popup.initial_focus().setFocus(Qt.FocusReason.PopupFocusReason)
        elif previous is not None and isValid(previous) and previous.isVisible():
            previous.setFocus(Qt.FocusReason.PopupFocusReason)
        else:  # what opened it is gone: a card deleted, a screen left (task 9.17)
            after = self._next_focus
            if after is None or not isValid(after) or not after.isVisible():
                after = self._host
            after.setFocus(Qt.FocusReason.PopupFocusReason)


def top_popup(anchor: QWidget) -> Popup | None:
    """The pop-up open over ``anchor``'s window, the top one if there are several."""
    overlays = [
        child
        for child in anchor.window().children()
        if isinstance(child, PopupOverlay) and not child._closing
    ]
    return overlays[-1].popup if overlays else None


def popup_open(anchor: QWidget) -> bool:
    """True while a pop-up is open over ``anchor``'s window (window-wide shortcuts wait)."""
    return top_popup(anchor) is not None


def show_popup(anchor: QWidget, popup: Popup, *, keep: bool = False) -> PopupOverlay:
    """Open ``popup`` over ``anchor``'s window. Returns the overlay showing it. ``keep``: it
    can be opened again after it closes."""
    overlay = PopupOverlay(anchor.window(), popup, keep=keep)
    overlay.open()
    return overlay


# Ready-made pop-ups


def _title(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "popupTitle")
    return label


class ConfirmPopup(Popup):
    """A question with a confirm button and Cancel. Cancel has focus, so a stray Enter
    does not delete anything.

    ``other_label`` adds a second way to go on, between the two (task 7.10: "Save and
    copy", "Cancel and copy", "Keep editing"): it accepts too, with ``chose_other`` set."""

    def __init__(
        self,
        title: str,
        message: str,
        confirm_label: str,
        *,
        danger: bool = True,
        cancel_label: str = "Cancel",
        other_label: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("confirmPopup")
        self.chose_other = False
        self.message_label = QLabel(message)
        self.message_label.setWordWrap(True)
        self.message_label.setProperty("role", "muted")
        self.confirm_button = QPushButton(confirm_label)
        self.confirm_button.setProperty("role", "dangerFilled" if danger else "primary")
        self.confirm_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton(cancel_label)
        self.cancel_button.clicked.connect(self.reject)
        self.other_button: QPushButton | None = None
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        if other_label is not None:
            self.other_button = QPushButton(other_label)
            self.other_button.clicked.connect(self._choose_other)
            buttons.addWidget(self.other_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addWidget(_title(title))
        layout.addWidget(self.message_label)
        layout.addSpacing(6)
        layout.addLayout(buttons)

    @Slot()
    def _choose_other(self) -> None:
        if not self.finished:
            self.chose_other = True
            self.accept()

    def preferred_size(self, window: QSize) -> QSize:
        width = 420 if self.other_button is None else 480
        height = self.heightForWidth(width) if self.hasHeightForWidth() else -1
        return QSize(width, max(height, self.sizeHint().height()))

    def initial_focus(self) -> QWidget:
        return self.cancel_button


class MessagePopup(ConfirmPopup):
    """A message with one OK button."""

    def __init__(self, title: str, message: str, parent: QWidget | None = None) -> None:
        super().__init__(title, message, "OK", danger=False, parent=parent)
        self.setObjectName("messagePopup")
        self.cancel_button.hide()

    def initial_focus(self) -> QWidget:
        return self.confirm_button


def show_not_saved(anchor: QWidget, error: Exception) -> PopupOverlay:
    """The one message for a small change that could not be stored: a tag, a saved graph, a
    notebook's name (task 9.1). Also over an open pop-up; the focus then goes back there."""
    message = MessagePopup(NOT_SAVED_TITLE, NOT_SAVED_TEXT.format(error=error))
    return show_popup(anchor, message)


class NamePopup(Popup):
    """A Name field with a confirm button and Cancel. The text starts selected, so typing
    replaces it. Enter confirms."""

    def __init__(
        self,
        title: str,
        name: str,
        confirm_label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("namePopup")
        label = QLabel("Name")
        label.setProperty("role", "muted")
        self.name_edit = QLineEdit(name)
        self.name_edit.setProperty("role", "field")
        self.name_edit.setMaxLength(200)
        self.name_edit.returnPressed.connect(self.accept)
        label.setBuddy(self.name_edit)
        self.confirm_button = QPushButton(confirm_label)
        self.confirm_button.setProperty("role", "primary")
        self.confirm_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(_title(title))
        layout.addSpacing(4)
        layout.addWidget(label)
        layout.addWidget(self.name_edit)
        layout.addSpacing(8)
        layout.addLayout(buttons)

    @property
    def name(self) -> str:
        """The name as typed, without surrounding spaces."""
        return self.name_edit.text().strip()

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(400, self.sizeHint().height())

    def initial_focus(self) -> QWidget:
        self.name_edit.selectAll()
        return self.name_edit
