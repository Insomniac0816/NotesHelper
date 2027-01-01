"""The reader (task 3.2): one notebook, with its notes in the sidebar and the open note
on the page (``docs/design/General Notes.png``).

The header (task 8.27, ``ReaderHeader``, ``docs/design/Reader — Header.svg``) holds the
notebook's name, the open note's reading time, the search bar, Study, Focus mode, the view
buttons, ⋮ and Edit (task 4.1). ⋮ lists Collapse all, Expand all and Version history, and
what a narrow window has no room for. "+" at the top of the sidebar adds a note (a menu: New
note, task 4.6, or Import file…). The side rail goes back to the notebooks. Double-click the
name (or press Enter or F2 on it) to rename the notebook in place; not while a note is being
edited.

Each note in the sidebar has a ⋮ menu: Rename, Export… (task 5.1, as Markdown, or as a PDF
by task 7.13: the note as last saved, to a folder the reader remembers) and Delete note
(after asking). Rename, or F2, opens the note in edit mode if it is not there already and
puts the cursor in its title, which is a field in the sidebar while the note is edited (one
undo step). F2 opens a collapsed sidebar for it; nothing else does.

Search (task 3.3) finds text in the open note as it is typed: every match is highlighted,
the count shows in the bar, with a button to the next and the previous match, and the first
match from the top of the page in view becomes the current one. Enter or the down button goes
to the next match, Shift+Enter or the up button to the previous, both wrapping around; going
to a match opens the collapsed nodes above it, and closes again what only the match before
needed. Escape or a blank
search clears the highlights and leaves open what shows the last match. The search stays when
another note opens or the note is read again (after Save), and finds in what is shown.
Ctrl/Cmd+F puts the cursor in the bar (task 8.23). A row found in the search of all notes
opens here with the bar filled in and the focus on the row (``open_at_row``).

A notebook opens on the note it was last left on, at the place that note was left, or on
its first note at its first chapter the first time ("The first chapter" in Settings always
opens the first note). A notebook with no notes shows a PDF drop zone instead (task 5.3):
"Drop a lecture file here or choose a file" imports them (one or more, task 7.11) into the
notebook at once (``pdf_import_requested``), and a New note button beside it starts a blank note.

New note (task 4.6) makes an "Untitled note" with no PDF at once, after the notebook's
other notes. Until its first Save it opens in edit mode on one empty block
(``core.blank_note``), the cursor in its sidebar title to name it (Enter goes on to the
block), or in the block if the sidebar is collapsed. Leaving it untouched (another note, the
side rail, closing) deletes it; Done keeps it, even empty. A note with no PDF shows no page
tags or page preview.

A note's title and its nodes are independent: only the sidebar renames a note, and no
chapter on the page follows the title.

Edit (task 4.1) puts the open note in edit mode (``docs/design/General Notes — Edit
mode.png``): the note's title in the sidebar becomes a field, a bar above the page holds the
tools on one row (task 8.30, ``Reader — One-row edit bar.svg``), and clicking any text edits
it in place. Done (the header's checkmark, Ctrl/Cmd+S or Ctrl/Cmd+E) saves the changes and leaves
edit mode. Leaving the note any other way (another note, the side rail, closing the window)
saves them too (task 8.29), and the Edit button says "Saved" for a moment. There is no Cancel: undo
takes back a small change, version history a big one. A note that cannot be saved stays open
in edit mode and says so. A draft is kept as the student works, for a crash: the note then
opens in edit mode on it next time, saying what changed and showing the first change. While
editing, a bar inside the outline marks
every node that differs from the saved note.

Settings (task 5.2) take effect at once, through ``AppSettings.changed``: text size, reader
width, line spacing, page tags, drag handles, select whole blocks and Escape on the open
page; Open notes at and Remember collapsed sections for the next note opened. Confirm before
deleting asks before Remove line and Drop block; deleting a note always asks.

Help (task 5.3): Ctrl/Cmd+E starts editing (and saves, as the Edit button does); every icon
button's tooltip names its keys. A search that finds nothing says "No matches".
The editing guide is a side panel at the right of the note, under the edit bar, opened by
F1 in edit mode (the window's Help key) or Help > Editing guide on the rail; it never
takes the focus, so typing goes on, and it stays open or closed as the student last left it
(a setting). Its link asks for the Getting started notebook's editing chapter
(``guide_chapter_requested``).
The first time in edit mode a one-time tip points to it.

The original PDF (task 5.8, ``docs/design/Reader — Split.svg`` and ``Reader — PDF
only.svg``): three buttons in the header choose Notes
only, Split (the note on the left, the PDF pane on the right, a divider between) or PDF
only (the pane across the reader, the sidebar kept); Ctrl/Cmd+\\ steps through them. The
mode is the app's, kept in the view settings with the divider; a note with no PDF shows
Notes only, and the mode comes back on the next note that has one. A blank note hides the
buttons; a kept PDF that is missing or cannot be read disables them, saying why.

The modes only show or hide the note's side, so the note keeps its place, selection,
collapse state and edit session. In PDF only, search, Collapse/Expand all and Edit wait
for the note to show again (Ctrl/Cmd+S still saves). Clicking a note in the sidebar there
shows its first ``source_page``. While the pane shows, a page tag shows its page in the
pane rather than the pop-up. Tab moves between the note and the pane; keys pressed in the
pane never change the note. In edit mode a row's menu links it to a page of the PDF by hand
(``link_page``, task 8.16), changes the page or unlinks it.

Linked scrolling (task 8.6, ``linked_scroll``): in Split, the pane's Link button,
Ctrl/Cmd+Shift+L or the switch in Settings (one saved value, off at first) makes the note
and the pane follow each other. It waits while a row is being typed in or dragged. A page
turned from the note (a page tag, Go to selected) leaves the note where it is.

Version history (task 6.1): ⋮ in the header opens the history panel beside the note
(``HistoryPanel``): the note's versions newest first. Choosing one shows it read-only (Edit
waits; nothing of the note's place or collapse state is kept for it); "Current note",
closing the panel, another note or Edit go back. Restore copies the version back as a new
version; it is unavailable in edit mode.

Focus mode (task 6.2, "hoisting" in the code, ``docs/design/Reader — Hoisted.svg``): the
focus mode button in the header, a row's context menu ("Focus on section") or Alt+Right
shows only the focused row's branch, reading or editing
(``NoteView.set_hoist``). The breadcrumb bar above the page leads back out: the note's
title shows the whole note, an ancestor hoists there; Alt+Left or Escape (once nothing
else uses it) steps out one level. Search stays in the branch and the bar says how many
matches are outside. The hoist is view state, kept per note with the scroll position;
deleting the hoisted node leaves the reader on its parent.

The sidebar (task 9.3) closes by itself while Split, Version history or the editing guide
does not fit beside it, and opens again when there is room. Once the student opens or closes
it, it stays as they put it until a notebook is next opened from the Notebooks screen.

The outline (task 6.3, ``docs/design/Reader — Sidebar outline.svg``): the open note's
chapters and headings fold out in the sidebar under its title (``SidebarOutline``), in
every view mode. Outline in a note's ⋮ menu (or a right-click on the note) turns it on or
off, opening that note first if it is another; Ctrl/Cmd+Shift+O turns it on, opening a
collapsed sidebar, and puts the keyboard in it, or, from inside it, turns it off and hands
the keyboard back to the note. It is the app's, kept in the view settings. It follows the
tree as it is edited, and draws the section at the top of the page in the accent colour.
Clicking an entry, or Enter on it, scrolls the note there (out of focus mode if it hides
it, opening collapsed nodes above it) and puts the focus on its row. In PDF only, an entry
with a ``source_page`` turns the pane to that page instead; one with no page shows
Split, to scroll the note. "Focus on section" (an entry's right-click menu, or
Alt+Right in the outline) puts focus mode on it. Escape in the outline goes back to the note.

Study mode (task 6.17): the Study toggle in the header, while reading, covers each hidden
highlight with a block to fill in (``NoteView.set_study``); Reset, Reveal all and the
"7 / 10 correct" count show beside it while it is on. It is not kept: editing, opening a
note (or a version) and Save turn it off, and nothing of the attempts is stored. Search
skips hidden text while it is on.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from enum import Enum, auto
from functools import partial
from pathlib import Path
from typing import Final

from PySide6.QtCore import (
    QByteArray,
    QMimeData,
    QPoint,
    QSettings,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDesktopServices,
    QFocusEvent,
    QGuiApplication,
    QHideEvent,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import clipboard, design_scale
from notes_helper.core import toolbar as toolbar_choices
from notes_helper.core.blank_note import (
    BLOCK_ID,
    DEFAULT_TITLE,
    is_new_note,
    starting_tree,
)
from notes_helper.core.callout import Callout
from notes_helper.core.chart import Chart, from_table
from notes_helper.core.drawing import DrawingKind, is_chart, kind_of
from notes_helper.core.editing import EditSummary
from notes_helper.core.geometry import Diagram
from notes_helper.core.graph import Graph
from notes_helper.core.guide import GUIDE_LINKS
from notes_helper.core.history import BEFORE_SAVE, EditSession, relinked
from notes_helper.core.hoist import branch_forest, find, in_branch, path_to
from notes_helper.core.kept_history import KeptHistories
from notes_helper.core.links import (
    Backlink,
    LinkTarget,
    backlinks_in,
    choices_in,
    targets_of,
    title_of,
)
from notes_helper.core.marks import Format
from notes_helper.core.model import NodeType, Note, Notebook, TreeNode
from notes_helper.core.note_order import neighbour_note
from notes_helper.core.outline import chapters
from notes_helper.core.reading import EMPTY_STATS, ReadingStats, reading_stats
from notes_helper.core.scripts import LABELS as SCRIPT_LABELS
from notes_helper.core.scripts import NO_FORM_MESSAGES, Script
from notes_helper.core.search import (
    Match,
    count_text,
    find_matches,
    match_at_or_after,
    match_before,
    normalise_query,
    reading_order,
    short_count_text,
    step,
)
from notes_helper.core.sections import limit_depth, section_at, sections
from notes_helper.core.source_file import DIALOG_FILTER, is_pdf
from notes_helper.core.study import BlankKey, StudySession
from notes_helper.core.study import count_text as study_count_text
from notes_helper.core.study import short_count_text as short_study_count_text
from notes_helper.core.symbols import read_recent, with_recent
from notes_helper.core.table import Table
from notes_helper.core.text_selection import TextSpan
from notes_helper.core.tree import Tree, TreeError
from notes_helper.db.export import ExportResult, write_markdown
from notes_helper.db.files import delete_note, duplicate_notebook
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.importer.crop import crop_png
from notes_helper.importer.pipeline import library_path
from notes_helper.ui import full_screen, motion, shortcuts
from notes_helper.ui.chart.drawing import drawing_png
from notes_helper.ui.chart.popup import ChartPopup
from notes_helper.ui.diagram.popup import DiagramPopup
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.link_picker import OTHERS, THIS_NOTE, THIS_NOTEBOOK, Group
from notes_helper.ui.editor.move_picker import MovePickerPopup
from notes_helper.ui.editor.note_editor import KeptEdit, NoteEditor
from notes_helper.ui.editor.page_link import PageLinkPopup
from notes_helper.ui.editor.symbol_picker import SymbolPickerPopup
from notes_helper.ui.editor.toolbar import FORMAT_SHORTCUTS, EditToolbar
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.graph.popup import GraphPopup
from notes_helper.ui.graph.saved import SaveGraphPopup, suggested_name
from notes_helper.ui.help.editing_guide import EditingGuidePanel
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.practice_banner import PracticeBanner
from notes_helper.ui.help.tips import EDIT_TIP, LeftOutBanner, NoticeBar, offer_tip
from notes_helper.ui.icon_motion import animate_icons
from notes_helper.ui.note_font import NoteFonts, resolve_fonts
from notes_helper.ui.overlay import (
    ConfirmPopup,
    MessagePopup,
    popup_open,
    show_not_saved,
    show_popup,
)
from notes_helper.ui.page_view import PageImages
from notes_helper.ui.reader.breadcrumb import HoistBar
from notes_helper.ui.reader.drop_zone import PdfDropZone
from notes_helper.ui.reader.export_popup import ExportPopup, exported_message
from notes_helper.ui.reader.header import (
    EditButton,
    EditState,
    HeaderMenu,
    ReaderHeader,
)
from notes_helper.ui.reader.highlight_popup import ONLY_COPY_TEXT, ReadingMarker
from notes_helper.ui.reader.history_panel import HistoryPanel
from notes_helper.ui.reader.linked_scroll import LinkedScroll
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.page_preview import PDF_MISSING_MESSAGE, PagePreviewPopup
from notes_helper.ui.reader.pdf_copy import make_copy
from notes_helper.ui.reader.pdf_crop import (
    END_OF_BRANCH_TEXT,
    END_OF_NOTE_TEXT,
    CropAction,
    CropChoice,
)
from notes_helper.ui.reader.pdf_export import PdfLook, locale_page_size, paper_tokens, write_pdf
from notes_helper.ui.reader.pdf_pages import Load, PdfPages
from notes_helper.ui.reader.pdf_pane import (
    GO_TO_SELECTED_TIP,
    NO_SOURCE_PAGE_TIP,
    PdfPane,
)
from notes_helper.ui.reader.pdf_place import PdfMode, PdfPlace, clamp_share, next_mode
from notes_helper.ui.reader.row_look import COMPACT_LEADING, LEADING, TagMode
from notes_helper.ui.reader.row_menus import card_count, cards_text
from notes_helper.ui.reader.selection_count import SelectionCount
from notes_helper.ui.reader.sidebar import SIDEBAR_WIDTH, ChapterSidebar, SidebarNote
from notes_helper.ui.reader.sidebar_outline import SidebarOutline
from notes_helper.ui.reader.state import ReaderState
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.reader.view_sync import (
    first_node_on,
    nearest_page,
    page_near_row,
    shown_node,
)
from notes_helper.ui.search_field import CountLabel, SearchBar
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import (
    AppSettings,
    BlankLength,
    HoistSearch,
    LineSpacing,
    OpenAt,
    ReaderWidth,
)
from notes_helper.ui.shortcuts import (
    bind,
    insert_name,
    keys,
    set_tip,
    shortcut,
    tip_keys,
    type_name,
)
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.themed import search_field_icons, set_icon, theme_signal

NEW_NOTE_TEXT: Final = "New note"
IMPORT_TEXT: Final = "Import file…"
COPY_GUIDE_ERROR: Final = "The notebook could not be copied"
EDIT_TEXT: Final = "Edit this note"
STOP_EDIT_TEXT: Final = "Done"
SAVED_MS: Final = 1500  # how long the Edit button says "Saved"
NOT_SAVED_TEXT: Final = "This note could not be saved ({error}). "
DRAFT_KEPT_TEXT: Final = "A draft of your changes is kept."
NO_DRAFT_TEXT: Final = "Your changes are only in this window: closing it loses them."
TRY_AGAIN_TEXT: Final = " Press \u2713 to try again."
NO_DRAFT_NOW_TEXT: Final = (  # the timed draft (task 9.1)
    "A draft of your changes could not be kept ({error}). Press \u2713 to save the note."
)
NOT_RESTORED_TEXT: Final = (
    "This version could not be restored ({error}). The note is as it was. Try again."
)
PICK_A_CARD_TEXT: Final = "Click the row with the question first, then make it a flashcard."
CARD_NOT_SAVED_TEXT: Final = "The flashcard could not be saved ({error})."
HIGHLIGHT_NOT_SAVED_TEXT: Final = "The highlight could not be saved ({error})."
UNDO_NOT_SAVED_TEXT: Final = "The highlights could not be changed ({error})."
DRILL_NOTE_TEXT: Final = "Drill this note"  # in the menu of the header (task 8.8)
DRILL_NOTEBOOK_TEXT: Final = "Drill this notebook"
BACK_TO_REVIEW_TEXT: Final = "Back to review"
FROM_BOX_TEXT: Final = "Opened from the Card box."
BACK_TO_BOX_TEXT: Final = "Back to the Card box"
RENAME_NOTEBOOK_TIP: Final = "Double-click to rename the notebook"
RENAME_BLOCKED_TIP: Final = "Press \u2713 first to rename the notebook"
READING_TIP: Final = "Reading time for this note"
HISTORY_TIP: Final = "Version history"
MORE_TIP: Final = "More: collapse, expand, version history"
# The search box's hint leaves the keys out where it is narrow, so they are here too.
SEARCH_HINT: Final = "Find block or keyword (Enter / Shift+Enter)"
SHORT_SEARCH_HINT: Final = "Find block or keyword"
SEARCH_TIP: Final = (
    f"Find in this note\n{tip_keys('next_match')}: next match, "
    f"{tip_keys('previous_match')}: previous match"
)
HOIST_TEXT: Final = "Focus mode"
HOIST_TIP: Final = "Focus mode: show only the selected row and what is under it"
HOIST_PICK_TEXT: Final = "Click a row first: focus mode shows only that row and what is under it."
# The default keys of focus mode (6.2) and the outline (6.3), in the shortcut table since
# task 6.15 (recordable there). Alt+Up/Down and Ctrl+Shift+Up/Down
# move rows; Alt+Left/Right were free.
HOIST_KEYS: Final = shortcut("hoist").keys
STEP_OUT_KEYS: Final = shortcut("step_out").keys
OUTLINE_KEYS: Final = shortcut("outline").keys
# Study mode (task 6.17)
STUDY_TEXT: Final = "Study"
STUDY_TIP: Final = "Study: cover hidden highlights and fill them in"
NO_BLANKS_TIP: Final = "Study: hide highlights in edit mode (the eye in Highlight) to make blanks"
RESET_STUDY_TEXT: Final = "Reset"
REVEAL_ALL_TEXT: Final = "Reveal all"
IN_VIEW_DELAY_MS: Final = 60  # the section in view follows the scrolling after this pause
TITLE_MIN_WIDTH: Final = 80
TITLE_PAD: Final = 8  # left and right of the notebook's name
PAGE_BAR_MARGIN: Final = 18  # the edit bar lines up with the page's left edge
UNDO_TIP: Final = "Undo ({keys})"
# Ctrl is Cmd on macOS. Every key is in the one table, ``ui.shortcuts``.
MOVE_UNDER_KEYS: Final = keys("move_under")
REMOVE_LINE_TITLE: Final = "Remove this line?"
DROP_BLOCK_TITLE: Final = "Drop this block?"
REMOVE_LINE_MESSAGE: Final = (
    "The selected lines are deleted; anything under them moves up a level. Undo brings them back."
)
DROP_BLOCK_MESSAGE: Final = (
    "The selected blocks are deleted with everything under them. Undo brings them back."
)
MODE_BUTTONS: Final = (
    (PdfMode.NOTES, "view_notes", "Notes only"),
    (PdfMode.SPLIT, "view_split", "Split: the note and its PDF side by side"),
    (PdfMode.PDF, "view_pdf", "PDF only"),
)
PDF_UNREADABLE_MESSAGE: Final = (
    "The original PDF can't be read, so its pages can't be shown. The note itself is safe."
)
COPY_FAILED_MESSAGE: Final = "The PDF could not be copied for the PDF viewer."
OPEN_ORIGINAL_TEXT: Final = "Open original"
ORIGINAL_MISSING_MESSAGE: Final = (
    "The original file is missing from the data folder. The note itself is safe."
)
ORIGINAL_COPY_FAILED_MESSAGE: Final = "The original file could not be copied to open it."
NO_PROGRAM_MESSAGE: Final = "No program on this computer opens {ending} files."
MIN_NOTE_WIDTH: Final = 360
# The gap between the sidebar and the note, and between the note and the PDF pane in Split.
PANE_GAP: Final = 16
# The divider's style sheet (QSplitter#readerSplit::handle in qss.py) has a 5 px margin
# each side, which Qt adds to the handle width: the handle itself is the rest of the gap.
DIVIDER_SIDE_MARGIN: Final = 5
# Keys that change the note: they do nothing while the PDF pane has the focus.
NOTE_CHANGING_KEYS: Final = frozenset(
    {
        "undo",
        "redo",
        "copy_rows",
        "cut_rows",
        "paste_rows",
        "move_under",
        "more_tools",
        "insert_table",
        "move_up",
        "move_down",
        "bold",
        "italic",
        "code",
        "formula",
        "subscript",
        "superscript",
        "symbol",
        "equation",
        "flashcard",
    }
)
# Inline formatting keys (task 6.4), by the format they toggle.
FORMAT_KEYS: Final = {name: fmt for fmt, name in FORMAT_SHORTCUTS.items()}


FROM_LINK_TEXT: Final = "Opened from a link."
BACK_TO_LINK_TEXT: Final = "Back to the link"
NO_LINK_HERE_TEXT: Final = "Links go into a row's text: click into it first."


@dataclass(frozen=True)
class LinkPlace:
    """Where a link was followed from (task 9.9)."""

    notebook_id: int
    note_id: int
    node_id: int
    title: str  # the note's


def back_to_note_text(title: str) -> str:
    short = title if len(title) <= 40 else title[:39].rstrip() + "…"
    return f"Back to {short}".replace("&", "&&")


def first_source_page(forest: list[TreeNode]) -> int | None:
    """The first page of the PDF a note's nodes came from, or None (a blank note)."""
    pages = [
        item.node.source_page
        for root in forest
        for item in root.walk()
        if item.node.source_page is not None
    ]
    return min(pages) if pages else None


def _walk(view: NoteView) -> list[TreeNode]:
    """Every node the view shows (the hoisted branch, or the whole note)."""
    return [item for root in view.shown_forest for item in root.walk()]


def native_keys(text: str) -> str:
    return QKeySequence(text).toString(QKeySequence.SequenceFormat.NativeText)


def recovered_text(changes: EditSummary, renamed: bool) -> str:
    """The edit bar's line after a draft is recovered: what changed, and where to see it.
    "Recovered unsaved changes (2 edited, 1 added; note renamed), marked ..."."""
    parts = [] if changes.empty else [changes.text]
    if renamed:
        parts.append("note renamed")
    detail = f" ({'; '.join(parts)})" if parts else ""
    return (
        f"Recovered unsaved changes{detail}, marked at the left of each changed row. "
        "Version history has the note as it was before them."
    )


def delete_note_message(title: str, source_file: str | None) -> str:
    """``source_file``: the note's kept original, or None."""
    what = f"“{title}”"
    if source_file is not None:
        what += f" and its copy of the {'PDF' if is_pdf(source_file) else 'original file'}"
    return f"{what} will be deleted. This cannot be undone."


class ReadingPill(QLabel):
    """ "~25 min read". Hovering or focusing it shows the counts behind the estimate."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("readingPill")
        self.setProperty("role", "count")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(32)  # QSS drops the rounding if the radius passes half the height
        self._stats = EMPTY_STATS
        self.set_stats(EMPTY_STATS)

    @property
    def stats(self) -> ReadingStats:
        return self._stats

    def set_stats(self, stats: ReadingStats) -> None:
        self._stats = stats
        self.setText(stats.label)
        self.setToolTip(f"{READING_TIP}\n{stats.detail}")
        self.setAccessibleName(f"{READING_TIP} {stats.label}")
        self.setAccessibleDescription(stats.detail)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height() + 4)), self.toolTip(), self)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        QToolTip.hideText()


class TitleField(QLineEdit):
    """The notebook name while renaming it in the header: plain text on one line. Enter
    or leaving the field commits it (``committed``); Escape puts back the name it had.
    Enter, Escape and leaving all end the rename (``finished``)."""

    committed = Signal(str)
    finished = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = ""

    def set_title(self, title: str) -> None:
        self._title = title
        self.setText(title)
        self.setCursorPosition(0)

    def revert(self) -> None:
        self.setText(self._title)

    def commit(self) -> None:
        if self.text() != self._title:
            self.committed.emit(self.text())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()
            self.finished.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.revert()
            self.finished.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.commit()
        self.finished.emit()


class ElidedTitle(QLabel):
    """A title that shortens with "…" when the header is narrow, instead of widening the
    window. The full title is in its tooltip and accessible name. ``TITLE_PAD`` at both sides
    of the text is what ``sizeHint`` asks for and ``_elide`` keeps free."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self._hint = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        # Said here, as Qt otherwise adds an indent of its own to a label with a border,
        # which nothing counted: the last letter was cut (task 8.28).
        self.setIndent(TITLE_PAD)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    @property
    def full_text(self) -> str:
        return self._full

    def set_title(self, title: str) -> None:
        self._full = title
        self.setAccessibleName(title)
        self.updateGeometry()
        self._elide()

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        margins = self.contentsMargins()
        width = self._text_width() + 2 * TITLE_PAD + margins.left() + margins.right()
        return QSize(width, hint.height())

    def _text_width(self) -> int:
        """The full title's width. ``sizeHint`` and ``_elide`` must both measure it this way:
        at a scale such as 125% it is rounded, and ``elidedText`` compares the exact width,
        so a title given all it asked for was shortened (task 8.28)."""
        return self.fontMetrics().horizontalAdvance(self._full)

    def minimumSizeHint(self) -> QSize:
        return QSize(TITLE_MIN_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        room = max(self.contentsRect().width() - 2 * TITLE_PAD, 10)
        shown = self._full
        if self._text_width() > room:
            shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, room)
        if shown != self.text():
            self.setText(shown)
        lines = [self._full if shown != self._full else "", self._hint]
        self.setToolTip("\n".join(line for line in lines if line))

    def set_hint(self, hint: str) -> None:
        """A line for the tooltip, under the full title when it is shortened."""
        self._hint = hint
        self._elide()


