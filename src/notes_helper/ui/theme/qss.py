"""Build the application style sheet from theme tokens."""

from __future__ import annotations

import re
from string import Template
from typing import Final

from notes_helper.core import design_scale
from notes_helper.core.theme_styles import GLASS_ALPHA
from notes_helper.ui.theme.tokens import ThemeTokens

# ``$token`` placeholders are filled from ThemeTokens; no colour literals belong here. Nor do
# corners and text sizes: ``$corner_small`` and ``$size_body`` are on the app's one scale
# (``core/design_scale.py``), and ``$round_40`` is the corner of a pill 40 px high.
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
    border-radius: $corner_small;
    padding: 5px 8px;
    font-size: $size_hint;
}
QLabel[role="muted"] {
    color: $text_muted;
    font-size: $size_hint;
}
QLabel[role="title"] {
    font-size: $size_title;
    font-weight: 600;
}
QLabel[role="error"] {
    color: $danger;
}
QFrame[role="card"] {
    background-color: $surface;
    border-radius: $corner_panel;
}
QFrame[role="card"] QLabel {
    background-color: transparent;
}
QFrame[role="dropzone"] {
    background-color: $surface_sunken;
    border: 2px dashed $border;
    border-radius: $corner_large;
}
QComboBox {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: $corner_medium;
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
    border-radius: $corner_medium;
    padding: 6px;
    outline: none;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QComboBox QAbstractItemView::item {
    min-height: 30px;
    padding: 0 10px;
    border-radius: $corner_small;
}
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QProgressBar {
    background-color: $surface_sunken;
    border: none;
    border-radius: $round_8;
    max-height: 8px;
}
QProgressBar::chunk {
    background-color: $accent;
    border-radius: $round_8;
}
QPushButton:disabled, QPushButton[role="primary"]:disabled {
    background-color: $surface_raised;
    color: $text_muted;
}
QPushButton {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: $corner_medium;
    padding: 6px 14px;
}
QPushButton#studyToggle {
    background-color: transparent;
}
QPushButton#studyToggle:hover {
    background-color: $surface_raised;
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
    border-radius: $corner_medium;
    padding: 6px 12px;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QFrame[role="panel"] {
    background-color: $surface;
    border-radius: $corner_large;
}
QFrame[role="panel"] QLabel, QFrame[role="panel"] QScrollArea,
QFrame[role="panel"] #removedList, QFrame[role="panel"] #removedGroupBody {
    background-color: transparent;
}
QLabel[role="panelTitle"] {
    font-size: $size_body;
    font-weight: 600;
}
QTreeWidget {
    background-color: $surface_sunken;
    color: $text;
    border: none;
    border-radius: $corner_medium;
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
QFrame[role="removedGroup"] {
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QPushButton[role="removedGroupHeader"] {
    background-color: transparent;
    border: 1px solid transparent;
    font-weight: 600;
    text-align: left;
    padding: 3px 4px;
}
QPushButton[role="removedGroupHeader"]:focus {
    border-color: $accent;
}
QFrame[role="removedRow"] {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: $corner_medium;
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
    border-radius: $round_40;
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
    font-size: $size_screen;
    font-weight: 600;
}
QLabel[role="count"] { /* beside a title: plain text, no pill (task 9.30) */
    background-color: transparent;
    color: $text_muted;
    border: 1px solid transparent;
    border-radius: $corner_small;
    padding: 4px 5px;
    font-size: $size_body;
}
QLabel[role="count"]:focus {
    border-color: $accent;
}
QLabel#noteResultsHeading {
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#noteResultsCount {
    background-color: transparent;
    color: $text_muted;
    padding: 4px 0;
    font-size: $size_hint;
}
QLabel#noteResultsEnd {
    font-size: $size_body;
}
QFrame#noteResultCard {
    background-color: $surface;
    border-radius: $corner_large;
}
QLabel#noteResultTitle {
    background-color: transparent;
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#noteResultNotebook {
    background-color: $accent_soft;
    color: $accent;
    border-radius: $round_26;
    padding: 0 11px;
    font-size: $size_hint;
}
QWidget#noteResult {
    font-size: $size_body;
}
QLineEdit#notebookSearch {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: $round_48;
    padding: 0 16px 0 8px;
    min-height: 46px;
    font-size: $size_body;
}
QLineEdit#notebookSearch:focus {
    border-color: $accent;
}
/* Filled only under the mouse or with the keyboard on it, which also gets a ring (task 9.30). */
QToolButton[role="iconRound"] {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: $round_48;
}
QToolButton[role="iconRound"]:hover {
    background-color: $surface_raised;
}
QToolButton[role="iconRound"]:focus {
    background-color: $surface_raised;
    border-color: $accent;
}
QToolButton[role="iconRound"][floating="true"] {
    background-color: $surface_raised;
}
QToolButton[role="iconRound"][floating="true"]:hover,
QToolButton[role="iconRound"][floating="true"]:focus {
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
    border-radius: $round_48;
    padding: 0 26px;
    min-height: 48px;
    font-size: $size_body;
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
    border-radius: $round_48;
    padding: 0 22px;
    min-height: 44px;
    font-size: $size_body;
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
    border-radius: $corner_medium;
    padding: 0 4px 0 0;
    font-size: $size_screen;
}
QPushButton#workshopCrumb:hover {
    background-color: $surface_raised;
}
QPushButton#workshopCrumb:focus {
    border-color: $accent;
}
QLabel#workshopSeparator {
    color: $text_muted;
    font-size: $size_screen;
}
QFrame#workshopTools {
    background-color: $surface_raised;
    border-radius: $round_48;
}
QToolButton[role="workshopTool"] {
    background-color: transparent; /* a sliding pill shows the tool in use */
    border: 2px solid transparent;
    border-radius: $round_40;
    padding: 0 20px;
    font-size: $size_body;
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
    border-radius: $corner_large;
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
    font-size: $size_body;
}
QPushButton#workshopRow QLabel[role="cardTitle"] {
    font-size: $size_heading;
}
QPushButton#workshopRow QLabel#workshopTile {
    background-color: $accent_soft;
    color: $accent;
    border-radius: $corner_medium;
    font-size: $size_heading;
    font-weight: 600;
}
QPushButton#workshopRow QLabel#workshopTile[long="true"] {
    font-size: $size_body;
}
QFrame#workshopEmpty QLabel#workshopEmptyTitle {
    font-size: $size_heading;
    font-weight: 600;
}
QFrame#workshopEmpty QLabel#workshopEmptyIcon {
    background-color: $surface_raised;
    border-radius: $round_72;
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
    border-radius: $round_44;
}
QFrame#rescheduleStrip QLabel {
    background-color: transparent;
    font-size: $size_body;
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
    font-size: $size_body;
}
QFrame#cardNoteRow QLabel[role="cardTitle"] {
    font-size: $size_heading;
}
QPushButton#workshopRow QLabel[role="duePill"], QFrame#cardNoteRow QLabel[role="duePill"] {
    background-color: $accent_soft;
    color: $accent;
    border-radius: $round_28;
    padding: 4px 14px;
    min-height: 20px;
    font-size: $size_body;
    font-weight: 600;
}
QFrame#cardNoteRow {
    background-color: $surface;
    border-radius: $corner_large;
}
QPushButton#drillButton, QPushButton#openInNote, QPushButton#noticeButton,
QPushButton#rescheduleUndo {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $round_36;
    padding: 0 18px;
    min-height: 34px;
    font-size: $size_body;
    font-weight: 600;
}
QPushButton#noticeButton {
    border-radius: $round_28;
    padding: 0 14px;
    min-height: 26px;
    font-size: $size_hint;
}
QPushButton#rescheduleUndo {
    border-radius: $round_36;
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
    border-radius: $corner_panel;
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
    border-radius: $round_42; /* narrower than its height, or Qt drops the rounding */
}
QLabel#boxTitle, QWidget#boxNothing QLabel#workshopEmptyTitle {
    font-size: $size_heading;
    font-weight: 600;
}
QFrame#boxCard QLabel[role="muted"] {
    font-size: $size_body;
}
QFrame#boxLine {
    background-color: $border;
}
QLineEdit#boxSearch {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $round_40;
    padding: 0 10px;
    min-height: 38px;
    font-size: $size_body;
}
QLineEdit#boxSearch:focus {
    border-color: $accent;
}
QComboBox#boxFilter {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $round_40;
    padding: 0 10px 0 14px;
    min-height: 36px;
    font-size: $size_body;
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
    font-size: $size_hint;
    font-weight: 600;
}
QPushButton#boxSort {
    background-color: transparent;
    color: $text_muted;
    border: 2px solid transparent;
    border-radius: $corner_medium;
    padding: 3px 8px;
    font-size: $size_hint;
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
    border-radius: $round_36;
    padding: 0 14px;
    min-height: 32px;
    font-size: $size_body;
    font-weight: 600;
}
QPushButton#boxDay {
    background-color: $accent_soft;
    color: $accent;
    border-radius: $round_40;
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
    border-radius: $corner_large;
}
QFrame#dayPicker QLabel, QWidget#monthGrid {
    background-color: transparent;
}
QLabel#dayPickerMonth {
    font-size: $size_body;
    font-weight: 600;
}
QPushButton[role="plainLarge"]:disabled {
    color: $text_muted;
}
QFrame#reviewCard {
    background-color: $surface;
    border: 2px solid transparent;
    border-radius: $corner_panel;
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
    border-radius: $corner_medium;
    padding: 3px 11px;
    font-size: $size_hint;
    font-weight: 600;
}
QFrame#reviewCard QLabel#practiceChip {
    background-color: $surface_raised;
}
QPushButton#gradeButton {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $corner_large;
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
    border-radius: $corner_small;
    font-size: $size_hint;
    font-weight: 600;
}
QFrame#workshopEmpty QLabel#keyCap {
    padding: 3px 9px;
}
QLabel#gradeName {
    font-size: $size_heading;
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
    border-radius: $corner_large;
}
QFrame#gradeCount QLabel#gradeName {
    font-size: $size_body;
}
QLabel#gradeNumber, QLabel#reviewEndTitle {
    font-size: $size_title;
    font-weight: 600;
}
QLabel#missedTitle {
    font-size: $size_body;
    font-weight: 600;
}
QLabel#missedText {
    font-size: $size_body;
    font-weight: 600;
}
QFrame#reviewEnd QLabel#workshopEmptyIcon {
    background-color: $accent_soft;
    border-radius: $round_64;
}
QWidget#workshopChips, QWidget#boardBar {
    background-color: transparent;
}
QPushButton#workshopChip {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $corner_medium;
    padding: 0 14px;
    min-height: 34px;
    font-size: $size_body;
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
    border-radius: $corner_panel;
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
    border-radius: $corner_large;
}
QLineEdit#boardName {
    background-color: $window_bg;
    color: $text;
    border: 2px solid $accent;
    border-radius: $corner_medium;
    padding: 2px 10px;
    font-size: $size_screen;
    font-weight: 600;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QToolButton#boardTool {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $round_40;
    padding: 0 6px;
    font-size: $size_body;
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
    font-size: $size_heading;
    font-weight: 600;
}
QPlainTextEdit#boardCardEditor {
    background-color: $window_bg;
    color: $text;
    border: 2px solid $accent;
    border-radius: $corner_medium;
    padding: 0;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QFrame#boardLineBar {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QLineEdit#boardLineLabel {
    background-color: $window_bg;
    border: 2px solid $border;
    border-radius: $corner_medium;
    padding: 4px 9px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit#boardLineLabel:focus {
    border-color: $accent;
}
QToolButton#boardLineButton {
    border: 2px solid transparent;
    border-radius: $round_34;
}
QToolButton#boardLineButton:focus {
    border-color: $accent;
}
QFrame#boardPanel {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: $corner_panel;
}
QTreeWidget#boardRows {
    background-color: transparent;
    padding: 0;
    outline: none;
    font-size: $size_body;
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
    border-radius: $corner_tiny;
    background-color: $window_bg;
}
QTreeWidget#boardRows::indicator:checked {
    border-color: $accent;
    background-color: $accent;
}
QLabel#boardEditingNote {
    background-color: $accent_soft;
    border: 1px solid $border;
    border-radius: $corner_medium;
    padding: 8px 12px;
    font-size: $size_hint;
}
QFrame#graphPanel {
    background-color: $surface;
    border-radius: $corner_panel;
}
QFrame#graphRow, QFrame#graphPanel QLabel, QFrame#graphPanel QWidget#graphClear,
QFrame#graphPopup QWidget#graphClear, QScrollArea#graphLines,
QScrollArea#graphLines > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QToolButton#graphRound {
    border-radius: $round_40;
}
QFrame#graphMode {
    background-color: $surface_raised;
    border-radius: $round_40;
}
QPushButton#graphModeButton {
    background-color: transparent; /* a sliding pill shows the side in use */
    border: 2px solid transparent;
    border-radius: $round_34;
    padding: 0;
    font-size: $size_body;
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
    border-radius: $corner_small;
    padding: 0 2px;
    font-size: $size_hint;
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
    font-size: $size_hint;
    padding-bottom: 6px;
}
QLabel#graphShadeNote {
    color: $text_muted;
    font-size: $size_hint;
    padding: 2px 0 6px 0;
}
QFrame#graphPanel QLabel#graphFit {
    color: $text;
    padding: 0 0 6px 0;
}
QFrame#graphPanel QLabel#graphUnit {
    color: $text_muted;
}
QFrame#graphPanel QLabel#graphCount {
    background-color: $surface;
    color: $text_muted;
    border-radius: $corner_small;
    font-size: $size_hint;
    padding: 2px 8px;
}
QPushButton#graphAdd {
    background-color: transparent;
    color: $accent;
    border: 2px solid transparent;
    border-radius: $round_28;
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
QPushButton#graphAdd[list="true"] {
    padding-right: 42px;
}
QPushButton#graphAdd[open="true"] {
    background-color: $accent_soft;
    border-color: $accent;
}
QLabel#graphExamplesTitle {
    color: $text_muted;
    font-weight: 600;
}
QPlainTextEdit#graphCode {
    background-color: $window_bg;
    color: $text;
    border: 2px solid $border;
    border-radius: $corner_medium;
    padding: 10px 6px 10px 2px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QPlainTextEdit#graphCode:focus {
    border-color: $accent;
}
QLabel#graphProblem {
    color: $danger;
    font-size: $size_body;
    font-weight: 600;
}
QLabel#graphNote {
    color: $text_muted;
    font-size: $size_hint;
}
QLabel#graphKeysHint {
    background-color: $surface_raised;
    color: $text;
    border-radius: $round_34;
    padding: 8px 18px;
    font-size: $size_hint;
}
QPushButton#graphButton {
    border: 2px solid transparent;
    border-radius: $round_40;
    padding: 0 18px;
    font-size: $size_body;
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
    border-radius: $round_8;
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
    border-radius: $corner_medium;
}
QLineEdit#chartCell {
    background-color: $surface_sunken;
    border: 2px solid $surface_sunken;
    border-radius: 0;
    padding: 0 9px;
    font-size: $size_body;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QLineEdit#chartCell[head="true"] {
    background-color: $surface_raised;
    border-color: $surface_raised;
    font-weight: 600;
}
QLineEdit#chartCell[corner="top-left"] {
    border-top-left-radius: $corner_medium;
}
QLineEdit#chartCell[corner="top-right"] {
    border-top-right-radius: $corner_medium;
}
QLineEdit#chartCell[corner="bottom-left"] {
    border-bottom-left-radius: $corner_medium;
}
QLineEdit#chartCell[corner="bottom-right"] {
    border-bottom-right-radius: $corner_medium;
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
    border-radius: $round_36;
    padding: 0 14px 0 12px;
    font-size: $size_body;
    font-weight: 600;
}
QPushButton#chartButton:focus {
    border-color: $accent;
}
QLabel#chartMessage {
    font-size: $size_body;
}
QLabel#chartHint {
    color: $text_muted;
    font-size: $size_hint;
}
QFrame#diagramTools {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $round_46;
}
QToolButton#diagramTool {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: $round_40;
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
QToolButton#diagramTool[menu="true"] {
    padding-right: 14px; /* its small arrow is drawn there */
}
QFrame#diagramChoices:disabled QPushButton#graphModeButton {
    color: $text_muted;
}
QPushButton#diagramFree {
    border: 2px solid transparent;
    border-radius: $round_36;
    padding: 0 14px;
    font-size: $size_body;
    font-weight: 600;
}
QPushButton#diagramFree:hover {
    background-color: $accent_soft;
}
QPushButton#diagramFree:focus {
    border-color: $accent;
}
QMenu#diagramMenu::item {
    min-width: 246px;
    padding: 8px 18px 28px 12px; /* what to click is under the name */
}
QMenu#diagramMenu::icon {
    padding-left: 10px;
}
QFrame#diagramRule {
    background-color: $border;
    border: none;
}
QListWidget#diagramList {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: $corner_medium;
    padding: 4px;
    outline: none;
}
QListWidget#diagramList:focus {
    border-color: $accent;
}
QListWidget#diagramList::item {
    border-radius: $corner_small;
}
QListWidget#diagramList::item:hover {
    background-color: $surface_raised;
}
QListWidget#diagramList::item:selected {
    background-color: $accent_soft;
}
QFrame#diagramChoices {
    background-color: $surface_raised;
    border-radius: $round_36;
}
QFrame#diagramChoices QPushButton#graphModeButton {
    border-radius: $round_30;
}
QToolButton#diagramDelete {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $round_36;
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
    font-size: $size_body;
    font-weight: 600;
}
QLabel#diagramTitle {
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#diagramLost {
    color: $text;
    font-size: $size_hint;
}
QLabel#diagramWrong {
    color: $danger;
    font-size: $size_hint;
}
QLineEdit#diagramField {
    background-color: $window_bg;
    border: 2px solid $border;
    border-radius: $corner_medium;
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
    border-radius: $round_40;
}
QFrame#graphUndo QPushButton#graphAdd {
    border-radius: $round_32;
}
QLineEdit#graphSearch {
    background-color: $window_bg;
    border-radius: $round_44;
    font-size: $size_body;
}
QLineEdit#graphSearch:focus {
    border: 2px solid $accent;
}
QLineEdit#pageLinkField {
    background-color: $window_bg;
    border-radius: $corner_medium;
    padding: 6px 10px;
}
QLineEdit#pageLinkField:focus {
    border: 2px solid $accent;
    padding: 5px 9px;
}
QLabel#graphName {
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#graphStatus {
    color: $text_muted;
    font-size: $size_hint;
}
QFrame#graphMenu {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QFrame#graphMenu QLabel, QFrame#graphMenu QCheckBox, QFrame#graphMenu QWidget#graphMenuClear,
QScrollArea#graphMenuClear > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QFrame#graphMenu QLabel#graphMenuLabel {
    font-size: $size_body;
}
QScrollArea#tagScroll, QWidget#tagList, QWidget#tagList > QWidget,
QScrollArea#tagScroll > QWidget#qt_scrollarea_viewport, QCheckBox#tagRow,
QScrollArea#customiseScroll, QWidget#customiseBody, QWidget#customiseBody QLabel,
QScrollArea#customiseScroll > QWidget#qt_scrollarea_viewport {
    background-color: transparent;
}
QCheckBox#graphCheck, QCheckBox#tagRow {
    border: 2px solid transparent;
    border-radius: $corner_small;
    padding: 4px 8px 4px 4px;
    spacing: 10px;
    font-size: $size_body;
}
QCheckBox#graphCheck:focus, QCheckBox#tagRow:focus {
    border-color: $accent;
}
QCheckBox#graphCheck::indicator, QCheckBox#tagRow::indicator {
    width: 18px;
    height: 18px;
    border: 1px solid $text_muted;
    border-radius: $corner_tiny;
    background-color: $window_bg;
}
QCheckBox#graphCheck::indicator:checked, QCheckBox#tagRow::indicator:checked {
    border-color: $accent;
    background-color: $accent;
}
QFrame#graphMenu QLineEdit {
    background-color: $window_bg;
    border-radius: $corner_medium;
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
    border-radius: $corner_panel;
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
    border-radius: $corner_medium;
    padding: 3px 10px;
    min-height: 18px;
    font-size: $size_hint;
}
QFrame[role="notebookCard"] QLabel[role="muted"] {
    font-size: $size_hint;
}
QLabel[role="cardTitle"] {
    font-size: $size_heading;
    font-weight: 600;
}
QFrame[role="notebookCard"] QLabel[role="cardTitle"] {
    font-size: $size_heading;
}
QToolButton[role="cardMenu"] {
    background-color: $surface_raised;
    border: none;
    border-radius: $corner_small;
}
QToolButton[role="cardMenu"]:hover, QToolButton[role="cardMenu"]:focus,
QToolButton[role="cardMenu"][open="true"] {
    background-color: $accent_soft;
}
QFrame#cardMenuPopup, QFrame#colourMenu {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QFrame#cardMenuPopup {
    border-radius: $corner_medium;
}
QFrame#colourMenu QLabel, QAbstractButton#colourDot {
    background-color: transparent;
}
QFrame#cardMenuPopup QFrame[role="separator"], QFrame#colourMenu QFrame[role="separator"],
QFrame#graphMenu QFrame[role="separator"], QFrame#graphPanel QFrame[role="separator"] {
    background-color: $border;
    max-height: 1px;
    min-height: 1px;
}
QPushButton[role="menuItem"], QPushButton[role="menuItemDanger"] {
    background-color: transparent;
    text-align: left;
    border: 1px solid transparent;
    border-radius: $corner_small;
    padding: 7px 14px 7px 10px;
    font-size: $size_body;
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
    border-radius: $corner_medium;
    padding: 6px;
}
QMenu::item {
    padding: 7px 18px 7px 28px;
    border-radius: $corner_small;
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
    font-size: $size_screen;
    font-weight: 600;
    border-bottom: 2px solid $text;
    padding-bottom: 2px;
}
QLabel[role="readerTitle"][renamable="true"]:hover,
QLabel[role="readerTitle"][renamable="true"]:focus {
    border-bottom-color: $accent;
}
QLineEdit#readerSearch, QLineEdit#settingsSearch {
    background-color: $window_bg;
    border: 1px solid $border;
    border-radius: $round_48;
    padding: 0 16px 0 10px;
    min-height: 46px;
    font-size: $size_body;
}
QLineEdit#readerSearch:focus, QLineEdit#settingsSearch:focus {
    border-color: $accent;
}
QLineEdit#readerSearch:disabled {
    color: $text_muted;
}
QToolButton[role="iconRound"]:disabled {
    background-color: transparent;
}
QToolButton[role="iconRound"][floating="true"]:disabled {
    background-color: $surface;
}
QWidget#readerHeader, QWidget#searchTail {
    background-color: transparent;
}
QLabel#searchCount, QLabel#studyCount {
    background-color: transparent;
    font-size: $size_body;
}
QToolButton[role="searchStep"] {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: $round_26;
}
QToolButton[role="searchStep"]:hover {
    background-color: $surface_raised;
}
QToolButton[role="searchStep"]:focus {
    background-color: $surface_raised;
    border-color: $accent;
}
QToolButton[role="searchStep"]:disabled {
    background-color: transparent;
}
QToolButton[role="headerEdit"] {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: $round_48;
    padding: 0 10px 0 14px;
    font-size: $size_body;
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
    border-radius: $round_28; /* the lowest of them: 28 to 36 px */
}
QToolButton[role="iconSmall"]:hover, QToolButton[role="iconSmall"]:focus {
    background-color: $surface_raised;
}
QFrame#editBar {
    background-color: $toolbar_bg;
    border: 1px solid $toolbar_border;
    border-radius: $corner_panel;
}
QFrame#editBar QWidget#toolRow, QFrame#editBar QLabel {
    background-color: transparent;
}
QFrame#editBar QPushButton {
    border-radius: $round_32;
    min-height: 20px;
    padding: 8px 18px;
    font-size: $size_body;
}
QFrame#editStatusBanner {
    background-color: $surface_raised;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QLabel#editStatus {
    color: $text_muted;
    font-size: $size_hint;
}
QLabel#selectedCount {
    background-color: $accent_soft;
    color: $accent;
    border: 1px solid $toolbar_border;
    border-radius: $round_32;
    padding: 6px 16px;
    font-size: $size_body;
    font-weight: 500;
}
QFrame#toolbarDivider {
    background-color: $border;
}
QToolButton#toolbarDropdown {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: $round_32;
    padding: 7px 12px;
    font-size: $size_body;
}
QToolButton#toolbarInsert {
    background-color: $surface_raised;
    border-radius: $round_32;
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
    border-radius: $corner_large;
}
QFrame#popover QLabel {
    background-color: transparent;
}
QFrame#linkPicker {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QScrollArea#linkPickerArea, QScrollArea#linkPickerArea > QWidget > QWidget {
    background-color: transparent;
}
QLabel#popoverTitle {
    color: $text_muted;
    font-size: $size_body;
}
QPushButton#popoverItem {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: $corner_medium;
    padding: 9px 16px;
    min-width: 150px;
    text-align: left;
    font-size: $size_body;
}
QPushButton#popoverItem:hover, QPushButton#popoverItem:focus {
    background-color: $border;
}
QFrame#equationEditor {
    background-color: $surface_sunken;
    border: 1px solid $accent;
    border-radius: $corner_large;
}
QPlainTextEdit#equationSource {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: $corner_small;
    padding: 2px 4px;
}
QPlainTextEdit#equationSource:focus {
    border-color: $accent;
}
QLabel#equationHint {
    color: $text_muted;
    font-size: $size_hint;
}
QLabel#symbolSection {
    color: $text_muted;
    font-size: $size_hint;
}
QListWidget#symbolGrid, QListWidget#symbolRecent {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: $corner_medium;
    padding: 4px;
    outline: none;
}
QListWidget#symbolGrid:focus, QListWidget#symbolRecent:focus {
    border-color: $accent;
}
QListWidget#symbolGrid::item, QListWidget#symbolRecent::item {
    color: $text;
    border-radius: $corner_small;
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
    border-radius: $corner_medium;
    padding: 3px 10px;
    font-size: $size_hint;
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
    border-radius: $round_30;
}
QToolButton#swatch[shape="square"] {
    border-radius: $corner_small;
}
QToolButton#swatch:hover, QToolButton#swatch:focus {
    border-color: $text;
}
QLineEdit#titleEdit {
    background-color: transparent;
    font-size: $size_screen;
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
    border-radius: $corner_small;
}
QToolButton[role="sidebarAdd"]:hover, QToolButton[role="sidebarAdd"]:focus {
    border: 2px solid $text;
}
QToolButton[role="sidebarAdd"]::menu-indicator {
    image: none;
    width: 0;
}
QFrame#chapterSidebar, QFrame#readerPanel {
    border-radius: $corner_panel;
}
QFrame#chapterSidebar #sidebarList, QFrame#readerPanel QStackedWidget,
QFrame#readerPanel #noteView, QFrame#readerPanel #noteContent,
QFrame#readerPanel #readerEmptyState, QFrame#readerPanel #readerEmptyState > QLabel {
    background-color: transparent;
}
QFrame#dropIndicator {
    background-color: $accent;
    border-radius: $round_2;
}
QLabel[role="sidebarTitle"] {
    color: $text_muted;
    font-size: $size_body;
    font-weight: 600;
    padding: 8px 2px 0 2px;
}
QToolButton[role="sidebarToggle"] {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: $corner_small;
}
QToolButton[role="sidebarToggle"]:hover {
    background-color: $surface_raised;
}
QToolButton[role="sidebarToggle"]:focus {
    background-color: $surface_raised;
    border-color: $accent;
}
QFrame[role="sidebarNote"] {
    background-color: transparent;
    border-radius: $corner_large;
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
    font-size: $size_body;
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
    border-radius: $corner_small;
}
QToolButton[role="sidebarMenu"]:hover, QToolButton[role="sidebarMenu"]:focus,
QToolButton[role="sidebarMenu"][open="true"] {
    background-color: $surface;
}
QFrame[role="popup"] {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: $corner_panel;
}
QLabel#customiseHead {
    color: $text_muted;
    font-size: $size_hint;
    font-weight: 600;
}
QPushButton#slotReset {
    background-color: transparent;
    color: $accent;
    font-weight: 600;
    border: 1px solid transparent;
    border-radius: $corner_medium;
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
    border-radius: $corner_medium;
    padding: 8px 12px;
}
QScrollArea#binScroll, QWidget#binList, QWidget#binNothing {
    background-color: transparent;
}
QFrame#binRow { /* the bin, task 10.2: a fill and a ring only where the keyboard is */
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: $corner_medium;
}
QFrame#binRow[here="true"] {
    background-color: $accent_soft;
    border-color: $accent;
}
QFrame#binRow QPushButton {
    border: 2px solid transparent;
    border-radius: $round_30;
    padding: 5px 14px;
}
QFrame#binRow[here="true"] QPushButton {
    background-color: $surface;
}
QFrame#binRow QPushButton:focus {
    border-color: $accent;
}
QFrame#binRow QToolButton[role="iconRound"] {
    border-radius: $round_36;
}
QToolButton#binIcon {
    background-color: transparent;
    border: none;
}
QLabel#binName {
    font-weight: 600;
}
QLabel#binCount {
    color: $text_muted;
}
QFrame#binRow QLabel[soon="true"] {
    color: $danger;
}
QPushButton#binChange {
    background-color: transparent;
    color: $accent;
    border: 1px solid transparent;
    border-radius: $corner_small;
    padding: 2px 4px;
    font-size: $size_hint;
}
QPushButton#binChange:hover {
    color: $text;
}
QPushButton#binChange:focus {
    border-color: $accent;
}
QLabel#binNothingTitle {
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#binNotice {
    padding: 8px 14px 0px 14px;
}
QFrame[role="popup"] > QPushButton, QWidget#importScreen QPushButton {
    border: 2px solid transparent;
    border-radius: $round_34;
    padding: 7px 18px;
}
QWidget#importScreen QPushButton#importChoose {
    border-radius: $round_28;
    padding: 4px 14px; /* it is part of a line of text */
}
QFrame[role="popup"] > QPushButton:focus, QWidget#importScreen QPushButton:focus {
    border-color: $accent;
}
QWidget#importScreen QPushButton[role="primary"]:focus {
    border-color: $text; /* the button is the accent colour itself */
}
QWidget#importSay, QWidget#importGuide, QWidget#importNotebook, QScrollArea#importMessage {
    background-color: transparent;
}
QFrame#importGuideBox {
    background-color: $accent_soft;
    border-radius: $corner_large;
}
QLabel#importGuideTitle {
    font-weight: 600;
}
QFrame#importGuideBox QComboBox, QFrame#importGuideBox QLineEdit {
    background-color: $surface;
}
QFrame[role="popup"] QLabel, QFrame[role="popup"] QScrollArea,
QFrame[role="popup"] #coverGrid, QFrame[role="popup"] #positionPanel {
    background-color: transparent;
}
QListWidget#movePickerList, QListWidget#historyList {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: $corner_medium;
    padding: 4px;
    outline: none;
}
QListWidget#movePickerList::item, QListWidget#historyList::item {
    border-radius: $corner_small;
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
    font-size: $size_title;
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
    border-radius: $round_8;
    min-height: 24px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
}
QLabel#pageTitle {
    font-size: $size_title;
    font-weight: 700;
}
QLabel#sectionLabel {
    font-size: $size_heading;
    font-weight: 600;
    padding-left: 14px; /* in line with the names in the rows */
}
QFrame#settingsSidebar {
    background-color: $surface;
    border-radius: $corner_panel;
}
QFrame#settingsSidebar QScrollBar:vertical {
    background: $surface;
}
QFrame#settingsSidebar QScrollArea, QWidget#settingsNavContent,
QWidget#settingsCategoryEntry, QWidget#settingsSectionHolder {
    background-color: transparent;
}
QTreeWidget#settingsSections {
    background-color: transparent;
    border: none;
    padding: 0px;
    outline: none;
    font-size: $size_hint;
}
QTreeWidget#settingsSections::item {
    border-radius: $corner_small;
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
    border-radius: $corner_small;
}
QToolButton#settingsFold:hover {
    background-color: $surface_raised;
}
QLabel#navCount {
    color: $text_muted;
    background-color: $surface_raised;
    border-radius: $corner_small;
    padding: 1px 7px;
    font-size: $size_hint;
}
QLabel#fontPreview {
    color: $text_muted;
    font-size: $size_body;
}
QLabel#languageName {
    font-size: $size_body;
}
QLabel#languageSample {
    color: $text_muted;
    font-size: $size_body;
}
QLabel#languageHint {
    color: $text_muted;
    font-size: $size_hint;
}
QPushButton#settingsNav {
    background-color: transparent;
    color: $text;
    text-align: left;
    padding: 7px 12px 7px 8px;
    border: 2px solid transparent;
    border-radius: $round_34;
    font-size: $size_body;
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
    border-radius: $round_32;
    font-size: $size_body;
}
QPushButton#resetButton:hover {
    background-color: $surface_raised;
}
QFrame#settingRow {
    background-color: $surface;
    border-radius: $corner_small;
}
QFrame#settingRow[place="first"] {
    border-top-left-radius: $corner_panel;
    border-top-right-radius: $corner_panel;
}
QFrame#settingRow[place="last"] {
    border-bottom-left-radius: $corner_panel;
    border-bottom-right-radius: $corner_panel;
}
QFrame#settingRow[place="only"] {
    border-radius: $corner_panel;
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
    font-size: $size_hint;
}
QLabel#notemateMore {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: $corner_medium;
    color: $text_muted;
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#notemateTileName[main="true"] {
    color: $accent;
    font-weight: 600;
}
QLabel#accentName, QLabel#creditText {
    color: $text_muted;
    font-size: $size_hint;
}
QLabel#settingTitle {
    font-size: $size_body;
    font-weight: 600;
}
QLabel#settingTitle:disabled { /* not ":disabled" on the row: Qt then greys every name */
    color: $text_muted;
}
QLabel#settingDescription, QLabel#pageIntro, QLabel#sectionNote {
    color: $text_muted;
}
QLabel#settingDescription {
    font-size: $size_hint;
}
QLabel#settingDescription[warning="true"] {
    color: $danger;
}
QLabel#settingValue {
    color: $text_muted;
    font-size: $size_body;
}
QPushButton#changelogButton:checked {
    background-color: $accent_soft;
}
QLabel#changelogTitle {
    font-size: $size_body;
    font-weight: 600;
}
QLabel#changelogText {
    color: $text_muted;
    font-size: $size_hint;
}
QFrame#segmented {
    background-color: $surface_sunken;
    border-radius: $round_36;
}
QPushButton#segment {
    background-color: transparent;
    color: $text;
    border: 2px solid transparent;
    border-radius: $round_28;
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
    border-radius: $corner_small;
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
    border-radius: $corner_medium;
    padding: 5px 10px;
    selection-background-color: $accent_soft;
}
QLabel#recordPrompt {
    color: $accent;
    font-weight: 600;
}
QPushButton#recordReset {
    background-color: transparent;
    border-radius: $round_28;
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
    border-radius: $round_6;
}
QSlider#wallpaperSlider::add-page:horizontal,
QSlider#tintSlider::add-page:horizontal {
    background: $surface_raised;
    border: none;
    border-radius: $round_6;
}
QSlider#wallpaperSlider::sub-page:horizontal,
QSlider#tintSlider::sub-page:horizontal {
    background: $accent;
    border: none;
    border-radius: $round_6;
}
QSlider#wallpaperSlider::handle:horizontal,
QSlider#tintSlider::handle:horizontal {
    background: $accent;
    width: 18px;
    height: 18px;
    margin: -6px 0;
    border-radius: $round_18;
}
QSlider#wallpaperSlider::handle:horizontal:focus,
QSlider#tintSlider::handle:horizontal:focus {
    border: 3px solid $text;
}
QWidget#cornerScreen {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: $corner_small;
}
QToolButton#cornerButton {
    background-color: $surface_raised;
    border: 2px solid transparent;
    border-radius: $corner_tiny;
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
    font-size: $size_body;
}
QPushButton#helpLink {
    background-color: transparent;
    color: $accent;
    text-decoration: underline;
    padding: 2px 2px;
    font-size: $size_body;
}
QPushButton#helpLink:hover {
    color: $text;
}
QFrame#hoistBar {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QPushButton#hoistCrumb {
    background-color: transparent;
    color: $accent;
    border: none;
    padding: 4px 6px;
    font-size: $size_body;
}
QPushButton#hoistCrumb:hover, QPushButton#hoistCrumb:focus {
    background-color: $surface_raised;
    border-radius: $corner_small;
    color: $text;
}
QFrame#hoistBar QLabel {
    background-color: transparent;
    font-size: $size_body;
}
QFrame#hoistBar QLabel#hoistOutside {
    color: $text_muted;
    font-size: $size_hint;
}
QLabel#hoistCurrent {
    font-weight: 600;
    padding: 4px 6px;
}
QFrame#practiceBanner {
    background-color: $accent_soft;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QFrame#practiceBanner QLabel {
    background-color: transparent;
    color: $text;
}
QPushButton#practiceCopyButton, QPushButton#practiceOpenButton {
    background-color: $surface;
    border: 1px solid $border;
}
QLabel#practiceTitle {
    font-size: $size_body;
    font-weight: 600;
}
QLabel#practiceText {
    font-size: $size_hint;
}
QFrame#tipBanner, QFrame#leftOutBanner, QFrame#saveBanner, QFrame#cardNotice,
QFrame#reviewNotice, QFrame#boxNotice, QFrame#linkNotice {
    background-color: $accent_soft;
    border: 1px solid $border;
    border-radius: $corner_medium;
}
QFrame#tipBanner QLabel, QFrame#leftOutBanner QLabel, QFrame#saveBanner QLabel,
QFrame#cardNotice QLabel, QFrame#reviewNotice QLabel, QFrame#boxNotice QLabel,
QFrame#linkNotice QLabel {
    background-color: transparent;
    color: $text;
    font-size: $size_hint;
}
QFrame#editingGuide, QFrame#historyPanel {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: $corner_panel;
}
QFrame#sidebarOutline {
    background-color: transparent;
}
QTreeWidget#outlineTree {
    background-color: transparent;
    border: none;
    padding: 0px;
    outline: none;
    font-size: $size_body;
}
QTreeWidget#outlineTree::item {
    border-radius: $corner_small;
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
    font-size: $size_heading;
    font-weight: 600;
}
QLabel#helpGroupTitle {
    color: $accent;
    font-size: $size_hint;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#helpRowText {
    font-size: $size_hint;
}
QLabel#helpRowLabel {
    font-size: $size_hint;
    font-weight: 700;
}
QLabel#helpRowDescription {
    color: $text_muted;
    font-size: $size_hint;
}
QFrame#editingGuide QWidget#helpTwoLineRow {
    background-color: transparent;
}
QLabel#helpButtonName {
    color: $text_muted;
    font-size: $size_hint;
}
QFrame#shortcutsPopup QScrollArea, QFrame#shortcutsPopup QWidget#shortcutsBody,
QFrame#shortcutsPopup QLabel, QFrame#shortcutsPopup #keyCaps {
    background-color: transparent;
}
QFrame#libraryIntro QLabel {
    background-color: transparent;
}
QLabel#introTitle {
    font-size: $size_title;
    font-weight: 600;
}
QFrame#viewModes {
    background-color: transparent;
    border-radius: $round_48;
}
QToolButton[role="viewMode"] {
    background-color: transparent;
    border: 2px solid transparent;
    border-radius: $round_40;
}
QToolButton[role="viewMode"]:hover {
    background-color: $surface_raised;
}
QToolButton[role="viewMode"]:focus {
    border-color: $accent;
}
QToolButton[role="viewMode"]:checked {
    background-color: transparent; /* a sliding pill shows the view (task 7.8) */
}
QSplitter#readerSplit::handle {
    background-color: transparent;
    border-radius: $round_6;
    margin: 40px 5px; /* DIVIDER_SIDE_MARGIN in reader_screen.py */
}
QSplitter#readerSplit::handle:hover, QSplitter#readerSplit::handle:pressed {
    background-color: $border;
}
QFrame#pdfPane QScrollArea#pdfPageArea, QWidget#pdfViewport {
    background-color: $surface_sunken;
    border-radius: $corner_medium;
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
    border-radius: $corner_medium;
    padding: 8px 14px;
    font-size: $size_hint;
}
QWidget#pdfCropOverlay {
    background-color: transparent;
    qproperty-boxColour: $accent;
}
QWidget#pdfToolbar, QWidget#pdfToolGroup {
    background-color: transparent;
}
QLineEdit#pdfPageBox {
    border-radius: $corner_medium;
    padding: 3px 6px;
}
QLabel#pdfZoom, QLabel#pdfMessage {
    color: $text_muted;
    font-size: $size_hint;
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
QFrame#popover, QFrame#linkPicker, QFrame#dayPicker, QFrame[role="popup"] {
    background-color: $surface;
}
QToolButton[role="iconRound"], QFrame#viewModes, QPushButton#studyToggle {
    background-color: $glass_surface; /* an icon alone is hard to see on a picture */
}
QPushButton#studyToggle:checked {
    background-color: $accent;
}
QLabel[role="count"], QLabel#noteResultsCount {
    background-color: $glass_surface;
    border-radius: $round_30;
    padding: 5px 12px;
}
QLabel[role="screenTitle"] {
    background-color: $glass_surface;
    border-radius: $round_40;
    padding: 4px 16px;
}
QLabel#libraryNoMatch, QPushButton#chipsClearFilters, QLabel#noteResultsHeading,
QLabel#noteResultsEnd {
    background-color: $glass_surface;
    border-radius: $round_30;
    padding: 5px 14px;
}
QLineEdit#titleEdit {
    background-color: $glass_surface;
    border-top-left-radius: $corner_large;
    border-top-right-radius: $corner_large;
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


