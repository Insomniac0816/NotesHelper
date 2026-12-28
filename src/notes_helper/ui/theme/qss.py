"""Build the application style sheet from theme tokens."""

from __future__ import annotations

from string import Template
from typing import Final

from notes_helper.core.theme_styles import GLASS_ALPHA
from notes_helper.ui.theme.tokens import ThemeTokens

# ``$token`` placeholders are filled from ThemeTokens; no colour literals belong here.
_QSS_TEMPLATE = Template(
    """
QWidget {
    background-color: $base_bg;
    color: $text;
}
QMainWindow, QMainWindow > QWidget {
    background-color: $window_bg;
}
QWidget[themeContainer="true"] {
    background-color: transparent;
}
QMainWindow[themeContainer="true"] {
    background-color: $window_bg;
}
QToolTip {
    background-color: $surface_raised;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 13px;
}
QLabel[role="muted"] {
    color: $text_muted;
}
QLabel[role="title"] {
    font-size: 24px;
    font-weight: 600;
}
QLabel[role="error"] {
    color: $danger;
}
QFrame[role="card"] {
    background-color: $surface;
    border-radius: 24px;
}
QFrame[role="card"] QLabel {
    background-color: transparent;
}
QFrame[role="dropzone"] {
    background-color: $surface_sunken;
    border: 2px dashed $border;
    border-radius: 16px;
}
QComboBox {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 6px 12px;
}
QComboBox:hover {
    border-color: $text_muted;
}
QComboBox:focus, QComboBox:on {
    border-color: $accent;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 14px;
    padding: 6px;
    outline: none;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QComboBox QAbstractItemView::item {
    min-height: 30px;
    padding: 0 10px;
    border-radius: 8px;
}
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QProgressBar {
    background-color: $surface_sunken;
    border: none;
    border-radius: 4px;
    max-height: 8px;
}
QProgressBar::chunk {
    background-color: $accent;
    border-radius: 4px;
}
QPushButton:disabled, QPushButton[role="primary"]:disabled {
    background-color: $surface_raised;
    color: $text_muted;
}
QPushButton {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: 10px;
    padding: 6px 14px;
}
QPushButton#studyToggle:checked {
    background-color: $accent;
    color: $on_accent;
}
QPushButton#studyToggle:disabled {
    background-color: transparent;
    color: $text_muted;
    border: 1px dashed $border;
    padding: 5px 13px;
}
QPushButton[role="primary"] {
    background-color: $accent;
    color: $on_accent;
}
QPushButton#notePrevious, QPushButton#noteNext {
    border: 1px solid transparent;
    padding: 7px 14px;
}
QPushButton#notePrevious:focus, QPushButton#noteNext:focus {
    border: 1px solid $accent;
}
QPushButton[role="danger"] {
    color: $danger;
}
QLineEdit {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 6px 12px;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QFrame[role="panel"] {
    background-color: $surface;
    border-radius: 16px;
}
QFrame[role="panel"] QLabel, QFrame[role="panel"] QScrollArea,
QFrame[role="panel"] #removedList {
    background-color: transparent;
}
QLabel[role="panelTitle"] {
    font-size: 15px;
    font-weight: 600;
}
QTreeWidget {
    background-color: $surface_sunken;
    color: $text;
    border: none;
    border-radius: 10px;
    padding: 4px;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QTreeWidget::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QHeaderView::section {
    background-color: $surface_sunken;
    color: $text_muted;
    border: none;
    padding: 4px 6px;
}
QFrame[role="removedRow"] {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 10px;
}
QFrame[role="removedRow"][restored="true"] {
    border-color: $accent;
}
QPushButton[role="removedItem"] {
    background-color: transparent;
    color: $text;
    text-align: left;
    padding: 2px 4px;
}
QPushButton[role="removedItem"]:focus {
    color: $accent;
}
QWidget#pageView {
    background-color: $surface_sunken;
    color: $text_muted;
    qproperty-nodeColour: $accent;
    qproperty-removedColour: $danger;
}
QSplitter::handle {
    background-color: transparent;
    width: 8px;
}
QFrame#sideRail {
    background-color: $surface;
}
QFrame#sideRail QLabel {
    background-color: transparent;
}
QToolButton[role="railItem"] {
    background-color: transparent;
    border: none;
    border-radius: 20px;
    padding: 8px;
}
QToolButton[role="railItem"]:hover {
    background-color: $surface_raised;
}
QToolButton[role="railItem"]:checked {
    background-color: $accent_soft;
}
QToolButton[role="railItem"]:focus {
    border: 2px solid $accent;
}
QLabel[role="screenTitle"] {
    font-size: 30px;
    font-weight: 600;
}
QLabel[role="pill"] {
    background-color: $surface_raised;
    color: $text_muted;
    border-radius: 15px;
    padding: 5px 12px;
    font-size: 14px;
    font-weight: 500;
}
QLabel#noteResultsHeading {
    font-size: 18px;
    font-weight: 600;
}
QLabel#noteResultsCount {
    background-color: $surface_raised;
    color: $text_muted;
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 13px;
}
QLabel#noteResultsEnd {
    font-size: 14px;
}
QFrame#noteResultCard {
    background-color: $surface;
    border-radius: 20px;
}
QLabel#noteResultTitle {
    background-color: transparent;
    font-size: 16px;
    font-weight: 600;
}
QLabel#noteResultNotebook {
    background-color: $accent_soft;
    color: $accent;
    border-radius: 13px; /* half its fixed height */
    padding: 0 11px;
    font-size: 13px;
}
QWidget#noteResult {
    font-size: 15px;
}
QLineEdit#notebookSearch {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: 24px;
    padding: 0 16px 0 8px;
    min-height: 46px;
    font-size: 15px;
}
QLineEdit#notebookSearch:focus {
    border-color: $accent;
}
QToolButton[role="iconRound"] {
    background-color: $surface_raised;
    border: none;
    border-radius: 24px;
}
QToolButton[role="iconRound"]:hover, QToolButton[role="iconRound"]:focus {
    background-color: $accent_soft;
}
QToolButton[role="iconRound"]::menu-indicator {
    image: none;
    width: 0;
}
QPushButton[role="primaryLarge"] {
    background-color: $accent;
    color: $on_accent;
    border: 2px solid transparent; /* the focus ring then takes no room from the text */
    border-radius: 24px;
    padding: 0 26px;
    min-height: 48px;
    font-size: 15px;
    font-weight: 600;
}
QPushButton[role="primaryLarge"]:focus {
    border: 2px solid $text;
}
QPushButton[role="primaryLarge"]:disabled {
    background-color: $surface_raised;
    color: $text_muted;
}
QPushButton[role="plainLarge"] {
    background-color: $surface_raised;
    color: $text;
    border: 2px solid transparent;
    border-radius: 24px;
    padding: 0 22px;
    min-height: 44px;
    font-size: 15px;
    font-weight: 600;
}
QPushButton[role="plainLarge"]:hover {
    background-color: $accent_soft;
}
QPushButton[role="plainLarge"]:focus {
    border-color: $accent;
}
QPushButton#workshopCrumb {
    background-color: transparent;
    color: $accent;
    border: 2px solid transparent;
    border-radius: 10px;
    padding: 0 4px 0 0;
    font-size: 30px;
}
QPushButton#workshopCrumb:hover {
    background-color: $surface_raised;
}
QPushButton#workshopCrumb:focus {
    border-color: $accent;
}
QLabel#workshopSeparator {
    color: $text_muted;
    font-size: 28px;
}
QFrame#workshopTools {
    background-color: $surface_raised;
    border-radius: 24px;
}
QToolButton[role="workshopTool"] {
    background-color: transparent; /* a sliding pill shows the tool in use */
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0 20px;
    font-size: 15px;
    font-weight: 600;
}
QToolButton[role="workshopTool"]:hover {
    background-color: $accent_soft;
}
QToolButton[role="workshopTool"]:checked {
    background-color: transparent;
    color: $accent;
}
QToolButton[role="workshopTool"]:focus {
    border-color: $accent;
}
QPushButton#workshopRow {
    background-color: $surface;
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0;
}
QPushButton#workshopRow:hover {
    background-color: $surface_raised;
}
QPushButton#workshopRow:focus {
    border-color: $accent;
}
QPushButton#workshopRow QLabel, QFrame#workshopEmpty QLabel,
QFrame#workshopNone QLabel[role="muted"] {
    background-color: transparent;
    font-size: 15px;
}
QPushButton#workshopRow QLabel[role="cardTitle"] {
    font-size: 19px;
}
QPushButton#workshopRow QLabel#workshopTile {
    background-color: $accent_soft;
    color: $accent;
    border-radius: 12px;
    font-size: 17px;
    font-weight: 600;
}
QPushButton#workshopRow QLabel#workshopTile[long="true"] {
    font-size: 14px;
}
QFrame#workshopEmpty QLabel#workshopEmptyTitle {
    font-size: 17px;
    font-weight: 600;
}
QFrame#workshopEmpty QLabel#workshopEmptyIcon {
    background-color: $surface_raised;
    border-radius: 36px;
}
QPushButton[role="primaryLarge"][lit="true"] {
    background-color: $accent_soft;
    color: $accent;
}
QPushButton[role="plainLarge"][lit="true"] {
    background-color: $accent_soft;
    color: $accent;
}
QFrame#rescheduleStrip {
    background-color: $surface;
    border-radius: 22px;
}
QFrame#rescheduleStrip QLabel {
    background-color: transparent;
    font-size: 14px;
}
QPushButton#workshopRow QWidget#dueColumn, QFrame#cardNoteRow QWidget#dueColumn,
QFrame#cardNoteRow QLabel, QFrame#missedRow QLabel, QFrame#gradeCount QLabel,
QPushButton#gradeButton QLabel, QFrame#reviewEnd QLabel, QFrame#reviewCard QLabel,
QWidget#reviewFiller, QWidget#reviewBar, QWidget#reviewBar QLabel, QWidget#missedRows,
QScrollArea#missedArea {
    background-color: transparent;
}
QWidget#reviewBar QProgressBar {
    background-color: $surface_raised;
}
QLabel#cardsSummary, QFrame#cardNoteRow QLabel {
    font-size: 15px;
}
QFrame#cardNoteRow QLabel[role="cardTitle"] {
    font-size: 17px;
}
QPushButton#workshopRow QLabel[role="duePill"], QFrame#cardNoteRow QLabel[role="duePill"] {
    background-color: $accent_soft;
    color: $accent;
    border-radius: 14px;
    padding: 4px 14px;
    font-size: 15px;
    font-weight: 600;
}
QFrame#cardNoteRow {
    background-color: $surface;
    border-radius: 18px;
}
QPushButton#drillButton, QPushButton#openInNote, QPushButton#noticeButton,
QPushButton#rescheduleUndo {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 18px;
    padding: 0 18px;
    min-height: 34px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#noticeButton {
    border-radius: 14px;
    padding: 0 14px;
    min-height: 26px;
    font-size: 13px;
}
QPushButton#rescheduleUndo {
    border-radius: 18px; /* the strip's 22px - the 4px beside the button */
    padding: 0 16px;
    min-height: 32px;
}
QPushButton#drillButton:hover, QPushButton#openInNote:hover, QPushButton#rescheduleUndo:hover {
    background-color: $accent_soft;
}
QPushButton#drillButton:focus, QPushButton#openInNote:focus, QPushButton#noticeButton:focus,
QPushButton#rescheduleUndo:focus {
    border-color: $accent;
}
QFrame#boxCard {
    background-color: $surface;
    border-radius: 20px;
}
QFrame#boxCard QStackedWidget, QFrame#boxCard QLabel, QWidget#boxNothing,
QWidget#boxHeader, QWidget#daysGraph,
QListView#boxList {
    background-color: transparent;
    border: none;
}
QListView#boxList {
    outline: none;
}
QFrame#boxCard QScrollBar:vertical {
    background: $surface;
}
QPushButton[role="plainLarge"][iconOnly="true"] {
    padding: 0;
    min-width: 42px;
}
QLabel#boxTitle, QWidget#boxNothing QLabel#workshopEmptyTitle {
    font-size: 17px;
    font-weight: 600;
}
QFrame#boxCard QLabel[role="muted"] {
    font-size: 14px;
}
QFrame#boxLine {
    background-color: $border;
}
QLineEdit#boxSearch {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 20px;
    padding: 0 10px;
    min-height: 38px;
    font-size: 15px;
}
QLineEdit#boxSearch:focus {
    border-color: $accent;
}
QComboBox#boxFilter {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0 10px 0 14px;
    min-height: 36px;
    font-size: 14px;
    font-weight: 600;
}
QComboBox#boxFilter:hover {
    background-color: $accent_soft;
}
QComboBox#boxFilter:focus, QComboBox#boxFilter:on {
    border-color: $accent;
}
QLabel#boxColumn {
    color: $text_muted;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#boxSort {
    background-color: transparent;
    color: $text_muted;
    border: 2px solid transparent;
    border-radius: 10px;
    padding: 3px 8px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#boxSort[lit="true"] {
    color: $accent;
}
QPushButton#boxSort:hover {
    background-color: $surface_raised;
}
QPushButton#boxSort:focus {
    border-color: $accent;
}
QPushButton#boxAction, QPushButton#boxDay, QPushButton#dayPickerButton {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 18px;
    padding: 0 14px;
    min-height: 32px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#boxDay {
    background-color: $accent_soft;
    color: $accent;
    border-radius: 20px;
    min-height: 36px;
}
QPushButton#boxAction:hover, QPushButton#dayPickerButton:hover {
    background-color: $accent_soft;
}
QPushButton#boxAction:focus, QPushButton#boxDay:focus, QPushButton#dayPickerButton:focus {
    border-color: $accent;
}
QPushButton#boxAction:disabled, QPushButton#dayPickerButton:disabled {
    color: $text_muted;
}
QFrame#dayPicker {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 16px;
}
QFrame#dayPicker QLabel, QWidget#monthGrid {
    background-color: transparent;
}
QLabel#dayPickerMonth {
    font-size: 15px;
    font-weight: 600;
}
QPushButton[role="plainLarge"]:disabled {
    color: $text_muted;
}
QFrame#reviewCard {
    background-color: $surface;
    border: 2px solid transparent;
    border-radius: 24px;
}
QFrame#reviewCard:focus {
    border-color: $accent;
}
QScrollArea#reviewRows, QScrollArea#reviewRows > QWidget,
QScrollArea#reviewRows QWidget#noteContent {
    background-color: transparent;
    border: none;
}
QFrame#reviewDivider {
    background-color: $border;
}
QLabel#practiceChip {
    border-radius: 12px;
    padding: 3px 11px;
    font-size: 13px;
    font-weight: 600;
}
QFrame#reviewCard QLabel#practiceChip {
    background-color: $surface_raised;
}
QPushButton#gradeButton {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0;
    text-align: left;
}
QPushButton#gradeButton:hover {
    background-color: $accent_soft;
}
QPushButton#gradeButton:focus {
    border-color: $accent;
}
QLabel#keyCap, QPushButton#gradeButton QLabel#keyCap, QFrame#workshopEmpty QLabel#keyCap {
    background-color: transparent;
    color: $text_muted;
    border: 1px solid $border;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
}
QFrame#workshopEmpty QLabel#keyCap {
    padding: 3px 9px;
}
QLabel#gradeName {
    font-size: 17px;
    font-weight: 600;
}
QLabel#gradeName[grade="missed"] {
    color: $danger;
}
QLabel#gradeName[grade="hard"] {
    color: $note_yellow;
}
QLabel#gradeName[grade="good"] {
    color: $note_green;
}
QLabel#gradeName[grade="easy"] {
    color: $note_blue;
}
QFrame#gradeCount, QFrame#missedRow {
    background-color: $surface_sunken;
    border-radius: 16px;
}
QFrame#gradeCount QLabel#gradeName {
    font-size: 14px;
}
QLabel#gradeNumber, QLabel#reviewEndTitle {
    font-size: 24px;
    font-weight: 600;
}
QLabel#missedTitle {
    font-size: 15px;
    font-weight: 600;
}
QLabel#missedText {
    font-size: 16px;
    font-weight: 600;
}
QFrame#reviewEnd QLabel#workshopEmptyIcon {
    background-color: $accent_soft;
    border-radius: 32px;
}
QWidget#workshopChips, QWidget#boardBar {
    background-color: transparent;
}
QPushButton#workshopChip {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 0 14px;
    min-height: 34px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#workshopChip:hover {
    background-color: $accent_soft;
}
QPushButton#workshopChip:focus {
    border-color: $accent;
}
QFrame#boardTile {
    background-color: $surface;
    border: 2px solid transparent;
    border-radius: 24px;
}
QFrame#boardTile:hover {
    background-color: $surface_raised;
}
QFrame#boardTile:focus {
    border-color: $accent;
}
QFrame#boardTile QLabel {
    background-color: transparent;
}
QFrame#boardPicture {
    background-color: $surface_sunken;
    border-radius: 16px;
}
QLineEdit#boardName {
    background-color: $window_bg;
    color: $text;
    border: 2px solid $accent;
    border-radius: 14px;
    padding: 2px 10px;
    font-size: 30px;
    font-weight: 600;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QToolButton#boardTool {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0 8px;
    font-size: 15px;
    font-weight: 600;
}
QToolButton#boardTool:hover, QToolButton#boardTool:checked {
    background-color: $accent_soft;
}
QToolButton#boardTool:checked {
    color: $accent;
}
QToolButton#boardTool:focus {
    border-color: $accent;
}
QToolButton#boardTool:disabled {
    background-color: $surface;
    color: $text_muted;
}
QWidget#boardEmpty, QWidget#boardEmpty QLabel {
    background-color: transparent;
}
QWidget#boardEmpty QLabel#workshopEmptyTitle {
    font-size: 17px;
    font-weight: 600;
}
QPlainTextEdit#boardCardEditor {
    background-color: $window_bg;
    color: $text;
    border: 2px solid $accent;
    border-radius: 12px;
    padding: 0;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QFrame#boardLineBar {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 14px;
}
QLineEdit#boardLineLabel {
    background-color: $window_bg;
    border: 2px solid $border;
    border-radius: 10px;
    padding: 4px 9px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit#boardLineLabel:focus {
    border-color: $accent;
}
QToolButton#boardLineButton {
    border: 2px solid transparent;
    border-radius: 17px;
}
QToolButton#boardLineButton:focus {
    border-color: $accent;
}
QFrame#boardPanel {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 20px;
}
QTreeWidget#boardRows {
    background-color: transparent;
    padding: 0;
    outline: none;
    font-size: 14px;
    show-decoration-selected: 0;
}
QTreeWidget#boardRows::item {
    padding: 6px 4px;
}
QTreeWidget#boardRows::item:hover {
    background-color: $surface_raised;
}
QTreeWidget#boardRows::item:selected {
    background-color: $accent_soft;
}
QTreeWidget#boardRows::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid $text_muted;
    border-radius: 5px;
    background-color: $window_bg;
}
QTreeWidget#boardRows::indicator:checked {
    border-color: $accent;
    background-color: $accent;
}
QLabel#boardEditingNote {
    background-color: $accent_soft;
    border: 1px solid $border;
    border-radius: 12px;
    padding: 8px 12px;
    font-size: 13px;
}
QFrame#graphPanel {
    background-color: $surface;
    border-radius: 24px;
}
QFrame#graphRow, QFrame#graphPanel QLabel, QFrame#graphPanel QWidget#graphClear,
QFrame#graphPopup QWidget#graphClear, QScrollArea#graphLines,
QScrollArea#graphLines > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QToolButton#graphRound {
    border-radius: 20px;
}
QToolButton#graphRound:focus {
    border: 2px solid $accent;
}
QFrame#graphMode {
    background-color: $surface_raised;
    border-radius: 20px;
}
QPushButton#graphModeButton {
    background-color: transparent; /* a sliding pill shows the side in use */
    border: 2px solid transparent;
    border-radius: 17px;
    padding: 0;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#graphModeButton:checked {
    background-color: transparent;
    color: $accent;
}
QPushButton#graphModeButton:focus {
    border-color: $accent;
}
QLineEdit#graphLine {
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit#graphEnd {
    background-color: transparent;
    color: $text_muted;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 0 2px;
    font-size: 13px;
}
QLineEdit#graphEnd:hover, QLineEdit#graphEnd:focus {
    color: $text;
    background-color: $surface;
}
QLineEdit#graphEnd:focus {
    border-color: $accent;
}
QLabel#graphError {
    color: $danger;
    font-size: 13px;
    padding-bottom: 6px;
}
QLabel#graphShadeNote {
    color: $text_muted;
    font-size: 13px;
    padding: 2px 0 6px 0;
}
QFrame#graphPanel QLabel#graphFit {
    color: $text;
    padding: 0 0 6px 0;
}
QFrame#graphPanel QLabel#graphCount {
    background-color: $surface;
    color: $text_muted;
    border-radius: 9px; /* more than half its height, and Qt draws square corners */
    font-size: 13px;
    padding: 2px 8px;
}
QPushButton#graphAdd {
    background-color: transparent;
    color: $accent;
    border: 2px solid transparent;
    border-radius: 14px;
    padding: 6px 16px 6px 12px;
    font-weight: 600;
    text-align: left;
}
QPushButton#graphAdd:hover {
    background-color: $surface_raised;
}
QPushButton#graphAdd:focus {
    border-color: $accent;
}
QPushButton#graphAdd:disabled {
    color: $text_muted;
}
QLabel#graphExamplesTitle {
    color: $text_muted;
    font-weight: 600;
}
QPlainTextEdit#graphCode {
    background-color: $window_bg;
    color: $text;
    border: 2px solid $border;
    border-radius: 14px;
    padding: 10px 6px 10px 2px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QPlainTextEdit#graphCode:focus {
    border-color: $accent;
}
QLabel#graphProblem {
    color: $danger;
    font-size: 14px;
    font-weight: 600;
}
QLabel#graphNote {
    color: $text_muted;
    font-size: 13px;
}
QLabel#graphKeysHint {
    background-color: $surface_raised;
    color: $text;
    border-radius: 17px;
    padding: 8px 18px;
    font-size: 13px;
}
QPushButton#graphButton {
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0 18px;
    font-size: 15px;
    font-weight: 600;
}
QPushButton#graphButton:focus {
    border-color: $accent;
}
QPushButton#graphButton[role="primary"]:focus {
    border-color: $text;
}
QScrollArea#chartCells, QScrollArea#chartCells > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QWidget#chartClear, QWidget#chartClear QLabel {
    background-color: transparent;
}
QScrollArea#chartCells QScrollBar:horizontal {
    background: transparent;
    height: 8px;
}
QScrollArea#chartCells QScrollBar::handle:horizontal {
    background: $border;
    border-radius: 4px;
    min-width: 24px;
}
QScrollArea#chartCells QScrollBar::add-line:horizontal,
QScrollArea#chartCells QScrollBar::sub-line:horizontal {
    width: 0;
}
QScrollArea#chartCells::corner, QScrollArea#chartCells QScrollBar::add-page:horizontal,
QScrollArea#chartCells QScrollBar::sub-page:horizontal {
    background: transparent;
}
QFrame#chartTable {
    background-color: $border; /* the lines between the cells */
    border-radius: 12px;
}
QLineEdit#chartCell {
    background-color: $surface_sunken;
    border: 2px solid $surface_sunken;
    border-radius: 0;
    padding: 0 9px;
    font-size: 14px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit#chartCell[head="true"] {
    background-color: $surface_raised;
    border-color: $surface_raised;
    font-weight: 600;
}
QLineEdit#chartCell[corner="top-left"] {
    border-top-left-radius: 11px;
}
QLineEdit#chartCell[corner="top-right"] {
    border-top-right-radius: 11px;
}
QLineEdit#chartCell[corner="bottom-left"] {
    border-bottom-left-radius: 11px;
}
QLineEdit#chartCell[corner="bottom-right"] {
    border-bottom-right-radius: 11px;
}
QLineEdit#chartCell[unused="true"] {
    color: $text_muted;
}
QLineEdit#chartCell[wrong="true"] {
    border-color: $danger;
}
QLineEdit#chartCell:focus {
    border-color: $accent;
}
QPushButton#chartButton {
    border: 2px solid transparent;
    border-radius: 18px;
    padding: 0 14px 0 12px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#chartButton:focus {
    border-color: $accent;
}
QLabel#chartMessage {
    font-size: 14px;
}
QLabel#chartHint {
    color: $text_muted;
    font-size: 13px;
}
QFrame#diagramTools {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 23px;
}
QToolButton#diagramTool {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: 20px;
    padding: 0;
}
QToolButton#diagramTool:hover {
    background-color: $surface_raised;
}
QToolButton#diagramTool:checked {
    background-color: $accent_soft;
}
QToolButton#diagramTool:focus {
    border-color: $accent;
}
QFrame#diagramRule {
    background-color: $border;
    border: none;
}
QListWidget#diagramList {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: 12px;
    padding: 4px;
    outline: none;
}
QListWidget#diagramList:focus {
    border-color: $accent;
}
QListWidget#diagramList::item {
    border-radius: 8px;
}
QListWidget#diagramList::item:hover {
    background-color: $surface_raised;
}
QListWidget#diagramList::item:selected {
    background-color: $accent_soft;
}
QFrame#diagramChoices {
    background-color: $surface_raised;
    border-radius: 18px;
}
QFrame#diagramChoices QPushButton#graphModeButton {
    border-radius: 15px;
}
QToolButton#diagramDelete {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 18px;
    padding: 0;
}
QToolButton#diagramDelete:hover {
    background-color: $accent_soft;
}
QToolButton#diagramDelete:focus {
    border-color: $accent;
}
QLabel#diagramRow {
    color: $text_muted;
    font-size: 14px;
    font-weight: 600;
}
QLabel#diagramTitle {
    font-size: 16px;
    font-weight: 600;
}
QLabel#diagramWrong {
    color: $danger;
    font-size: 13px;
}
QLineEdit#diagramField {
    background-color: $window_bg;
    border: 2px solid $border;
    border-radius: 10px;
    padding: 0 9px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit#diagramField[wrong="true"] {
    border-color: $danger;
}
QLineEdit#diagramField:focus {
    border-color: $accent;
}
QScrollArea#diagramSettings, QScrollArea#diagramSettings > QWidget#qt_scrollarea_viewport,
QWidget#diagramClear, QWidget#diagramClear QLabel {
    background-color: transparent;
}
QFrame#graphUndo {
    background-color: $surface_raised;
    border-radius: 20px;
}
QFrame#graphUndo QPushButton#graphAdd {
    border-radius: 16px; /* the strip's 20px - the 4px beside the button */
}
QLineEdit#graphSearch {
    background-color: $window_bg;
    border-radius: 22px;
    font-size: 15px;
}
QLineEdit#graphSearch:focus {
    border: 2px solid $accent;
}
QLineEdit#pageLinkField {
    background-color: $window_bg;
    border-radius: 10px;
    padding: 6px 10px;
}
QLineEdit#pageLinkField:focus {
    border: 2px solid $accent;
    padding: 5px 9px;
}
QLabel#graphName {
    font-size: 17px;
    font-weight: 600;
}
QLabel#graphStatus {
    color: $text_muted;
    font-size: 13px;
}
QFrame#graphMenu {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 12px;
}
QFrame#graphMenu QLabel, QFrame#graphMenu QCheckBox, QFrame#graphMenu QWidget#graphMenuClear,
QScrollArea#graphMenuClear > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QFrame#graphMenu QLabel#graphMenuLabel {
    font-size: 14px;
}
QCheckBox#graphCheck {
    border: 2px solid transparent;
    border-radius: 8px;
    padding: 4px 8px 4px 4px;
    spacing: 10px;
    font-size: 14px;
}
QCheckBox#graphCheck:focus {
    border-color: $accent;
}
QCheckBox#graphCheck::indicator {
    width: 18px;
    height: 18px;
    border: 1px solid $text_muted;
    border-radius: 5px;
    background-color: $window_bg;
}
QCheckBox#graphCheck::indicator:checked {
    border-color: $accent;
    background-color: $accent;
}
QFrame#graphMenu QLineEdit {
    background-color: $window_bg;
    border-radius: 10px;
    padding: 6px 10px;
}
QFrame#graphMenu QLineEdit:focus {
    border: 2px solid $accent;
    padding: 5px 9px;
}
QFrame#graphMenu QLineEdit[wrong="true"] {
    border: 2px solid $danger;
    padding: 5px 9px;
}
QFrame[role="notebookCard"] {
    background-color: $surface;
    border: 2px solid transparent;
    border-radius: 24px;
}
QFrame[role="notebookCard"]:hover {
    background-color: $surface_raised;
}
QFrame[role="notebookCard"]:focus {
    border-color: $accent;
}
QFrame[role="notebookCard"] QLabel {
    background-color: transparent;
}
QFrame[role="notebookCard"] QLabel[role="pill"] {
    background-color: $surface_raised;
    border-radius: 11px; /* under half the height, or Qt draws square corners */
    padding: 3px 10px;
    min-height: 17px;
    font-size: 12px;
}
QFrame[role="notebookCard"] QLabel[role="muted"] {
    font-size: 13px; /* well under the name, or the card looks crowded */
}
QLabel[role="cardTitle"] {
    font-size: 19px;
    font-weight: 600;
}
QFrame[role="notebookCard"] QLabel[role="cardTitle"] {
    font-size: 17px;
}
QToolButton[role="cardMenu"] {
    background-color: $surface_raised;
    border: none;
    border-radius: 8px;
}
QToolButton[role="cardMenu"]:hover, QToolButton[role="cardMenu"]:focus,
QToolButton[role="cardMenu"][open="true"] {
    background-color: $accent_soft;
}
QFrame#cardMenuPopup, QFrame#colourMenu {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 12px;
}
QFrame#cardMenuPopup {
    border-radius: 14px; /* its items' 8px + the 6px around them */
}
QFrame#colourMenu QLabel, QAbstractButton#colourDot {
    background-color: transparent;
}
QFrame#cardMenuPopup QFrame[role="separator"], QFrame#colourMenu QFrame[role="separator"],
QFrame#graphMenu QFrame[role="separator"] {
    background-color: $border;
    max-height: 1px;
    min-height: 1px;
}
QPushButton[role="menuItem"], QPushButton[role="menuItemDanger"] {
    background-color: transparent;
    text-align: left;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 7px 14px 7px 10px;
    font-size: 14px;
}
QPushButton[role="menuItemDanger"] {
    color: $danger;
}
QPushButton[role="menuItem"]:checked {
    color: $accent;
}
QPushButton[role="menuItem"]:hover, QPushButton[role="menuItem"]:focus {
    background-color: $accent_soft;
}
/* No fill keeps red text readable in every style: a red outline instead (task 7.9). */
QPushButton[role="menuItemDanger"]:hover, QPushButton[role="menuItemDanger"]:focus {
    background-color: transparent;
    border-color: $danger;
}
QMenu {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 14px;
    padding: 6px;
}
QMenu::item {
    padding: 7px 18px 7px 28px;
    border-radius: 8px;
}
QMenu::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QMenu::item:disabled {
    color: $text_muted;
}
QMenu::separator {
    height: 1px;
    background-color: $border;
    margin: 4px 8px;
}
QMenu::section {
    color: $text_muted;
    padding: 4px 10px;
}
QLabel[role="readerTitle"] {
    font-size: 30px;
    font-weight: 600;
    border-bottom: 2px solid $text;
    padding-bottom: 2px;
}
QLabel[role="readerTitle"][renamable="true"]:hover,
QLabel[role="readerTitle"][renamable="true"]:focus {
    border-bottom-color: $accent;
}
QLabel[role="pill"]:focus {
    border: 1px solid $accent;
}
QLabel[role="pill"]:disabled {
    color: $border;
}
QLineEdit#readerSearch {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: 24px;
    padding: 0 16px 0 10px;
    min-height: 46px;
    font-size: 15px;
}
QLineEdit#readerSearch:focus {
    border-color: $accent;
}
QLineEdit#readerSearch:disabled {
    color: $text_muted;
}
QLabel#matchCount {
    font-size: 14px;
    padding: 0 4px;
}
QToolButton[role="iconRound"]:disabled {
    background-color: $surface;
}
QWidget#readerHeader, QWidget#searchTail {
    background-color: transparent;
}
QLabel#searchCount, QLabel#studyCount {
    background-color: transparent;
    font-size: 14px;
}
QToolButton[role="searchStep"] {
    background-color: $surface_raised;
    border: none;
    border-radius: 13px;
}
QToolButton[role="searchStep"]:hover, QToolButton[role="searchStep"]:focus {
    background-color: $accent_soft;
}
QToolButton[role="searchStep"]:disabled {
    background-color: transparent;
}
QToolButton[role="headerEdit"] {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: 24px;
    padding: 0 10px 0 14px;
    font-size: 14px;
    font-weight: 600;
}
QToolButton[role="headerEdit"][compact="true"] {
    padding: 0;
}
QToolButton[role="headerEdit"]:hover, QToolButton[role="headerEdit"]:focus {
    background-color: $accent_soft;
}
QToolButton[role="headerEdit"][saved="true"] {
    color: $accent;
}
QToolButton[role="headerEdit"][active="true"] {
    background-color: $accent;
    color: $on_accent;
}
QToolButton[role="headerEdit"][active="true"]:hover,
QToolButton[role="headerEdit"][active="true"]:focus {
    border: 2px solid $text;
    padding: 0 8px 0 12px;
}
QToolButton[role="headerEdit"][active="true"][compact="true"]:hover,
QToolButton[role="headerEdit"][active="true"][compact="true"]:focus {
    padding: 0;
}
QToolButton[role="headerEdit"]:disabled {
    background-color: $surface;
    color: $text_muted;
}
QToolButton[role="iconSmall"] {
    background-color: transparent;
    border: none;
    border-radius: 18px;
}
QToolButton[role="iconSmall"]:hover, QToolButton[role="iconSmall"]:focus {
    background-color: $surface_raised;
}
QFrame#editBar {
    background-color: $toolbar_bg;
    border: 1px solid $toolbar_border;
    border-radius: 24px;
}
QFrame#editBar QWidget#toolRow, QFrame#editBar QLabel {
    background-color: transparent;
}
QFrame#editBar QPushButton {
    border-radius: 16px;
    min-height: 20px;
    padding: 8px 18px;
    font-size: 14px;
}
QFrame#editStatusBanner {
    background-color: $surface_raised;
    border: 1px solid $border;
    border-radius: 12px;
}
QLabel#editStatus {
    color: $text_muted;
    font-size: 13px;
}
QLabel#selectedCount {
    background-color: $accent_soft;
    color: $accent;
    border: 1px solid $toolbar_border;
    border-radius: 16px;
    padding: 6px 16px;
    font-size: 14px;
    font-weight: 500;
}
QFrame#toolbarDivider {
    background-color: $border;
}
QToolButton#toolbarDropdown {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: 16px;
    padding: 7px 12px;
    font-size: 14px;
}
QToolButton#toolbarInsert {
    background-color: $surface_raised;
    border-radius: 16px;
}
QToolButton#toolbarDropdown:hover, QToolButton#toolbarInsert:hover {
    background-color: $border;
}
QToolButton#toolbarDropdown:disabled, QToolButton[role="iconSmall"]:disabled {
    color: $text_muted;
}
QToolButton#toolbarDropdown::menu-indicator {
    image: none;
}
QFrame#popover {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 16px;
}
QLabel#popoverTitle {
    color: $text_muted;
    font-size: 15px;
}
QPushButton#popoverItem {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: 10px;
    padding: 9px 16px;
    min-width: 150px;
    text-align: left;
    font-size: 15px;
}
QPushButton#popoverItem:hover, QPushButton#popoverItem:focus {
    background-color: $border;
}
QFrame#equationEditor {
    background-color: $surface_sunken;
    border: 1px solid $accent;
    border-radius: 16px;
}
QPlainTextEdit#equationSource {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 2px 4px;
}
QPlainTextEdit#equationSource:focus {
    border-color: $accent;
}
QLabel#equationHint {
    color: $text_muted;
    font-size: 12px;
}
QLabel#symbolSection {
    color: $text_muted;
    font-size: 13px;
}
QListWidget#symbolGrid, QListWidget#symbolRecent {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 12px;
    padding: 4px;
    outline: none;
}
QListWidget#symbolGrid:focus, QListWidget#symbolRecent:focus {
    border-color: $accent;
}
QListWidget#symbolGrid::item, QListWidget#symbolRecent::item {
    color: $text;
    border-radius: 8px;
}
QListWidget#symbolGrid::item:hover, QListWidget#symbolRecent::item:hover {
    background-color: $surface_raised;
}
QListWidget#symbolGrid::item:selected, QListWidget#symbolRecent::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QPushButton#symbolGroup {
    background-color: $surface_raised;
    color: $text;
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 13px;
}
QPushButton#symbolGroup:hover {
    background-color: $border;
}
QPushButton#symbolGroup:focus {
    border-color: $accent;
}
QPushButton#symbolGroup:checked {
    background-color: $accent_soft;
    border-color: $accent;
}
QToolButton#swatch {
    border: 2px solid transparent;
    border-radius: 15px;
}
QToolButton#swatch[shape="square"] {
    border-radius: 6px;
}
QToolButton#swatch:hover, QToolButton#swatch:focus {
    border-color: $text;
}
QLineEdit#titleEdit {
    background-color: transparent;
    font-size: 30px;
    font-weight: 600;
    border: none;
    border-bottom: 2px solid $accent;
    border-radius: 0;
    padding: 0 0 2px 0;
}
QTextEdit#inlineEditor, QTextEdit#inlineEditor > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
    border: none;
}
QToolButton[role="sidebarAdd"] {
    background-color: $accent;
    border: none;
    border-radius: 8px;
}
QToolButton[role="sidebarAdd"]:hover, QToolButton[role="sidebarAdd"]:focus {
    border: 2px solid $text;
}
QToolButton[role="sidebarAdd"]::menu-indicator {
    image: none;
    width: 0;
}
QFrame#chapterSidebar, QFrame#readerPanel {
    border-radius: 24px;
}
QFrame#chapterSidebar #sidebarList, QFrame#readerPanel QStackedWidget,
QFrame#readerPanel #noteView, QFrame#readerPanel #noteContent,
QFrame#readerPanel #readerEmptyState, QFrame#readerPanel #readerEmptyState > QLabel {
    background-color: transparent;
}
QFrame#dropIndicator {
    background-color: $accent;
    border-radius: 1px;
}
QLabel[role="sidebarTitle"] {
    color: $text_muted;
    font-size: 13px;
    font-weight: 600;
    padding: 8px 2px 0 2px;
}
QToolButton[role="sidebarToggle"] {
    background-color: $surface_raised;
    border: none;
    border-radius: 8px;
}
QToolButton[role="sidebarToggle"]:hover, QToolButton[role="sidebarToggle"]:focus {
    background-color: $accent_soft;
}
QFrame[role="sidebarNote"] {
    background-color: transparent;
    border-radius: 16px;
}
QFrame[role="sidebarNote"]:hover, QFrame[role="sidebarNote"]:focus {
    background-color: $surface_raised;
}
QFrame[role="sidebarNote"][current="true"] {
    background-color: $accent_soft;
}
QLabel[role="sidebarNoteText"], QTextEdit#sidebarRename {
    background-color: transparent;
    color: $text;
    padding: 2px 0;
    font-size: 15px;
    font-weight: 600;
}
QLabel[role="sidebarNoteText"][current="true"] {
    color: $accent;
}
QTextEdit#sidebarRename {
    border: none;
    border-bottom: 2px solid $accent;
    border-radius: 0;
    padding: 0 0 2px 0;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QTextEdit#sidebarRename > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QToolButton[role="sidebarMenu"] {
    background-color: transparent;
    border: none;
    border-radius: 8px;
}
QToolButton[role="sidebarMenu"]:hover, QToolButton[role="sidebarMenu"]:focus,
QToolButton[role="sidebarMenu"][open="true"] {
    background-color: $surface;
}
QFrame[role="popup"] {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: 20px;
}
QLabel#customiseHead {
    color: $text_muted;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#slotReset {
    background-color: transparent;
    color: $accent;
    font-weight: 600;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 4px 10px;
}
QPushButton#slotReset:disabled {
    background-color: transparent;
    color: $text_muted;
}
QPushButton#slotReset:focus {
    border-color: $accent;
}
QLabel#customiseNotice {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 8px 12px;
}
QFrame[role="popup"] > QPushButton {
    border: 2px solid transparent;
    border-radius: 16px; /* under half the height, or Qt draws square corners */
    padding: 7px 18px;
}
QFrame[role="popup"] > QPushButton:focus {
    border-color: $accent;
}
QFrame[role="popup"] QLabel, QFrame[role="popup"] QScrollArea,
QFrame[role="popup"] #coverGrid, QFrame[role="popup"] #positionPanel {
    background-color: transparent;
}
QListWidget#movePickerList, QListWidget#historyList {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 12px;
    padding: 4px;
    outline: none;
}
QListWidget#movePickerList::item, QListWidget#historyList::item {
    border-radius: 8px;
    padding: 6px 8px;
}
QListWidget#movePickerList::item:hover, QListWidget#historyList::item:hover {
    background-color: $surface_raised;
}
QListWidget#movePickerList::item:selected, QListWidget#historyList::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QLabel[role="popupTitle"] {
    font-size: 20px;
    font-weight: 600;
}
QPushButton[role="dangerFilled"] {
    background-color: $danger;
    color: $on_accent;
}
QPushButton[role="choice"]:checked {
    background-color: $accent_soft;
    color: $text;
    border: 2px solid $accent;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
}
QScrollBar::handle:vertical {
    background: $border;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
}
QLabel#pageTitle {
    font-size: 26px;
    font-weight: 700;
}
QLabel#navGroupLabel, QLabel#pageGroupLabel {
    color: $text_muted;
    font-size: 11px;
    font-weight: 600;
}
QLabel#navGroupLabel {
    padding: 6px 10px 4px 10px;
}
QLabel#sectionLabel {
    font-size: 20px;
    font-weight: 600;
    padding-left: 16px;
}
QFrame#settingsSidebar {
    background-color: $surface;
    border-radius: 20px;
}
QFrame#settingsSidebar QScrollBar:vertical {
    background: $surface;
}
QFrame#settingsSidebar QScrollArea, QWidget#settingsNavContent,
QWidget#settingsCategoryEntry, QWidget#settingsSectionHolder, QLabel#navGroupLabel {
    background-color: transparent;
}
QTreeWidget#settingsSections {
    background-color: transparent;
    border: none;
    padding: 0px;
    outline: none;
    font-size: 13px;
}
QTreeWidget#settingsSections::item {
    border-radius: 6px;
    padding: 4px 4px;
}
QTreeWidget#settingsSections::item:hover {
    background-color: $surface_raised;
}
QTreeWidget#settingsSections::item:selected {
    background-color: $accent_soft;
}
QTreeWidget#settingsSections::branch {
    background-color: transparent;
}
QToolButton#settingsFold {
    background-color: transparent;
    border: none;
    border-radius: 6px;
}
QToolButton#settingsFold:hover {
    background-color: $surface_raised;
}
QLabel#navCount {
    color: $text_muted;
    background-color: $surface_raised;
    border-radius: 9px;
    padding: 1px 7px;
    font-size: 12px;
}
QLabel#fontPreview {
    color: $text_muted;
    font-size: 14px;
}
QLabel#languageName {
    font-size: 14px;
}
QLabel#languageSample {
    color: $text_muted;
    font-size: 16px;
}
QLabel#languageHint {
    color: $text_muted;
    font-size: 13px;
}
QLineEdit#settingsSearch {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: 22px;
    padding: 0 16px 0 10px;
    min-height: 42px;
    font-size: 15px;
}
QLineEdit#settingsSearch:focus {
    border-color: $accent;
}
QPushButton#settingsNav {
    background-color: transparent;
    color: $text;
    text-align: left;
    padding: 7px 12px 7px 8px;
    border: 2px solid transparent;
    border-radius: 17px;
    font-size: 14px;
}
QPushButton#settingsNav:hover {
    background-color: $surface_raised;
}
QPushButton#settingsNav:checked {
    background-color: $accent_soft;
    color: $accent;
    font-weight: 600;
}
QPushButton#settingsNav:focus, QPushButton#resetButton:focus {
    border-color: $accent;
}
QPushButton#resetButton {
    background-color: transparent;
    color: $danger;
    text-align: left;
    padding: 10px 18px;
    border: 2px solid transparent;
    border-radius: 16px;
    font-size: 14px;
}
QPushButton#resetButton:hover {
    background-color: $surface_raised;
}
QFrame#settingRow {
    background-color: $surface;
    border-radius: 6px;
}
QFrame#settingRow[place="first"] {
    border-top-left-radius: 22px;
    border-top-right-radius: 22px;
}
QFrame#settingRow[place="last"] {
    border-bottom-left-radius: 22px;
    border-bottom-right-radius: 22px;
}
QFrame#settingRow[place="only"] {
    border-radius: 22px;
}
QFrame#settingRow[match="current"] {
    background-color: $accent_soft;
    border-left: 3px solid $accent;
}
QFrame#settingRow QLabel, QFrame#settingRow #wallpaperControl, QFrame#settingRow #keyCaps,
QFrame#settingRow QWidget#settingTexts,
QFrame#settingRow QWidget#percentField, QFrame#settingRow QWidget#shortcutRecorder,
QFrame#settingRow QWidget#changelogPanel, QFrame#settingRow QWidget#versionValue,
QFrame#settingRow QFrame#stylePicker, QFrame#settingRow QWidget#accentPicker,
QFrame#settingRow QFrame#accentGap, QFrame#settingRow QWidget#accentNamePanel,
QFrame#settingRow QWidget#creditsPanel, QSlider#wallpaperSlider, QSlider#tintSlider,
QFrame#settingRow QWidget#cornerPicker,
QFrame#settingRow QWidget#notemateStrip, QFrame#settingRow QWidget#notemateSet,
QFrame#settingRow QWidget#notemateSide {
    background-color: transparent;
}
QLabel#notemateTileName, QLabel#notemateHint {
    color: $text_muted;
    font-size: 12px;
}
QLabel#notemateMore {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 10px;
    color: $text_muted;
    font-size: 18px;
    font-weight: 600;
}
QLabel#notemateTileName[main="true"] {
    color: $accent;
    font-weight: 600;
}
QLabel#accentName, QLabel#creditText {
    color: $text_muted;
    font-size: 13px;
}
QFrame#settingRow:disabled QLabel#settingTitle {
    color: $text_muted;
}
QLabel#settingTitle {
    font-size: 16px;
    font-weight: 500;
}
QLabel#settingDescription, QLabel#pageIntro, QLabel#sectionNote, QLabel#keyJoiner {
    color: $text_muted;
}
QLabel#settingDescription {
    font-size: 13px;
}
QLabel#settingDescription[warning="true"] {
    color: $danger;
}
QLabel#settingValue {
    color: $text_muted;
    font-size: 15px;
}
QPushButton#changelogButton:checked {
    background-color: $accent_soft;
}
QLabel#changelogTitle {
    font-size: 14px;
    font-weight: 600;
}
QLabel#changelogText {
    color: $text_muted;
    font-size: 13px;
}
QFrame#segmented {
    background-color: $surface_sunken;
    border-radius: 18px;
}
QPushButton#segment {
    background-color: transparent;
    color: $text;
    border: 2px solid transparent;
    border-radius: 14px;
    padding: 6px 16px;
}
QPushButton#segment:checked {
    background-color: transparent; /* a sliding pill shows the choice (task 7.8) */
    color: $accent;
    font-weight: 600;
}
QPushButton#segment:focus {
    border-color: $accent;
}
QLabel#keyCap {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 4px 10px;
    font-weight: 600;
}
QComboBox#settingCombo:focus, QSpinBox#percentInput:focus {
    border-color: $accent;
}
QSpinBox#percentInput {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 5px 10px;
    selection-background-color: $accent_soft;
}
QLabel#recordPrompt {
    color: $accent;
    font-weight: 600;
}
QPushButton#recordReset {
    background-color: transparent;
    border-radius: 14px;
    padding: 6px;
}
QPushButton#recordReset:hover {
    background-color: $surface_raised;
}
QSlider#wallpaperSlider::groove:horizontal,
QSlider#tintSlider::groove:horizontal {
    height: 6px;
    background: $surface_raised;
    border: none;
    border-radius: 3px;
}
QSlider#wallpaperSlider::add-page:horizontal,
QSlider#tintSlider::add-page:horizontal {
    background: $surface_raised;
    border: none;
    border-radius: 3px;
}
QSlider#wallpaperSlider::sub-page:horizontal,
QSlider#tintSlider::sub-page:horizontal {
    background: $accent;
    border: none;
    border-radius: 3px;
}
QSlider#wallpaperSlider::handle:horizontal,
QSlider#tintSlider::handle:horizontal {
    background: $accent;
    width: 18px;
    height: 18px;
    margin: -6px 0;
    border-radius: 9px;
}
QSlider#wallpaperSlider::handle:horizontal:focus,
QSlider#tintSlider::handle:horizontal:focus {
    border: 3px solid $text;
}
QWidget#cornerScreen {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 8px;
}
QToolButton#cornerButton {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: 4px;
}
QToolButton#cornerButton:checked {
    background-color: $accent_soft;
    border-color: $accent;
}
QToolButton#cornerButton:focus {
    border-color: $text;
}
QToolButton#cornerButton:disabled {
    background-color: $surface;
}
QFrame[role="dropzone"][dragging="true"] {
    background-color: $accent_soft;
    border-color: $accent;
}
QFrame#pdfDropZone QLabel, QToolButton#dropArrow, QToolButton#helpButtonIcon {
    background-color: transparent;
    border: none;
}
QLabel#dropText {
    font-size: 16px;
}
QPushButton#helpLink {
    background-color: transparent;
    color: $accent;
    text-decoration: underline;
    padding: 2px 2px;
    font-size: 15px;
}
QPushButton#helpLink:hover {
    color: $text;
}
QFrame#hoistBar {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 12px;
}
QPushButton#hoistCrumb {
    background-color: transparent;
    color: $accent;
    border: none;
    padding: 4px 6px;
    font-size: 14px;
}
QPushButton#hoistCrumb:hover, QPushButton#hoistCrumb:focus {
    background-color: $surface_raised;
    border-radius: 8px;
    color: $text;
}
QFrame#hoistBar QLabel {
    background-color: transparent;
    font-size: 14px;
}
QFrame#hoistBar QLabel#hoistOutside {
    color: $text_muted;
    font-size: 13px;
}
QLabel#hoistCurrent {
    font-weight: 600;
    padding: 4px 6px;
}
QFrame#practiceBanner {
    background-color: $accent_soft;
    border: 1px solid $border;
    border-radius: 14px;
}
QFrame#practiceBanner QLabel {
    background-color: transparent;
    color: $text;
}
QLabel#practiceTitle {
    font-size: 14px;
    font-weight: 600;
}
QLabel#practiceText {
    font-size: 13px;
}
QFrame#tipBanner, QFrame#leftOutBanner, QFrame#saveBanner, QFrame#cardNotice,
QFrame#reviewNotice, QFrame#boxNotice {
    background-color: $accent_soft;
    border: 1px solid $border;
    border-radius: 12px;
}
QFrame#tipBanner QLabel, QFrame#leftOutBanner QLabel, QFrame#saveBanner QLabel,
QFrame#cardNotice QLabel, QFrame#reviewNotice QLabel, QFrame#boxNotice QLabel {
    background-color: transparent;
    color: $text;
    font-size: 13px;
}
QFrame#editingGuide, QFrame#historyPanel {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 20px;
}
QFrame#sidebarOutline {
    background-color: transparent;
}
QTreeWidget#outlineTree {
    background-color: transparent;
    border: none;
    padding: 0px;
    outline: none;
    font-size: 14px;
}
QTreeWidget#outlineTree::item {
    border-radius: 6px;
    padding: 5px 4px;
}
QTreeWidget#outlineTree::item:hover {
    background-color: $surface_raised;
}
QTreeWidget#outlineTree::item:selected {
    background-color: $accent_soft;
}
QTreeWidget#outlineTree::branch {
    background-color: transparent;
}
QFrame#editingGuide QWidget#editingGuideBody, QFrame#editingGuide QWidget#helpButtonChip {
    background-color: transparent;
}
QLabel#helpPanelTitle {
    font-size: 18px;
    font-weight: 600;
}
QLabel#helpGroupTitle {
    color: $accent;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#helpRowText {
    font-size: 13px;
}
QLabel#helpRowLabel {
    font-size: 13px;
    font-weight: 700;
}
QLabel#helpRowDescription {
    color: $text_muted;
    font-size: 12px;
}
QFrame#editingGuide QWidget#helpTwoLineRow {
    background-color: transparent;
}
QLabel#helpButtonName {
    color: $text_muted;
    font-size: 12px;
}
QFrame#editingGuide QLabel#keyCap, QFrame#shortcutsPopup QLabel#keyCap {
    background-color: $surface_sunken;
    padding: 2px 7px;
    font-size: 12px;
}
QFrame#shortcutsPopup QScrollArea, QFrame#shortcutsPopup QWidget#shortcutsBody,
QFrame#shortcutsPopup QLabel, QFrame#shortcutsPopup #keyCaps {
    background-color: transparent;
}
QFrame#libraryIntro QLabel {
    background-color: transparent;
}
QLabel#introTitle {
    font-size: 20px;
    font-weight: 600;
}
QFrame#viewModes {
    background-color: $surface_raised;
    border-radius: 24px;
}
QToolButton[role="viewMode"] {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: 20px;
}
QToolButton[role="viewMode"]:hover {
    background-color: $accent_soft;
}
QToolButton[role="viewMode"]:focus {
    border-color: $accent;
}
QToolButton[role="viewMode"]:checked {
    background-color: transparent; /* a sliding pill shows the view (task 7.8) */
}
QSplitter#readerSplit::handle {
    background-color: transparent;
    border-radius: 3px;
    margin: 40px 5px; /* DIVIDER_SIDE_MARGIN in reader_screen.py */
}
QSplitter#readerSplit::handle:hover, QSplitter#readerSplit::handle:pressed {
    background-color: $border;
}
QFrame#pdfPane QScrollArea#pdfPageArea, QWidget#pdfViewport {
    background-color: $surface_sunken;
    border-radius: 12px;
}
QScrollArea#pdfPageArea:focus {
    border: 2px solid $accent;
}
QWidget#pdfCanvas {
    background-color: transparent;
    qproperty-paperColour: $surface;
    qproperty-edgeColour: $border;
}
QMenu#pdfCropMenu::item {
    padding: 7px 18px 7px 6px;
}
QLabel#pdfCropWarning, QLabel#pdfCropWarning:disabled {
    color: $danger;
    font-weight: 600;
    padding: 6px 12px;
}
QLabel#pdfCropNote {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 8px 14px;
    font-size: 13px;
}
QWidget#pdfCropOverlay {
    background-color: transparent;
    qproperty-boxColour: $accent;
}
QWidget#pdfToolbar, QWidget#pdfToolGroup {
    background-color: transparent;
}
QLineEdit#pdfPageBox {
    border-radius: 12px;
    padding: 3px 6px;
}
QLabel#pdfZoom, QLabel#pdfMessage {
    color: $text_muted;
    font-size: 13px;
}
QToolButton[role="iconSmall"]:checked {
    background-color: $accent_soft;
}
QToolButton[role="iconSmall"]::menu-indicator {
    image: none;
    width: 0;
}
"""
)