class NotebookTitle(ElidedTitle):
    """The notebook name in the reader's header. Double-click it, or press Enter or F2 on
    it, to rename the notebook (``rename_requested``) while ``renamable``."""

    rename_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "readerTitle")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # for the :hover style
        self.set_renamable(True)

    @property
    def renamable(self) -> bool:
        return bool(self.property("renamable"))

    def set_renamable(self, renamable: bool) -> None:
        self.set_hint(RENAME_NOTEBOOK_TIP if renamable else RENAME_BLOCKED_TIP)
        if self.property("renamable") == renamable:
            return
        self.setProperty("renamable", renamable)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_title(self, title: str) -> None:
        super().set_title(title)
        self.setAccessibleName(f"Notebook {title}")
        self.setAccessibleDescription(RENAME_NOTEBOOK_TIP)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.renamable:
            self.rename_requested.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        if plain and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            if self.renamable:
                self.rename_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


PICTURE_FILTER: Final = "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;All files (*)"
# Settings that change how the page is laid out (task 7.18): the note opens again on
# leaving Settings after one changed, so it comes back at its saved place. Others (the
# theme, Select whole blocks) apply in place.
LOOK_KEYS: Final = frozenset(
    {
        store.TEXT_SIZE.key,
        store.NOTE_FONT.key,
        store.LANGUAGE_FONTS.key,
        store.READER_WIDTH.key,
        store.LINE_SPACING.key,
        store.PAGE_TAGS.key,
    }
)


VIEW_MODE_RADIUS: Final = design_scale.pill(40)  # behind the view shown, as the buttons' corners


def _round_button(name: str, tip: str) -> QToolButton:
    button = QToolButton()
    button.setProperty("role", "iconRound")
    set_icon(button, name, "text")
    button.setIconSize(QSize(22, 22))
    button.setFixedSize(48, 48)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    return button


class Stored(Enum):
    """What storing an edit did (``ReaderScreen._store_edits``)."""

    SAVED = auto()
    UNCHANGED = auto()  # nothing differed from the stored note
    FAILED = auto()


