"""Settings > About."""

from __future__ import annotations

import platform
import sys
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, Qt, QUrl, Slot
from PySide6.QtGui import (
    QDesktopServices,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.theme_styles import (
    CREDITS,
    Credit,
)
from notes_helper.error_log import ERROR_LOG_NAME
from notes_helper.ui.help.menu import SHOW_TIPS_TEXT
from notes_helper.ui.help.tips import ALL_TIPS_ON_TEXT, tips_again_text
from notes_helper.ui.settings import store
from notes_helper.ui.settings.changelog import CHANGELOG, release_text
from notes_helper.ui.settings.controls import (
    SettingsSection,
)
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps
from notes_helper.ui.themed import (
    set_icon,
)

APP_NAME: Final = "Notes Helper"
CREDITS_TEXT: Final = "Styles based on open-source colour schemes, used under their licences."
FLASHCARD_CREDITS_TEXT: Final = (
    "Reschedule and the graph of the Card box are inspired by WordVault, by César Del Solar"
    " (aerolith.org). The dates come from FSRS, by Open Spaced Repetition."
)
OCR_CREDITS_TEXT: Final = (
    "Text in scanned pages is read on this computer with the PP-OCRv6 models of PaddleOCR (Apache"
    " 2.0) and ONNX Runtime, by Microsoft (MIT)."
)
CREDITS_BUTTON_TEXT: Final = "Credits"
CHANGELOG_BUTTON_TEXT: Final = "What's new"
# Task 7.14: reporting problems, in the browser only on a click
ISSUES_URL: Final = "https://github.com/Insomniac0816/NotesHelper/issues"
REPORT_TEXT: Final = "Report a problem or request a feature"
REPORT_HINT: Final = (
    "Opens the GitHub Issues page. For a problem, say what you did, what you expected, and "
    "the version above. Don't attach notebooks or PDFs that are private."
)
ERROR_LOG_HINT: Final = (  # task 9.1
    "If the app said that something went wrong, the details are in {path}. The app never sends "
    "this file. It can hold file names, so look through it before you share it."
)

TIPS_ROW_TEXT: Final = "Tips show once each. Show them all again, once more."


def app_version() -> str:
    try:
        return version("notes-helper")
    except PackageNotFoundError:
        return "1.4.0"


def platform_name() -> str:
    if sys.platform == "darwin":
        return "macOS"
    if sys.platform.startswith("win"):
        return "Windows"
    return platform.system() or "Desktop"


class AboutPage(Page):
    """Tips, the version with its changelog, the credits and where to report a problem."""

    def __init__(self, kit: PageKit, library_dir: Path) -> None:
        super().__init__(kit)
        self._library_dir = library_dir
        self.url_opener: Callable[[QUrl], object] = QDesktopServices.openUrl  # tests stub it

    def build(self, layout: QVBoxLayout) -> Steps:
        help_section = self.kit.section(layout, "Help", titled=False)
        self.show_tips_button = QPushButton(SHOW_TIPS_TEXT)
        self.show_tips_button.setObjectName("showTips")
        self.show_tips_button.clicked.connect(self.show_tips_again)
        self.tips_row = self.kit.row(help_section, "Tips", TIPS_ROW_TEXT, self.show_tips_button)
        self.kit.refreshers.append(self._show_tips_state)
        # A tip seen while Settings is open (or built) re-enables the button at once.
        self.prefs.changed.connect(self._on_tip_changed)
        yield
        about = self.kit.section(layout, "Version and credits")
        for title, description, value in (
            ("Application", "", APP_NAME),
            ("Version", "Works offline: no accounts, no tracking.", app_version()),
            ("Platform", "", platform_name()),
        ):
            label = QLabel(value)
            label.setObjectName("settingValue")
            control: QWidget = label
            if title == "Version":
                control = self._version_control(label)
            row = self.kit.row(about, title, description, control)
            if title == "Version":
                self.version_row = row
                row.add_details(self._changelog_panel())
                # The changelog is found by the search too; its match opens the panel.
                self.kit.extra_search[row] = " ".join(release_text(r) for r in CHANGELOG)
        self._build_credits(about)
        thanks = QLabel("WordVault and FSRS")
        thanks.setObjectName("settingValue")
        self.flashcard_credits_row = self.kit.row(
            about, "Flashcards", FLASHCARD_CREDITS_TEXT, thanks
        )
        reader = QLabel("PP-OCRv6 and ONNX Runtime")  # task 8.18, for 8.4
        reader.setObjectName("settingValue")
        self.ocr_credits_row = self.kit.row(about, "Scanned pages", OCR_CREDITS_TEXT, reader)
        self._build_report(about)

    @Slot()
    def show_tips_again(self) -> None:
        """Show tips again, and say where they will show: the tips appear later, on the
        screen each belongs to, so the click needs words of its own."""
        self.prefs.show_tips_again()
        self._show_tips_state()
        self.tips_row.description_label.setText(tips_again_text())

    @Slot(str)
    def _on_tip_changed(self, key: str) -> None:
        if key.startswith(store.TIP_PREFIX):
            self._show_tips_state()

    def _show_tips_state(self) -> None:
        """The button works only with a tip to show again; with none, the row says so."""
        seen = bool(self.prefs.seen_tips())
        self.show_tips_button.setEnabled(seen)
        self.tips_row.description_label.setText(TIPS_ROW_TEXT if seen else ALL_TIPS_ON_TEXT)

    def _build_report(self, about: SettingsSection) -> None:
        """Task 7.14: one button opens the GitHub Issues page in the browser, for problems
        and feature requests alike, only on a click: the app sends nothing itself. The
        focus stays on the button."""
        self.report_button = QPushButton(REPORT_TEXT)
        self.report_button.setObjectName("reportButton")
        self.report_button.setToolTip(f"Opens {ISSUES_URL} in your browser")
        self.report_button.clicked.connect(lambda: self._open_issues(self.report_button))
        self.report_row = self.kit.row(
            about,
            "Problems and ideas",
            f"{REPORT_HINT}\n{ERROR_LOG_HINT.format(path=self._library_dir / ERROR_LOG_NAME)}",
            self.report_button,
        )

    def _open_issues(self, button: QPushButton) -> None:
        self.url_opener(QUrl(ISSUES_URL))
        button.setFocus(Qt.FocusReason.OtherFocusReason)

    def _build_credits(self, about: SettingsSection) -> None:
        """Task 7.6: the colour schemes the styles are based on, with their licences."""
        self.credits_button = QPushButton(CREDITS_BUTTON_TEXT)
        self.credits_button.setObjectName("changelogButton")  # looks like What's new
        self.credits_button.setCheckable(True)
        self.credits_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.credits_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.credits_button.setToolTip("The colour schemes behind the styles")
        set_icon(self.credits_button, "chevron_right", "text_muted", 14)
        self.credits_row = self.kit.row(about, "Colour schemes", CREDITS_TEXT, self.credits_button)
        panel = QWidget()
        panel.setObjectName("creditsPanel")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        lines = [credit_line(credit) for credit in CREDITS]
        for line in lines:
            text = QLabel(line)
            text.setObjectName("creditText")
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(text)
        self.credits_row.add_details(panel)
        self.kit.extra_search[self.credits_row] = " ".join(lines)

        def toggled(open_: bool) -> None:
            self.credits_row.set_details_open(open_)
            chevron = "chevron_down" if open_ else "chevron_right"
            set_icon(self.credits_button, chevron, "text_muted", 14)

        self.credits_button.toggled.connect(toggled)

    def _version_control(self, value: QLabel) -> QWidget:
        """The version number, then What's new: a button that opens the changelog."""
        self.changelog_button = QPushButton(CHANGELOG_BUTTON_TEXT)
        self.changelog_button.setObjectName("changelogButton")
        self.changelog_button.setCheckable(True)
        self.changelog_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.changelog_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after
        self.changelog_button.setToolTip("What changed in each version")
        self.changelog_button.toggled.connect(self.set_changelog_open)
        set_icon(self.changelog_button, "chevron_right", "text_muted", 14)
        box = QWidget()
        box.setObjectName("versionValue")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(value)
        row.addWidget(self.changelog_button)
        return box

    def _changelog_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("changelogPanel")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)  # the row sets the indent: under the title
        column.setSpacing(6)
        for release in CHANGELOG:
            title = QLabel(f"Version {release.version}")
            title.setObjectName("changelogTitle")
            text = QLabel(release_text(release))
            text.setObjectName("changelogText")
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(title)
            column.addWidget(text)
        self.changelog_texts = panel.findChildren(QLabel)
        return panel

    @property
    def changelog_open(self) -> bool:
        return self.version_row.details_open

    @Slot(bool)
    def set_changelog_open(self, open_: bool) -> None:
        """Open or close the changelog under the Version row. The page is laid out again
        before it is painted: drawn at once, the panel would flash where it was last laid out
        (over the rows above) before it moved to its place."""
        viewport = self.screen.page_scroll.viewport()
        viewport.setUpdatesEnabled(False)
        try:
            self.version_row.set_details_open(open_)
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        finally:
            viewport.setUpdatesEnabled(True)
        button = self.changelog_button
        if button.isChecked() != open_:
            button.blockSignals(True)
            button.setChecked(open_)
            button.blockSignals(False)
        set_icon(button, "chevron_down" if open_ else "chevron_right", "text_muted", 14)


def credit_line(credit: Credit) -> str:
    """One colour scheme for About: what is used, its licence and its copyright."""
    return (
        f"{credit.scheme} ({credit.versions}): {credit.licence} License, "
        f"{credit.copyright}. {credit.url}"
    )