_GLASS_TOKENS: Final = ("window_bg", "surface", "surface_sunken", "surface_raised")

# Over a wallpaper, these float above the page: menus are windows of their own (a see-
# through one would show black behind) and pop-ups need a solid surface.
_GLASS_SOLID = Template(
    """
QToolTip {
    background-color: $surface_raised;
}
QMenu, QComboBox QAbstractItemView, QFrame#cardMenuPopup, QFrame#colourMenu,
QFrame#popover, QFrame#dayPicker, QFrame[role="popup"] {
    background-color: $surface;
}
QLabel[role="screenTitle"] {
    background-color: $glass_surface;
    border-radius: 20px;
    padding: 4px 16px;
}
QLabel#libraryNoMatch, QPushButton#chipsClearFilters, QLabel#noteResultsHeading,
QLabel#noteResultsEnd {
    background-color: $glass_surface;
    border-radius: 15px;
    padding: 5px 14px;
}
QLineEdit#titleEdit {
    background-color: $glass_surface;
    border-top-left-radius: 16px;
    border-top-right-radius: 16px;
    padding: 2px 14px 2px 14px;
}
"""
)


def _rgba(colour: str, alpha: float) -> str:
    red, green, blue = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return f"rgba({red}, {green}, {blue}, {round(alpha * 255)})"


