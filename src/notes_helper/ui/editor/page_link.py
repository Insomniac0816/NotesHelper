"""The pop-up that asks which page of the original PDF to link rows to (task 8.16).

"Page [ 12 ] of 48": the number starts selected, so typing replaces it. Enter, or the
button, confirms; Escape or Cancel closes it with no change. A page the PDF does not have, or
anything that is not a number, shows "Enter a page from 1 to 48" and the pop-up stays open.
``page`` says which page was picked once ``accepted`` fires.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Slot
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from notes_helper.core.page_link import page_from_text, popup_title, range_error
from notes_helper.ui.overlay import Popup


class PageLinkPopup(Popup):
    def __init__(
        self,
        page: int,
        count: int,
        *,
        rows: int = 1,
        change: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        """Starts at ``page`` of ``count``. ``rows``: how many rows it is for; ``change``:
        they all have a page already."""
        super().__init__(parent)
        self.setObjectName("pageLink")
        self._count = count
        self._page: int | None = None

        title = QLabel(popup_title(rows, change=change))
        title.setProperty("role", "popupTitle")
        before = QLabel("Page")
        self.field = QLineEdit(str(page))
        self.field.setProperty("role", "field")
        self.field.setObjectName("pageLinkField")
        self.field.setAccessibleName(f"Page, from 1 to {count}")
        self.field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.field.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
        self.field.setMaxLength(9)
        self.field.setFixedWidth(84)
        before.setBuddy(self.field)
        after = QLabel(f"of {count:,}")
        after.setObjectName("pageLinkCount")
        self.error_label = QLabel(range_error(count))
        self.error_label.setProperty("role", "error")
        policy = self.error_label.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # the pop-up does not grow when it shows
        self.error_label.setSizePolicy(policy)
        self.error_label.hide()
        self.field.textEdited.connect(self.error_label.hide)
        self.confirm_button = QPushButton("Change" if change else "Link")
        self.confirm_button.setProperty("role", "primary")
        self.confirm_button.clicked.connect(self.enter_pressed)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)

        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(before)
        line.addWidget(self.field)
        line.addWidget(after)
        line.addStretch()
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addSpacing(4)
        layout.addLayout(line)
        layout.addWidget(self.error_label)
        layout.addLayout(buttons)

    @property
    def page(self) -> int | None:
        """The page confirmed; None until then."""
        return self._page

    @Slot()
    def enter_pressed(self) -> None:
        """Enter in the field, or the button: take the page, or say what it can be and wait
        for another."""
        if self.finished:
            return
        page = page_from_text(self.field.text(), self._count)
        if page is None:
            self.error_label.show()
            self.field.setFocus(Qt.FocusReason.OtherFocusReason)
            self.field.selectAll()
            return
        self._page = page
        self.accept()

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(400, self.sizeHint().height()).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        self.field.selectAll()
        return self.field