def _sizes(template: str) -> dict[str, str]:
    """The corners and text sizes ``template`` names (task 9.16)."""
    sizes = {f"corner_{name}": f"{px}px" for name, px in design_scale.CORNERS.items()}
    sizes |= {f"size_{name}": f"{px}px" for name, px in design_scale.TEXT_SIZES.items()}
    for height in set(re.findall(r"\$round_(\d+)", template)):
        sizes[f"round_{height}"] = f"{design_scale.pill(int(height)):g}px"
    return sizes


_SIZES: Final = _sizes(_QSS_TEMPLATE.template + _GLASS_SOLID.template)


def build_qss(tokens: ThemeTokens, *, glass: bool = False) -> str:
    """Return the full QSS for ``tokens``. Raises KeyError on an unknown placeholder.

    ``glass`` is the style sheet of a screen with a wallpaper behind it: plain containers
    are see-through, and the theme's surfaces (cards, the sidebar, the toolbar, the
    reading column, fields) let only a little of the picture through (``GLASS_ALPHA``),
    so no text sits on the bare picture. Screen headers get a surface of their own."""
    colours = tokens.colours()
    values = {**colours, **_SIZES, "base_bg": colours["window_bg"]}
    if not glass:
        return _QSS_TEMPLATE.substitute(values) + _panel_rules(tokens, glass)
    for name in _GLASS_TOKENS:
        values[name] = _rgba(colours[name], GLASS_ALPHA)
    values["base_bg"] = "transparent"
    values["glass_surface"] = values["surface"]
    sheet = _QSS_TEMPLATE.substitute(values) + _GLASS_SOLID.substitute(values | colours)
    return sheet + _panel_rules(tokens, glass)