# Task 7.9: the student's panel colours (``ThemeTokens.panels``), over the style's.
_PANEL_RULES: Final = {
    "rail": "QFrame#sideRail",
    "sidebar": "QFrame#chapterSidebar",
    "page": "QFrame#readerPanel",
    "pdf": "QFrame#pdfPane",
    "pdf_area": "QFrame#pdfPane QScrollArea#pdfPageArea, QFrame#pdfPane QWidget#pdfViewport",
}


def _panel_rules(tokens: ThemeTokens, glass: bool) -> str:
    rules = []
    for panel, colour in tokens.panels:
        selector = _PANEL_RULES.get(panel)
        if selector is not None:
            value = _rgba(colour, GLASS_ALPHA) if glass else colour
            rules.append(f"{selector} {{\n    background-color: {value};\n}}\n")
    return "".join(rules)


def build_qss(tokens: ThemeTokens, *, glass: bool = False) -> str:
    """Return the full QSS for ``tokens``. Raises KeyError on an unknown placeholder.

    ``glass`` is the style sheet of a screen with a wallpaper behind it: plain containers
    are see-through, and the theme's surfaces (cards, the sidebar, the toolbar, the
    reading column, fields) let only a little of the picture through (``GLASS_ALPHA``),
    so no text sits on the bare picture. Screen headers get a surface of their own."""
    colours = tokens.colours()
    values = {**colours, "base_bg": colours["window_bg"]}
    if not glass:
        return _QSS_TEMPLATE.substitute(values) + _panel_rules(tokens, glass)
    for name in _GLASS_TOKENS:
        values[name] = _rgba(colours[name], GLASS_ALPHA)
    values["base_bg"] = "transparent"
    values["glass_surface"] = values["surface"]
    sheet = _QSS_TEMPLATE.substitute(values) + _GLASS_SOLID.substitute(values | colours)
    return sheet + _panel_rules(tokens, glass)
