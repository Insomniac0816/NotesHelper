"""The original PDF beside the note (Split) or across the reader (PDF only), task 5.8
(``docs/design/Reader — Split.svg`` and ``Reader — PDF only.svg``).

One page at a time, or Continuous: every page in one vertical strip, 12 px apart, each
with a thin border and shadow, scrolled through (the toolbar's toggle, kept for the app in
the view settings). The page on ``surface_sunken``, scrollable when zoomed. The toolbar holds
Previous / Next, the page box ("Page 14 of 52": type a number and press Enter), Fit Width
(the default) and Fit Page, zoom out / in (50% to 400%), Go to selected (the selected
node's page) and a menu: the divider presets (Split only) and Open in PDF viewer. The
toolbar wraps onto a second line when the pane is narrow.

Keys, while the pane has the focus, from the shortcut table (``ui.shortcuts``): Left /
Right and Page Up / Page Down page, Home / End go to the first / last page, Ctrl/Cmd+=
and Ctrl/Cmd+- zoom, Ctrl/Cmd+0 is Fit Width, and Ctrl/Cmd+wheel zooms. The pane keeps
every key pressed in it: none reaches the note.

The mouse (task 6.14): Shift+wheel scrolls sideways. A quick middle-click starts or stops
autoscroll (``pdf_mouse``); a middle-button drag pans the page 1:1, unless the Drag to pan
setting is off. Both only move the scroll bars, so a single page stops at its edge, and the
focus stays on the page.

Pages are drawn by ``PdfPages`` on its worker thread at the zoom times the screen's pixel
ratio, so they stay sharp; until the sharp drawing arrives the last one is shown scaled.

Crop (task 8.2, ``pdf_crop``): the toolbar's Crop button or Ctrl/Cmd+Shift+R starts crop
mode, where a box drawn on a page (mouse or keys) offers Insert as cropped image and Extract
text in box, or Text from picture (task 8.4: OCR, on a worker thread) when the box has no
visible text. The pick goes out as ``crop_chosen``; the
reader inserts it. Esc, the button again, another note or the pane hiding leaves crop mode.

Link (task 8.6, Split only; ``linked_scroll``): the note and the pane follow each other. The
reader keeps its state; ``page_turned`` tells it that another page is being read.

In Continuous, every page's size is known when the PDF opens, so the strip is laid out at
once, but only the pages in view and one either side are drawn. The page box follows the
page at the middle of the view. Paging, the page box, a page tag, a chapter in PDF only and
Go to selected scroll smoothly to the page (at once unless Interface motion is Full, task
7.8). Zooming and fitting keep the place being read where it was.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import replace
from typing import Final

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPointF,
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
    QAction,
    QColor,
    QCursor,
    QFocusEvent,
    QHideEvent,
    QImage,
    QIntValidator,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from notes_helper.importer.crop import crop_lines
from notes_helper.importer.pipeline import ImportCancelledError
from notes_helper.importer.scan import crop_text
from notes_helper.ui import motion, shortcuts
from notes_helper.ui.flow_layout import FlowLayout
from notes_helper.ui.icon_motion import animate_icons
from notes_helper.ui.library.import_worker import Errors, WorkerRunner
from notes_helper.ui.reader.pdf_crop import (
    CROP_TIP,
    END_TIP,
    IMAGE_ACTION_TEXT,
    NOTHING_READ_TEXT,
    PICTURE_TEXT_ACTION_TEXT,
    PICTURE_TEXT_TIP,
    READ_FAILED_TEXT,
    READING_TEXT,
    TEXT_ACTION_TEXT,
    CropAction,
    CropChoice,
    CropOverlay,
)
from notes_helper.ui.reader.pdf_mouse import (
    AUTOSCROLL_MS,
    AutoscrollAnchor,
    autoscroll_step,
    direction_cursor,
)
from notes_helper.ui.reader.pdf_pages import Load, PdfPages
from notes_helper.ui.reader.pdf_place import (
    HALF_AND_HALF,
    MAX_ZOOM,
    MIN_ZOOM,
    NOTE_WIDER,
    PAGE_GAP,
    PDF_WIDER,
    POINT_PX,
    Fit,
    PdfPlace,
    ScrollMode,
    clamp_zoom,
    fit_page_zoom,
    fit_width_zoom,
    page_at,
    page_count_text,
    pages_between,
    strip_tops,
    with_buffer,
    zoom_in,
    zoom_out,
    zoom_text,
)
from notes_helper.ui.shortcuts import set_tip, tip_keys
from notes_helper.ui.themed import set_icon

CROP_ERRORS: Final = Errors(unexpected=READ_FAILED_TEXT)
PAGE_MARGIN: Final = 16  # pixels round the page
DRAW_DELAY_MS: Final = 80  # after a resize, so dragging the divider draws once
WHEEL_STEP: Final = 120
MIN_PANE_WIDTH: Final = 360
SCROLL_MS: Final = 220  # the smooth scroll to a page, in Continuous
SHADOW: Final = 3  # pixels of shadow under each page
CONTINUOUS_TIP: Final = "Continuous scroll: every page in one strip"
SINGLE_TIP: Final = "Single page: one page at a time"
LINK_TIP: Final = "Link: scroll the note and the PDF together (waits while you type in a row)"

PRESETS: Final = (
    ("Note wider", NOTE_WIDER),
    ("Half and half", HALF_AND_HALF),
    ("PDF wider", PDF_WIDER),
)
OPEN_VIEWER_TEXT: Final = "Open in PDF viewer"
GO_TO_SELECTED_TEXT: Final = "Go to selected"
GO_TO_SELECTED_TIP: Final = "Show the page of the selected row"
NO_SOURCE_PAGE_TIP: Final = "The selected row has no page in the PDF"
LOADING_TEXT: Final = "Opening the PDF…"


Drawing = tuple[float, QImage]  # a page's drawing and its scale (pixels per point)


class PageCanvas(QWidget):
    """The pages on show, each in its slot: a rectangle the size of the page at the zoom.
    One slot for a single page, one per page for the strip; only the slots in the area
    being painted are drawn. A drawing at another scale (the last one, while the sharp
    one is made) is scaled to fit; a page not drawn yet is blank paper."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pdfCanvas")
        self._slots: list[tuple[int, QRect]] = []
        self._by_page: dict[int, QRect] = {}
        self._drawing_of: Callable[[int], Drawing | None] = lambda _page: None
        self._paper = QColor(Qt.GlobalColor.white)
        self._edge = QColor(0, 0, 0, 60)

    def set_source(self, drawing_of: Callable[[int], Drawing | None]) -> None:
        self._drawing_of = drawing_of

    def set_slots(self, size: QSize, slots: list[tuple[int, QRect]]) -> None:
        self._slots = slots
        self._by_page = dict(slots)
        self.setFixedSize(size)
        self.update()

    @property
    def slots(self) -> list[tuple[int, QRect]]:
        return list(self._slots)

    def slot(self, page: int) -> QRect | None:
        return self._by_page.get(page)

    def drawing_scale(self, page: int) -> float | None:
        """The scale of the drawing shown for ``page`` (pixels per point), or None."""
        if page not in self._by_page:
            return None
        drawing = self._drawing_of(page)
        return drawing[0] if drawing is not None else None

    def update_page(self, page: int) -> None:
        rect = self._by_page.get(page)
        if rect is not None:
            self.update(rect.adjusted(-2, -2, SHADOW + 2, SHADOW + 2))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            area = event.rect()
            for page, rect in self._slots:
                if rect.top() > area.bottom() + SHADOW:
                    break  # the slots go down the strip in order
                if rect.bottom() + SHADOW < area.top():
                    continue
                shadow = QColor(self._edge)
                shadow.setAlpha(self._edge.alpha() // 2)
                painter.fillRect(rect.translated(0, SHADOW).adjusted(1, 0, -1, 0), shadow)
                painter.fillRect(rect.adjusted(-1, -1, 1, 1), self._edge)  # a thin border
                painter.fillRect(rect, self._paper)
                drawing = self._drawing_of(page)
                if drawing is not None:
                    painter.drawImage(QRectF(rect), drawing[1])
        finally:
            painter.end()

    def _get_paper(self) -> QColor:
        return self._paper

    def _set_paper(self, colour: QColor) -> None:
        self._paper = QColor(colour)
        self.update()

    def _get_edge(self) -> QColor:
        return self._edge

    def _set_edge(self, colour: QColor) -> None:
        self._edge = QColor(colour)
        self.update()

    paperColour = Property(QColor, _get_paper, _set_paper)  # noqa: N815 (QSS name)
    edgeColour = Property(QColor, _get_edge, _set_edge)  # noqa: N815 (QSS name)


class PageArea(QScrollArea):
    """The scrollable page. It takes the focus (Tab from the note lands here) and passes
    the pane's keys on to the pane rather than scrolling with them.

    The middle button (task 6.14) is told apart by the drag distance: a press and release
    that never passes it toggles autoscroll; a drag past it pans 1:1 while ``drag_pan``
    is on. While autoscroll runs the viewport holds the mouse, so any click (anywhere)
    stops it, as do Esc, the page hiding and the focus leaving it."""

    zoom_wheel = Signal(int)  # +1 in, -1 out
    resized = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pdfPageArea")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.setWidgetResizable(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAccessibleName("Original PDF page")
        self.viewport().setObjectName("pdfViewport")
        self._wheel = 0
        self._side_wheel = 0.0  # Shift+wheel pixels not scrolled yet
        self.drag_pan = True
        # In crop mode (task 8.2), the crop box's keys: True if the key was one of them.
        self.crop_keys: Callable[[QKeyEvent], bool] | None = None
        # A middle press: where (global), the scroll bars then, and whether it is a drag.
        self._press: QPointF | None = None
        self._press_values = (0, 0)
        self._dragging = False
        self._swallow: Qt.MouseButton | None = None  # the release of the click that stopped
        self.anchor = AutoscrollAnchor(self.viewport())
        self.anchor_at = QPoint()  # where autoscroll started, in the viewport
        self._pointer = QPointF()  # in the viewport, while autoscrolling
        self._left = [0.0, 0.0]  # fractions of a pixel not scrolled yet, x and y
        self._autoscroll = QTimer(self)
        self._autoscroll.setInterval(AUTOSCROLL_MS)
        self._autoscroll.timeout.connect(self._autoscroll_step)

    @property
    def autoscrolling(self) -> bool:
        return self._autoscroll.isActive()

    @property
    def panning(self) -> bool:
        return self._press is not None and self._dragging and self.drag_pan

    def set_drag_pan(self, on: bool) -> None:
        self.drag_pan = on

    # Autoscroll

    def start_autoscroll(self, at: QPoint) -> None:
        """Start autoscroll with its anchor at ``at`` (in the viewport)."""
        self.anchor_at = QPoint(at)
        self._pointer = QPointF(at)
        self._left = [0.0, 0.0]
        self.anchor.centre_on(at)
        self.anchor.show()
        self.anchor.raise_()
        viewport = self.viewport()
        viewport.setMouseTracking(True)
        viewport.setCursor(Qt.CursorShape.SizeAllCursor)
        viewport.grabMouse()
        self._autoscroll.start()

    def stop_autoscroll(self) -> None:
        if not self.autoscrolling:
            return
        self._autoscroll.stop()
        self.anchor.hide()
        viewport = self.viewport()
        viewport.releaseMouse()
        viewport.setMouseTracking(False)
        viewport.unsetCursor()

    def _autoscroll_offset(self) -> tuple[float, float]:
        return (
            autoscroll_step(self._pointer.x() - self.anchor_at.x()),
            autoscroll_step(self._pointer.y() - self.anchor_at.y()),
        )

    def _follow_pointer(self) -> None:
        """Read where the pointer is (anywhere on screen: autoscroll goes on while it is
        outside the pane) and show the direction."""
        self._pointer = self.viewport().mapFromGlobal(QCursor.pos().toPointF())
        self.viewport().setCursor(direction_cursor(*self._autoscroll_offset()))

    @Slot()
    def _autoscroll_step(self) -> None:
        self._follow_pointer()
        dx, dy = self._autoscroll_offset()
        for axis, (bar, speed) in enumerate(
            ((self.horizontalScrollBar(), dx), (self.verticalScrollBar(), dy))
        ):
            self._left[axis] += speed
            whole = int(self._left[axis])
            self._left[axis] -= whole
            if whole:
                bar.setValue(bar.value() + whole)

    # Mouse

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self.autoscrolling:
            self.stop_autoscroll()
            self._swallow = event.button()
            event.accept()
            return
        if event.button() is Qt.MouseButton.MiddleButton:
            self._press = event.globalPosition()
            self._press_values = (
                self.horizontalScrollBar().value(),
                self.verticalScrollBar().value(),
            )
            self._dragging = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.autoscrolling:
            self._follow_pointer()
            event.accept()
            return
        if self._press is not None and event.buttons() & Qt.MouseButton.MiddleButton:
            moved = event.globalPosition() - self._press
            if not self._dragging:
                distance = abs(moved.x()) + abs(moved.y())
                if distance >= QApplication.startDragDistance():
                    self._dragging = True
                    if self.drag_pan:
                        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            if self.panning:
                self.horizontalScrollBar().setValue(self._press_values[0] - round(moved.x()))
                self.verticalScrollBar().setValue(self._press_values[1] - round(moved.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._swallow is not None and event.button() is self._swallow:
            self._swallow = None
            event.accept()
            return
        if event.button() is Qt.MouseButton.MiddleButton and self._press is not None:
            press, dragging = self._press, self._dragging
            self._press = None
            self._dragging = False
            self.viewport().unsetCursor()
            if not dragging:
                self.start_autoscroll(self.viewport().mapFromGlobal(press).toPoint())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.stop_autoscroll()
        super().focusOutEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:
        self.stop_autoscroll()
        self._press = None
        super().hideEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.autoscrolling and event.key() == Qt.Key.Key_Escape:
            self.stop_autoscroll()
            event.accept()
            return
        if self.crop_keys is not None and self.crop_keys(event):
            event.accept()
            return
        if pane_key(event) is not None:
            event.ignore()  # the pane acts on it
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._wheel += event.angleDelta().y()
            while abs(self._wheel) >= WHEEL_STEP:
                step = 1 if self._wheel > 0 else -1
                self._wheel -= step * WHEEL_STEP
                self.zoom_wheel.emit(step)
            event.accept()
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # Sideways, as far as the plain wheel goes down (Qt pages instead). A wheel
            # the system already turned sideways gives x; a plain one gives y.
            angle = event.angleDelta()
            delta = angle.y() or angle.x()
            bar = self.horizontalScrollBar()
            line = min(QApplication.wheelScrollLines() * bar.singleStep(), bar.pageStep())
            self._side_wheel += delta / WHEEL_STEP * line
            whole = int(self._side_wheel)
            self._side_wheel -= whole
            bar.setValue(bar.value() - whole)
            event.accept()
            return
        super().wheelEvent(event)


_PANE_KEYS: Final = (
    "pdf_page_previous",
    "pdf_page_next",
    "pdf_first_page",
    "pdf_last_page",
    "pdf_zoom_in",
    "pdf_zoom_out",
    "pdf_fit_width",
)


def pane_key(event: QKeyEvent) -> str | None:
    """The name of the pane's shortcut ``event`` is, or None."""
    return next((name for name in _PANE_KEYS if shortcuts.matches(name, event)), None)


def _tool_button(icon: str, tip: str, *, checkable: bool = False) -> QToolButton:
    button = QToolButton()
    button.setProperty("role", "iconSmall")
    set_icon(button, icon, "text")
    button.setIconSize(QSize(18, 18))
    button.setFixedSize(34, 34)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    button.setCheckable(checkable)
    return button


def _group(*widgets: QWidget, spacing: int = 2) -> QWidget:
    box = QWidget()
    box.setObjectName("pdfToolGroup")
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    for widget in widgets:
        row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    box.setFixedSize(box.sizeHint())
    return box


class PdfPane(QFrame):
    """``place_changed`` fires when the page or the zoom changes (to remember them);
    ``go_to_selected_requested``, ``open_viewer_requested`` and ``preset_requested`` (the
    note's share of the split) are for the reader to act on."""

    place_changed = Signal()
    page_turned = Signal(int)  # another page is being read (not a zoom, nor a note opened)
    link_toggled = Signal(bool)  # the Link button was clicked (task 8.6)
    scroll_mode_changed = Signal(object)  # ScrollMode
    go_to_selected_requested = Signal()
    open_viewer_requested = Signal()
    preset_requested = Signal(float)
    note_previous_requested = Signal()  # PDF only (task 6.8): the note before
    note_next_requested = Signal()  # and after, in the sidebar
    crop_chosen = Signal(object)  # CropChoice: a crop box's action was picked (task 8.2)
    crop_mode_changed = Signal(bool)

    def __init__(self, pages: PdfPages, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pdfPane")
        self.setProperty("role", "panel")
        self.setMinimumWidth(MIN_PANE_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._pages = pages
        self._place = PdfPlace()
        self._zoom = 100.0  # the zoom shown, fitted or chosen
        self._mode = ScrollMode.SINGLE
        self._tops: list[int] = []  # the strip: each page's top and height, in pixels
        self._heights: list[int] = []
        self._scroll_to_page = True  # once laid out, go to the page (a note just opened)
        self._jumping = False  # a smooth scroll to a page is running
        self._programmatic = False  # the pane is scrolling the strip, not the student
        self._clamping = False  # the strip got shorter: Qt pulls the bar back into range
        self._anchor: tuple[int, float] | None = None  # the place read: page_offset()
        self._crop_on = False
        self._at_top = False  # the strip shows the page's top (a jump), until scrolled

        self.previous_button = _tool_button("chevron_left", "Previous page")
        set_tip(self.previous_button, "pdf_page_previous", "Previous page ({keys})")
        self.previous_button.clicked.connect(self.previous_page)
        self.next_button = _tool_button("chevron_right", "Next page")
        set_tip(self.next_button, "pdf_page_next", "Next page ({keys})")
        self.next_button.clicked.connect(self.next_page)
        page_label = QLabel("Page")
        page_label.setProperty("role", "muted")
        self.page_box = QLineEdit()
        self.page_box.setObjectName("pdfPageBox")
        self.page_box.setAccessibleName("Page number")
        self.page_box.setToolTip("Type a page number and press Enter")
        self.page_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_box.setFixedWidth(52)
        self._validator = QIntValidator(1, 1, self.page_box)
        self.page_box.setValidator(self._validator)
        self.page_box.returnPressed.connect(self._jump)
        self.page_box.editingFinished.connect(self._show_page_number)
        self.count_label = QLabel(page_count_text(0))
        self.count_label.setProperty("role", "muted")
        self.count_label.setMinimumWidth(52)

        self.fit_width_button = _tool_button("fit_width", "Fit width", checkable=True)
        set_tip(self.fit_width_button, "pdf_fit_width", "Fit width ({keys})")
        self.fit_width_button.clicked.connect(self.fit_width)
        self.fit_page_button = _tool_button("fit_page", "Fit page", checkable=True)
        self.fit_page_button.clicked.connect(self.fit_page)
        self.zoom_out_button = _tool_button("zoom_out", "Zoom out")
        set_tip(self.zoom_out_button, "pdf_zoom_out", "Zoom out ({keys})")
        self.zoom_out_button.clicked.connect(self.zoom_out)
        self.zoom_label = QLabel(zoom_text(100))
        self.zoom_label.setObjectName("pdfZoom")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setFixedWidth(48)
        self.zoom_in_button = _tool_button("zoom_in", "Zoom in")
        set_tip(self.zoom_in_button, "pdf_zoom_in", "Zoom in ({keys})")
        self.zoom_in_button.clicked.connect(self.zoom_in)

        self.scroll_button = _tool_button("scroll_pages", CONTINUOUS_TIP, checkable=True)
        self.scroll_button.setAccessibleName("Continuous scroll")
        self.scroll_button.clicked.connect(self._on_scroll_button)
        self.crop_button = _tool_button("crop", CROP_TIP, checkable=True)
        set_tip(self.crop_button, "pdf_crop", f"{CROP_TIP} ({{keys}})")
        self.crop_button.setAccessibleName("Crop")
        self.crop_button.clicked.connect(self.set_crop_mode)
        self.crop_menu: QMenu | None = None
        # Where a crop will go, when the student cannot see it (PDF only): a line for
        # the crop menu, or None. Set by the reader.
        self.crop_destination: Callable[[], str | None] = lambda: None
        self.link_button = _tool_button("link", LINK_TIP, checkable=True)
        set_tip(self.link_button, "pdf_link", f"{LINK_TIP} ({{keys}})")
        self.link_button.setAccessibleName("Link scrolling")
        self.link_button.clicked.connect(self.link_toggled)
        self.go_button = _tool_button("locate", GO_TO_SELECTED_TIP)
        self.go_button.setAccessibleName(GO_TO_SELECTED_TEXT)
        self.go_button.clicked.connect(self.go_to_selected_requested)
        self.more_button = _tool_button("more", "More: divider and PDF viewer")
        self.more_button.setAccessibleName("More PDF actions")
        self.more_menu = QMenu(self.more_button)
        self.preset_actions = []
        for label, share in PRESETS:
            action = self.more_menu.addAction(label)
            action.triggered.connect(lambda _=False, s=share: self.preset_requested.emit(s))
            self.preset_actions.append(action)
        self._preset_separator = self.more_menu.addSeparator()
        self.open_viewer_action = self.more_menu.addAction(OPEN_VIEWER_TEXT)
        set_icon(self.open_viewer_action, "open_external", "text")
        self.open_viewer_action.triggered.connect(self.open_viewer_requested)
        self.more_button.setMenu(self.more_menu)
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        # Previous / Next note, shown in PDF only (task 6.8), where the note is hidden.
        self.note_previous_button = _tool_button("note_previous", "Previous note")
        self.note_previous_button.setObjectName("pdfNotePrevious")
        self.note_previous_button.clicked.connect(self.note_previous_requested)
        self.note_next_button = _tool_button("note_next", "Next note")
        self.note_next_button.setObjectName("pdfNoteNext")
        self.note_next_button.clicked.connect(self.note_next_requested)
        self._note_group = _group(self.note_previous_button, self.note_next_button)
        self._note_group.hide()

        toolbar = QWidget()
        toolbar.setObjectName("pdfToolbar")
        flow = FlowLayout(toolbar, spacing=10)
        flow.addWidget(
            _group(
                self.previous_button, page_label, self.page_box, self.count_label, self.next_button,
                spacing=6,
            )
        )  # fmt: skip
        flow.addWidget(
            _group(
                self.fit_width_button,
                self.fit_page_button,
                self.zoom_out_button,
                self.zoom_label,
                self.zoom_in_button,
            )
        )
        self._view_group = _group(
            self.crop_button,
            self.scroll_button,
            self.link_button,
            self.go_button,
            self.more_button,
        )
        flow.addWidget(self._view_group)
        flow.addWidget(self._note_group)

        self.canvas = PageCanvas()
        self.canvas.set_source(self._pages.drawing)
        self.area = PageArea()
        self.area.setWidget(self.canvas)
        self.crop_overlay = CropOverlay(
            self.canvas,
            slots=lambda: self.canvas.slots,
            page_size=self._pages.page_size,
            current_page=lambda: self.page_offset()[0],
            focus_page=lambda: self.area.setFocus(Qt.FocusReason.MouseFocusReason),
        )
        self.crop_overlay.confirmed.connect(self._on_crop_confirmed)
        self.crop_overlay.leave_requested.connect(lambda: self.set_crop_mode(False))
        # Text from picture (task 8.4): read on a worker, with a note over the page saying
        # so. It moves nothing, so the box stays under the pointer.
        self.crop_note = QLabel(self)
        self.crop_note.setObjectName("pdfCropNote")
        self.crop_note.setWordWrap(True)
        self.crop_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.crop_note.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.crop_note.hide()
        self._crop_reader = WorkerRunner(self, errors=CROP_ERRORS)
        self._crop_reader.succeeded.connect(self._on_crop_read)
        self._crop_reader.failed.connect(self._on_crop_read_failed)
        self._crop_reader.finished.connect(self._read_next_crop)
        self._crop_wanted: CropChoice | None = None  # the box to read, or being read
        self._crop_reading: CropChoice | None = None
        self.area.zoom_wheel.connect(self._on_wheel)
        self.area.resized.connect(self._on_area_resized)
        self.area.verticalScrollBar().rangeChanged.connect(self._on_range_changed)
        self.area.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self._scroll = QPropertyAnimation(self.area.verticalScrollBar(), b"value", self)
        self._scroll.setDuration(SCROLL_MS)
        self._scroll.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._scroll.finished.connect(self._on_jump_done)
        self.message_label = QLabel()
        self.message_label.setObjectName("pdfMessage")
        self.message_label.setWordWrap(True)
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(toolbar)
        animate_icons(*toolbar.findChildren(QToolButton))  # task 7.8
        layout.addWidget(self.message_label)
        layout.addWidget(self.area, 1)

        # Tab goes from the page to the toolbar, in reading order.
        chain = [
            self.area,
            self.previous_button,
            self.page_box,
            self.next_button,
            self.fit_width_button,
            self.fit_page_button,
            self.zoom_out_button,
            self.zoom_in_button,
            self.crop_button,
            self.scroll_button,
            self.link_button,
            self.go_button,
            self.more_button,
            self.note_previous_button,
            self.note_next_button,
        ]
        for first, second in itertools.pairwise(chain):
            QWidget.setTabOrder(first, second)

        self._draw_timer = QTimer(self)
        self._draw_timer.setSingleShot(True)
        self._draw_timer.setInterval(DRAW_DELAY_MS)
        self._draw_timer.timeout.connect(self._request)
        pages.opened.connect(self._on_opened)
        pages.failed.connect(self._show)
        pages.drawn.connect(self._on_drawn)
        self.set_presets_visible(False)
        self.set_link_visible(False)
        self.set_go_enabled(False)
        self._show()

    # What is shown

    @property
    def pages(self) -> PdfPages:
        return self._pages

    @property
    def place(self) -> PdfPlace:
        return self._place

    @property
    def page(self) -> int:
        return self._place.page

    @property
    def page_count(self) -> int:
        return self._pages.page_count

    @property
    def zoom(self) -> float:
        """The zoom shown, in percent: fitted, or as chosen."""
        return self._zoom

    @property
    def fit(self) -> Fit:
        return self._place.fit

    def set_place(self, place: PdfPlace) -> None:
        """Show ``place`` (a note just opened); the page is checked once the PDF opens."""
        self._place = place
        self._scroll_to_page = True
        self.set_crop_mode(False)
        self._show()

    # Single page or Continuous

    @property
    def scroll_mode(self) -> ScrollMode:
        return self._mode

    def set_scroll_mode(self, mode: ScrollMode) -> None:
        """Show one page at a time, or the strip; the page being read stays in view."""
        self.scroll_button.setChecked(mode is ScrollMode.CONTINUOUS)
        self.scroll_button.setToolTip(
            SINGLE_TIP if mode is ScrollMode.CONTINUOUS else CONTINUOUS_TIP
        )
        if mode is self._mode:
            return
        self._scroll.stop()
        self._jumping = False
        self._mode = mode
        self._scroll_to_page = True
        self._show()
        self._request()
        self.scroll_mode_changed.emit(mode)

    @Slot(bool)
    def _on_scroll_button(self, checked: bool) -> None:
        self.set_scroll_mode(ScrollMode.CONTINUOUS if checked else ScrollMode.SINGLE)

    @property
    def continuous(self) -> bool:
        return self._mode is ScrollMode.CONTINUOUS

    def visible_pages(self) -> list[int]:
        """The pages of which some part is in view."""
        if not self.continuous:
            return [self.page] if self.page_count else []
        top = self.area.verticalScrollBar().value()
        return pages_between(self._tops, self._heights, top, top + self.area.viewport().height())

    def wanted_pages(self) -> list[int]:
        """The pages to draw: those in view and one either side."""
        return with_buffer(self.visible_pages(), self.page_count)

    def page_offset(self) -> tuple[int, float]:
        """The page at the middle of the view, and how far down it the middle is (0 to 1)."""
        if not self.continuous or not self._tops:
            return self.page, 0.0
        middle = self.area.verticalScrollBar().value() + self.area.viewport().height() / 2
        page = page_at(self._tops, self._heights, middle)
        height = max(self._heights[page - 1], 1)
        return page, min(max((middle - self._tops[page - 1]) / height, 0.0), 1.0)

    @property
    def jumping(self) -> bool:
        """True while a smooth scroll to a page runs."""
        return self._jumping

    def set_presets_visible(self, visible: bool) -> None:
        """The divider presets are for Split only."""
        for action in self.preset_actions:
            action.setVisible(visible)
        self._preset_separator.setVisible(visible)

    def set_link_visible(self, visible: bool) -> None:
        """The Link button is for Split only: elsewhere one side is hidden."""
        self.link_button.setVisible(visible)
        self._view_group.setFixedSize(self._view_group.sizeHint())

    def set_linked(self, on: bool) -> None:
        self.link_button.setChecked(on)

    def set_go_enabled(self, enabled: bool, tip: str = GO_TO_SELECTED_TIP) -> None:
        self.go_button.setEnabled(enabled)
        self.go_button.setToolTip(tip)

    def set_note_nav(
        self, visible: bool, previous: str | None = None, next_: str | None = None
    ) -> None:
        """Previous / Next note on the toolbar (PDF only): shown if ``visible``, each
        disabled when there is no note that way (``previous`` and ``next_`` are the
        titles), its tooltip naming the note and the keys."""
        self._note_group.setVisible(visible)
        for button, title, name, key in (
            (self.note_previous_button, previous, "Previous note", "note_previous"),
            (self.note_next_button, next_, "Next note", "note_next"),
        ):
            button.setEnabled(title is not None)
            suffix = f": {title}" if title is not None else ""
            button.setToolTip(f"{name}{suffix} ({tip_keys(key)})")

    def focus_page(self) -> None:
        self.area.setFocus(Qt.FocusReason.TabFocusReason)

    def has_focus_inside(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and (focus is self or self.isAncestorOf(focus))

    # Paging

    def show_page(self, page: int) -> bool:
        """Go to ``page`` (clamped to the PDF). False if it was shown already or the PDF
        is not open."""
        count = self.page_count
        if count == 0:
            if page >= 1 and page != self._place.page:
                self._place = replace(self._place, page=page)  # for when it opens
            return False
        page = min(max(page, 1), count)
        if self.continuous:
            changed = page != self._place.page
            self._place = replace(self._place, page=page)
            self._show_nav()
            self._jump_to(page)
            if changed:
                self.place_changed.emit()
                self.page_turned.emit(page)
            return changed
        if page == self._place.page:
            self._show_page_number()
            return False
        self._place = replace(self._place, page=page)
        self.area.verticalScrollBar().setValue(0)
        self.area.horizontalScrollBar().setValue(0)
        self._show()
        self._request()
        self.place_changed.emit()
        self.page_turned.emit(page)
        return True

    def page_top(self, page: int) -> int:
        """Where the strip is scrolled to, to show ``page``: just above its top edge, with
        none of the page before it in view (its shadow included)."""
        if not self._tops or page <= 1:
            return 0
        return self._tops[page - 1] - (PAGE_GAP - SHADOW - 1)

    def _jump_to(self, page: int) -> None:
        """Scroll the strip to ``page``'s top: smoothly while it shows, if Interface motion
        is Full (task 7.8)."""
        bar = self.area.verticalScrollBar()
        target = min(self.page_top(page), bar.maximum())
        self._scroll.stop()
        self._at_top = True
        if not (self.isVisible() and motion.slides()) or bar.value() == target:
            self._jumping = False
            self._set_bar(target)
            self._request()
            return
        self._jumping = True
        self._scroll.setStartValue(bar.value())
        self._scroll.setEndValue(target)
        self._scroll.start()

    @Slot()
    def _on_jump_done(self) -> None:
        self._jumping = False
        self._keep_anchor()
        self._request()

    def _keep_anchor(self) -> None:
        """Note the place being read, to keep it in view when the strip is laid out again
        (a zoom, a fit, or the pane resized)."""
        self._anchor = self.page_offset() if self.continuous and self._tops else None

    def _set_bar(self, value: int) -> None:
        """Scroll the strip from code: the page being read stays as it is."""
        self._programmatic = True
        try:
            self.area.verticalScrollBar().setValue(value)
        finally:
            self._programmatic = False

    @Slot(int, int)
    def _on_range_changed(self, low: int, high: int) -> None:
        """The strip was laid out again (narrower, or zoomed out). Qt emits this before it
        pulls a bar left out of range back to the end: that move is not the student's."""
        self._clamping = not low <= self.area.verticalScrollBar().value() <= high

    @Slot(int)
    def _on_scrolled(self, _value: int) -> None:
        """The student scrolled the strip: the page at the middle of the view becomes the
        page being read. (After a jump the page jumped to stays, even if it is short and
        the middle shows the next one, until the student scrolls.) A bar pulled back into
        range by a new layout changes nothing: the layout keeps the place being read."""
        if self._clamping:
            self._clamping = False
            return
        if not self.continuous or self._jumping or not self._tops:
            return
        self._keep_anchor()
        if not self._programmatic:
            self._at_top = False
            page, _ = self.page_offset()
            if page != self._place.page:
                self._place = replace(self._place, page=page)
                self._show_nav()
                self.place_changed.emit()
                self.page_turned.emit(page)
        self._request()

    @Slot()
    def next_page(self) -> bool:
        return self.show_page(self.page + 1)

    @Slot()
    def previous_page(self) -> bool:
        return self.show_page(self.page - 1)

    @Slot()
    def first_page(self) -> bool:
        return self.show_page(1)

    @Slot()
    def last_page(self) -> bool:
        return self.show_page(self.page_count)

    @Slot()
    def _jump(self) -> None:
        text = self.page_box.text().strip()
        if text.isdigit():
            self.show_page(int(text))
        self._show_page_number()
        self.area.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _show_page_number(self) -> None:
        count = self.page_count
        self.page_box.setText(str(self.page) if count else "")

    # Zoom

    @Slot()
    def fit_width(self) -> None:
        self._set_fit(Fit.WIDTH)

    @Slot()
    def fit_page(self) -> None:
        self._set_fit(Fit.PAGE)

    @Slot()
    def zoom_in(self) -> None:
        self.set_zoom(zoom_in(self._zoom))

    @Slot()
    def zoom_out(self) -> None:
        self.set_zoom(zoom_out(self._zoom))

    def set_zoom(self, percent: float) -> None:
        self._place = replace(self._place, fit=Fit.NONE, zoom=clamp_zoom(percent))
        self._show()
        self._request()
        self.place_changed.emit()

    def _set_fit(self, fit: Fit) -> None:
        self._place = replace(self._place, fit=fit)
        self._show()
        self._request()
        self.place_changed.emit()

    @Slot(int)
    def _on_wheel(self, step: int) -> None:
        if not self.page_count:
            return
        if step > 0:
            self.zoom_in()
        else:
            self.zoom_out()

    def _fitted_zoom(self, size: tuple[float, float]) -> float:
        fit = self._place.fit
        if fit is Fit.NONE:
            return self._place.zoom
        viewport = self.area.viewport().size()
        bar = self.area.verticalScrollBar().sizeHint().width()
        width = max(self.area.width() - 2 * PAGE_MARGIN - bar, 50)
        if fit is Fit.WIDTH:
            if self.continuous:  # the widest page fits, so no page is cut off
                size = max(self._pages_sizes(), key=lambda s: s[0], default=size)
            return fit_width_zoom(size, width)
        height = max(viewport.height() - 2 * PAGE_MARGIN, 50)
        return fit_page_zoom(size, max(self.area.width() - 2 * PAGE_MARGIN, 50), height)

    def _pages_sizes(self) -> list[tuple[float, float]]:
        return [s for n in range(1, self.page_count + 1) if (s := self._pages.page_size(n))]

    def scale(self) -> float:
        """Pixels per point to draw at: the zoom times the screen's pixel ratio."""
        return self._zoom / 100 * POINT_PX * self.area.devicePixelRatioF()

    # Drawing

    def _show_nav(self) -> None:
        """The page box and the paging buttons, for the page being read."""
        count = self.page_count
        ready = self._pages.load is Load.READY and count > 0
        self._show_page_number()
        self.previous_button.setEnabled(ready and self.page > 1)
        self.next_button.setEnabled(ready and self.page < count)

    def _show(self) -> None:
        """Lay out the page, or the strip, at the zoom, with the best drawings there are
        for now. In the strip, the place being read stays in view."""
        load = self._pages.load
        count = self.page_count
        ready = load is Load.READY and count > 0
        if ready and self._place.page > count:
            self._place = replace(self._place, page=count)
        self._validator.setTop(max(count, 1))
        self.count_label.setText(page_count_text(count))
        for widget in (
            self.page_box,
            self.fit_width_button,
            self.fit_page_button,
            self.zoom_out_button,
            self.zoom_in_button,
            self.scroll_button,
            self.link_button,
            self.crop_button,
        ):
            widget.setEnabled(ready)
        if not ready:
            self.set_crop_mode(False)
        self._show_nav()
        self.open_viewer_action.setEnabled(load is not Load.FAILED and self._pages.path is not None)
        self.fit_width_button.setChecked(self._place.fit is Fit.WIDTH)
        self.fit_page_button.setChecked(self._place.fit is Fit.PAGE)
        message = LOADING_TEXT if load is Load.LOADING else ""
        self.message_label.setText(message)
        self.message_label.setVisible(bool(message))
        size = self._pages.page_size(self.page) if ready else None
        if size is None:
            self._tops, self._heights = [], []
            self.canvas.set_slots(QSize(1, 1), [])
            self.zoom_label.setText("")
            return
        anchor = None
        if self.continuous and self._tops and not self._scroll_to_page and not self._jumping:
            anchor = self._anchor
        self._zoom = self._fitted_zoom(size)
        self.zoom_label.setText(zoom_text(self._zoom))
        self.zoom_out_button.setEnabled(self._zoom > MIN_ZOOM + 0.5)
        self.zoom_in_button.setEnabled(self._zoom < MAX_ZOOM - 0.5)
        no_bars = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        as_needed = Qt.ScrollBarPolicy.ScrollBarAsNeeded
        self.area.setHorizontalScrollBarPolicy(no_bars if self.fit is not Fit.NONE else as_needed)
        self._lay_out(size)
        bar = self.area.verticalScrollBar()
        if self.continuous and self._at_top and not self._scroll_to_page and not self._jumping:
            self._set_bar(self.page_top(self.page))  # still at the top of the page jumped to
        elif anchor is not None:  # the same point of the same page at the middle
            page, offset = anchor
            middle = self._tops[page - 1] + offset * self._heights[page - 1]
            self._set_bar(round(middle - self.area.viewport().height() / 2))
        elif self.continuous and self._scroll_to_page and self.isVisible():
            self._scroll_to_page = False
            self._scroll.stop()
            self._jumping = False
            self._at_top = True
            self._set_bar(self.page_top(self.page))
        elif self.continuous and self._jumping:
            self._scroll.setEndValue(min(self.page_top(self.page), bar.maximum()))
        if not self._jumping:
            self._keep_anchor()

    def _lay_out(self, size: tuple[float, float]) -> None:
        px = self._zoom / 100 * POINT_PX
        if not self.continuous:
            width, height = round(size[0] * px), round(size[1] * px)
            self._tops, self._heights = [], []
            slot = QRect(PAGE_MARGIN, PAGE_MARGIN, width, height)
            extent = QSize(width + 2 * PAGE_MARGIN, height + 2 * PAGE_MARGIN)
            self.canvas.set_slots(extent, [(self.page, slot)])
            return
        sizes = [(round(w * px), round(h * px)) for w, h in self._pages_sizes()]
        widest = max(w for w, _ in sizes)
        self._heights = [h for _, h in sizes]
        self._tops = strip_tops(self._heights, PAGE_GAP, PAGE_MARGIN)
        slots = [
            (n, QRect(PAGE_MARGIN + (widest - w) // 2, top, w, h))
            for n, ((w, h), top) in enumerate(zip(sizes, self._tops, strict=True), start=1)
        ]
        bottom = self._tops[-1] + self._heights[-1] + PAGE_MARGIN
        self.canvas.set_slots(QSize(widest + 2 * PAGE_MARGIN, bottom), slots)

    @Slot()
    def _request(self) -> None:
        """Ask for sharp drawings: of the page, and those either side; in the strip, of
        the pages in view and one either side, the page being read first."""
        if self.page_count == 0:
            return
        if not self.continuous:
            self._pages.request(self.page, self.scale(), [self.page + 1, self.page - 1])
            return
        if self._jumping:
            return  # the pages passed on the way are not drawn
        wanted = self.wanted_pages()
        first = self.page if self.page in wanted else (wanted[0] if wanted else self.page)
        self._pages.request(first, self.scale(), [n for n in wanted if n != first])

    @Slot(int)
    def _on_opened(self, _count: int) -> None:
        self._scroll_to_page = True
        self._show()
        self._request()

    @Slot(int)
    def _on_drawn(self, page: int) -> None:
        self.canvas.update_page(page)

    def is_sharp(self) -> bool:
        """True when every page in view is drawn at the scale it is shown at."""
        pages = self.visible_pages()
        scale = self.scale()
        return bool(pages) and all(self._pages.drawing_at(n, scale) is not None for n in pages)

    @Slot()
    def _on_area_resized(self) -> None:
        """The view changed size (the divider, the window, the toolbar wrapping): fit the
        page again, and in the strip keep the place being read."""
        if (self._place.fit is not Fit.NONE or self.continuous) and self.page_count:
            self._show()
            self._draw_timer.start()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._show()
        self._draw_timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self.set_crop_mode(False)
        super().hideEvent(event)

    # Keys

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """The pane's keys act here; every other key stops here too, so nothing typed in
        the pane reaches the note."""
        if self.crop_mode and self._crop_key(event):
            event.accept()
            return
        name = pane_key(event)
        actions = {
            "pdf_page_previous": self.previous_page,
            "pdf_page_next": self.next_page,
            "pdf_first_page": self.first_page,
            "pdf_last_page": self.last_page,
            "pdf_zoom_in": self.zoom_in,
            "pdf_zoom_out": self.zoom_out,
            "pdf_fit_width": self.fit_width,
        }
        if name is not None and self.page_count:
            actions[name]()
        event.accept()

    # The crop tool (task 8.2)

    @property
    def crop_mode(self) -> bool:
        return self.crop_button.isChecked()

    @Slot(bool)
    def set_crop_mode(self, on: bool) -> bool:
        """Start or leave crop mode. Starting needs the PDF open; the page takes the
        keyboard focus, for the box's keys. Leaving drops the box. False if nothing
        changed."""
        on = on and self.crop_button.isEnabled()
        changed = on != self._crop_on
        self._stop_crop_reading()
        self.crop_button.setChecked(on)
        self._crop_on = on
        overlay = self.crop_overlay
        overlay.clear()
        overlay.setVisible(on)
        if on:
            overlay.raise_()
        self.area.crop_keys = self._crop_key if on else None
        if on and changed:
            self.area.setFocus(Qt.FocusReason.OtherFocusReason)
        if changed:
            self.crop_mode_changed.emit(on)
        return changed

    def _crop_key(self, event: QKeyEvent) -> bool:
        if not self.crop_overlay.key(event):
            return False
        rect = self.crop_overlay.box_rect()
        if rect is not None and self.crop_mode:  # the box in view as it moves
            centre = rect.center().toPoint()
            self.area.ensureVisible(
                centre.x(), centre.y(), round(rect.width() / 2) + 8, round(rect.height() / 2) + 8
            )
        return True

    @Slot()
    def _on_crop_confirmed(self) -> None:
        """A box was drawn: offer what to do with it, under the box: its picture, and its
        text, or Text from picture for a box with no visible text in it. The box stays if
        the menu closes with nothing picked."""
        overlay, path = self.crop_overlay, self._pages.path
        page, box = overlay.page, overlay.box
        rect = overlay.box_rect()
        if page is None or box is None or rect is None or path is None:
            return
        self._stop_crop_reading()  # it was about the box before
        lines = tuple(crop_lines(path, page, box))
        if self.crop_menu is not None:
            self.crop_menu.deleteLater()
        menu = QMenu(self)
        menu.setObjectName("pdfCropMenu")
        menu.setToolTipsVisible(True)
        image = menu.addAction(IMAGE_ACTION_TEXT)
        set_icon(image, "image", "text")
        text = menu.addAction(TEXT_ACTION_TEXT if lines else PICTURE_TEXT_ACTION_TEXT)
        if not lines:
            text.setToolTip(PICTURE_TEXT_TIP)
        destination = self.crop_destination()
        if destination is not None:  # PDF only hides where it goes: say so, in red
            menu.addSeparator()
            label = QLabel(destination)
            label.setObjectName("pdfCropWarning")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setToolTip(END_TIP)
            warning = QWidgetAction(menu)
            warning.setDefaultWidget(label)
            warning.setText(destination)
            warning.setToolTip(END_TIP)
            warning.setEnabled(False)  # not a choice: the keys pass over it
            menu.addAction(warning)
        image.triggered.connect(lambda: self._choose(CropChoice(CropAction.IMAGE, page, box)))
        if lines:
            choice = CropChoice(CropAction.TEXT, page, box, lines)
            text.triggered.connect(lambda: self._choose(choice))
        else:
            asked = CropChoice(CropAction.PICTURE_TEXT, page, box)
            text.triggered.connect(lambda: self._read_crop(asked))
        menu.aboutToHide.connect(self._on_crop_menu_hidden)
        self.crop_menu = menu
        viewport = self.area.viewport()
        corner = self.canvas.mapTo(viewport, rect.bottomLeft().toPoint())
        inside = viewport.rect().adjusted(0, 0, -40, -40)
        corner.setX(min(max(corner.x(), inside.left()), inside.right()))
        corner.setY(min(max(corner.y() + 4, inside.top()), inside.bottom()))
        menu.popup(viewport.mapToGlobal(corner))
        menu.setActiveAction(image)

    def crop_actions(self) -> list[QAction]:
        """The actions of the open crop menu: image, then text, then the destination
        warning if any ([] with no menu)."""
        if self.crop_menu is None:
            return []
        return [a for a in self.crop_menu.actions() if not a.isSeparator()]

    @Slot()
    def _on_crop_menu_hidden(self) -> None:
        if self.crop_mode:  # closed with nothing picked: back to the box
            QTimer.singleShot(0, self._refocus_crop)

    def _refocus_crop(self) -> None:
        if self.crop_mode and self.isVisible():
            self.area.setFocus(Qt.FocusReason.PopupFocusReason)

    # Text from picture (task 8.4)

    def _read_crop(self, choice: CropChoice) -> None:
        """Read the text in the picture in the box, off the UI thread. Crop mode stays on
        with the box meanwhile; leaving it, or a new box, stops the reading."""
        self._crop_wanted = choice
        self._show_crop_note(READING_TEXT)
        self._read_next_crop()

    @Slot()
    def _read_next_crop(self) -> None:
        choice, path = self._crop_wanted, self._pages.path
        if choice is None or path is None or self._crop_reader.busy:
            return  # busy: called again when the reading before has stopped
        self._crop_reading = choice

        def read(_progress: object, is_cancelled: Callable[[], bool]) -> object:
            def check() -> None:
                if is_cancelled():
                    raise ImportCancelledError()

            return tuple(crop_text(path, choice.page, choice.box, check=check))

        self._crop_reader.start(read)

    @Slot(object)
    def _on_crop_read(self, lines: object) -> None:
        choice = self._crop_wanted
        if choice is None or choice is not self._crop_reading or not isinstance(lines, tuple):
            return  # stopped, or another box is waiting
        self._crop_wanted = None
        if lines:
            self._choose(CropChoice(CropAction.TEXT, choice.page, choice.box, lines))
        else:
            self._show_crop_note(NOTHING_READ_TEXT)

    @Slot(str)
    def _on_crop_read_failed(self, message: str) -> None:
        if self._crop_wanted is not None and self._crop_wanted is self._crop_reading:
            self._crop_wanted = None
            self._show_crop_note(message)

    def _stop_crop_reading(self) -> None:
        self._crop_wanted = None
        self._crop_reader.cancel()
        self.crop_note.hide()

    def _show_crop_note(self, text: str) -> None:
        self.crop_note.setText(text)
        self.crop_note.setAccessibleName(text)
        self._place_crop_note()
        self.crop_note.show()
        self.crop_note.raise_()

    def _place_crop_note(self) -> None:
        """In the middle at the top of the page area."""
        area, note = self.area.geometry(), self.crop_note
        width = min(note.fontMetrics().horizontalAdvance(note.text()) + 40, area.width() - 24)
        height = note.heightForWidth(width)
        note.setGeometry(area.center().x() - width // 2, area.top() + 10, width, height)

    def shutdown(self) -> None:
        """Stop reading a box and wait for its thread: before the pane goes away."""
        self._stop_crop_reading()
        self._crop_reader.shutdown()

    def _choose(self, choice: CropChoice) -> None:
        self.set_crop_mode(False)
        self.crop_chosen.emit(choice)
