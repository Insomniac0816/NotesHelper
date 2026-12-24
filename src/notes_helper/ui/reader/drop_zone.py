"""The drop zone of an empty notebook (task 5.3, ``docs/design/Help — Empty
notebook.svg``): "Drop a lecture file here or choose a file". PDF, PowerPoint and Word files
(task 8.5) are all taken.

Files dropped on it (``pdf_dropped``, one or more since task 7.11) or chosen with its link
(``choose_clicked``) are imported into the notebook at once. It accepts a drag of local files
with at least one of these among them, and lights up while one is over it; anything else goes on
to the window, which explains what it takes. The import screen says why any other files in
the drag were left out.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout

from notes_helper.core.source_file import can_import
from notes_helper.ui.library.import_screen import files_from_mime
from notes_helper.ui.themed import set_icon

DROP_TEXT: Final = "Drop a lecture file here or"
CHOOSE_TEXT: Final = "choose a file"
DROP_HINT: Final = (
    "PDF, PowerPoint or Word. It opens here as a note, and the original file is kept with it."
)


class PdfDropZone(QFrame):
    pdf_dropped = Signal(object)  # list[Path], every local file dropped
    choose_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pdfDropZone")
        self.setProperty("role", "dropzone")
        self.setProperty("dragging", False)
        self.setAcceptDrops(True)
        self.setMinimumHeight(180)
        arrow = QToolButton()
        arrow.setObjectName("dropArrow")
        set_icon(arrow, "drop", "accent", 36)
        arrow.setIconSize(QSize(36, 36))
        arrow.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        arrow.setAccessibleName("Drop a file")
        arrow.setToolTip("Drop a file")
        self.label = QLabel(DROP_TEXT)
        self.label.setObjectName("dropText")
        self.choose_button = QPushButton(CHOOSE_TEXT)
        self.choose_button.setObjectName("helpLink")
        self.choose_button.setFlat(True)
        self.choose_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_button.setToolTip("Pick a file to import into this notebook")
        self.choose_button.clicked.connect(self.choose_clicked)
        line = QHBoxLayout()
        line.setSpacing(4)
        line.addStretch(1)
        line.addWidget(self.label)
        line.addWidget(self.choose_button)
        line.addStretch(1)
        hint = QLabel(DROP_HINT)
        hint.setProperty("role", "muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addStretch(1)
        layout.addWidget(arrow, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addLayout(line)
        layout.addWidget(hint)
        layout.addStretch(1)

    def is_dragging(self) -> bool:
        return bool(self.property("dragging"))

    def _set_dragging(self, dragging: bool) -> None:
        if self.is_dragging() == dragging:
            return
        self.setProperty("dragging", dragging)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if any(can_import(path) for path in files_from_mime(event.mimeData())):
            event.acceptProposedAction()
            self._set_dragging(True)
        else:
            event.ignore()  # the window explains what can be dropped

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_dragging(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_dragging(False)
        paths = files_from_mime(event.mimeData())
        if not any(can_import(path) for path in paths):
            event.ignore()
            return
        event.acceptProposedAction()
        self.pdf_dropped.emit(paths)