class ReaderScreen(QWidget):
    import_requested = Signal(int)  # notebook id
    pdf_import_requested = Signal(int, object)  # notebook id, list of PDF Paths: import now
    guide_chapter_requested = Signal()  # the editing guide's link to Getting started
    guide_close_requested = Signal()  # the close button of Getting started (task 5.11)
    copy_open_requested = Signal(int)  # the copy of Getting started to open (task 7.10)
    note_deleted = Signal(int)  # note id
    notebook_renamed = Signal(int)  # notebook id
    saved = Signal()  # the edits were saved, by Done or by leaving (the notemate: 8.22)
    # Flashcards (task 8.8): drill a notebook, one of its notes (or None), and one branch of
    # that note (or None); and go back to the review that waits.
    drill_requested = Signal(int, object, object)
    review_requested = Signal()
    box_requested = Signal()  # back to the Card box (task 9.12)
    # A link leads to another notebook (task 9.9): open its note (notebook id, note id), at once.
    notebook_link_followed = Signal(int, int)
    full_screen_requested = Signal()  # enter or leave it (task 9.26)
    sidebar_needed = Signal()  # renaming and the outline are in the sidebar: leave it now
    study_round_finished = Signal()  # the last covered blank was answered (8.22)

    def __init__(
        self,
        repo: Repository,
        library_dir: Path,
        parent: QWidget | None = None,
        *,
        settings: QSettings | None = None,
        prefs: AppSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("readerScreen")
        self._repo = repo
        self._library_dir = library_dir
        self._state = ReaderState(settings)
        self._prefs = prefs if prefs is not None else AppSettings(settings, self)
        self._symbol_picker: SymbolPickerPopup | None = None  # while open (task 7.22)
        self._notebook_id: int | None = None
        self._notebook_font: str | None = None  # the open notebook's own (task 9.8)
        self._notebook_name = ""
        self._notes: list[Note] = []
        self._note: Note | None = None
        self._shown_id: int | None = None  # the note on the page, kept while it is read again
        self._forest: list[TreeNode] = []
        self._pages: PageImages | None = None
        self._pending_scroll = False
        self._from_start = False  # the next scroll restore goes to the first chapter
        self._open_at_top = False  # the next scroll restore goes to the top (6.8)
        self._editor: NoteEditor | None = None
        # Undo history kept after Save, for the next time a note is edited (task 6.10)
        self._kept: KeptHistories[KeptEdit] = KeptHistories()
        # Links between notes (task 9.9): the rows of other notes that links lead to (None:
        # gone), the links to this note's rows from other notes, and the way back.
        self._linked_rows: dict[int, LinkTarget | None] = {}
        self._links_here: dict[int, tuple[Backlink, ...]] = {}
        self._link_trail: list[LinkPlace] = []
        self._following = False
        self._undo_notice = ""  # the edit status, if it says an undo went back past a Save
        # Highlights made while reading since the note was opened (task 9.28): how many of the
        # newest undo steps are one, and how many of them were undone.
        self._marks_made = self._marks_undone = 0
        self._new_note_id: int | None = None  # the open note, if it was never saved
        self._reopen = False  # leaving saved an edit the page still shows (task 8.29)
        self._new_ids: dict[int, int] = {}  # the last save's: new nodes' real ids
        self.save_problem = ""  # why the note being edited could not be saved, if so
        self._draft_failing = False  # the timed draft cannot be stored, which the banner said
        self._round_open = False  # study mode: a blank is still covered (task 8.22)
        self._pdf_pages = PdfPages(self)  # the open note's PDF, drawn on a worker (5.8)
        self._pdf_mode = self._state.pdf_mode()
        self._hidden_anchor: tuple[int, int] | None = None  # the note's place, in PDF only
        self._reveal_on_settle: int | None = None  # a crop's row, shown once the note settles
        # Each side's place when it was hidden, to see whether the other side moved (6.12)
        self._hidden_page: int | None = None  # the pane's page when the note hid
        self._pane_hidden_at: tuple[int, int] | None = None  # the note's place when the pane hid
        self._viewing: int | None = None  # the version on show read-only (task 6.1)
        self._outside = 0  # search matches outside the hoisted branch (task 6.2)
        self.url_opener: Callable[[QUrl], object] = QDesktopServices.openUrl

        # Header
        self.title_label = NotebookTitle()
        self.title_label.rename_requested.connect(self.start_notebook_rename)
        self.name_edit = TitleField()
        self.name_edit.setObjectName("titleEdit")
        self.name_edit.setAccessibleName("Notebook name")
        self.name_edit.setMinimumWidth(TITLE_MIN_WIDTH)
        self.name_edit.committed.connect(self.rename_notebook)
        self.name_edit.finished.connect(self._end_notebook_rename)
        self.name_edit.hide()
        self.reading_pill = ReadingPill()
        self.search = SearchBar(SEARCH_HINT, SHORT_SEARCH_HINT)
        self.search.setObjectName("readerSearch")
        self.search.setAccessibleName("Find in this note")
        self.search.setToolTip(SEARCH_TIP)
        self.search.setClearButtonEnabled(True)
        search_field_icons(self.search, "Find in this note")
        self.search.textChanged.connect(self._on_search_changed)
        self.search.next_requested.connect(self.next_match)
        self.search.previous_requested.connect(self.previous_match)
        self.match_count = self.search.match_count
        self.previous_button = self.search.previous_button
        self.previous_button.clicked.connect(self.previous_match)
        self.next_button = self.search.next_button
        self.next_button.clicked.connect(self.next_match)
        self.hoist_button = _round_button("hoist", HOIST_TIP)
        self.hoist_button.setObjectName("hoistButton")
        set_tip(self.hoist_button, "hoist", f"{HOIST_TIP} ({{keys}})")
        self.hoist_button.clicked.connect(self.hoist_selected)
        self.study_button = QPushButton(STUDY_TEXT)
        self.study_button.setObjectName("studyToggle")
        self.study_button.setCheckable(True)
        self.study_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.study_button.setToolTip(STUDY_TIP)
        self.study_button.clicked.connect(self.set_study_mode)
        self.reset_study_button = QPushButton(RESET_STUDY_TEXT)
        self.reset_study_button.setObjectName("resetStudy")
        self.reset_study_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reset_study_button.setToolTip("Cover every blank again and clear the answers")
        self.reset_study_button.clicked.connect(self.reset_study)
        self.reveal_all_button = QPushButton(REVEAL_ALL_TEXT)
        self.reveal_all_button.setObjectName("revealAll")
        self.reveal_all_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reveal_all_button.setToolTip("Show every answer")
        self.reveal_all_button.clicked.connect(self.reveal_all_blanks)
        self.study_count = CountLabel()
        self.study_count.setObjectName("studyCount")
        self.study_count.setAccessibleName("Correct answers")
        self.view_modes = QFrame()
        self.view_modes.setObjectName("viewModes")
        modes_row = QHBoxLayout(self.view_modes)
        modes_row.setContentsMargins(4, 4, 4, 4)
        modes_row.setSpacing(2)
        self.mode_buttons: dict[PdfMode, QToolButton] = {}
        for mode, icon_name, text in MODE_BUTTONS:
            button = QToolButton()
            button.setProperty("role", "viewMode")
            button.setCheckable(True)
            set_icon(button, icon_name, "text")
            button.setIconSize(QSize(20, 20))
            button.setFixedSize(40, 40)
            button.setAccessibleName(text.split(":")[0])
            button.clicked.connect(lambda _=False, m=mode: self.set_pdf_mode(m))
            modes_row.addWidget(button)
            self.mode_buttons[mode] = button
        # The tint behind the view shown slides to the next one (task 7.8).
        self.mode_pill = motion.SlidingPill(
            self.view_modes, list(self.mode_buttons.values()), VIEW_MODE_RADIUS
        )
        self.full_button = _round_button(full_screen.NAME, full_screen.ENTER_TEXT)
        self.full_button.setObjectName("fullScreenButton")
        full_screen.show_state(self.full_button, False)
        self.full_button.clicked.connect(self.full_screen_requested)
        self.more_button = _round_button("more", MORE_TIP)
        self.more_button.setObjectName("headerMore")
        self.more_button.clicked.connect(self.open_header_menu)
        self.more_menu = HeaderMenu(self.more_button, self)
        self.more_menu.aboutToHide.connect(self._later(self._after_header_menu))
        self.reset_study_action = self._menu_action("eye_off", self.reset_study)
        self.reveal_all_action = self._menu_action("eye", self.reveal_all_blanks)
        self.hoist_action = self._menu_action("hoist", self._hoist_from_menu)
        self.full_action = self._menu_action(full_screen.NAME, self.full_screen_requested.emit)
        self.collapse_all_action = self._menu_action("collapse_all", self.collapse_all)
        self.expand_all_action = self._menu_action("expand_all", self.expand_all)
        self.drill_note_action = self._menu_action("cards", self.drill_note)
        self.drill_notebook_action = self._menu_action("cards", self.drill_notebook)
        self.open_original_action = self._menu_action("open_external", self.open_original)
        self.history_action = self._menu_action("history", self._toggle_history)
        self.history_action.setCheckable(True)
        self.edit_button = EditButton()
        self.edit_button.setAccessibleName(EDIT_TEXT)
        set_tip(self.edit_button, "edit", f"{EDIT_TEXT} ({{keys}})")
        self.edit_button.clicked.connect(self._on_edit_button)
        # Getting started only: back to where Help opened it from (the window sets the tip).
        self.close_guide_button = _round_button("close", "Close Getting started")
        self.close_guide_button.setObjectName("closeGuideButton")
        self.close_guide_button.clicked.connect(self.guide_close_requested)
        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.setInterval(SAVED_MS)
        self._saved_timer.timeout.connect(self._hide_saved)

        self.header = ReaderHeader(
            title=self.title_label,
            field=self.name_edit,
            reading=self.reading_pill,
            search=self.search,
            study_count=self.study_count,
            study_tools=(self.reset_study_button, self.reveal_all_button),
            study=self.study_button,
            focus=self.hoist_button,
            views=self.view_modes,
            full=self.full_button,
            more=self.more_button,
            edit=self.edit_button,
            close=self.close_guide_button,
        )

        # Body
        self.sidebar = ChapterSidebar()
        self.add_button = self.sidebar.add_button
        self.add_menu = QMenu(self.add_button)
        self.add_menu.setObjectName("addMenu")
        self.new_note_action = self.add_menu.addAction(NEW_NOTE_TEXT, self.new_note)
        self.import_action = self.add_menu.addAction(IMPORT_TEXT, self._on_add)
        self.add_menu.aboutToHide.connect(self._later(self._after_add_menu))
        self.add_button.setMenu(self.add_menu)
        animate_icons(  # task 7.8: the icons play on hover
            self.previous_button,
            self.next_button,
            self.hoist_button,
            *self.mode_buttons.values(),
            self.full_button,
            self.more_button,
            self.edit_button,
            self.close_guide_button,
            self.add_button,
        )
        self.sidebar.set_open(self._state.sidebar_open())
        self.sidebar.open_changed.connect(self._state.set_sidebar_open)
        self.sidebar.open_changed.connect(self._on_sidebar_by_hand)
        self._sidebar_by_hand = False  # the student opened or closed it: leave it (task 9.3)
        self._sidebar_made_room = False  # closed by the app, to open again
        self._full_screen = False  # only the header and the note show (task 9.26)
        self.sidebar.note_requested.connect(self._on_sidebar_note)
        self.sidebar.note_moved.connect(self.move_note)
        self.sidebar.rename_requested.connect(self.rename_from_sidebar)
        self.sidebar.delete_requested.connect(self.delete_note)
        self.sidebar.export_requested.connect(self.export_note)
        self.sidebar.note_renamed.connect(self._on_sidebar_rename)
        self.sidebar.rename_done.connect(self._on_rename_done)
        self.sidebar.outline_requested.connect(self.toggle_outline_for)
        self.outline = SidebarOutline()
        self.outline.jump_requested.connect(self.go_to_section)
        self.outline.focus_requested.connect(self.focus_on_section)
        self.outline.escape_pressed.connect(self.focus_note)
        self.sidebar.set_outline(self.outline)
        self.sidebar.set_outline_open(self._state.outline_open())
        self._in_view_timer = QTimer(self)
        self._in_view_timer.setSingleShot(True)
        self._in_view_timer.setInterval(IN_VIEW_DELAY_MS)
        self._in_view_timer.timeout.connect(self._show_in_view)
        self.note_view = NoteView()
        self._apply_view_settings()
        self.note_view.scroll_saver = self._save_scroll
        self.note_view.collapsed_changed.connect(self._on_collapsed_changed)
        self.note_view.page_requested.connect(self.open_page)
        self.note_view.hoist_changed.connect(self._on_hoist_changed)
        self.note_view.hoist_requested.connect(self.hoist)
        self.note_view.pill_requested.connect(self.set_pill)
        self.note_view.callout_requested.connect(self.set_callout)
        self.note_view.callout_state = self.callout_state
        self.note_view.hide_requested.connect(self.toggle_hidden)
        self.note_view.graph_requested.connect(self._later(self.edit_graph))
        self.note_view.new_graph_requested.connect(self._later(self.new_graph))
        self.note_view.graph_save_requested.connect(self._later(self.save_graph_copy))
        self.note_view.chart_requested.connect(self._later(self.edit_chart))
        self.note_view.new_chart_requested.connect(self._later(self.new_chart))
        self.note_view.table_chart_requested.connect(self._later(self.chart_from_table))
        self.note_view.diagram_requested.connect(self._later(self.edit_diagram))
        self.note_view.new_diagram_requested.connect(self._later(self.new_diagram))
        self.note_view.can_link_pages = self.can_link_pages
        self.note_view.link_requested.connect(self._later(self.link_page))
        self.note_view.unlink_requested.connect(self._later(self.unlink_page))
        self.note_view.note_link_followed.connect(self._later(self.follow_link))
        self.note_view.link_choices = self.link_choices
        self.note_view.move_under_requested.connect(self._later(self.move_under))
        self.note_view.can_make_cards = lambda: self._note is not None and self._viewing is None
        self.note_view.card_requested.connect(self._later(self.toggle_card))
        self.note_view.drill_requested.connect(self._later(self.drill_branch))
        self.selection_count = SelectionCount(self.note_view)
        self.marker = ReadingMarker(
            self.note_view, lambda: self._highlight_colour, self._can_highlight_text
        )
        self.marker.chosen.connect(self.highlight_reading)
        self.marker.copy_asked.connect(self.copy_rows)
        self.note_view.study_changed.connect(self._show_study)
        self.note_view.tree_shown.connect(self._show_outline)
        self.note_view.verticalScrollBar().valueChanged.connect(self._in_view_timer.start)
        self.hoist_bar = HoistBar()
        self.hoist_bar.crumb_chosen.connect(self.hoist)
        self.hoist_bar.hide()
        self.empty_state = self._build_empty_state()
        self._pages_stack = QStackedWidget()
        self._pages_stack.addWidget(self.note_view)
        self._pages_stack.addWidget(self.empty_state)
        panel = QFrame()
        panel.setObjectName("readerPanel")
        panel.setProperty("role", "panel")
        self.edit_bar = self._build_edit_bar()
        inner = QVBoxLayout(panel)
        inner.setContentsMargins(0, 6, 6, 6)
        inner.setSpacing(10)
        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(PAGE_BAR_MARGIN, 14, 18, 0)
        bar_row.addWidget(self.edit_bar)
        inner.addLayout(bar_row)
        # A note that could not be saved says so until the student closes it (task 8.29).
        self.save_banner = NoticeBar("saveBanner", "Dismiss the message")
        save_row = QHBoxLayout()
        save_row.setContentsMargins(PAGE_BAR_MARGIN, 0, 18, 0)
        save_row.addWidget(self.save_banner)
        inner.addLayout(save_row)
        # Flashcards (task 8.8): why a row cannot be one, and the way back to a review that
        # waits while the student looks at a card's row.
        self.card_notice = NoticeBar("cardNotice", "Dismiss the message")
        self.review_notice = NoticeBar("reviewNotice", "Dismiss the message")
        self.review_button = self.review_notice.add_button(BACK_TO_REVIEW_TEXT)
        self.review_button.clicked.connect(self.review_requested)
        self.review_notice.dismissed.connect(self.focus_note)
        self.box_notice = NoticeBar("boxNotice", "Dismiss the message")  # task 9.12
        self.box_button = self.box_notice.add_button(BACK_TO_BOX_TEXT)
        self.box_button.clicked.connect(self.box_requested)
        self.box_notice.dismissed.connect(self.focus_note)
        self.link_notice = NoticeBar("linkNotice", "Dismiss the message")  # task 9.9
        self.link_button = self.link_notice.add_button(BACK_TO_LINK_TEXT)
        self.link_button.clicked.connect(self.back_from_link)
        self.link_notice.dismissed.connect(self._dismiss_link_notice)
        for notice in (self.link_notice, self.review_notice, self.box_notice, self.card_notice):
            notice_row = QHBoxLayout()
            notice_row.setContentsMargins(PAGE_BAR_MARGIN, 0, 18, 0)
            notice_row.addWidget(notice)
            inner.addLayout(notice_row)
        # Task 7.9: Getting started says it is a practice notebook, above its notes.
        self.practice_banner = PracticeBanner()
        self.practice_banner.hide()
        self.practice_banner.copy_requested.connect(self.copy_guide)
        self.practice_banner.open_requested.connect(self._open_guide_copy)
        self.practice_banner.link_requested.connect(self._open_guide_link)
        self._guide_copy: tuple[int, int] | None = None  # (the guide, its last copy): 7.10
        banner_row = QHBoxLayout()
        banner_row.setContentsMargins(PAGE_BAR_MARGIN, 0, 18, 0)
        banner_row.addWidget(self.practice_banner)
        inner.addLayout(banner_row)
        # An import saved with no review says here what it left out: under the edit bar and
        # its one-time tip.
        self.left_out_banner = LeftOutBanner()
        left_out_row = QHBoxLayout()
        left_out_row.setContentsMargins(PAGE_BAR_MARGIN, 0, 18, 0)
        left_out_row.addWidget(self.left_out_banner)
        inner.addLayout(left_out_row)
        crumb_row = QHBoxLayout()
        crumb_row.setContentsMargins(PAGE_BAR_MARGIN, 0, 18, 0)
        crumb_row.addWidget(self.hoist_bar)
        inner.addLayout(crumb_row)
        # The editing guide sits beside the note, under the edit bar: the bar keeps the
        # page's full width, so none of its controls get squeezed.
        self.editing_guide = EditingGuidePanel(build_now=False)
        self.editing_guide.closed.connect(lambda: self.set_editing_guide_open(False))
        self.editing_guide.chapter_requested.connect(self.guide_chapter_requested)
        self.editing_guide.hide()
        self.history_panel = HistoryPanel()
        self.history_panel.closed.connect(lambda: self.set_history_open(False))
        self.history_panel.version_chosen.connect(self.view_version)
        self.history_panel.current_chosen.connect(self.view_current)
        self.history_panel.rename_requested.connect(self.rename_version)
        self.history_panel.restore_requested.connect(self.restore_version)
        self.history_panel.hide()
        page_row = QHBoxLayout()
        page_row.setContentsMargins(0, 0, 0, 0)
        page_row.setSpacing(8)
        page_row.addWidget(self._pages_stack, 1)
        page_row.addWidget(self.editing_guide)
        page_row.addWidget(self.history_panel)
        inner.addLayout(page_row)
        self.note_panel = panel
        # The note side keeps room to read in Split; the drop zone of an empty notebook
        # (never beside a PDF) does not widen it.
        self.note_view.setMinimumWidth(MIN_NOTE_WIDTH)
        self.empty_state.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.pdf_pane = PdfPane(self._pdf_pages)
        self.pdf_pane.area.set_drag_pan(self._prefs.get(store.PDF_DRAG_PAN))
        self.pdf_pane.place_changed.connect(self._on_pdf_place_changed)
        self.pdf_pane.go_to_selected_requested.connect(self.go_to_selected)
        self.pdf_pane.note_previous_requested.connect(self.previous_note)
        self.pdf_pane.note_next_requested.connect(self.next_note)
        self.note_view.note_nav.previous_requested.connect(self.previous_note)
        self.note_view.note_nav.next_requested.connect(self.next_note)
        self.pdf_pane.open_viewer_requested.connect(self.open_in_viewer)
        self.pdf_pane.preset_requested.connect(self.set_split_share)
        self.pdf_pane.crop_chosen.connect(self.insert_crop)
        self.pdf_pane.crop_destination = self.crop_destination
        self.pdf_pane.set_scroll_mode(self._state.pdf_scroll_mode())
        self.pdf_pane.scroll_mode_changed.connect(self._state.set_pdf_scroll_mode)
        self.linked_scroll = LinkedScroll(
            self.note_view,
            self.pdf_pane,
            active=self.scroll_linked,
            paused=self._link_paused,
            row_for_page=self._row_for_page,
            page_for_row=self._page_for_row,
            page_with_rows=lambda page: nearest_page(self._pages_with_rows(), page),
            parent=self,
        )
        self.pdf_pane.set_linked(self._prefs.get(store.LINK_SCROLL))
        self.pdf_pane.link_toggled.connect(self.set_scroll_linked)
        self.pdf_pane.hide()
        self._pdf_pages.failed.connect(self._on_pdf_failed)
        self._pdf_pages.opened.connect(self._on_pdf_opened)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("readerSplit")
        self.splitter.setChildrenCollapsible(False)  # the mode buttons hide a side instead
        self.splitter.setHandleWidth(PANE_GAP - 2 * DIVIDER_SIDE_MARGIN)
        self.splitter.addWidget(panel)
        self.splitter.addWidget(self.pdf_pane)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.splitterMoved.connect(self._on_divider_moved)
        self.note_view.current_changed.connect(self._show_go_button)
        self.note_view.selection_changed.connect(self._show_go_button)
        body = QHBoxLayout()
        body.setSpacing(PANE_GAP)
        body.addWidget(self.sidebar)
        body.addWidget(self.splitter, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 14, 28, 24)
        layout.setSpacing(22)
        layout.addWidget(self.header)
        layout.addLayout(body, 1)

        self._shortcuts: list[QShortcut] = [
            bind(self, name, slot, guard=self._key_guard(name))
            for name, slot in (
                ("collapse_all", self.collapse_all),
                ("expand_all", self.expand_all),
                ("save", self._save_key),
                ("undo", self.undo),
                ("redo", self.redo),
                ("copy_rows", self.copy_rows),
                ("cut_rows", self.cut_rows),
                ("paste_rows", self.paste_rows),
                ("row_menu", self.note_view.menus.open_row_menu),
                ("move_under", self._move_under_key),
                ("more_tools", self.open_more_tools),
                ("insert_table", self.insert_table),
                ("equation", self.insert_equation),
                ("move_up", self.move_up),
                ("move_down", self.move_down),
                ("edit", self._edit_key),
                ("flashcard", self._card_key),
                ("pdf_mode", self.cycle_pdf_mode),
                ("pdf_crop", self.toggle_crop),
                ("pdf_link", self.toggle_scroll_link),
                *((name, lambda f=fmt: self.toggle_format(f)) for name, fmt in FORMAT_KEYS.items()),
            )
        ]
        # Subscript and Superscript (task 7.20) on the note only: the PDF pane keeps its
        # own Ctrl/Cmd+= (zoom in) while it has the focus, and the two never both fire.
        self._shortcuts += [
            bind(
                self.note_view,
                kind.value,
                partial(self.toggle_script, kind),
                guard=self._key_guard(kind.value),
            )
            for kind in (Script.SUB, Script.SUPER)
        ]
        # Symbol (task 7.22): the symbol picker beside the cursor, on the note only.
        self._shortcuts.append(
            bind(
                self.note_view,
                "symbol",
                self.open_symbol_picker,
                guard=self._key_guard("symbol"),
            )
        )
        # Links between notes (task 9.9): make one while typing, follow one from its row.
        self._shortcuts += [
            bind(self.note_view, "link", self.open_links, guard=self._key_guard("link")),
            bind(
                self.note_view,
                "follow_link",
                self.note_view.links.follow_from_row,
                guard=self._key_guard("follow_link"),
            ),
        ]
        self._shortcuts += [
            bind(self, "note_previous", self.previous_note, guard=self._note_key_guard),
            bind(self, "note_next", self.next_note, guard=self._note_key_guard),
        ]
        self._shortcuts.append(
            bind(
                self,
                "find",
                self.focus_search,
                context=Qt.ShortcutContext.WindowShortcut,
                guard=lambda: self.isVisible() and not popup_open(self),
            )
        )
        self._shortcuts += [
            bind(self, "hoist", self.hoist_selected, guard=self._hoist_key_allowed),
            bind(self, "step_out", self.step_out, guard=self._hoist_key_allowed),
            bind(self, "outline", self._outline_key),
            bind(self, "highlight", self._highlight_key),
        ]
        # Quick insert (task 6.6): Ctrl/Cmd+Alt and a digit, like Insert's items.
        row_guard = self._key_guard("insert_table")
        for node_type in toolbar_choices.INSERT_KEYS:
            self._shortcuts.append(
                bind(
                    self,
                    insert_name(node_type),
                    partial(self.insert_node, node_type),
                    guard=row_guard,
                )
            )
        # Quick type switch (task 8.3): Ctrl/Cmd+Shift and a digit, like the type chooser.
        for node_type in toolbar_choices.TYPE_KEYS:
            self._shortcuts.append(
                bind(
                    self,
                    type_name(node_type),
                    partial(self.change_type, node_type),
                    guard=row_guard,
                )
            )
        self._set_enabled(False)
        self._apply_pdf_mode()
        self._guide_while_reading = False
        self._look_changed = False  # a LOOK_KEYS setting changed since the note opened
        self._highlight_colour = Format.HIGHLIGHT_YELLOW  # Ctrl/Cmd+Shift+H's colour
        self._show_editing_guide()
        self._prefs.changed.connect(self._on_setting)
        self.note_view.edit_wanted_here.connect(self._say_how_to_edit)
        theme_signal().changed.connect(self.note_view.restyle)

    def _build_empty_state(self) -> QWidget:
        """A notebook with no notes (task 5.3): a drop zone that imports a PDF into it, and
        beside it New note, to write one from scratch."""
        state = QWidget()
        state.setObjectName("readerEmptyState")
        self.drop_zone = PdfDropZone()
        self.drop_zone.pdf_dropped.connect(self._import_pdf)
        self.drop_zone.choose_clicked.connect(self.choose_pdf)
        self.empty_import_button = self.drop_zone.choose_button
        self.empty_new_button = QPushButton(NEW_NOTE_TEXT)
        self.empty_new_button.setProperty("role", "primary")
        self.empty_new_button.setToolTip("Write a note from scratch, with no file")
        self.empty_new_button.clicked.connect(self.new_note)
        or_label = QLabel("or")
        or_label.setProperty("role", "muted")
        row = QHBoxLayout()
        row.setSpacing(20)
        row.addWidget(self.drop_zone, 1)
        row.addWidget(or_label)
        row.addWidget(self.empty_new_button)
        layout = QVBoxLayout(state)
        layout.setContentsMargins(36, 32, 36, 32)
        layout.setSpacing(16)
        layout.addLayout(row)
        layout.addStretch()
        return state

    @Slot()
    def choose_pdf(self) -> None:
        """The drop zone's "choose a file": pick one or more files (task 7.11), and import
        them into this notebook."""
        paths = self._ask_pdfs()
        if paths:
            self._import_pdf(paths)

    def _ask_pdfs(self) -> list[Path]:
        names, _ = QFileDialog.getOpenFileNames(self, "Choose files", "", DIALOG_FILTER)
        return [Path(name) for name in names]

    def _import_pdf(self, paths: list[Path]) -> None:
        if self._notebook_id is not None and paths and self.leave_edit_mode():
            self.save_view_state()
            self.pdf_import_requested.emit(self._notebook_id, list(paths))

    def _build_edit_bar(self) -> EditToolbar:
        """The edit toolbar (task 4.2): shown in edit mode, acting on the selection."""
        bar = EditToolbar("Undo", "Redo", "Move under…")
        # The keys in these follow the keys the student records in Settings.
        set_tip(bar.undo_button, "undo", UNDO_TIP)
        set_tip(bar.redo_button, "redo", "Redo ({keys})")
        set_tip(bar.move_under_button, "move_under", "Move under… ({keys})")
        bar.format_chosen.connect(self.toggle_format)
        bar.script_chosen.connect(self.toggle_script)
        # After the Format menu has closed and given the focus back to the row.
        bar.symbol_clicked.connect(lambda: QTimer.singleShot(0, self.open_symbol_picker))
        bar.link_clicked.connect(lambda: QTimer.singleShot(0, self.open_links))
        bar.equation_clicked.connect(lambda: QTimer.singleShot(0, self.insert_equation))
        bar.highlight_chosen.connect(self.highlight)
        bar.highlight_toggled.connect(self.toggle_highlight)
        bar.hidden_toggled.connect(self.toggle_hidden)
        bar.hidden_state = self.hidden_state
        self.toolbar = bar
        animate_icons(*bar.findChildren(QToolButton))
        self.undo_button = bar.undo_button
        self.redo_button = bar.redo_button
        self.edit_status = bar.status
        bar.undo_clicked.connect(self.undo)
        bar.redo_clicked.connect(self.redo)
        bar.focus_return.connect(self._return_focus_to_note)
        bar.type_chosen.connect(self.change_type)
        bar.pill_toggled.connect(self.toggle_pill)
        bar.callout_chosen.connect(lambda p: self.set_callout(self.selected_ids(), p))
        bar.callout_state = lambda: self.callout_state(self.selected_ids())
        bar.size_chosen.connect(lambda v: self._on_selection(lambda e, ids: e.set_size(ids, v)))
        bar.colour_chosen.connect(lambda v: self._on_selection(lambda e, ids: e.set_colour(ids, v)))
        bar.indent_clicked.connect(lambda: self._on_selection(lambda e, ids: e.indent(ids)))
        bar.outdent_clicked.connect(lambda: self._on_selection(lambda e, ids: e.outdent(ids)))
        bar.move_under_clicked.connect(lambda: self.move_under())
        bar.remove_line_clicked.connect(self.remove_lines)
        bar.drop_block_clicked.connect(self.drop_blocks)
        bar.insert_chosen.connect(self.insert_node)
        # After the menu has closed and given the focus back to the row.
        bar.graph_clicked.connect(lambda: QTimer.singleShot(0, self.new_graph))
        bar.chart_clicked.connect(lambda: QTimer.singleShot(0, self.new_chart))
        bar.diagram_clicked.connect(lambda: QTimer.singleShot(0, self.new_diagram))
        self.note_view.current_changed.connect(self._show_selection)
        self.note_view.selection_changed.connect(self._show_selection)
        bar.hide()
        return bar

    # Settings (task 5.2)

    @property
    def prefs(self) -> AppSettings:
        return self._prefs

    def _note_fonts(self) -> NoteFonts:
        prefs, own = self._prefs, self._notebook_font
        return resolve_fonts(prefs.get(store.NOTE_FONT), prefs.get(store.LANGUAGE_FONTS), own)

    def _apply_view_settings(self, *, opening: bool = False) -> None:
        """``opening``: a note is about to be shown, and takes the fonts with it."""
        prefs, view = self._prefs, self.note_view
        view.set_select_blocks(prefs.get(store.SELECT_BLOCKS))
        view.set_text_size(prefs.get(store.TEXT_SIZE))
        if not opening:
            view.set_fonts(self._note_fonts())
        view.set_reader_width(narrow=prefs.get(store.READER_WIDTH) is ReaderWidth.NARROW)
        compact = prefs.get(store.LINE_SPACING) is LineSpacing.COMPACT
        view.set_line_spacing(COMPACT_LEADING if compact else LEADING)
        view.set_tag_mode(TagMode(prefs.get(store.PAGE_TAGS).value))
        view.escape_leaves_rows = prefs.get(store.ESCAPE_LEAVES_ROWS)
        view.typing.set_symbol_names(prefs.get(store.SYMBOL_NAMES))
        self._repo.retention = store.retention(prefs)  # version pruning (task 6.15)

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in LOOK_KEYS:
            self._look_changed = True
        if key == store.EDITING_GUIDE_OPEN.key:
            self._show_editing_guide()
            return
        if key.startswith(store.SHORTCUT_PREFIX):
            shortcuts.set_custom(self._prefs.custom_shortcuts())  # before the keys are shown
            self.editing_guide.refresh()
        self._apply_view_settings()
        if key == store.PDF_DRAG_PAN.key:
            self.pdf_pane.area.set_drag_pan(self._prefs.get(store.PDF_DRAG_PAN))
        if key == store.LINK_SCROLL.key:
            self._show_scroll_link()
        if key == store.SHOW_BREADCRUMB.key:
            self._show_hoist()
        if key == store.HOIST_SEARCH.key:
            self.refresh_search()
        if key == store.OUTLINE_DEPTH.key:
            self._show_outline()
        if key in (store.BLANK_LENGTH.key, store.STUDY_TYPOS.key):
            self._apply_study_settings()
        if key == store.DRAG_HANDLES.key and self._editor is not None:
            self.note_view.set_editing(True, handles=self._prefs.get(store.DRAG_HANDLES))

    def show_import_notice(self, left_out: int, read: int, pages: int) -> None:
        """Say above the open note, just imported, how many items the import left out (0
        after a review, which showed them) and that the text of ``read`` of its ``pages``
        was read from pictures. It goes when dismissed, or when another note opens."""
        if self._note is not None:
            self.left_out_banner.show_import(
                left_out, read, pages, crop=self.pdf_path() is not None
            )

    def set_practice_banner(self, shown: bool) -> None:
        """Show the practice-notebook banner (in Getting started), or hide it. The notice
        of a copy stays only while the same guide is shown: made again, it starts clean."""
        copied = self._guide_copy
        if not shown or copied is None or copied[0] != self.notebook_id:
            self._guide_copy = None
            self.practice_banner.reset()
        self.practice_banner.setVisible(shown)
        self._sync_guide_links()

    def _sync_guide_links(self) -> None:
        """The links of the guide note on show (task 7.14), in the practice banner."""
        note = self._note
        links = GUIDE_LINKS.get(note.title, ()) if note is not None else ()
        self.practice_banner.set_links(links if self.practice_banner.isVisibleTo(self) else ())

    @Slot(str)
    def _open_guide_link(self, url: str) -> None:
        """Open a guide link in the browser (only on its click), focus back on the note."""
        self.url_opener(QUrl(url))
        self.focus_note()

    @Slot()
    def copy_guide(self) -> Notebook | None:
        """Copy to my notebooks (task 7.10): the Getting started notebook becomes an ordinary
        notebook. In edit mode the note is saved first, as Done does (task 8.29), so the copy
        has everything on screen; if it cannot be saved nothing is copied. The focus goes
        back to the note."""
        if not self.practice_banner.isVisible() or popup_open(self):
            return None
        if self._editor is not None and not self.save_edits():
            return None
        return self._copy_guide_now()

    def _copy_guide_now(self) -> Notebook | None:
        notebook_id = self.notebook_id
        if notebook_id is None:
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            copy = duplicate_notebook(self._repo, notebook_id, self._library_dir)
        except OSError as error:
            show_popup(self, MessagePopup(COPY_GUIDE_ERROR, f"{error.strerror or error}."))
            return None
        finally:
            QApplication.restoreOverrideCursor()
        self._guide_copy = (notebook_id, copy.id)
        self.practice_banner.show_copied(copy.name)
        self.focus_note()
        return copy

    @Slot()
    def _open_guide_copy(self) -> None:
        """The notice's Open copy: the copy opens as any notebook; leaving the guide so
        resets it the next time it is opened."""
        copied = self._guide_copy
        if copied is not None and not popup_open(self):
            self.copy_open_requested.emit(copied[1])

    def set_guide_close(self, tip: str | None) -> None:
        """Show the close button of Getting started with ``tip`` ("Back to your note"),
        or hide it (None)."""
        button = self.close_guide_button
        if tip is not None:
            button.setToolTip(tip)
        self.header.want(button, tip is not None)

    def apply_sidebar_start(self) -> None:
        """Open or collapse the sidebar as the Chapter sidebar setting says, when a
        notebook is opened from the Notebooks screen."""
        start = self._prefs.get(store.SIDEBAR_START)
        if start is store.SidebarStart.EXPANDED:
            self.sidebar.set_open(True)
        elif start is store.SidebarStart.COLLAPSED:
            self.sidebar.set_open(False)
        else:
            self.sidebar.set_open(self._state.sidebar_open())
        self._sidebar_by_hand = self._sidebar_made_room = False
        self._fit_sidebar()

    @Slot(bool)
    def _on_sidebar_by_hand(self, _open: bool) -> None:
        self._sidebar_by_hand, self._sidebar_made_room = True, False

    def _fit_sidebar(self) -> None:
        """Close the sidebar when what is open beside it does not fit, and open it again
        when there is room (task 9.3). Not once the student has opened or closed it, until
        a notebook is next opened; and never remembered as their choice."""
        layout = self.layout()
        if self._full_screen or self._sidebar_by_hand or layout is None or not self.isVisible():
            return
        page = self.note_panel.layout()
        if page is not None:
            page.activate()  # measured with a panel just shown or hidden
        margins = layout.contentsMargins()
        room = self.width() - margins.left() - margins.right() - SIDEBAR_WIDTH - PANE_GAP
        fits = self.splitter.minimumSizeHint().width() <= room
        if self.sidebar.is_open and not fits:
            focus = QApplication.focusWidget()
            if focus is not None and self.sidebar.list_scroll.isAncestorOf(focus):
                self.focus_note()  # its title or its outline is about to go
            self._sidebar_made_room = True
            self.sidebar.set_open(False)
        elif fits and self._sidebar_made_room:
            self._sidebar_made_room = False
            self.sidebar.set_open(True)

    # What is open

    @property
    def repo(self) -> Repository:
        return self._repo

    @property
    def state(self) -> ReaderState:
        return self._state

    @property
    def notebook_id(self) -> int | None:
        return self._notebook_id

    @property
    def note(self) -> Note | None:
        return self._note

    @property
    def note_id(self) -> int | None:
        return self._note.id if self._note is not None else None

    @property
    def stats(self) -> ReadingStats:
        return self.reading_pill.stats

    def is_new_note(self) -> bool:
        """True while the open note is a blank note never saved (task 4.6)."""
        return self._note is not None and self._new_note_id == self._note.id

    def leaving_deletes(self) -> bool:
        """The open note is new and untouched: leaving edit mode deletes it (task 4.6)."""
        return self.is_new_note() and self._editor is not None and not self._editor.session.changed

    def is_empty(self) -> bool:
        return self._pages_stack.currentWidget() is self.empty_state

    def show_notebook(self, notebook_id: int, note_id: int | None = None) -> bool:
        """Show the notebook, on ``note_id`` if it is one of its notes, else (with "Where
        I left off") on the note it was last left on, else on its first note. False if
        the notebook no longer exists. A note being edited is saved first; if it cannot be,
        it stays open and this is False too."""
        if not self.leave_edit_mode():
            return False
        self.save_view_state()
        notebook = self._repo.get_notebook(notebook_id)
        if notebook is None:
            self._notebook_id = None
            return False
        if self._notebook_id != notebook_id:
            self.marker.stop_keeping()
        self._notebook_id = notebook_id
        self._notes = self._repo.list_notes(notebook_id)
        self._notebook_name = notebook.name
        self._notebook_font = notebook.font
        self._set_title(notebook.name)
        self.sidebar.set_notes([self._sidebar_note(n) for n in self._notes])
        if note_id is None and self._prefs.get(store.OPEN_AT) is OpenAt.LAST_PLACE:
            note_id = self._state.last_note(notebook_id)  # where the notebook was left
        target = next((n for n in self._notes if n.id == note_id), None)
        if target is None and self._notes:
            target = self._notes[0]
        self._close_pages()
        self._note = None
        if target is None:
            self._show_empty()
        else:
            self._open(target)
        return True

    def close_notebook(self) -> None:
        """Let go of the open notebook, which is about to be deleted (the Getting started
        sandbox, task 5.3): leave edit mode and forget its notes, keeping nothing of them."""
        self.marker.stop_keeping()
        self._end_edit_mode()
        self._close_pages()
        self._pdf_pages.close()
        self._note = None
        self._shown_id = None
        self.left_out_banner.hide()
        self.card_notice.hide()
        self._new_note_id = None
        self._viewing = None
        self._notebook_id = None
        self._notes = []

    def _sidebar_note(self, note: Note) -> SidebarNote:
        """The note's title in the sidebar: as edited, before Save, for the note in edit
        mode. Only titles are listed, not the chapters inside a note."""
        editor = self._editor
        title = editor.title if editor is not None and editor.note_id == note.id else note.title
        return SidebarNote(note.id, title)

    def _show_sidebar(self) -> None:
        self.sidebar.set_notes([self._sidebar_note(n) for n in self._notes])
        if self._note is not None:
            self.sidebar.set_current(self._note.id)
        self._show_note_nav()  # the order or a title may have changed

    def _show_empty(self) -> None:
        self.marker.stop_keeping()
        self._forest = []
        self._shown_id = None
        self.left_out_banner.hide()
        self.card_notice.hide()
        self._viewing = None
        self.note_view.preset_hoist(None)
        self.hoist_bar.set_path("", [])
        self.history_panel.hide()  # no note: no history
        self.history_action.setChecked(False)
        self.note_view.set_note(
            [], set(), text_size=self._prefs.get(store.TEXT_SIZE), show_pages=False
        )
        self._pages_stack.setCurrentWidget(self.empty_state)
        self.reading_pill.set_stats(EMPTY_STATS)
        self.sidebar.set_current(None)
        self._show_note_nav()
        self._pdf_pages.close()
        self._apply_pdf_mode()
        self._set_enabled(False)

    def _set_enabled(self, has_note: bool) -> None:
        """What needs a note; and, for all but the reading time, the note on show (not
        in PDF only)."""
        shown = has_note and self.effective_pdf_mode() is not PdfMode.PDF
        self.reading_pill.setEnabled(has_note)
        for widget in (
            self.search,
            self.hoist_button,
            self.hoist_action,
            self.collapse_all_action,
            self.expand_all_action,
            self.history_action,
        ):
            widget.setEnabled(shown)
        self.more_button.setEnabled(has_note)
        self.full_button.setEnabled(has_note or self._full_screen)
        self.edit_button.setEnabled(shown and self._viewing is None)  # a version is read-only
        self._show_study()
        self._show_count()
        self._show_outline_state()

    def _set_title(self, title: str) -> None:
        self.title_label.set_title(title)

    @Slot(int)
    def open_note(self, note_id: int) -> None:
        """Open one of the notebook's notes where it was left."""
        if self._note is not None and self._note.id == note_id:
            self.sidebar.set_current(note_id)
            return
        note = next((n for n in self._notes if n.id == note_id), None)
        if note is None or not self.leave_edit_mode():
            return
        self.save_view_state()
        self._close_pages()
        self._open(note)

    @Slot(int, int)
    def move_note(self, note_id: int, index: int) -> None:
        """Put a note at ``index`` in the notebook's order and show the new order. The
        open note and the page stay as they are."""
        if self._notebook_id is None or note_id not in {n.id for n in self._notes}:
            return
        self._notes = self._repo.move_note(note_id, index)
        self._show_sidebar()

    def _open(self, note: Note) -> None:
        self.note_view.blanks.set_study(None)  # study mode is not kept (task 6.17)
        self._look_changed = False
        self._reopen = False
        # Reading the same note again (after Save) keeps the current match where it was.
        again = self._shown_id == note.id
        follow = self._current_match() if again else None
        if not again:
            self.left_out_banner.hide()  # it was about the note before
            self.card_notice.hide()
            self.save_banner.hide()
            self._marks_made = self._marks_undone = 0
            if not self._following:
                self._forget_link_trail()
        self._viewing = None
        self.note_view.text_select.allowed = True
        self._shown_id = note.id
        self._note = note
        self._sync_guide_links()
        self._state.set_last_note(note.notebook_id, note.id)
        self._forest = self._repo.load_tree(note.id)
        self._new_note_id = note.id if is_new_note(note, self._forest) else None
        # Opened afresh, a note may start fully expanded and at its first chapter (the
        # settings); read again after Save it stays as it was.
        remember = again or self._prefs.get(store.REMEMBER_COLLAPSED)
        self._from_start = not again and self._prefs.get(store.OPEN_AT) is OpenAt.FIRST_CHAPTER
        self._apply_view_settings(opening=True)
        self.note_view.preset_hoist(self._state.hoist(note.id))
        self._read_links()
        self.note_view.links.preset_links(note.id, note.notebook_id, *self._links_shown())
        self.note_view.set_note(
            self._forest,
            self._state.collapsed(note.id) if remember else set(),
            text_size=self._prefs.get(store.TEXT_SIZE),
            show_pages=note.source_file is not None,
            pages_open=self.pdf_path() is not None,
            image_path=lambda stored: library_path(self._library_dir, stored),
            fonts=self._note_fonts(),
        )
        self._pages_stack.setCurrentWidget(self.note_view)
        self._show_hoist()
        self.reading_pill.set_stats(reading_stats(self._forest))
        self._open_pdf(note, again=again)
        self._set_enabled(True)
        self.sidebar.set_current(note.id)
        self._find(follow, jump=False)
        self._restore_scroll()
        self._show_versions()
        self._show_note_nav()
        draft = self._repo.load_draft(note.id)
        if draft is not None:  # an edit that never ended: carry on with it
            stored = {item.node.id for root in self._forest for item in root.walk()}
            try:
                tree = Tree(draft.nodes)
                if any(n.id > 0 and n.id not in stored for n in tree.walk()):
                    raise TreeError("the draft names nodes the note no longer has")
            except TreeError:  # unusable: the saved note is all there is
                self._repo.delete_draft(note.id)
            else:
                self.enter_edit_mode(draft=(tree, draft.title))
                return
        if self.is_new_note():  # never saved: it is written, not read
            self.enter_edit_mode()

    def step_aside(self) -> None:
        """The Workshop opens over the reader (task 8.7): the note stays open as it is, an
        edit included, for ``resume``. The draft is written now, in case of a crash."""
        if self._editor is not None:
            self.sidebar.commit_rename()
            self._editor.keep_draft()
        self.save_view_state()

    def resume(self, notebook_id: int, note_id: int | None) -> bool:
        """Leaving Settings (task 7.18): True if the reader can show the note as it was
        left, with nothing drawn again. False if it must open it again: it shows another
        notebook or note (Getting started), the note was being edited and leaving saved it,
        or it is gone.

        After a setting that lays the page out differently (``LOOK_KEYS``) it still
        resumes: the rows already follow it, and the saved place is scrolled to again.

        Back from the Workshop (task 8.7) an edit may still be open (``step_aside``): it
        just carries on."""
        note = self._note
        if note is None or note.id != note_id or self._notebook_id != notebook_id:
            return False
        if self._editor is not None:
            return True
        if self._reopen:
            return False
        if self._repo.get_note(note.id) is None or self._repo.load_draft(note.id) is not None:
            return False
        if self._look_changed:
            # The rows took the new look in place while Settings was open (cleanup v2
            # item 2): only the saved place is found again, once the page is shown.
            self._look_changed = False
            self._pending_scroll = True
        return True

    def reload_note(self) -> None:
        """Read the open note again, after Save (task 4.1): the page, the sidebar and the
        reading time. Collapsed nodes and the scroll position stay."""
        if self._notebook_id is None:
            return
        note_id = self.note_id
        self.save_view_state()
        self._note = None  # so show_notebook opens it again
        self.show_notebook(self._notebook_id, note_id)

    # Search

    @property
    def query(self) -> str:
        return normalise_query(self.search.text())

    def _current_match(self) -> Match | None:
        index = self.note_view.current_match
        return self.note_view.matches[index] if index is not None else None

    @Slot(str)
    def _on_search_changed(self, _text: str) -> None:
        """Search again as the query changes. The current match moves on from where it
        was, or starts from the top of the page in view, and comes into view."""
        follow = self._current_match()
        if follow is None:
            top = self.note_view.row_at_top()
            follow = Match(top.node_id, 0, 0) if top is not None else None
        self._find(follow, jump=True)

    def _find(self, follow: Match | None, *, jump: bool) -> None:
        """Find the query in the open note. With ``follow``, the current match is the
        first at or after it; with ``jump``, it is also brought into view."""
        shown = branch_forest(self._forest, self.note_view.hoist)
        skip = self.studying  # study mode: hidden text is no match (task 6.17)
        matches = find_matches(shown, self.query, skip_hidden=skip) if self._note else []
        # Hoisted, search stays in the branch; the count says what is outside (6.2).
        self._outside = 0
        if shown is not self._forest and self.query:
            everywhere = find_matches(self._forest, self.query, skip_hidden=skip)
            outside = len(everywhere) - len(matches)
            # Search in focus mode: Whole note (task 6.15). Matches outside the branch
            # leave focus mode, and the search goes on in the whole note.
            whole = self._prefs.get(store.HOIST_SEARCH) is HoistSearch.WHOLE
            if whole and outside > 0 and self.hoist(None):
                matches = everywhere
            else:
                self._outside = outside
        if not self.query:
            self.note_view.keep_peek()  # the search ended: what it opened stays open
        current = None
        if matches and follow is not None:
            order = reading_order(self._forest)
            current = match_at_or_after(matches, order, follow.node_id, follow.start)
        self.note_view.set_matches(matches, current)
        if jump and current is not None:
            self.note_view.show_match(current)
        self._show_count()

    def refresh_search(self) -> None:
        """Find again in the note as shown, keeping the current match where it was: for
        edits made on the page (task 4.1)."""
        self._find(self._current_match(), jump=False)

    @Slot()
    def next_match(self) -> None:
        self._step(forward=True)

    @Slot()
    def previous_match(self) -> None:
        self._step(forward=False)

    def _step(self, *, forward: bool) -> None:
        matches = self.note_view.matches
        if not matches or popup_open(self):
            return
        index = self.note_view.current_match
        if index is None:  # none chosen yet: from the top of the page in view
            top = self.note_view.row_at_top()
            node_id = top.node_id if top is not None else matches[0].node_id
            order = reading_order(self._forest)
            pick = match_at_or_after if forward else match_before
            index = pick(matches, order, node_id, 0)
        else:
            index = step(index, len(matches), forward)
        if index is not None:
            chosen = index
            self.note_view.jump_to(  # smooth, then a glow (task 7.8)
                matches[chosen].node_id, lambda: self.note_view.show_match(chosen)
            )
        self._show_count()

    @Slot()
    def focus_search(self) -> None:
        """Ctrl/Cmd+F: the cursor in the search bar, its text selected to type over. In PDF
        only, Split shows the note first, as the bar finds in the note."""
        if self._note is None:
            return
        if not self.note_shown():
            self.set_pdf_mode(PdfMode.SPLIT)
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    def open_at_row(self, node_id: int, text: str) -> bool:
        """Go to a row of the note just opened (task 8.23): ``text`` in the search bar, its
        match in the row as the current one, what hides the row opened, and the focus on
        it. A row that an unsaved draft deleted: the nearest one the draft still has."""
        target = self._make_way_to(node_id)
        if target is None:
            return False
        view = self.note_view
        self.search.setText(text)
        self._find(Match(target, 0, 0), jump=True)
        row = view.row(target)
        if row is None or not view.reveal(target):
            return False
        view.focus_row(row)
        return True

    def _make_way_to(self, node_id: int) -> int | None:
        """Show the note, whole if need be, to go to ``node_id``: the row to go to, or None."""
        if self._note is None:
            return None
        if not self.note_shown():
            self.set_pdf_mode(PdfMode.SPLIT)
        target = self._nearest_kept(node_id)
        if target is None:
            return None
        view = self.note_view
        if view.hoist is not None and not any(n.node.id == target for n in _walk(view)):
            self.hoist(None)  # the hoist hides it: the whole note
        # Here, not where the note was left.
        self._open_at_top = self._from_start = self._pending_scroll = False
        return target

    # Links between notes (task 9.9)

    def _read_links(self) -> None:
        """Forget what is known of other notes, and read the links to this one again."""
        self._linked_rows.clear()
        note = self._note
        self._links_here = self._repo.backlinks(note.id) if note is not None else {}

    def refresh_links(self) -> None:
        """Another note changed: show the links of the open one as they are now."""
        if self._note is not None:
            self._read_links()
            self.note_view.links.set_links(*self._links_shown())

    def _here(self) -> LinkTarget:
        """The open note, as the place of its rows."""
        note = self._note
        assert note is not None
        title = self._editor.title if self._editor is not None else note.title
        return LinkTarget(0, "", note.id, title, note.notebook_id, self._notebook_name)

    def _links_shown(self) -> tuple[dict[int, LinkTarget], dict[int, tuple[Backlink, ...]]]:
        """What the links of the note as shown lead to, and what links to its rows."""
        nodes = [item.node for root in self._forest for item in root.walk()]
        here = self._here()
        wanted = {target for node in nodes if node.marks for target in targets_of(node.marks)}
        found: dict[int, LinkTarget] = {}
        if wanted:
            found = {
                node.id: replace(here, node_id=node.id, title=title_of(node))
                for node in nodes
                if node.id in wanted
            }
            outside = wanted - found.keys()
            missing = outside - self._linked_rows.keys()
            if missing:
                read = self._repo.link_targets(missing)
                self._linked_rows.update({i: read.get(i) for i in missing})
            own = here.note_id  # a row of this note that is not shown was deleted in this edit
            found |= {
                i: row
                for i in outside
                if (row := self._linked_rows[i]) is not None
                and (row.note_id != own or self._viewing is not None)
            }
        if self._viewing is not None:
            return found, {}
        links = backlinks_in(nodes, here)
        ids = {node.id for node in nodes}
        for target, others in self._links_here.items():
            outer = tuple(link for link in others if link.note_id != here.note_id)
            if outer and target in ids:
                links[target] = links.get(target, ()) + outer
        return found, links

    def link_choices(self, node_id: int, query: str) -> tuple[list[Group], int]:
        """The rows to link to from row ``node_id``, for what was typed after the brackets."""
        note, editor = self._note, self._editor
        if note is None or editor is None:
            return [], 0
        repo = self._repo
        groups = [
            (THIS_NOTE, choices_in(editor.tree, query, self._here(), skip=node_id)),
            (THIS_NOTEBOOK, repo.link_choices(query, note.id, here=True)),
        ]
        if query.strip():  # links to other notebooks are rare: only once they are looked for
            guide = guide_id(repo, self._prefs)
            others = repo.link_choices(query, note.id, here=False, skip_notebook=guide)
            groups.append((OTHERS, others))
        return groups, note.notebook_id

    def open_links(self) -> bool:
        """The key, or Link... in the Format menu: the list of rows to link to, under the
        cursor. On a row not being typed in, the link goes to its end."""
        if self._editor is None or popup_open(self):
            return False
        view = self.note_view
        if view.editing_row is None:
            row = view.current_row
            if row is None or not view.holds(row) or not view.edit(row.node_id):
                self.edit_status.setText(NO_LINK_HERE_TEXT)
                return False
        box = view.editor
        if box is None or not box.open_links():
            self.edit_status.setText(NO_LINK_HERE_TEXT)
            return False
        return True

    def follow_link(self, source: int, target: int) -> bool:
        """Go to the row ``target``, from the row ``source`` of the open note, with a strip
        that offers the way back. An edit is saved as on any way out of a note."""
        note = self._note
        found = self._link_place(target)
        if note is None or found is None or popup_open(self):
            return False
        title = self._editor.title if self._editor is not None else note.title
        self._link_trail.append(LinkPlace(note.notebook_id, note.id, source, title))
        if not self._go_to(found.notebook_id, found.note_id, found.node_id):
            if self._link_trail:
                self._link_trail.pop()
            return False
        self._show_link_notice()
        return True

    @Slot()
    def back_from_link(self) -> bool:
        """Back to the row with the link that was followed last."""
        if not self._link_trail or popup_open(self):
            return False
        place = self._link_trail.pop()
        found = self._link_place(place.node_id)
        node_id = found.node_id if found is not None else place.node_id
        done = self._go_to(place.notebook_id, place.note_id, node_id)
        there = self._repo.get_note(place.note_id) is not None
        if not done and there and self.note_id != place.note_id:
            self._link_trail.append(place)  # the open note could not be saved: still here
        self._show_link_notice()
        if not done:
            self.focus_note()
        return done

    def _link_place(self, node_id: int) -> LinkTarget | None:
        """Where the row is now; None if it is gone."""
        if any(item.node.id == node_id for root in self._forest for item in root.walk()):
            return replace(self._here(), node_id=node_id)
        return self._repo.link_targets([node_id]).get(node_id)

    def _go_to(self, notebook_id: int, note_id: int, node_id: int) -> bool:
        """Open the note if it is another one, and put the focus on the row."""
        self._following = True
        try:
            if self.note_id != note_id:
                if self._notebook_id == notebook_id:
                    self.open_note(note_id)
                else:
                    self.notebook_link_followed.emit(notebook_id, note_id)
            elif self._viewing is not None and node_id not in reading_order(self._forest):
                self.view_current()
        finally:
            self._following = False
        return self.note_id == note_id and self.go_to_row(node_id)

    def go_to_row(self, node_id: int) -> bool:
        """Show a row of the open note, with the focus on it."""
        target = self._make_way_to(node_id)
        if target is None:
            return False
        view = self.note_view

        def move() -> bool:
            row = view.row(target)
            if row is None or not view.reveal(target):
                return False
            view.close_editor()
            view.focus_row(row)
            return True

        return view.jump_to(target, move)

    def _show_link_notice(self) -> None:
        """The strip above the note, while there is a way back from a link."""
        if not self._link_trail:
            self.link_notice.hide()
            return
        place = self._link_trail[-1]
        same = place.note_id == self.note_id
        self.link_button.setText(BACK_TO_LINK_TEXT if same else back_to_note_text(place.title))
        self.link_notice.show_text(FROM_LINK_TEXT)

    def _forget_link_trail(self) -> None:
        self._link_trail.clear()
        self.link_notice.hide()

    @Slot()
    def _dismiss_link_notice(self) -> None:
        self._link_trail.clear()
        self.focus_note()

    def _kept_edit(self, tree: Tree, note: Note) -> KeptEdit | None:
        """The note's undo history kept at its last save, if the note is still as saved. The
        titles its links show may have changed since, in other notes."""

        def fresh(kept_tree: Tree, kept: KeptEdit) -> tuple[Tree, KeptEdit]:
            found = self._repo.link_targets(kept.history.outside_links())
            history = relinked(kept.history, found)
            return (history.tree if found else kept_tree), replace(kept, history=history)

        self._kept.change(note.id, fresh)
        return self._kept.get(note.id, tree, note.title)

    def _nearest_kept(self, node_id: int) -> int | None:
        """``node_id`` if the note shown has it, else the nearest row of the saved note
        that it has: the next one down, else the one above."""
        kept = reading_order(self._forest)
        if node_id in kept or self._note is None:
            return node_id if node_id in kept else None
        saved = list(reading_order(self._repo.load_tree(self._note.id)))
        if node_id not in saved:
            return next(iter(kept), None)
        at = saved.index(node_id)
        around = [*saved[at + 1 :], *reversed(saved[:at])]
        return next((other for other in around if other in kept), next(iter(kept), None))

    def _show_count(self) -> None:
        searching = bool(self.query) and self._note is not None
        count = len(self.note_view.matches) if searching else 0
        current = self.note_view.current_match
        full = count_text(count, current) if searching else ""
        short = short_count_text(count, current) if searching else ""
        self.search.set_searching(searching, full, short)
        self.match_count.setToolTip(full)
        self.hoist_bar.set_outside(self._outside if searching else 0)
        for button in (self.previous_button, self.next_button):
            button.setEnabled(count > 0)

    # Scroll position

    def _restore_scroll(self) -> None:
        self._pending_scroll = True
        if self.isVisible():
            self._apply_scroll()
        QTimer.singleShot(0, self._apply_scroll)  # again once the layout has settled

    @Slot()
    def _apply_scroll(self) -> None:
        note = self._note
        if note is None or not self._pending_scroll or not self.isVisible():
            return
        if self._open_at_top:  # Previous / Next note: read it from the start
            self._open_at_top = self._from_start = self._pending_scroll = False
            self.note_view.scroll_to_top()
            self._keep_place_for_pane()
            self.linked_scroll.rebase()
            return
        saved = None if self._from_start else self._state.scroll(note.id)
        self._from_start = False
        if saved is None or not self.note_view.scroll_to(*saved):
            self._scroll_to_first_chapter()
        self._pending_scroll = False
        self._keep_place_for_pane()
        self.linked_scroll.rebase()

    def _scroll_to_first_chapter(self) -> None:
        first = chapters(self._forest)
        if not first or not self.note_view.scroll_to_chapter(first[0].node.id):
            self.note_view.scroll_to_top()

    def _save_scroll(self) -> None:
        if self._note is None or self._pending_scroll or self._viewing is not None:
            return
        position = self.note_view.scroll_position()
        if position is not None:
            self._state.set_scroll(self._note.id, *position)

    def save_view_state(self) -> None:
        """Keep the open note's scroll position now (also done while scrolling)."""
        if self._note is not None and not self._pending_scroll and self._viewing is None:
            self.note_view.flush_scroll()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous() and self._note is not None:
            self._pdf_pages.open(self.pdf_path())  # let go of while hidden
            self._apply_pdf_mode()
            self.refresh_links()  # another screen may have changed what they lead to
        self._fit_sidebar()
        if self._pending_scroll:
            QTimer.singleShot(0, self._apply_scroll)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_sidebar()

    # Collapse

    @Slot()
    def collapse_all(self) -> None:
        """Fold everything. The keyboard stays on its row, or goes to the nearest one above
        it that still shows."""
        if self._note is None:
            return
        view = self.note_view
        focused = QApplication.focusWidget()
        node_id = view.focused_node()
        inside = focused is not None and view.isAncestorOf(focused)
        view.collapse_all()
        if not inside or node_id is None or not view.is_hidden(node_id):
            return
        for node in reversed(path_to(view.shown_forest, node_id)):
            row = view.row(node.id) if not view.is_hidden(node.id) else None
            if row is not None:
                view.focus_row(row)
                return

    @Slot()
    def expand_all(self) -> None:
        if self._note is not None:
            self.note_view.expand_all()

    @Slot()
    def _on_collapsed_changed(self) -> None:
        if self._note is not None and self._viewing is None:
            self._state.set_collapsed(self._note.id, self.note_view.collapsed)

    # Page preview

    @Slot(int)
    def open_page(self, node_id: int) -> PagePreviewPopup | None:
        """Preview the page of the original PDF that ``node_id`` came from."""
        note = self._note
        row = self.note_view.row(node_id)
        if note is None or row is None or row.page is None or popup_open(self):
            return None
        if self.can_open_original():  # its slides have no pictures
            return None
        if self.pdf_pane_shown():  # the pane shows it, beside the note
            with self.linked_scroll.quiet():  # the note stays on the row clicked
                self.pdf_pane.show_page(row.page)
            return None
        pdf = self.pdf_path()
        if self._pages is None:
            self._pages = PageImages(pdf)
        image = self._pages.image(row.page)
        missing = pdf is not None and not pdf.is_file()  # deleted from the data folder
        popup = PagePreviewPopup(
            row.page,
            note.title,
            image,
            self._pages.scale,
            message=PDF_MISSING_MESSAGE if missing else None,
        )
        show_popup(self, popup)
        return popup

    def _close_pages(self) -> None:
        if self._pages is not None:
            self._pages.close()
            self._pages = None

    # Header actions

    @Slot()
    def _on_add(self) -> None:
        if self._notebook_id is not None and self.leave_edit_mode():
            self.save_view_state()
            self.import_requested.emit(self._notebook_id)

    @Slot()
    def new_note(self) -> Note | None:
        """New note (task 4.6): make a blank note called "Untitled note" after the
        notebook's other notes and open it in edit mode. With the sidebar open, the cursor
        goes to its title there, all of it selected, to name it at once (Enter then goes
        to the empty block); with the sidebar collapsed, straight to the empty block."""
        notebook_id = self._notebook_id
        if notebook_id is None or popup_open(self) or not self.leave_edit_mode():
            return None
        self.save_view_state()
        note = self._repo.create_note(notebook_id, DEFAULT_TITLE)
        self.show_notebook(notebook_id, note.id)
        if self.sidebar.is_open and self.is_editing() and self.note_id == note.id:
            self.sidebar.focus_rename()
        return note

    @Slot(int)
    def delete_note(self, note_id: int | None = None) -> ConfirmPopup | None:
        """Ask, then delete a note (the open one by default) with its files. Deleting the
        open note opens the next one, or the previous one if it was the last; with none
        left, the empty notebook shows. Deleting another note leaves the open one, and
        its edit, as they are."""
        if note_id is None:
            note = self._note
        else:
            note = next((n for n in self._notes if n.id == note_id), None)
        if note is None or self._notebook_id is None or popup_open(self):
            return None
        message = delete_note_message(note.title, note.source_file)
        popup = ConfirmPopup("Delete note?", message, "Delete note")
        popup.accepted.connect(lambda: self._delete_chosen(note))
        show_popup(self, popup)
        return popup

    def export_note(self, note_id: int | None = None) -> ExportPopup | None:
        """Ask for a format, file name and folder, then write a note (the open one by
        default) as Markdown with its pictures, or as a PDF (task 7.13: the whole note,
        whatever is collapsed or hoisted, as Markdown does). It exports the note as last
        saved: in edit mode the pop-up says that unsaved changes are left out."""
        if note_id is None:
            note = self._note
        else:
            note = next((n for n in self._notes if n.id == note_id), None)
        if note is None or popup_open(self):
            return None
        editing = self._editor is not None and self._note is not None and self._note.id == note.id

        def export(target: Path) -> ExportResult:
            # A graph is drawn on paper colours, as in a PDF: the file is read anywhere.
            paper = GraphLook.of(
                paper_tokens(self._prefs.get(store.STYLE), self._prefs.get(store.ACCENT))
            )
            forest = self._repo.load_tree(note.id)
            return write_markdown(
                forest, self._library_dir, target, lambda graph: drawing_png(graph, paper)
            )

        def export_pdf(target: Path) -> Callable[[], ExportResult]:
            # The tree and the look are read here, on the UI thread; the job runs on a worker.
            forest = self._repo.load_tree(note.id)
            look = self.pdf_look(note.title)
            library = self._library_dir
            return lambda: write_pdf(forest, library, target, look)

        folder = self._prefs.export_folder(self._state.export_folder())
        popup = ExportPopup(
            note.title,
            folder,
            export,
            export_pdf=export_pdf,
            format_name=self._state.export_format(),
            editing=editing,
        )
        popup.format_changed.connect(self._state.set_export_format)
        popup.exported.connect(self._on_exported)
        show_popup(self, popup)
        return popup

    def pdf_look(self, title: str = "") -> PdfLook:
        """How a PDF export looks now: the Light version of the style, the reader's text
        size, line spacing and the notebook's fonts, and the locale's page size."""
        prefs, fonts = self._prefs, self._note_fonts()
        load_maths_fonts()
        compact = prefs.get(store.LINE_SPACING) is LineSpacing.COMPACT
        return PdfLook(
            tokens=paper_tokens(prefs.get(store.STYLE), prefs.get(store.ACCENT)),
            family=fonts.family or self.font().family(),
            languages=fonts.languages,
            text_size=prefs.get(store.TEXT_SIZE),
            leading=COMPACT_LEADING if compact else LEADING,
            page=locale_page_size(),
            math_font=math_font_file(),
            title=title,
        )

    def _on_exported(self, result: ExportResult) -> ConfirmPopup:
        """Remember the folder and say where the file went, with a way to open it."""
        folder = result.markdown.parent
        self._state.set_export_folder(folder)
        popup = ConfirmPopup(
            "Note exported",
            exported_message(result),
            "Show in folder",
            danger=False,
            cancel_label="Close",
        )
        popup.accepted.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
        show_popup(self, popup)
        return popup

    def _delete_chosen(self, note: Note) -> None:
        if note.id not in {n.id for n in self._notes}:
            return  # gone already
        if self._note is not None and self._note.id == note.id:
            self._remove_note(note)
            return
        try:
            self._forget(note)
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self._show_sidebar()
        self.refresh_links()
        self.note_deleted.emit(note.id)

    def _remove_note(self, note: Note) -> None:
        """Delete ``note`` with its files and its draft. The next note opens, or the
        previous one if it was the last; with none left, the empty notebook shows."""
        if self._notebook_id is None:
            return
        ids = [n.id for n in self._notes]
        index = ids.index(note.id) if note.id in ids else 0
        rest = [i for i in ids if i != note.id]
        following = rest[min(index, len(rest) - 1)] if rest else None
        self._end_edit_mode()  # the draft goes with the note
        self._close_pages()
        try:
            self._forget(note)
        except SAVE_ERRORS as error:  # a picture a board still shows could not be copied
            self.show_notebook(self._notebook_id, note.id)
            show_not_saved(self, error).closed.connect(self.focus_note)
            return
        self.show_notebook(self._notebook_id, following)
        self.note_deleted.emit(note.id)

    def _forget(self, note: Note) -> None:
        """Delete ``note`` from the library and from what the reader holds."""
        if self._note is not None and self._note.id == note.id:
            self._pdf_pages.close()  # the worker lets go of the file, so it can be deleted
            self._note = None
            self._shown_id = None
        if self._new_note_id == note.id:
            self._new_note_id = None
        delete_note(self._repo, note.id, self._library_dir)
        self._kept.drop(note.id)
        self._state.forget_note(note.id)
        self._notes = [n for n in self._notes if n.id != note.id]

    def shutdown(self) -> None:
        """Save the note being edited, keep the view state and let go of the PDF before the
        window closes. If it cannot be saved the draft is all that is kept (the window has
        asked by then)."""
        if not self.leave_edit_mode():
            self._end_edit_mode()
        self.save_view_state()
        self._close_pages()
        self.pdf_pane.shutdown()
        self._pdf_pages.shutdown()

    def hideEvent(self, event: QHideEvent) -> None:
        """Leaving the reader lets go of the PDF, so the note or its notebook can be
        deleted from elsewhere; it opens again when the reader shows."""
        super().hideEvent(event)
        if not event.spontaneous():
            self._close_pages()  # now, not when Python frees it: the worker may be drawing then
            self.pdf_pane.shutdown()
            self._pdf_pages.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._close_pages()
        self.pdf_pane.shutdown()  # the worker threads must end before the reader goes
        self._pdf_pages.shutdown()
        super().closeEvent(event)

    # Edit mode

    @property
    def editor(self) -> NoteEditor | None:
        """The open note's edit session, while in edit mode."""
        return self._editor

    def is_editing(self) -> bool:
        return self._editor is not None

    @Slot()
    def _on_edit_button(self) -> None:
        if self._editor is None:
            self.enter_edit_mode()
        else:
            self.save_edits()

    def _edit_key(self) -> None:
        """Ctrl/Cmd+E: what the Edit button does, while it can be pressed."""
        if self.edit_button.isEnabled() and self.isVisible():
            self._on_edit_button()

    # The editing guide (task 5.3)

    def is_editing_guide_open(self) -> bool:
        return self.editing_guide.isVisibleTo(self)

    @Slot()
    def toggle_editing_guide(self) -> None:
        self.set_editing_guide_open(not self._prefs.get(store.EDITING_GUIDE_OPEN))

    def set_editing_guide_open(self, open_: bool) -> None:
        """Open or close the guide; it stays so until the student changes it."""
        self._prefs.set(store.EDITING_GUIDE_OPEN, open_)
        self._guide_while_reading = open_ and self._editor is None  # Help > Editing guide
        self._show_editing_guide()

    def _show_editing_guide(self) -> None:
        """The guide is for editing (task 5.9): shown in edit mode while its setting is
        on, and while reading only when opened on purpose (Help > Editing guide). Leaving
        edit mode hides it; the setting brings it back when editing starts again."""
        open_ = self._prefs.get(store.EDITING_GUIDE_OPEN)
        shown = open_ and (self._editor is not None or self._guide_while_reading)
        if shown:
            self.editing_guide.build()
        self.editing_guide.setVisible(shown)
        self._fit_sidebar()

    def enter_edit_mode(self, *, draft: tuple[Tree, str] | None = None) -> bool:
        """Edit the open note. With ``draft`` (autosaved earlier), carry on with it and
        say so. False if no note is open, or it is already being edited."""
        note = self._note
        if note is None or self._editor is not None or popup_open(self):
            return False
        if self._viewing is not None:  # a version is read-only: edit the note as it is
            self.view_current()
        focused = self.note_view.focused_node()  # keeps the focus if the student sees it
        kept_row = focused if self.note_view.node_in_view(focused) else None
        self.note_view.blanks.set_study(None)  # study mode is for reading (task 6.17)
        self.marker.stop_keeping()
        self._marks_made = self._marks_undone = 0  # from here undo is the edit's
        new = self.is_new_note()
        tree = starting_tree(note.id) if new else Tree.from_forest(self._forest)
        kept = None
        if new or draft is not None:  # a draft goes on from its own edits, not a Save
            self._kept.drop(note.id)
        else:  # the history kept at the last Save, if the note is still as saved
            kept = self._kept_edit(tree, note)
        editor = NoteEditor(
            self._repo,
            note,
            tree,
            self.note_view,
            draft=draft,
            kept=kept,
            library_dir=self._library_dir,
            parent=self,
        )
        editor.edited.connect(self._on_edited)
        editor.save_requested.connect(self.save_edits)
        editor.undone.connect(self._on_undone)
        editor.draft_failed.connect(self._on_draft_failed)
        editor.draft_stored.connect(self._on_draft_stored)
        self._editor = editor
        self.save_banner.hide()  # a restore that failed, while reading
        self._forest = editor.forest
        self._apply_view_settings()
        handles = self._prefs.get(store.DRAG_HANDLES)
        self.note_view.set_editing(True, handles=handles, forest=self._forest)
        self._show_edit_ui(True)
        self.edit_status.setText("")
        offer_tip(self.toolbar.tip_banner, self._prefs, EDIT_TIP)
        self.refresh_search()
        if draft is not None:
            self._show_sidebar()
            changes = editor.session.summary()
            renamed = editor.title != note.title
            self.edit_status.setText(recovered_text(changes, renamed))
            first = self.note_view.first_changed()
            if first is not None:
                self._pending_scroll = False  # show the change, not the place left
                self.note_view.reveal(first)
                return True
        if new and BLOCK_ID in editor.tree:
            self.note_view.edit(BLOCK_ID)  # straight to typing
        elif len(editor.tree) == 1 and not any(n.content for n in editor.tree.walk()):
            self.note_view.edit(next(editor.tree.walk()).id)  # somewhere to type
        elif self.note_shown():  # where the student was reading (task 9.27)
            self.note_view.focus_in_view(kept_row)
        else:
            self.note_view.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _show_edit_ui(self, editing: bool) -> None:
        self.edit_bar.setVisible(editing)
        self._guide_while_reading = False
        self._show_editing_guide()  # the guide is for editing: it goes with the edit bar
        self.title_label.set_renamable(not editing)
        self.sidebar.set_renaming(self._note.id if editing and self._note is not None else None)
        self._saved_timer.stop()  # "Saved" is about the edit before
        self._show_edit_state()
        text = STOP_EDIT_TEXT if editing else EDIT_TEXT
        set_tip(self.edit_button, "edit", f"{text} ({{keys}})")
        self.edit_button.setAccessibleName(text)
        self.history_panel.set_editing(editing)
        self._show_study()
        self._show_history()
        self._show_note_nav()

    def _show_history(self) -> None:
        editor = self._editor
        self.toolbar.set_history(
            editor is not None and editor.can_undo, editor is not None and editor.can_redo
        )
        label = editor.session.history.undo_label if editor is not None else None
        # "Undo Typing (Ctrl+Z)"; "Undo Typing (before last Save) (Ctrl+Z)" past a Save
        set_tip(self.undo_button, "undo", f"Undo {label} ({{keys}})" if label else UNDO_TIP)
        self._show_selection()

    @Slot(str)
    def _on_undone(self, label: str) -> None:
        """An undo that went back past the last Save says so in the edit bar (task
        6.10); the next undo that does not takes the message away."""
        if label.endswith(BEFORE_SAVE):
            self._undo_notice = f"Undo {label}"
            self.edit_status.setText(self._undo_notice)
        elif self._undo_notice and self.edit_status.text() == self._undo_notice:
            self.edit_status.clear()

    # The selection (task 4.3): the rows picked by click, Shift+click and Ctrl/Cmd+click

    def selected_ids(self) -> tuple[int, ...]:
        """The selected nodes in reading order (edit mode only). Toolbar moves carry each
        one's subtree (``core.toolbar.outermost``); text edits act on these alone."""
        editor = self._editor
        if editor is None:
            return ()
        return tuple(i for i in self.note_view.selected_ids if i in editor.tree)

    @Slot()
    def _show_selection(self) -> None:
        editor = self._editor
        nodes = [] if editor is None else [editor.tree[i] for i in self.selected_ids()]
        self.toolbar.set_selection([(n.type, n.style) for n in nodes])
        self.selection_count.show_count(len(nodes))

    def _on_selection(self, action: Callable[[NoteEditor, tuple[int, ...]], bool]) -> bool:
        editor, ids = self._editor, self.selected_ids()
        if editor is None or not ids or popup_open(self):
            return False
        return action(editor, ids)

    def change_type(self, node_type: NodeType) -> bool:
        """Make the selected text rows ``node_type``, as one undo step (edit mode only).
        False if that changes nothing."""
        return self._on_selection(lambda editor, ids: editor.set_type(ids, node_type))

    @Slot()
    def _return_focus_to_note(self) -> None:
        """A toolbar popover or menu closed: the note takes the focus back, so Space,
        Enter and Ctrl/Cmd+Z act there and never on the rail (task 5.9). The editor if a
        row's text is being edited, else the current row, else the page."""
        if self._editor is None or popup_open(self) or not self.isVisible():
            return
        view = self.note_view
        window = self.window()
        focused = window.focusWidget() if window is not None else None
        if focused is not None and (focused is view or view.isAncestorOf(focused)):
            return
        editor, row = view.editor, view.editing_row
        if editor is not None and row is not None:
            editor.setFocus(Qt.FocusReason.PopupFocusReason)
        elif view.current_row is not None and not view.is_hidden(view.current_row.node_id):
            view.current_row.setFocus(Qt.FocusReason.PopupFocusReason)  # selection as it is
        else:
            view.setFocus(Qt.FocusReason.PopupFocusReason)

    @Slot()
    def open_more_tools(self) -> None:
        """The key of "⋯" (task 8.30): every tool of the edit bar as a list."""
        if self._editor is not None and self.edit_bar.isVisible():
            self.toolbar.open_more(every=True)

    @Slot()
    def remove_lines(self) -> ConfirmPopup | bool:
        """Remove line: delete the selected nodes, their children moving up a level. Asks
        first with Confirm before deleting on (returns the question then)."""
        return self._delete_blocks(
            REMOVE_LINE_TITLE, REMOVE_LINE_MESSAGE, "Remove", lambda e, ids: e.remove_lines(ids)
        )

    @Slot()
    def drop_blocks(self) -> ConfirmPopup | bool:
        """Drop block: delete the selected nodes with everything under them. Asks first
        with Confirm before deleting on (returns the question then)."""
        return self._delete_blocks(
            DROP_BLOCK_TITLE, DROP_BLOCK_MESSAGE, "Drop", lambda e, ids: e.drop_blocks(ids)
        )

    def _delete_blocks(
        self,
        title: str,
        message: str,
        label: str,
        action: Callable[[NoteEditor, tuple[int, ...]], bool],
    ) -> ConfirmPopup | bool:
        if self._editor is None or not self.selected_ids() or popup_open(self):
            return False
        if not self._prefs.get(store.CONFIRM_DELETE):
            return self._on_selection(action)
        editor, ids = self._editor, self.selected_ids()
        popup = ConfirmPopup(title, message, label)
        popup.setObjectName("deleteBlocksPopup")

        def confirmed() -> None:  # the pop-up still counts as open while it fades out
            if self._editor is editor and all(i in editor.tree for i in ids):
                action(editor, ids)

        show_popup(self, popup)
        # Connected after the overlay's own slot, so the focus is back on the note when
        # the rows go: the redraw then hands it to the row below, as without the question
        # (deleting first left it on the reader and the page at the note's start).
        popup.accepted.connect(confirmed)
        return popup

    def move_under(self, rows: Collection[int] | None = None) -> MovePickerPopup | None:
        """Move under…: pick a parent for the selection (or for ``rows``, right-clicked
        without being selected) in a searchable list. Picking
        one moves the selection to the end of its children, as one undo step. None if
        nothing is selected or the selection has nowhere to go."""
        editor = self._editor
        ids = self.selected_ids() if rows is None else tuple(rows)
        if editor is None or not ids or popup_open(self):
            return None
        targets = toolbar_choices.move_targets(editor.tree, ids)
        root = self.note_view.hoist
        if root is not None:  # hoisted: only somewhere in the branch (task 6.2)
            targets = [t for t in targets if in_branch(editor.tree, root, t.node_id)]
        if not targets:
            self.edit_status.setText("There is no other node to move the selection under.")
            return None
        count = len(toolbar_choices.outermost(editor.tree, ids))
        popup = MovePickerPopup(targets, count)

        def apply() -> None:
            if popup.chosen_id is not None and self._editor is editor:
                editor.move_under(ids, popup.chosen_id)

        show_popup(self, popup)
        # After the overlay's own handler, which gives the focus back to the row that had
        # it before the move redraws the page; the move then focuses the moved row.
        popup.accepted.connect(apply)
        return popup

    def _move_under_key(self) -> None:
        self.move_under()

    def move_up(self) -> bool:
        """Ctrl/Cmd+Shift+Up, dragging's keyboard twin: the selection goes a place up
        among its siblings, as one undo step."""
        return self._on_selection(lambda e, ids: e.move_up(ids))

    def move_down(self) -> bool:
        return self._on_selection(lambda e, ids: e.move_down(ids))

    @Slot(object)
    def insert_node(self, node_type: NodeType) -> bool:
        """Insert > Chapter, Heading, Block, Line or Table, or their keys (task 6.6): a
        new empty node after the selection, the cursor in it. Insert > Image: pick a
        picture file; it is saved as a PNG like a pasted screenshot."""
        if node_type is NodeType.IMAGE:
            return self.pick_picture()
        return self._on_selection(lambda e, ids: e.insert(ids, node_type) is not None)

    def insert_table(self) -> bool:
        """Ctrl/Cmd+Shift+T, or Insert > Table: a new table after the selection (task
        6.9), the cursor in its first cell."""
        return self.insert_node(NodeType.TABLE)

    def insert_equation(self) -> bool:
        """Equation... (Format menu or key, task 7.24): the equation editor under the
        selected row, else the row with the focus (after Esc, undo or a delete a row has
        the focus but is not selected), for a new equation after it; on an equation row,
        its own source. The keyboard goes into the editor's source box."""
        editor = self._editor
        if editor is None or popup_open(self):
            return False
        ids = self.selected_ids()
        row = self.note_view.current_row
        if not ids and row is not None and row.node_id in editor.tree:
            ids = (row.node_id,)
        if not ids:
            self.edit_status.setText("Pick a row first: the equation goes after it.")
            return False
        return editor.insert_equation(ids)

    def pick_picture(self) -> bool:
        if self._editor is None or not self.selected_ids():
            return False
        path, _ = QFileDialog.getOpenFileName(self, "Insert image", "", PICTURE_FILTER)
        if not path:
            return False
        image = QImage(path)
        if image.isNull():
            self.edit_status.setText("That file is not a picture the app can read.")
            return False
        return self.insert_picture(image)

    def insert_picture(self, image: QImage) -> bool:
        """A new picture node for the selection, its PNG in the note's images folder:
        pasted or picked (Insert > Image), it goes inside a selected block or parent row,
        as its last child, else after the selected row (task 6.13)."""
        return self._on_selection(lambda e, ids: e.paste_image(ids[-1], image))

    # Copy, cut and paste rows (task 6.5)

    def _rows_in_focus(self) -> bool:
        """The focus is on a row or the page, not typing in a row: the row keys act on
        the selected rows. Typing, the inline editor copies and pastes text itself."""
        view = self.note_view
        window = self.window()
        focused = window.focusWidget() if window is not None else None
        if focused is None or not (focused is view or view.isAncestorOf(focused)):
            return False
        return view.editor is None or focused is not view.editor

    @Slot()
    def copy_rows(self) -> bool:
        """Ctrl/Cmd+C on selected rows: they and their subtrees go on the clipboard, as
        rows for this app and as plain text for others. While reading: the text selected
        with the mouse (task 9.28), which stays selected."""
        selected = self.note_view.text_select
        if self._editor is None and selected.active and not popup_open(self):
            QGuiApplication.clipboard().setText(selected.text())
            self._keep_focus_on_note()
            return True
        return self._copy_rows(cut=False)

    @Slot()
    def cut_rows(self) -> bool:
        """Ctrl/Cmd+X: copy the selected rows, then delete them (one undo step)."""
        return self._copy_rows(cut=True)

    def _copy_rows(self, *, cut: bool) -> bool:
        editor, ids = self._editor, self.selected_ids()
        if editor is None or not ids or popup_open(self) or not self._rows_in_focus():
            return False
        copied = editor.copy_rows(ids, cut=cut)
        if copied is None:
            return False
        data = QMimeData()
        data.setData(clipboard.MIME_TYPE, QByteArray(clipboard.to_json(copied).encode()))
        data.setText(clipboard.plain_text(copied))
        QGuiApplication.clipboard().setMimeData(data)
        return True

    @Slot()
    def paste_rows(self) -> bool:
        """Ctrl/Cmd+V on a selected row: rows copied in this app, else a picture, else
        text from another app (a block per line), after the last selected row."""
        editor, ids = self._editor, self.selected_ids()
        if editor is None or not ids or popup_open(self) or not self._rows_in_focus():
            return False
        after = toolbar_choices.last_selected(editor.tree, ids)
        data = QGuiApplication.clipboard().mimeData()
        if after is None or data is None:
            return False
        if data.hasFormat(clipboard.MIME_TYPE):
            copied = clipboard.from_json(bytes(data.data(clipboard.MIME_TYPE).data()))
            if copied is not None:
                return editor.paste_rows(after, copied)
        if data.hasImage():
            image = QGuiApplication.clipboard().image()
            if not image.isNull():
                return self.insert_picture(image)
        if data.hasText():
            return editor.paste_text(after, data.text())
        return False

    @Slot(bool)
    def _on_edited(self, title_changed: bool) -> None:
        editor = self._editor
        if editor is None:
            return
        self._forest = editor.forest
        self.note_view.links.set_links(*self._links_shown())
        self.refresh_search()
        self._show_history()
        self._show_hoist()  # the breadcrumb follows renamed or moved ancestors
        self._show_outline()  # a heading's text as it is typed
        self._show_go_button()  # the selected row may have got or lost its page (8.16)
        if title_changed:
            self._show_sidebar()

    @Slot(str)
    def rename_note(self, title: str) -> bool:
        """Rename the open note in edit mode (one undo step, with the chapter that
        repeats the title). A blank title goes back to the one it had."""
        editor = self._editor
        if editor is None:
            return False
        renamed = editor.rename(title)
        field = self.sidebar.rename_field()
        if field is not None:
            field.set_title(editor.title)  # a blank title shows the one it had again
        return renamed

    @Slot(int, str)
    def _on_sidebar_rename(self, note_id: int, title: str) -> None:
        if self._note is not None and self._note.id == note_id:
            self.rename_note(title)

    @Slot()
    def _on_rename_done(self) -> None:
        """Enter or Escape in the note's title field: back to the page. A new note's
        cursor goes into its first node, to start writing."""
        editor = self._editor
        first = next(editor.tree.walk(), None) if editor is not None else None
        if self.is_new_note() and first is not None and self.note_view.edit(first.id):
            return
        self.note_view.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(int)
    def rename_from_sidebar(self, note_id: int) -> bool:
        """Rename a note (its sidebar menu, or F2): open it if it is not open, start
        editing it if it is not being edited, so the rename is one undo step, and put the
        cursor in its title field, opening the sidebar if it is collapsed. False if that
        could not happen."""
        if popup_open(self):
            return False
        if self._note is None or self._note.id != note_id:
            self.open_note(note_id)
            if self._note is None or self._note.id != note_id:
                return False
        if self._editor is None and not self.enter_edit_mode():
            return False
        self.sidebar_needed.emit()
        return self.sidebar.focus_rename()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """F2 renames the open note, unless the page has the focus in edit mode: there
        F2 edits the text of the row in focus. Escape with the keyboard beside the note (a
        button of the header, say) takes a text selection away, or ends Keep highlighting."""
        plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        if (
            plain
            and event.key() == Qt.Key.Key_Escape
            and (self.note_view.text_select.cancel() or self.marker.stop_keeping())
        ):
            event.accept()
            return
        if plain and event.key() == Qt.Key.Key_F2 and self._note is not None:
            focus = QApplication.focusWidget()
            view = self.note_view
            in_page = focus is not None and (focus is view or view.isAncestorOf(focus))
            if not (self._editor is not None and in_page):
                self.rename_from_sidebar(self._note.id)
                event.accept()
                return
        super().keyPressEvent(event)

    @Slot()
    def start_notebook_rename(self) -> bool:
        """Show the notebook name as a field in the header, all of it selected. Not while
        a note is being edited."""
        if self._notebook_id is None or self._editor is not None or popup_open(self):
            return False
        self.name_edit.set_title(self._notebook_name)
        self.header.want(self.title_label, False)
        self.header.want(self.name_edit, True)
        self.name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self.name_edit.selectAll()
        return True

    @Slot(str)
    def rename_notebook(self, name: str) -> bool:
        """Store a new name for the notebook. A blank or unchanged name changes
        nothing."""
        name = name.strip()
        notebook_id = self._notebook_id
        if notebook_id is None or not name or name == self._notebook_name:
            self.name_edit.set_title(self._notebook_name)
            return False
        try:
            self._repo.update_notebook(notebook_id, name=name)
        except SAVE_ERRORS as error:
            self.name_edit.set_title(self._notebook_name)
            message = show_not_saved(self, error)
            message.closed.connect(
                lambda: self.title_label.setFocus(Qt.FocusReason.OtherFocusReason)
            )
            return False
        self._notebook_name = name
        self.name_edit.set_title(name)
        self._set_title(name)
        self.notebook_renamed.emit(notebook_id)
        return True

    @Slot()
    def _end_notebook_rename(self) -> None:
        if not self.name_edit.isVisible():
            return
        refocus = self.name_edit.hasFocus()
        self.header.want(self.name_edit, False)
        self.header.want(self.title_label, True)
        if refocus:
            self.title_label.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def undo(self) -> None:
        if popup_open(self):
            return
        if self._editor is not None:
            self._editor.undo()
        else:
            self._undo_reading()

    @Slot()
    def redo(self) -> None:
        if popup_open(self):
            return
        if self._editor is not None:
            self._editor.redo()
        else:
            self._undo_reading(redo=True)

    def _save_key(self) -> None:
        if self._editor is not None:
            self.save_edits()

    @Slot()
    def save_edits(self) -> bool:
        """Done, Ctrl/Cmd+S and Ctrl/Cmd+E: store the edited note and leave edit mode. False
        if not editing, or if it could not be stored (``save_banner`` says so): it is still
        being edited then."""
        if self._editor is None or self._note is None:
            return False
        self.sidebar.commit_rename()
        row = self.note_view.editing_row or self.note_view.current_row
        node_id = row.node_id if row is not None else None
        if not self.note_view.node_in_view(node_id):
            node_id = None
        stored = self._store_edits()
        if stored is Stored.FAILED:
            return False
        self._end_edit_mode()
        self.reload_note()
        self._focus_after_save(node_id)
        if stored is Stored.SAVED:
            self._show_saved()
        self.saved.emit()
        return True

    def _focus_after_save(self, node_id: int | None) -> None:
        """The keyboard back to the note, on the row it was on if that was in view, else on
        one that is (task 9.27): the page was made again, so nothing has the focus (or the
        side rail got it)."""
        if not self.isVisible() or popup_open(self):
            return
        if self.note_shown():
            kept = self._new_ids.get(node_id, node_id) if node_id is not None else None
            self.note_view.focus_in_view(kept)
        else:
            self.focus_note()

    def leave_edit_mode(self) -> bool:
        """Leave edit mode for something else (another note, the side rail, closing): the
        edits are saved as Done saves them (task 8.29), and with nothing changed nothing is
        stored. A new note left untouched is deleted. False if the edits could not be
        stored: the note is still being edited then, so the caller stays on it."""
        editor = self._editor
        note = self._note
        if editor is None or note is None:
            return True
        self.sidebar.commit_rename()
        if self.leaving_deletes():
            self._end_edit_mode()
            self._close_pages()
            self._forget(note)
            if self._notebook_id is not None:
                self._show_sidebar()
            self.note_deleted.emit(note.id)
            return True
        stored = self._store_edits()
        if stored is Stored.FAILED:
            return False
        self._end_edit_mode()
        if stored is Stored.SAVED:
            self._reopen = True  # the page still shows the edit's own ids and no new title
            if self._notebook_id is not None:
                self._notes = self._repo.list_notes(self._notebook_id)
                self._show_sidebar()
            self._show_saved()
            self.saved.emit()
        return True

    def _store_edits(self) -> Stored:
        """Store the open edit, with a version, and keep its undo history. Nothing is stored
        if nothing changed; a new note is stored even so. If it cannot be stored, the edit
        goes on as it was, with a draft of it if that can be written."""
        editor, note = self._editor, self._note
        assert editor is not None and note is not None
        session, new = editor.session, self.is_new_note()
        self._new_ids = {}
        if not session.changed and not new:
            self._repo.delete_draft(note.id)
            session.save()  # nothing to store; undo and redo may have moved
            self._keep_history(note.id, editor)
            editor.tidy_pictures()
            return Stored.UNCHANGED
        title = session.title if session.title != note.title else None
        try:
            tree = session.save()
            ids = self._repo.save_tree(
                note.id,
                tree,
                title=title,
                keep_original=not new,
                came_back=session.came_back,
            )
        except SAVE_ERRORS as error:
            session.unsave()
            self._show_not_saved(editor, error)
            return Stored.FAILED
        self._new_ids = ids
        self._link_trail = [
            replace(p, node_id=ids.get(p.node_id, p.node_id)) if p.note_id == note.id else p
            for p in self._link_trail
        ]
        session.renumber(ids)
        self._keep_view_state(note.id, ids)
        self._keep_history(note.id, editor)
        editor.saved()
        self._new_note_id = None
        return Stored.SAVED

    def _show_not_saved(self, editor: NoteEditor, error: Exception) -> None:
        """Say that the note could not be stored, until the student closes the message or it
        is stored after all. The keyboard stays with the note."""
        try:
            editor.autosave_now()
        except SAVE_ERRORS:
            self._draft_failing = True
            self.save_problem = NOT_SAVED_TEXT.format(error=error) + NO_DRAFT_TEXT
        else:
            self._draft_failing = False
            self.save_problem = NOT_SAVED_TEXT.format(error=error) + DRAFT_KEPT_TEXT
        self._hide_saved()  # the save before this one
        self.save_banner.show_text(self.save_problem + TRY_AGAIN_TEXT)
        if not self.note_shown():  # PDF only: the message and the edit are beside the PDF
            self.set_pdf_mode(PdfMode.SPLIT)
        if self.isVisible() and not popup_open(self):
            self.focus_note()

    @Slot(str)
    def _on_draft_failed(self, error: str) -> None:
        """Say once that no draft can be kept, not again at each try (task 9.1). A note that
        could not be saved says so already: only its draft is out of date."""
        if self._draft_failing:
            return
        self._draft_failing = True
        if self.save_problem:
            self.save_problem = self.save_problem.replace(DRAFT_KEPT_TEXT, NO_DRAFT_TEXT)
            self.save_banner.show_text(self.save_problem + TRY_AGAIN_TEXT)
        else:
            self.save_banner.show_text(NO_DRAFT_NOW_TEXT.format(error=error))

    @Slot()
    def _on_draft_stored(self) -> None:
        """A draft is kept again: the message that none could be is over."""
        if not self._draft_failing:
            return
        self._draft_failing = False
        if self.save_problem:
            self.save_problem = self.save_problem.replace(NO_DRAFT_TEXT, DRAFT_KEPT_TEXT)
            if self.save_banner.isVisibleTo(self):
                self.save_banner.show_text(self.save_problem + TRY_AGAIN_TEXT)
        else:
            self.save_banner.hide()

    def says_saved(self) -> bool:
        """The Edit button says "Saved" now."""
        return self.edit_button.state is EditState.SAVED

    def _show_saved(self) -> None:
        """The Edit button says "Saved" for a moment, and works as Edit all the time. It never
        takes the focus. Not over Done: a new note opens in edit mode at once."""
        self._saved_timer.start()
        self._show_edit_state()

    @Slot()
    def _hide_saved(self) -> None:
        self._saved_timer.stop()
        self._show_edit_state()

    def _show_edit_state(self) -> None:
        if self._editor is not None:
            state = EditState.EDITING
        else:
            state = EditState.SAVED if self._saved_timer.isActive() else EditState.READING
        self.edit_button.show_state(state)

    def _end_edit_mode(self) -> None:
        editor = self._editor
        if editor is None:
            return
        editor.stop()
        self._editor = None
        editor.deleteLater()
        self.note_view.close_editor()
        self.note_view.set_editing(False)
        self.edit_status.clear()  # the edit ended: its messages are done
        self.toolbar.tip_banner.hide()
        self.save_banner.hide()
        self.card_notice.hide()
        self.save_problem = ""
        self._draft_failing = False
        self._show_edit_ui(False)

    def _keep_history(self, note_id: int, editor: NoteEditor) -> None:
        """Save: keep the note's undo history for the next time it is edited (task
        6.10), with the note as saved, so any change made outside edit mode drops it."""
        kept = editor.kept()
        if kept is None:
            self._kept.drop(note_id)
        else:
            self._kept.put(note_id, kept.history.tree, kept.history.title, kept)

    def _keep_view_state(self, note_id: int, ids: dict[int, int]) -> None:
        """New nodes got real ids on Save: what was collapsed and the scroll position
        follow them."""
        collapsed = {ids.get(i, i) for i in self.note_view.collapsed}
        self._state.set_collapsed(note_id, {i for i in collapsed if i > 0})
        hoist = self.note_view.hoist
        if hoist is not None:  # a hoisted new node keeps its hoist under its real id
            self._state.set_hoist(note_id, ids.get(hoist, hoist))
        position = self.note_view.scroll_position()
        if position is not None:
            node_id, offset = position
            self._state.set_scroll(note_id, ids.get(node_id, node_id), offset)
            self._pending_scroll = True  # so nothing saves the old id meanwhile

    # Hoisting (task 6.2)

    @Slot(object)
    def set_pill(self, ids: tuple[int, ...], pill: bool | None) -> bool:
        """Draw the lines ``ids`` as pills (True), plain text (False) or automatically
        (None), as one undo step (edit mode only)."""
        editor = self._editor
        if editor is None or not ids:
            return False
        return editor.set_pill(ids, pill)

    @Slot(object)
    def toggle_format(self, fmt: Format) -> bool:
        """Bold, Italic, Code or Formula (key or button): over the text selected in the
        row being typed in (with none, for what is typed next), else over the whole text
        of each selected row. One undo step; the focus stays where it was."""
        if self._editor is None or popup_open(self):
            return False
        view = self.note_view
        editor = view.editor
        if editor is not None and view.editing_row is not None and editor.node_id is not None:
            return editor.toggle_format(fmt)
        return self._on_selection(lambda e, ids: e.set_format(ids, fmt))

    @Slot(object)
    def toggle_script(self, kind: Script) -> bool:
        """Subscript or Superscript (key or menu item, task 7.20) in the row being typed
        in: the selected characters as Unicode scripts, or back, as one undo step; with
        nothing selected, script typing on or off. The focus and selection stay, and the
        status line says what happened when there is something to say."""
        if self._editor is None or popup_open(self):
            return False
        view = self.note_view
        box = view.editor
        name = SCRIPT_LABELS[kind]
        if box is None or view.editing_row is None or box.node_id is None:
            self.edit_status.setText(
                f"{name}s are typed in a row's text: click into it and select digits first."
            )
            return False
        result = box.toggle_script(kind)
        key_text = tip_keys(kind.value)
        if result is None:
            return False
        if not result.text:  # nothing selected: script typing on or off
            self.edit_status.setText(
                f"{name} off."
                if result.back
                else f"{name} on: digits come out as {name.lower()}s until you press "
                f"{key_text} again or move the cursor."
            )
        elif result.no_form:
            self.edit_status.setText(NO_FORM_MESSAGES[kind])
        elif self.edit_status.text() in NO_FORM_MESSAGES.values():
            self.edit_status.clear()
        return True

    @property
    def symbol_picker(self) -> SymbolPickerPopup | None:
        """The symbol picker while it is open."""
        picker = self._symbol_picker
        return picker if picker is not None and picker.isVisible() else None

    def open_symbol_picker(self) -> bool:
        """Symbol... (menu item or key, task 7.22): the symbol picker beside the cursor of
        the row being typed in. Each symbol picked goes in at the cursor as one undo step;
        when the picker closes, the focus goes back to the row, the cursor after what went
        in. False (and a status line hint) with no row being typed in."""
        if self._editor is None or popup_open(self):
            return False
        view = self.note_view
        box = view.editor
        equation = view.equations.equation_editor  # task 7.24: symbols go into its source
        if equation is None and (box is None or view.editing_row is None or box.node_id is None):
            self.edit_status.setText(
                "Symbols go into a row's text: click into it first, then pick a symbol."
            )
            return False
        if self.symbol_picker is not None:
            return True
        recent = read_recent(self._prefs.get(store.RECENT_SYMBOLS))
        if equation is not None:
            font = equation.source.font()
        else:
            font = box.font() if box is not None else self.font()
        picker = SymbolPickerPopup(recent, font, self)
        picker.chosen.connect(self._insert_symbol)
        picker.closed.connect(self._symbol_picker_closed)
        self._symbol_picker = picker
        if equation is not None:
            cursor = equation.source.cursorRect()
            place = equation.source.viewport().mapToGlobal(cursor.bottomLeft())
        elif box is not None:
            cursor = box.cursorRect()
            place = box.mapToGlobal(cursor.bottomLeft())
        picker.show_at(place, cursor.height())
        return True

    def _insert_symbol(self, char: str) -> None:
        equation = self.note_view.equations.equation_editor
        box = self.note_view.editor
        if equation is not None:
            equation.insert_symbol(char)
        elif box is None or not box.insert_symbol(char):
            return
        recent = read_recent(self._prefs.get(store.RECENT_SYMBOLS))
        self._prefs.set(store.RECENT_SYMBOLS, "".join(with_recent(recent, char)))

    def _symbol_picker_closed(self) -> None:
        picker, self._symbol_picker = self._symbol_picker, None
        if picker is not None:
            picker.deleteLater()
        view = self.note_view
        box = view.editor
        equation = view.equations.equation_editor
        if equation is not None:
            equation.focus_source()
        elif box is not None and box.node_id is not None and view.editing_row is not None:
            box.setFocus(Qt.FocusReason.PopupFocusReason)  # the cursor is after the insert
        else:
            view.setFocus()

    def highlight(self, colour: Format | None) -> bool:
        """A Highlight swatch: ``colour`` (None: no highlight) over the text selected in
        the row being typed in (with none, for what is typed next), else over the whole
        text of each selected row. One undo step; the colour becomes the key's."""
        if colour is not None:
            self._highlight_colour = colour
        return self._apply_highlight(colour, toggle=False)

    def toggle_highlight(self) -> bool:
        """Ctrl/Cmd+Shift+H, or Highlight in the Format menu: the last colour used (yellow
        first), or no highlight if what it acts on is highlighted throughout already."""
        return self._apply_highlight(self._highlight_colour, toggle=True)

    def _apply_highlight(self, colour: Format | None, *, toggle: bool) -> bool:
        if self._editor is None or popup_open(self):
            return False
        view = self.note_view
        editor = view.editor
        if editor is not None and view.editing_row is not None and editor.node_id is not None:
            return editor.highlight(colour, toggle_=toggle)
        if toggle and colour is not None:
            return self._on_selection(lambda e, ids: e.toggle_highlight(ids, colour))
        return self._on_selection(lambda e, ids: e.set_highlight(ids, colour))

    def _typing(self) -> InlineEditor | None:
        """The text editor, while typing in a row of the note being edited."""
        view = self.note_view
        editor = view.editor
        if editor is not None and view.editing_row is not None and editor.node_id is not None:
            return editor
        return None

    def hidden_state(self) -> bool | None:
        """The eye toggle's state (task 6.17): whether the highlight at the cursor (or every
        highlight of the selected rows) is hidden in study mode; None if there is none."""
        editor = self._editor
        if editor is None:
            return None
        typing = self._typing()
        if typing is not None:
            return typing.hidden_state()
        return toolbar_choices.rows_hidden_state(editor.tree, self.selected_ids())

    def toggle_hidden(self, ids: Collection[int] | None = None) -> bool:
        """The eye toggle: hide the highlight at the cursor in study mode, or show it
        again; with no typing, every highlight of ``ids`` (default: the selected rows).
        One undo step, the focus kept on the note."""
        if self._editor is None or popup_open(self):
            return False
        typing = self._typing()
        if typing is not None and ids is None:
            return typing.toggle_hidden()
        if ids is not None:
            done = self._editor.toggle_hidden(ids)
            self._return_focus_to_note()
            return done
        return self._on_selection(lambda e, chosen: e.toggle_hidden(chosen))

    @Slot()
    def _highlight_key(self) -> None:
        if not self.isVisible() or self.pdf_pane.has_focus_inside():
            return
        if self._editor is not None:
            self.toggle_highlight()
        else:
            self.highlight_reading(self._highlight_colour, toggle=True)

    # Highlighting while reading (task 9.28)

    def _reading_spans(self) -> list[TextSpan]:
        """The text to highlight while reading: what is selected, else all of the row in use."""
        view = self.note_view
        if view.text_select.active:
            return view.text_select.spans()
        node_id = view.focused_node()
        node = view.shown_node(node_id) if node_id is not None else None
        return [TextSpan(node.id, 0, len(node.content))] if node is not None else []

    def _can_highlight_text(self) -> bool:
        tree = Tree.from_forest(self._forest)
        return toolbar_choices.can_highlight(tree, self._reading_spans())

    @Slot(object)
    def highlight_reading(self, colour: Format | None, *, toggle: bool = False) -> bool:
        """Highlight the selected text, or the row in use, while reading: in ``colour``, or
        with None (or ``toggle``, if all of it is highlighted) not at all. One undo step,
        stored at once with no version. False if that could not be done, or changed nothing.
        The page does not move, and the focus stays on the note."""
        if not self.note_view.text_select.possible() or self._note is None or popup_open(self):
            return False
        if colour is not None and not toggle:
            self._highlight_colour = colour
        spans = self._reading_spans()
        tree = Tree.from_forest(self._forest)
        if not toolbar_choices.can_highlight(tree, spans):
            if spans:
                self._say_only_copy()
            return False
        if toggle and colour is not None:
            commands = toolbar_choices.toggle_text_highlight(tree, spans, colour)
        else:
            commands = toolbar_choices.set_text_highlight(tree, spans, colour)
        after = tree
        if commands:
            label = toolbar_choices.HIGHLIGHT_LABEL
            stored = self._store_reading(
                tree, lambda session: session.push_all(label, commands), HIGHLIGHT_NOT_SAVED_TEXT
            )
            if stored is None and not self.marker.keeping:
                self._keep_focus_on_note()
                return False  # it is still selected, to try again
            if stored is not None:
                after = stored
                self._marks_made, self._marks_undone = self._marks_made + 1, 0
        self.note_view.text_select.clear()
        self._show_marks(tree, after)
        self._keep_focus_on_note()
        return after is not tree

    def _say_only_copy(self) -> None:
        """A table's cells are plain text, so nothing there takes a highlight."""
        view = self.note_view
        end = view.text_select.end_rect()
        row = view.last_focused_row()
        if end is not None:
            QToolTip.showText(view.viewport().mapToGlobal(end.bottomLeft()), ONLY_COPY_TEXT, view)
        elif isinstance(row, TableRow):
            QToolTip.showText(row.mapToGlobal(row.rect().center()), ONLY_COPY_TEXT, row)
        if self.marker.keeping:
            view.text_select.clear()

    def _undo_reading(self, *, redo: bool = False) -> bool:
        """Ctrl/Cmd+Z (or redo) while reading: only for highlights made while reading since the
        note was opened, never for an edit or a flashcard. False if there is none."""
        note = self._note
        left = self._marks_undone if redo else self._marks_made
        if note is None or not left or not self.note_view.text_select.possible():
            return False
        tree = Tree.from_forest(self._forest)
        if self._kept_edit(tree, note) is None:  # the note changed some other way
            self._marks_made = self._marks_undone = 0
            return False
        after = self._store_reading(
            tree,
            lambda session: session.history.redo() if redo else session.history.undo(),
            UNDO_NOT_SAVED_TEXT,
        )
        if after is not None:
            step = 1 if redo else -1
            self._marks_made += step
            self._marks_undone -= step
            self.note_view.text_select.clear()
            self._show_marks(tree, after)
        self._keep_focus_on_note()
        return after is not None

    def _show_marks(self, before: Tree, after: Tree) -> None:
        """Only the highlights changed: draw the rows with other ones, and no more."""
        changed = [node for node in after.walk() if node != before[node.id]]
        if changed:
            self.note_view.update_nodes(changed)  # and with it ``_forest``
            self._show_study()  # a highlight hidden for study may have gone or come back

    def _keep_focus_on_note(self) -> None:
        """The keyboard is on the note, and the page stays where it is."""
        focused = self.window().focusWidget()
        view = self.note_view
        if focused is None or not (focused is view or view.isAncestorOf(focused)):
            view.focus_last_row()

    def callout_state(self, ids: Collection[int]) -> toolbar_choices.CalloutState:
        """What the Callout menu shows for the rows ``ids`` (task 8.13)."""
        editor = self._editor
        if editor is None:
            return toolbar_choices.CalloutState(None, False, False)
        return toolbar_choices.callout_state(editor.tree, ids)

    @Slot(object, object)
    def set_callout(self, ids: tuple[int, ...], preset: Callout | None) -> bool:
        """Box the lines and blocks ``ids`` as ``preset``, or take their box off (None), as
        one undo step (edit mode only). A callout inside a callout is refused: the edit
        bar says why."""
        editor = self._editor
        if editor is None or not ids:
            return False
        refusal = toolbar_choices.callout_refusal(editor.tree, ids, preset)
        self.edit_status.setText(refusal or "")
        if refusal is not None:
            return False
        return editor.set_callout(ids, preset)

    # Flashcards (task 8.8)

    def _card_key(self) -> None:
        if self.isVisible() and self.note_shown():
            self.toggle_card()

    def toggle_card(self, ids: Collection[int] | None = None) -> bool:
        """Make the rows ``ids`` flashcards, or cards no longer if all of them are: else the
        selected rows in edit mode, or the row in use while reading. One undo step; while
        reading it is stored at once. A row with nothing under it cannot be a card: the strip
        above the note says so. The focus stays on the row."""
        if self._note is None or self._viewing is not None or popup_open(self):
            return False
        editor, view = self._editor, self.note_view
        if ids is None:
            node_id = view.focused_node()
            ids = self.selected_ids() if editor is not None else ()
            ids = ids or (() if node_id is None else (node_id,))
        tree = editor.tree if editor is not None else Tree.from_forest(self._forest)
        ids = toolbar_choices.in_order(tree, ids)
        state = toolbar_choices.card_state(tree, ids)
        if state is None:
            self.card_notice.show_text(toolbar_choices.NO_ANSWER_TEXT if ids else PICK_A_CARD_TEXT)
            self._focus_card_row(ids)
            return False
        self.card_notice.hide()
        if editor is not None:
            done = editor.set_card(ids, not state)
        else:
            done = self._store_cards(tree, ids, not state)
        self._focus_card_row(ids)
        return done

    def _focus_card_row(self, ids: Collection[int]) -> None:
        """The keyboard is on one of the rows acted on, or in the text being typed."""
        focused = self.note_view.focused_node()
        window = self.window()
        inside = self.note_view.isAncestorOf(window.focusWidget() or window)
        if ids and not (inside and focused in ids):
            self._focus_menu_row(next(iter(ids)))
        elif not inside:
            self.focus_note()

    def _store_cards(self, tree: Tree, ids: Collection[int], card: bool) -> bool:
        """Reading: the change is stored at once, with no version of its own, and is a step
        in the note's undo history for the next time it is edited."""
        note = self._note
        assert note is not None
        label = toolbar_choices.CARD_LABEL if card else toolbar_choices.NO_CARD_LABEL
        commands = toolbar_choices.set_card(tree, ids, card)
        stored = self._store_reading(
            tree, lambda session: session.push_all(label, commands), CARD_NOT_SAVED_TEXT
        )
        if stored is None:
            return False
        self._marks_made = self._marks_undone = 0  # undo while reading stops here (9.28)
        self._forest = self._repo.load_tree(note.id)
        self.note_view.refresh(self._forest)
        return True

    def _store_reading(
        self, tree: Tree, change: Callable[[EditSession], object], failed: str
    ) -> Tree | None:
        """A change made while reading (a flashcard, a highlight): ``change`` one step on the
        note's undo history, and store the note at once, with no version of its own. Returns
        the note as it is now, for the caller to draw. None if it could not be stored, which the
        strip above the note says (``failed``): nothing has changed then."""
        note = self._note
        assert note is not None
        kept = self._kept_edit(tree, note)
        session = EditSession(
            tree, title=note.title, note_id=note.id, kept=kept.history if kept else None
        )
        change(session)
        try:
            self._repo.save_tree(note.id, session.save(), version=False)
        except SAVE_ERRORS as error:
            self.card_notice.show_text(failed.format(error=error))
            return None
        self.card_notice.hide()  # a failure before this one
        history = session.kept
        assert history is not None
        pictures = kept.pictures if kept is not None else {}
        self._kept.put(note.id, history.tree, history.title, KeptEdit(history, pictures))
        if kept is None:  # the steps before are gone
            self._marks_made = self._marks_undone = 0
        return history.tree

    def drill_branch(self, node_id: int) -> None:
        self._ask_drill(self.note_id, node_id)

    def drill_note(self) -> None:
        self._ask_drill(self.note_id)

    def drill_notebook(self) -> None:
        self._ask_drill()

    def _ask_drill(self, note_id: int | None = None, node_id: int | None = None) -> None:
        """An open edit is saved first, as leaving the note saves it (task 8.29): the drill
        asks what the note says now. If it cannot be saved, the note stays."""
        if self._notebook_id is None:
            return
        if not self.leave_edit_mode():
            self.focus_note()
            return
        if node_id is not None:
            node_id = self._new_ids.get(node_id, node_id)
        self.drill_requested.emit(self._notebook_id, note_id, node_id)

    def _card_counts(self) -> tuple[int, int]:
        """The cards of the open note, as it is on show, and of the whole notebook."""
        if self._notebook_id is None or self._viewing is not None:
            return 0, 0
        forest = self._editor.forest if self._editor is not None else self._forest
        here, note_id = card_count(forest), self.note_id
        others = [c for c in self._repo.list_cards(self._notebook_id) if c.note_id != note_id]
        return here, here + len(others)

    def show_review_waits(self, left: int | None) -> None:
        """The strip above the note while a review waits with ``left`` cards (0: it shows
        what came of it, None: there is none)."""
        if left is None:
            self.review_notice.hide()
        elif left:
            self.review_notice.show_text(f"Review paused, {cards_text(left)} left.")
        else:
            self.review_notice.show_text("Review finished.")

    def show_from_box(self, on: bool) -> None:
        """The strip above a note opened from the Card box (task 9.12), with the way back."""
        if on:
            self.box_notice.show_text(FROM_BOX_TEXT)
        else:
            self.box_notice.hide()

    def toggle_pill(self) -> bool:
        """Turn the selected lines into pills, or back into plain text if the first of
        them is a pill now ("Toggle pill" in the block type menu)."""
        ids, pill = self.note_view.menus.pill_toggle(self.selected_ids())
        return self.set_pill(ids, pill)

    def hoist(self, node_id: int | None) -> bool:
        """Show only ``node_id`` and its subtree (None: the whole note). False if there is
        no note on show, or a version is."""
        if self._note is None or self._viewing is not None:
            return False
        return self.note_view.set_hoist(node_id)

    @Slot()
    def hoist_selected(self) -> bool:
        """Hoist the row the student is on (focused, current or selected). With none,
        say how to pick one. The focus stays on the page, on that row."""
        view = self.note_view
        chosen = self.outline.current_id() if self._outline_has_focus() else None
        if chosen is not None:  # Alt+Right in the outline: its entry
            return self.focus_on_section(chosen)
        node_id = view.focused_node()
        if node_id is None:
            self._say_pick_a_row()
            return False
        if not self.hoist(node_id):
            return False
        row = view.row(node_id)
        if row is not None:
            view.focus_row(row)  # the keyboard carries on in the branch, no click needed
        return True

    @Slot()
    def _say_how_to_edit(self) -> None:
        """Under Edit, for a student who double-clicks a note to change it (task 9.17)."""
        button = self.edit_button
        if self._editor is None and button.isEnabled() and button.isVisible():
            text = f"Press Edit ({tip_keys('edit')}) to change this note"
            at = button.mapToGlobal(button.rect().bottomLeft())
            QToolTip.showText(at, text, button)

    def _say_pick_a_row(self) -> None:
        crowded = self.header.crowded_out(self.hoist_button)
        button = self.more_button if crowded else self.hoist_button
        at = button.mapToGlobal(button.rect().bottomLeft())
        QToolTip.showText(at, HOIST_PICK_TEXT, button)

    @Slot()
    def step_out(self) -> bool:
        """One level out of the hoisted branch. False if nothing is hoisted."""
        return self._viewing is None and self.note_view.step_out()

    def _hoist_key_allowed(self) -> bool:
        return (
            self.isVisible()
            and not popup_open(self)
            and not self.pdf_pane.has_focus_inside()
            and self.note_shown()
        )

    @Slot()
    def _on_hoist_changed(self) -> None:
        """Keep the hoist with the note's view state, show the breadcrumb, and find
        again in what is shown."""
        if self._note is None or self._viewing is not None:
            return
        self._state.set_hoist(self._note.id, self.note_view.hoist)
        self._show_hoist()
        self.refresh_search()

    # ⋮ in the header (task 8.27)

    def _menu_action(self, icon: str, slot: Callable[[], object]) -> QAction:
        action = QAction(self)
        set_icon(action, icon, "text")
        action.triggered.connect(lambda _checked=False: slot())
        return action

    @Slot()
    def open_header_menu(self) -> None:
        """⋮: what the header has no room for now, then what is always there."""
        crowded = self.header.crowded_out
        study = crowded(self.reset_study_button)
        full_text = full_screen.LEAVE_TEXT if self._full_screen else full_screen.ENTER_TEXT
        set_icon(self.full_action, full_screen.icon_name(self._full_screen), "text")
        in_note, in_notebook = self._card_counts()
        groups = (
            [
                (self.reset_study_action, RESET_STUDY_TEXT, None),
                (self.reveal_all_action, REVEAL_ALL_TEXT, None),
            ]
            if study
            else [],
            [
                (action, text, key)
                for button, action, text, key in (
                    (self.hoist_button, self.hoist_action, HOIST_TEXT, "hoist"),
                    (self.full_button, self.full_action, full_text, full_screen.NAME),
                )
                if crowded(button)
            ],
            [
                (self.collapse_all_action, "Collapse all", "collapse_all"),
                (self.expand_all_action, "Expand all", "expand_all"),
            ],
            [
                (action, f"{text}\t{cards_text(count)}", None)
                for action, text, count in (
                    (self.drill_note_action, DRILL_NOTE_TEXT, in_note),
                    (self.drill_notebook_action, DRILL_NOTEBOOK_TEXT, in_notebook),
                )
                if count
            ],
            [(self.open_original_action, OPEN_ORIGINAL_TEXT, None)]
            if self.can_open_original()
            else [],
            [(self.history_action, HISTORY_TIP, None)],
        )
        # Version history is ticked while its panel is open.
        look = ("check", "accent") if self.is_history_open() else ("history", "text")
        set_icon(self.history_action, *look)
        menu = self.more_menu
        menu.clear()
        for group in groups:
            if group and not menu.isEmpty():
                menu.addSeparator()
            for action, text, key in group:
                action.setText(f"{text}\t{tip_keys(key)}" if key else text)
                menu.addAction(action)
        menu.open()

    def _after_header_menu(self) -> None:
        """⋮ closed, and what was chosen is done: the keyboard goes to the note, unless it
        is there already, or somewhere the choice put it."""
        if self._note is None or popup_open(self) or not self.isVisible():
            return
        focused = self.window().focusWidget()
        if focused is None or not focused.isVisible() or self.header.isAncestorOf(focused):
            self.focus_note()

    def _after_add_menu(self) -> None:
        """The menu of "+" closed with nothing chosen: the keyboard goes back to the note."""
        if self._note is not None and self.isVisible() and self.add_button.hasFocus():
            self.focus_note()

    def _hoist_from_menu(self) -> None:
        if self.note_view.focused_node() is None and not self._outline_has_focus():
            self.focus_note()  # before the hint, which a change of focus would close
            self._say_pick_a_row()
            return
        self.hoist_selected()

    def _toggle_history(self) -> None:
        self.set_history_open(not self.is_history_open())

    def _show_hoist(self) -> None:
        root = self.note_view.hoist
        note = self._note
        shown = self._prefs.get(store.SHOW_BREADCRUMB)  # task 6.15
        if root is None or note is None or self._viewing is not None or not shown:
            self.hoist_bar.set_path("", [])
            return
        title = self._editor.title if self._editor is not None else note.title
        self.hoist_bar.set_path(title, path_to(self._forest, root))

    # The outline (task 6.3)

    def is_outline_open(self) -> bool:
        """The outline is on (it shows under the open note's title in the sidebar)."""
        return self._state.outline_open()

    def set_outline_open(self, open_: bool) -> None:
        """Turn the outline on or off, for every note after this one too. Turning it off
        with the keyboard in it hands the keyboard back to the note."""
        had_focus = self._outline_has_focus()
        self._state.set_outline_open(open_)
        self.sidebar.set_outline_open(open_)
        self._show_outline_state()
        if not open_ and had_focus:
            self.focus_note()

    @Slot(int)
    def toggle_outline_for(self, note_id: int) -> None:
        """Outline in a note's ⋮ menu: show or hide the outline of the open note; for
        another note, open it with its outline showing. The keyboard stays on the note."""
        if note_id != self.note_id:
            self._on_sidebar_note(note_id)
            if self.note_id != note_id:
                return
            self.set_outline_open(True)
        else:
            self.set_outline_open(not self.is_outline_open())
        self.focus_note()

    def _outline_key(self) -> None:
        """Ctrl/Cmd+Shift+O: turn the outline on, opening a collapsed sidebar, with the
        keyboard in it; from inside it, turn it off (the keyboard goes back to the note)."""
        if popup_open(self) or self._note is None or self.is_empty():
            return
        if self._outline_has_focus():
            self.set_outline_open(False)
            return
        self.sidebar_needed.emit()
        self.sidebar.set_open(True, notify=True)
        self.set_outline_open(True)
        self.outline.focus_list()
        self.sidebar.list_scroll.ensureWidgetVisible(self.outline.tree, 0, 24)

    def _outline_has_focus(self) -> bool:
        focus = QApplication.focusWidget()
        outline = self.outline
        return focus is not None and (focus is outline or outline.isAncestorOf(focus))

    def _show_outline_state(self) -> None:
        self.outline.set_focus_allowed(self._viewing is None)
        self._show_outline()

    @Slot()
    def _show_outline(self) -> None:
        """List the shown tree's chapters and headings (the whole note, in focus mode or
        not). Kept up to date while the sidebar is collapsed, to show as it opens."""
        if not self.is_outline_open() or self._note is None:
            return
        depth = self._prefs.get(store.OUTLINE_DEPTH).headings  # task 6.15
        self.outline.set_sections(limit_depth(sections(self.note_view.forest), depth))
        self._in_view_timer.start()

    @Slot()
    def _show_in_view(self) -> None:
        """The section of the row at the top of the page. Kept while the note is hidden
        (PDF only): there is no page to read it from."""
        if not self.is_outline_open() or not self.note_view.isVisibleTo(self):
            return
        row = self.note_view.row_at_top()
        found = section_at(self.note_view.forest, row.node_id) if row is not None else None
        if found is not None and self.outline.item(found) is None:
            # Deeper than the Outline depth setting lists: its nearest listed section.
            path = path_to(self.note_view.forest, found)
            found = next((n.id for n in reversed(path) if self.outline.item(n.id)), None)
        self.outline.set_in_view(found)

    @Slot(int)
    def go_to_section(self, node_id: int) -> bool:
        """An outline entry clicked (or Enter): scroll the note to it, with the focus on
        its row. In PDF only, an entry with a ``source_page`` turns the pane to that page
        and the note stays hidden; one with none shows Split, to scroll the note."""
        item = find(self.note_view.forest, node_id)
        if item is None or self._note is None:
            return False
        if self.effective_pdf_mode() is PdfMode.PDF:
            page = item.node.source_page
            if page is not None:
                self.pdf_pane.show_page(page)
                self.outline.set_in_view(node_id)
                return True
            self.set_pdf_mode(PdfMode.SPLIT)
        view = self.note_view
        if view.hoist is not None and not any(n.node.id == node_id for n in _walk(view)):
            self.hoist(None)  # the hoist hides it: the whole note

        def move() -> bool:
            if not view.reveal(node_id):
                return False
            view.scroll_to_chapter(node_id)
            row = view.row(node_id)
            if row is not None:
                view.focus_row(row)
            return True

        if not view.jump_to(node_id, move):  # smooth, then a glow (task 7.8)
            return False
        self.outline.set_current(node_id)
        self.outline.set_in_view(node_id)
        return True

    @Slot(int)
    def focus_on_section(self, node_id: int) -> bool:
        """Focus on section: hoist an outline entry (task 6.2), the keyboard on its row.
        In PDF only, Split shows the note first."""
        if self._viewing is not None or find(self.note_view.forest, node_id) is None:
            return False
        if self.effective_pdf_mode() is PdfMode.PDF:
            self.set_pdf_mode(PdfMode.SPLIT)
        if node_id != self.note_view.hoist and not self.hoist(node_id):
            return False
        row = self.note_view.row(node_id)
        if row is not None:
            self.note_view.focus_row(row)
        return True

    @Slot()
    def focus_note(self) -> None:
        """The keyboard to the note: the row last used, else the first row in view, else
        the page. In PDF only, to the pane."""
        view = self.note_view
        if not self.note_shown():
            self.pdf_pane.focus_page()
            return
        editor, editing_row = view.editor, view.editing_row
        if editor is not None and editing_row is not None and editor.isVisible():
            editor.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        row = view.current_row
        if row is None or not view.holds(row) or view.is_hidden(row.node_id):
            row = view.row_at_top()
        if row is not None:
            view.focus_row(row)
        else:
            view.setFocus(Qt.FocusReason.OtherFocusReason)

    def focus_in_place(self) -> None:
        """The keyboard to the note with the page left where it is: the row last used if it
        is in view, else one that is. In an empty notebook, to the + button."""
        if self.is_empty():
            self.add_button.setFocus(Qt.FocusReason.OtherFocusReason)
        elif self.note_shown():
            row = self.note_view.current_row
            node_id = row.node_id if row is not None else None
            if not self.note_view.node_in_view(node_id):
                node_id = None
            self.note_view.focus_in_view(node_id)
        else:
            self.focus_note()

    def notes_added(self) -> None:
        """An import put notes in the notebook on show (task 9.29): list them. The open note
        stays as it is; a notebook that was empty shows its first note."""
        if self._notebook_id is None:
            return
        if self._note is None:
            self.show_notebook(self._notebook_id)
            return
        self._notes = self._repo.list_notes(self._notebook_id)
        self._show_sidebar()

    # Full screen (task 9.26, ``ui.full_screen``)

    def can_fill_screen(self) -> bool:
        return self._note is not None

    def set_full_screen(self, on: bool) -> None:
        """Only the header and the note, or its PDF. The sidebar is hidden as it is: being
        open or closed, and the student's own choice of that, stay the same."""
        self._full_screen = on
        self.sidebar.setVisible(not on)
        full_screen.show_state(self.full_button, on)
        if not on:
            self._fit_sidebar()

    def stays_shown(self, widget: QWidget) -> bool:
        return self.header.isAncestorOf(widget) or self.splitter.isAncestorOf(widget)

    def take_focus(self) -> None:
        self.focus_note()

    def close_one(self) -> bool:
        """Escape pressed outside the note (a button, the search box) still leaves crop
        mode, clears the selection or steps out of focus mode first."""
        if self.pdf_pane.crop_mode:
            self.pdf_pane.set_crop_mode(False)
        elif self.is_editing() and self.note_view.selected_ids:  # reading shows none
            self.note_view.clear_selection()
        else:
            return self.step_out()
        return True

    # Study mode (task 6.17)

    @property
    def studying(self) -> bool:
        return self.note_view.blanks.study is not None

    def _can_study(self) -> bool:
        return (
            self._note is not None
            and self._editor is None
            and self.effective_pdf_mode() is not PdfMode.PDF
            and bool(
                self.note_view.blanks.study_keys() or self.note_view.blanks.equation_study_keys()
            )
        )

    def set_study_mode(self, on: bool) -> bool:
        """The Study toggle: cover the hidden highlights to fill them in, or show them as
        ordinary highlights again. The keyboard goes to the first covered blank from the
        row in use, or stays on the note. False if study mode cannot start."""
        if popup_open(self) or (on and not self._can_study()):
            self._show_study()
            return False
        if on:
            self.marker.stop_keeping()
        if on != self.studying:
            self.note_view.blanks.set_study(self._new_study_session() if on else None)
            self.refresh_search()
        self._show_study()
        if not on or not self._focus_first_blank():
            self.focus_note()
        return True

    def _new_study_session(self) -> StudySession:
        prefs = self._prefs
        return StudySession(
            typos=prefs.get(store.STUDY_TYPOS),
            answer_length=prefs.get(store.BLANK_LENGTH) is BlankLength.ANSWER,
        )

    def _apply_study_settings(self) -> None:
        """Blank length and Accept one typo changed in Settings: a study session on now
        follows them (its attempts kept)."""
        session = self.note_view.blanks.study
        if session is None:
            return
        fresh = self._new_study_session()
        session.typos, session.answer_length = fresh.typos, fresh.answer_length
        self.note_view.blanks.repaint_study()

    def _focus_first_blank(self) -> bool:
        key = self.note_view.blanks.first_covered_blank()
        if key is None:
            key = next((k for k in self.note_view.blanks.study_keys() if self._covered(k)), None)
        return key is not None and self.note_view.blanks.focus_blank(key)

    def _covered(self, key: BlankKey) -> bool:
        session = self.note_view.blanks.study
        return session is not None and session.state(key).covered

    def reset_study(self) -> bool:
        """Reset: every blank covered again, every attempt forgotten."""
        session = self.note_view.blanks.study
        if session is None or popup_open(self):
            return False
        session.reset()
        self.note_view.blanks.repaint_study()
        if not self._focus_first_blank():
            self.focus_note()
        return True

    def reveal_all_blanks(self) -> bool:
        """Reveal all: every covered blank shows its answer (answered ones stay so)."""
        session = self.note_view.blanks.study
        if session is None or popup_open(self):
            return False
        view = self.note_view
        session.reveal_all([*view.blanks.study_keys(), *view.blanks.equation_study_keys()])
        self._round_open = False  # given up, not finished: no Happy (task 8.22)
        view.blanks.repaint_study()
        self.focus_note()
        return True

    @Slot()
    def _show_study(self) -> None:
        on = self.studying
        reading = self._editor is None and self._note is not None
        self.header.want(self.study_button, reading)
        self.study_button.setEnabled(on or self._can_study())
        self.study_button.setChecked(on)
        self.study_button.setToolTip(STUDY_TIP if on or self._can_study() else NO_BLANKS_TIP)
        for widget in (self.reset_study_button, self.reveal_all_button, self.study_count):
            self.header.want(widget, on and reading)
        session = self.note_view.blanks.study
        self._follow_round(session)
        if session is not None:
            keys = self.note_view.blanks.study_keys()
            correct = session.correct(keys)
            self.study_count.set_texts(
                study_count_text(correct, len(keys)), short_study_count_text(correct, len(keys))
            )

    def _follow_round(self, session: StudySession | None) -> None:
        """A study round is finished when its last covered blank is answered or
        revealed by itself (Reveal all gives up instead): ``study_round_finished``."""
        covered = session is not None and any(
            session.state(key).covered
            for key in (
                *self.note_view.blanks.study_keys(),
                *self.note_view.blanks.equation_study_keys(),
            )
        )
        if session is not None and self._round_open and not covered:
            self.study_round_finished.emit()
        self._round_open = covered

    # Version history (task 6.1)

    def is_history_open(self) -> bool:
        return self.history_panel.isVisibleTo(self)

    def viewing_version(self) -> int | None:
        """The version on show read-only, or None for the note as it is."""
        return self._viewing

    @Slot(bool)
    def set_history_open(self, open_: bool) -> None:
        """Open or close the history panel. Closing it goes back to the note as it is."""
        open_ = open_ and self._note is not None
        if not open_:
            self.view_current()
        self.history_panel.setVisible(open_)
        self._fit_sidebar()
        self.history_action.setChecked(open_)
        if open_:
            self._show_versions()

    def _show_versions(self) -> None:
        if self.is_history_open() and self._note is not None:
            self.history_panel.set_versions(self._repo.list_versions(self._note.id), self._viewing)

    @Slot(int)
    def view_version(self, version_id: int) -> bool:
        """Show one of the open note's versions read-only. Not in edit mode."""
        note = self._note
        version = self._repo.get_version(version_id)
        if note is None or version is None or version.note_id != note.id or self._editor:
            return False
        if self._viewing is None:
            self.save_view_state()  # the note's own place, before the version replaces it
        self._viewing = version_id
        self.note_view.blanks.set_study(None)
        self.marker.stop_keeping()
        self.note_view.text_select.allowed = False
        self._forest = self._repo.version_tree(version_id).to_forest()
        self.note_view.preset_hoist(None)  # a version shows whole
        self.note_view.links.preset_links(note.id, note.notebook_id, *self._links_shown())
        self.hoist_bar.set_path("", [])
        self.note_view.set_note(
            self._forest,
            set(),
            text_size=self._prefs.get(store.TEXT_SIZE),
            show_pages=note.source_file is not None,
            pages_open=self.pdf_path() is not None,
            image_path=lambda stored: library_path(self._library_dir, stored),
        )
        self.reading_pill.set_stats(reading_stats(self._forest))
        self._set_enabled(True)
        self._find(None, jump=False)
        self.note_view.scroll_to_top()
        self._show_note_nav()
        return True

    @Slot()
    def view_current(self) -> None:
        """Back from a version to the note as it is, where it was left."""
        if self._viewing is None or self._note is None:
            return
        self._viewing = None
        self._open(self._note)

    @Slot(int, str)
    def rename_version(self, version_id: int, name: str) -> None:
        self.history_panel.update_version(self._repo.rename_version(version_id, name))

    @Slot(int)
    def restore_version(self, version_id: int) -> bool:
        """Copy a version back as the note, recorded as a new version. Not in edit mode. If
        that fails the note stays as it is, undo included, and the banner says so."""
        note = self._note
        version = self._repo.get_version(version_id)
        if note is None or version is None or version.note_id != note.id or self._editor:
            return False
        try:
            self._repo.restore_version(version_id)
        except SAVE_ERRORS as error:
            self.save_banner.show_text(NOT_RESTORED_TEXT.format(error=error))
            return False
        self.save_banner.hide()  # a restore that failed before
        self._kept.drop(note.id)  # undo across Save ends here (task 6.10)
        self.reload_note()  # the note, its title in the sidebar and the history again
        return True

    # The original PDF (task 5.8)

    @property
    def pdf_pages(self) -> PdfPages:
        return self._pdf_pages

    def original_path(self) -> Path | None:
        """The open note's kept original (a PDF, PowerPoint or Word file), or None (no note,
        or a blank note)."""
        note = self._note
        if note is None or not note.source_file:
            return None
        return library_path(self._library_dir, note.source_file)

    def pdf_path(self) -> Path | None:
        """The original if it is a PDF, else None: everything about pages (the pane, the view
        buttons, the crop tool, page links and previews) is only for a note that has one."""
        path = self.original_path()
        return path if path is not None and is_pdf(path) else None

    def can_open_original(self) -> bool:
        """The note is from a PowerPoint or Word file, which only its own program shows."""
        return self.original_path() is not None and self.pdf_path() is None

    def pdf_problem(self) -> str | None:
        """Why the open note's PDF cannot be shown, or None if it can (or it has none)."""
        path = self.pdf_path()
        if path is None or self._pdf_pages.load is not Load.FAILED:
            return None
        return PDF_MISSING_MESSAGE if not path.is_file() else PDF_UNREADABLE_MESSAGE

    def pdf_usable(self) -> bool:
        return self.pdf_path() is not None and self._pdf_pages.load is not Load.FAILED

    @property
    def pdf_mode(self) -> PdfMode:
        """The mode chosen for every note with a PDF."""
        return self._pdf_mode

    def effective_pdf_mode(self) -> PdfMode:
        """The mode shown: Notes only for a note whose PDF cannot be shown."""
        return self._pdf_mode if self.pdf_usable() else PdfMode.NOTES

    def pdf_pane_shown(self) -> bool:
        return self.effective_pdf_mode() is not PdfMode.NOTES

    def note_shown(self) -> bool:
        return self.effective_pdf_mode() is not PdfMode.PDF

    def set_pdf_mode(self, mode: PdfMode) -> bool:
        """Show the open note in ``mode``, and every note with a PDF after it. False if
        the open note's PDF cannot be shown (the buttons say why)."""
        if not self.pdf_usable():
            self._apply_pdf_mode()
            problem = self.pdf_problem()
            if problem is not None and self.isVisible():
                QToolTip.showText(
                    self.view_modes.mapToGlobal(QPoint(0, self.view_modes.height() + 4)),
                    problem,
                    self.view_modes,
                )
            return False
        if mode is not self._pdf_mode:
            self._pdf_mode = mode
            self._state.set_pdf_mode(mode)
        self._apply_pdf_mode()
        return True

    @Slot()
    def cycle_pdf_mode(self) -> bool:
        """Ctrl/Cmd+\\: Notes only, Split, PDF only, and round again."""
        if self.pdf_path() is None:
            return False
        return self.set_pdf_mode(next_mode(self._pdf_mode))

    def _apply_pdf_mode(self) -> None:
        """Show the note, the pane or both, as the effective mode says. The note is only
        hidden, never rebuilt: its place, selection and edit session stay."""
        mode = self.effective_pdf_mode()
        show_note, show_pdf = mode is not PdfMode.PDF, mode is not PdfMode.NOTES
        focus = QApplication.focusWidget()
        focus_in_note = focus is not None and self.note_panel.isAncestorOf(focus)
        focus_in_pane = self.pdf_pane.has_focus_inside()
        note_was_shown = self.note_panel.isVisibleTo(self)
        pane_was_shown = self.pdf_pane.isVisibleTo(self)
        anchor = None
        if note_was_shown and self._note is not None and not self._pending_scroll:
            anchor = self.note_view.scroll_position()
        if anchor is not None and not show_note:
            self._hidden_anchor = anchor
        sync = self._can_sync_views()
        if show_pdf and not pane_was_shown:
            moved = anchor is not None and self._pane_hidden_at not in (None, anchor)
            self._pane_hidden_at = None
            if sync and moved and anchor is not None:
                self._turn_pane_to_row(anchor[0])
        elif pane_was_shown and not show_pdf:
            self._pane_hidden_at = anchor  # from PDF only, set once the note has settled
        if note_was_shown and not show_note:
            self._hidden_page = self.pdf_pane.page
        self.linked_scroll.rebase()
        self.pdf_pane.set_presets_visible(mode is PdfMode.SPLIT)
        self.pdf_pane.set_link_visible(mode is PdfMode.SPLIT)
        self.pdf_pane.setVisible(show_pdf)
        self.note_panel.setVisible(show_note)
        self._fit_sidebar()
        if mode is PdfMode.SPLIT:
            self._apply_split_share(self._state.split_share())
        self._show_mode_buttons()
        self._show_note_nav()
        self._set_enabled(self._note is not None and not self.is_empty())
        if show_note and not note_was_shown:
            kept, self._hidden_anchor = self._hidden_anchor, None
            hidden_page, self._hidden_page = self._hidden_page, None
            page = self.pdf_pane.page
            turned = sync and hidden_page is not None and page != hidden_page
            note_id = self._note.id if self._note is not None else None
            QTimer.singleShot(
                0, lambda: self._settle_shown_note(note_id, kept, page if turned else None)
            )
            # Synced now too, so the focus goes on the row at once.
            synced = turned and self._sync_note_to_page(page)
            if not synced and focus_in_pane and not show_pdf:
                self.note_view.setFocus(Qt.FocusReason.TabFocusReason)
        if show_pdf and not show_note and focus_in_note:
            self.pdf_pane.focus_page()
        self._show_go_button()

    # Sync the note and the pane on a view switch (task 6.12)

    def _can_sync_views(self) -> bool:
        """Not for an old version, a blank note or a PDF that failed, nor with the setting
        off (each side then keeps its own place)."""
        return (
            self._prefs.get(store.SYNC_VIEWS)
            and self._note is not None
            and self._viewing is None
            and self.pdf_usable()
        )

    def _keep_place_for_pane(self) -> None:
        """The note settled while the pane is hidden: its place now is the one to compare
        with when the pane comes back."""
        if self.note_shown() and not self.pdf_pane_shown() and not self._pending_scroll:
            self._pane_hidden_at = self.note_view.scroll_position()

    def _settle_shown_note(
        self, note_id: int | None, kept: tuple[int, int] | None, page: int | None
    ) -> None:
        """The note shows again, laid out: go to ``page``'s row if the pane was turned while
        the note was hidden, else back to where the note was."""
        reveal, self._reveal_on_settle = self._reveal_on_settle, None
        if self._note is None or self._note.id != note_id or not self.note_shown():
            return
        row = self.note_view.row(reveal) if reveal is not None else None
        if reveal is not None and row is not None:  # a crop just inserted (task 8.2)
            self.note_view.reveal(reveal)
            row.setFocus(Qt.FocusReason.OtherFocusReason)
            self._keep_place_for_pane()
            return
        if (page is None or not self._sync_note_to_page(page)) and kept is not None:
            self.note_view.scroll_to(*kept)
        self._keep_place_for_pane()

    def _sync_note_to_page(self, page: int) -> bool:
        """Scroll the note to the first row from ``page`` (or the page standing in for it)
        and focus it: the nearest showing ancestor if it is under a collapsed parent, never
        opening one. In focus mode only the hoisted branch counts. False if no row fits."""
        view = self.note_view
        row = self._row_for_page(page)
        if row is None:
            return False
        shown = row

        def move() -> bool:
            if not view.scroll_to(shown.node_id):
                return False
            editor = view.editor
            if editor is not None and view.editing_row is shown:
                editor.setFocus(Qt.FocusReason.OtherFocusReason)  # keeps its text selection
            else:
                view.focus_row(shown)
            return True

        return view.jump_to(shown.node_id, move)  # smooth, then a glow (task 7.8)

    def _pages_with_rows(self) -> list[int]:
        """The pages the whole note's rows came from, in reading order."""
        nodes = (item.node for root in self.note_view.forest for item in root.walk())
        return [node.source_page for node in nodes if node.source_page is not None]

    def _row_for_page(self, page: int) -> NodeRow | None:
        """The first row from ``page`` (or the page standing in for it), or its nearest
        showing ancestor; None if it is outside the hoisted branch or no row has a page."""
        view = self.note_view
        target = nearest_page(self._pages_with_rows(), page)
        node_id = first_node_on(_walk(view), target) if target is not None else None
        if node_id is None:
            return None
        whole = (item.node for root in view.forest for item in root.walk())
        parents = {node.id: node.parent_id for node in whole}
        node_id = shown_node(node_id, parents, lambda i: view.has(i) and not view.is_hidden(i))
        return view.row(node_id) if node_id is not None else None

    def _page_for_row(self, node_id: int) -> int | None:
        """The page of a row: one with no page uses the nearest row above it with one,
        else below."""
        nodes = _walk(self.note_view)
        ids = [item.node.id for item in nodes]
        if node_id not in ids:
            return None
        return page_near_row([item.node.source_page for item in nodes], ids.index(node_id))

    def _turn_pane_to_row(self, node_id: int) -> None:
        """Turn the pane to the page of the row at the top of the note."""
        page = self._page_for_row(node_id)
        if page is not None:
            with self.linked_scroll.quiet():
                self.pdf_pane.show_page(page)

    # Linked scrolling in Split (task 8.6)

    def scroll_linked(self) -> bool:
        """The note and the pane follow each other now: the link is on and both show. Not
        for an old version or a PDF that cannot be shown."""
        return (
            self._prefs.get(store.LINK_SCROLL)
            and self._note is not None
            and self._viewing is None
            and self.effective_pdf_mode() is PdfMode.SPLIT
        )

    def _link_paused(self) -> bool:
        """The note must not jump under the cursor, nor under a drag; and until a note just
        opened is back at its place, its scroll says nothing."""
        view = self.note_view
        return view.editing_row is not None or view.drag.dragging or self._pending_scroll

    @Slot(bool)
    def set_scroll_linked(self, on: bool) -> None:
        """The Link button: kept for the app, the same value as the switch in Settings."""
        self._prefs.set(store.LINK_SCROLL, on)  # ``_on_setting`` shows it

    @Slot()
    def toggle_scroll_link(self) -> bool:
        """Ctrl/Cmd+Shift+L, in Split. False elsewhere, where the button does not show."""
        if self.effective_pdf_mode() is not PdfMode.SPLIT:
            return False
        self.set_scroll_linked(not self._prefs.get(store.LINK_SCROLL))
        return True

    def _show_scroll_link(self) -> None:
        on = self._prefs.get(store.LINK_SCROLL)
        self.pdf_pane.set_linked(on)
        if on:
            self.linked_scroll.align()

    def _show_mode_buttons(self) -> None:
        has_pdf = self.pdf_path() is not None
        usable = self.pdf_usable()
        problem = self.pdf_problem()
        self.header.want(self.view_modes, has_pdf)
        mode = self.effective_pdf_mode()
        for button_mode, _icon, text in MODE_BUTTONS:
            button = self.mode_buttons[button_mode]
            button.setEnabled(usable)
            button.setChecked(button_mode is mode)
            set_tip(button, "pdf_mode", problem or f"{text} ({{keys}} switches)")
        self.view_modes.setToolTip(problem or "")
        self.view_modes.setAccessibleDescription(problem or "")

    def _open_pdf(self, note: Note, *, again: bool) -> None:
        """A note opened: its PDF goes to the worker, and the pane to where this note's
        PDF was left (or its first page with notes, the first time)."""
        path = self.pdf_path()
        self._pdf_pages.open(path)
        if path is not None and not again:
            if self._state.has_pdf_place(note.id):
                place = self._state.pdf_place(note.id)
            else:
                place = PdfPlace(page=first_source_page(self._forest) or 1)
            self.pdf_pane.set_place(place)
        if not again:  # a new note: each side's place is compared afresh (6.12)
            self._pane_hidden_at = None
            self._hidden_page = self.pdf_pane.page if path is not None else None
        self._apply_pdf_mode()

    @Slot()
    def _on_pdf_failed(self) -> None:
        self._apply_pdf_mode()

    @Slot(int)
    def _on_pdf_opened(self, _count: int) -> None:
        self._show_go_button()

    @Slot()
    def _on_pdf_place_changed(self) -> None:
        if self._note is not None and self.pdf_path() is not None:
            self._state.set_pdf_place(self._note.id, self.pdf_pane.place)

    # Previous and next note (task 6.8)

    def neighbour(self, step: int) -> Note | None:
        """The note ``step`` places from the open one in the sidebar (-1 or 1), or None."""
        note_id = self._note.id if self._note is not None else None
        return neighbour_note(self._notes, note_id, step)

    def _show_note_nav(self) -> None:
        """The end-of-note bar and the PDF only buttons, for the note now open."""
        before, after = self.neighbour(-1), self.neighbour(1)
        titles = (
            before.title if before is not None else None,
            after.title if after is not None else None,
        )
        # Not while editing: a key pressed by accident never ends an edit.
        reading = self._note is not None and self._viewing is None and self._editor is None
        self.note_view.set_neighbours(*titles, allowed=reading)
        pdf_only = reading and self.effective_pdf_mode() is PdfMode.PDF
        self.pdf_pane.set_note_nav(pdf_only, *titles)

    @Slot()
    def previous_note(self) -> bool:
        return self.go_to_note(-1)

    @Slot()
    def next_note(self) -> bool:
        return self.go_to_note(1)

    def go_to_note(self, step: int) -> bool:
        """Previous (-1) or Next (1) note: opened as from the sidebar, at its top, the focus
        on its first row (in PDF only, on the page, at the note's first page). False if
        there is none, or in edit mode or a version: a key pressed by accident never ends
        an edit."""
        target = self.neighbour(step)
        if target is None or self._viewing is not None or self._editor is not None:
            return False
        self._open_at_top = True
        self._on_sidebar_note(target.id)
        if self.note_id != target.id:
            self._open_at_top = False
            return False
        self._apply_scroll()
        if self.effective_pdf_mode() is PdfMode.PDF:
            self.pdf_pane.focus_page()
        elif self._editor is None:
            shown = self.note_view.shown_ids()
            first = self.note_view.row(shown[0]) if shown else None
            if first is not None:
                self.note_view.focus_row(first)
            else:
                self.note_view.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    @Slot(int)
    def _on_sidebar_note(self, note_id: int) -> None:
        """A note clicked in the sidebar. In PDF only, the pane goes to its first page
        with notes, as a chapter's first ``source_page``."""
        self.open_note(note_id)
        if self.note_id != note_id or self.effective_pdf_mode() is not PdfMode.PDF:
            return
        page = first_source_page(self._forest)
        if page is not None:
            self.pdf_pane.show_page(page)

    # Split's divider

    def split_share(self) -> float:
        """The note's share of Split's width, as laid out."""
        sizes = self.splitter.sizes()
        total = sum(sizes)
        return sizes[0] / total if total > 0 and len(sizes) == 2 else self._state.split_share()

    @Slot(float)
    def set_split_share(self, share: float) -> None:
        """A divider preset: Note wider, Half and half or PDF wider."""
        self._state.set_split_share(share)
        if self.effective_pdf_mode() is PdfMode.SPLIT:
            self._apply_split_share(share)

    def _apply_split_share(self, share: float) -> None:
        share = clamp_share(share)
        total = sum(self.splitter.sizes()) or 10_000
        self.splitter.setSizes([round(total * share), round(total * (1 - share))])

    @Slot(int, int)
    def _on_divider_moved(self, _pos: int, _index: int) -> None:
        if self.effective_pdf_mode() is PdfMode.SPLIT:
            self._state.set_split_share(self.split_share())

    # The crop tool (task 8.2)

    @Slot()
    def toggle_crop(self) -> bool:
        """Ctrl/Cmd+Shift+R: start or leave the PDF pane's crop mode. In Notes only the
        PDF comes into view (Split) first. False for a note with no PDF to show."""
        pane = self.pdf_pane
        if pane.crop_mode:
            return pane.set_crop_mode(False)
        if self.pdf_path() is None or not self.pdf_usable():
            return False
        if self.effective_pdf_mode() is PdfMode.NOTES and not self.set_pdf_mode(PdfMode.SPLIT):
            return False
        return pane.set_crop_mode(True)

    @Slot(object)
    def insert_crop(self, choice: object) -> bool:
        """A crop box's action was picked: its picture or its text goes into the note
        as one undo step, with its page as ``source_page``. From PDF only the note comes
        back (Split), and edit mode starts if it is off, so the insert is its first undo
        step and Cancel takes it back. It goes after the selected row, else the row in
        focus, else at the end of the note (or the hoisted node); the focus ends on it."""
        path = self.pdf_path()
        if not isinstance(choice, CropChoice) or path is None or self._note is None:
            return False
        png = None
        if choice.action is CropAction.IMAGE:
            png = crop_png(path, choice.page, choice.box)
            if png is None:
                return False
        elif not choice.lines:
            return False
        row = self._crop_row()  # before edit mode starts, which moves the focus
        switched = self.effective_pdf_mode() is PdfMode.PDF
        if switched:
            self.set_pdf_mode(PdfMode.SPLIT)
        if self._editor is None and not self.enter_edit_mode():
            return False
        editor = self._editor
        if editor is None:
            return False
        if row is not None and row not in editor.tree:
            row = None
        if png is not None:
            done = editor.insert_cropped_picture(row, png, choice.page)
        else:
            done = editor.insert_cropped_lines(row, choice.lines, choice.page)
        self.linked_scroll.rebase()  # the pane stays on the page being cropped
        current = self.note_view.current_row
        if done and switched and current is not None:
            # The note scrolls to the new row now; from PDF only, again once the note has
            # settled, as that goes back to the place the note was left at.
            self._reveal_on_settle = current.node_id
        return done

    def crop_destination(self) -> str | None:
        """In PDF only, where the note cannot be seen: a warning for the crop menu when
        the crop will go at the end of the note (or the hoisted section), no row being
        picked. None otherwise."""
        if self.effective_pdf_mode() is not PdfMode.PDF or self._crop_row() is not None:
            return None
        return END_OF_BRANCH_TEXT if self.note_view.hoist is not None else END_OF_NOTE_TEXT

    def _crop_row(self) -> int | None:
        """The row a crop goes after: the last selected (edit mode), else the one in
        focus (reading too), else None (the end)."""
        editor, ids = self._editor, self.selected_ids()
        if editor is not None and ids:
            return toolbar_choices.last_selected(editor.tree, ids)
        row = self.note_view.current_row
        if row is None or self.note_view.is_hidden(row.node_id):
            row = self.note_view.last_focused_row()
        return row.node_id if row is not None else None

    # Graphs (task 8.10)

    def _later(self, act: Callable[..., object]) -> Callable[..., None]:
        """``act`` once the menu that asked for it has closed and given the focus back."""
        return lambda *asked: QTimer.singleShot(0, self, lambda: act(*asked))

    def new_graph(self, after_id: int | None = None) -> GraphPopup | None:
        """Graph... (Insert or a row's menu): the graph sketcher, for a new graph after
        row ``after_id``, else after the row in use."""
        editor = self._editor
        if editor is None or popup_open(self):
            return None
        row = after_id if after_id is not None else self._crop_row()
        popup = GraphPopup(self._repo)

        def insert(graph: object) -> None:
            if self._editor is editor and isinstance(graph, Graph):
                at = row if row is not None and row in editor.tree else None
                editor.insert_graph(at, graph.to_json())

        popup.finished_graph.connect(insert)
        show_popup(self, popup)
        return popup

    def edit_graph(self, node_id: int) -> GraphPopup | None:
        """Edit graph... (Enter, a double-click or the menu): the sketcher on the graph of
        row ``node_id``. Update changes the note in one undo step."""
        editor = self._editor
        if editor is None or popup_open(self) or node_id not in editor.tree:
            return None
        source = editor.tree[node_id].graph
        if source is None:
            return None
        popup = GraphPopup(self._repo, Graph.from_json(source))

        def update(graph: object) -> None:
            if self._editor is editor and isinstance(graph, Graph):
                editor.edit_graph(node_id, graph.to_json())

        popup.finished_graph.connect(update)
        show_popup(self, popup)
        return popup

    def save_graph_copy(self, node_id: int) -> SaveGraphPopup | None:
        """Save to Saved graphs (a graph's row menu): a copy under a name, apart from the
        note's."""
        editor = self._editor
        if editor is None or popup_open(self) or node_id not in editor.tree:
            return None
        node = editor.tree[node_id]
        if node.graph is None:
            return None
        source = node.graph
        popup = SaveGraphPopup(node.content.strip() or suggested_name(Graph.from_json(source)))

        def take() -> None:
            try:
                saved = self._repo.add_saved_graph(popup.graph_name, source)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self.edit_status.setText(f"“{saved.name}” is in Saved graphs now.")

        popup.accepted.connect(take)
        show_popup(self, popup)
        return popup

    def insert_graph(self, graph: Graph) -> bool:
        """ "Insert into note" in the Workshop: ``graph`` goes after the row the student
        left, as one undo step, like a crop (``insert_crop``): from PDF only the note comes
        back, and edit mode starts if it is off. The focus ends on the graph."""
        if self._note is None:
            return False
        row = self._crop_row()  # before edit mode starts, which moves the focus
        if self.effective_pdf_mode() is PdfMode.PDF:
            self.set_pdf_mode(PdfMode.SPLIT)
        if self._editor is None and not self.enter_edit_mode():
            return False
        editor = self._editor
        if editor is None:
            return False
        done = editor.insert_graph(row if row in editor.tree else None, graph.to_json())
        current = self.note_view.current_row
        if done and current is not None:
            self._reveal_on_settle = current.node_id  # the page is only being shown again
        return done

    # Charts (task 9.21)

    def new_chart(self, after_id: int | None = None) -> ChartPopup | None:
        """Chart... (Insert or a row's menu): the chart pop-up, for a new chart after row
        ``after_id``, else after the row in use."""
        if self._editor is None or popup_open(self):
            return None
        return self._insert_from(
            ChartPopup(), after_id if after_id is not None else self._crop_row()
        )

    def chart_from_table(self, node_id: int) -> ChartPopup | None:
        """Make chart... (a table's row menu): a new chart after the table, starting from a
        copy of its cells."""
        editor = self._editor
        if editor is None or popup_open(self) or node_id not in editor.tree:
            return None
        node = editor.tree[node_id]
        if node.type is not NodeType.TABLE:
            return None
        chart, left_out = from_table(Table.from_json(node.content))
        self._focus_menu_row(node_id)  # the pop-up gives the focus back to it
        return self._insert_from(ChartPopup(chart, notice=left_out), node_id)

    def _insert_from(self, popup: ChartPopup, row: int | None) -> ChartPopup:
        """Show ``popup``; its chart goes after ``row``, as one undo step."""
        editor = self._editor

        def insert(chart: object) -> None:
            if editor is not None and self._editor is editor and isinstance(chart, Chart):
                at = row if row is not None and row in editor.tree else None
                editor.insert_graph(at, chart.to_json())

        popup.finished_chart.connect(insert)
        show_popup(self, popup)
        return popup

    def edit_chart(self, node_id: int) -> ChartPopup | None:
        """Edit chart... (Enter, a double-click or the menu): the pop-up on the chart of row
        ``node_id``. Update changes the note in one undo step."""
        editor = self._editor
        if editor is None or popup_open(self) or node_id not in editor.tree:
            return None
        source = editor.tree[node_id].graph
        if not is_chart(source):
            return None
        popup = ChartPopup(Chart.from_json(source or ""), new=False)

        def update(chart: object) -> None:
            if self._editor is editor and isinstance(chart, Chart):
                editor.edit_graph(node_id, chart.to_json())

        popup.finished_chart.connect(update)
        show_popup(self, popup)
        return popup

    # Geometry diagrams (task 9.25)

    def new_diagram(self, after_id: int | None = None) -> DiagramPopup | None:
        """Diagram... (Insert or a row's menu): the diagram pop-up, for a new one after row
        ``after_id``, else after the row in use."""
        editor = self._editor
        if editor is None or popup_open(self):
            return None
        row = after_id if after_id is not None else self._crop_row()
        popup = DiagramPopup()

        def insert(diagram: object) -> None:
            if self._editor is editor and isinstance(diagram, Diagram):
                at = row if row is not None and row in editor.tree else None
                editor.insert_graph(at, diagram.to_json())

        popup.finished_diagram.connect(insert)
        show_popup(self, popup)
        return popup

    def edit_diagram(self, node_id: int) -> DiagramPopup | None:
        """Edit diagram... (Enter, a double-click or the menu): the pop-up on the diagram of row
        ``node_id``. Update changes the note in one undo step."""
        editor = self._editor
        if editor is None or popup_open(self) or node_id not in editor.tree:
            return None
        source = editor.tree[node_id].graph
        if source is None or kind_of(source) is not DrawingKind.DIAGRAM:
            return None
        popup = DiagramPopup(Diagram.from_json(source))

        def update(diagram: object) -> None:
            if self._editor is editor and isinstance(diagram, Diagram):
                editor.edit_graph(node_id, diagram.to_json())

        popup.finished_diagram.connect(update)
        show_popup(self, popup)
        return popup

    # Links to a page of the PDF (task 8.16)

    def can_link_pages(self) -> bool:
        """Rows can be linked to a page: in edit mode, in a note whose PDF is there and
        open (so its page count is known)."""
        path = self.pdf_path()
        if self._editor is None or path is None or self._pdf_pages.load is not Load.READY:
            return False
        return path.is_file()

    def link_page(self, ids: Collection[int], node_id: int) -> PageLinkPopup | None:
        """Link to PDF page... or Change page... in the menu of row ``node_id``: asks for the
        page, then links the rows ``ids`` to it as one undo step. It starts at the row's own
        page, else the one the PDF pane is at. The focus goes back to the row."""
        editor = self._editor
        if editor is None or popup_open(self) or not self.can_link_pages():
            return None
        rows = [i for i in ids if i in editor.tree]
        if node_id not in rows:
            return None
        self._focus_menu_row(node_id)  # the pop-up gives the focus back to it
        count = self._pdf_pages.page_count
        pages = [editor.tree[i].source_page for i in rows]
        page = editor.tree[node_id].source_page or min(self.pdf_pane.page, count)
        popup = PageLinkPopup(page, count, rows=len(rows), change=None not in pages)

        def apply() -> None:
            if popup.page is not None and self._editor is editor:
                editor.set_page(rows, popup.page)

        show_popup(self, popup)
        popup.accepted.connect(apply)  # after the overlay's own: the row has the focus again
        return popup

    def unlink_page(self, ids: Collection[int], node_id: int) -> bool:
        """Unlink in the menu of row ``node_id``: the rows ``ids`` have no page any more, as
        one undo step. The focus stays on the row."""
        editor = self._editor
        if editor is None or popup_open(self) or node_id not in editor.tree:
            return False
        self._focus_menu_row(node_id)
        return editor.set_page(ids, None)

    def _focus_menu_row(self, node_id: int) -> None:
        """The row a menu was opened on takes the focus, keeping the selection if it is in
        it: a right-click can land on a row other than the one in use. Typing in that row
        goes on."""
        view = self.note_view
        row = view.row(node_id)
        if row is None:
            return
        if view.editor is not None and view.editing_row is row:
            view.editor.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if view.editing_row is not None:
            view.close_editor()
        view.focus_row(row)

    # Go to selected, and Open in PDF viewer

    def selected_source_page(self) -> int | None:
        """The page of the first selected row (or the row in focus), or None."""
        ids = self.selected_ids()
        row = self.note_view.row(ids[0]) if ids else self.note_view.current_row
        return row.page if row is not None else None

    @Slot()
    def _show_go_button(self) -> None:
        page = self.selected_source_page() if self.note_shown() else None
        usable = page is not None and self._pdf_pages.load is Load.READY
        self.pdf_pane.set_go_enabled(usable, GO_TO_SELECTED_TIP if usable else NO_SOURCE_PAGE_TIP)

    @Slot()
    def go_to_selected(self) -> bool:
        page = self.selected_source_page()
        if page is None or not self.pdf_pane_shown():
            return False
        with self.linked_scroll.quiet():  # the note stays on the selected row
            self.pdf_pane.show_page(page)
        return True

    @Slot()
    def open_in_viewer(self) -> Path | None:
        """Copy the kept PDF, read-only, to a temporary folder as ``<note title>.pdf`` and
        open the copy in the system's PDF viewer. The library copy is never touched."""
        note, path = self._note, self.pdf_path()
        if note is None or path is None or not path.is_file():
            return None
        try:
            copy = make_copy(path, note.title)
        except OSError:
            QToolTip.showText(
                self.pdf_pane.more_button.mapToGlobal(QPoint(0, 40)),
                COPY_FAILED_MESSAGE,
                self.pdf_pane,
            )
            return None
        self.url_opener(QUrl.fromLocalFile(str(copy)))
        return copy

    @Slot()
    def open_original(self) -> Path | None:
        """Copy the kept PowerPoint or Word file, read-only, to a temporary folder and open the
        copy in the program the system has for it. The library copy is never touched."""
        note, path = self._note, self.original_path()
        if note is None or path is None:
            return None
        problem, copy = ORIGINAL_MISSING_MESSAGE, None
        if path.is_file():
            try:
                copy = make_copy(path, note.title)
            except OSError:
                problem = ORIGINAL_COPY_FAILED_MESSAGE
        if copy is not None:
            if self.url_opener(QUrl.fromLocalFile(str(copy))) is not False:
                return copy
            problem = NO_PROGRAM_MESSAGE.format(ending=copy.suffix)
        corner = self.more_button.mapToGlobal(QPoint(0, self.more_button.height()))
        QToolTip.showText(corner, problem, self.more_button)
        return None

    # Keys

    def _note_key_guard(self) -> bool:
        """Previous / Next note: not under a pop-up, nor from the PDF pane in Split (its
        keys are its own) but from anywhere in PDF only."""
        if popup_open(self):
            return False
        return not self.pdf_pane.has_focus_inside() or self.effective_pdf_mode() is PdfMode.PDF

    def _key_guard(self, name: str) -> Callable[[], bool]:
        """No shortcut runs under a pop-up; keys that change the note don't run while
        the PDF pane has the focus."""
        changes_note = name in NOTE_CHANGING_KEYS

        def guard() -> bool:
            if popup_open(self):
                return False
            return not (changes_note and self.pdf_pane.has_focus_inside())

        return guard

    def focusNextPrevChild(self, next: bool) -> bool:
        """In Split, Tab goes from the note to the PDF pane's page, and Shift+Tab from
        the page back to the note."""
        if self.effective_pdf_mode() is PdfMode.SPLIT and not popup_open(self):
            focus = QApplication.focusWidget()
            in_note = focus is not None and (
                focus is self.note_view or self.note_view.isAncestorOf(focus)
            )
            if in_note and next:
                self.pdf_pane.focus_page()
                return True
            if focus is self.pdf_pane.area and not next:
                self.note_view.setFocus(Qt.FocusReason.BacktabFocusReason)
                return True
        return super().focusNextPrevChild(next)
