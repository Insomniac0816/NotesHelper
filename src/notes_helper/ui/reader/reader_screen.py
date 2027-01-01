"""The reader (task 3.2): one notebook, with its notes in the sidebar and the open note
on the page (``docs/design/General Notes.png``).

The header (task 8.27, ``ReaderHeader``, ``docs/design/Reader — Header.svg``) holds the
notebook's name, the open note's reading time, the search bar, Study, Focus mode, the view
buttons, ⋮ and Edit (task 4.1). ⋮ lists Collapse all, Expand all and Version history, and
what a narrow window has no room for. "+" at the top of the sidebar adds a note (a menu: New
note, task 4.6, or Import file…). The side rail goes back to the notebooks. Double-click the
name (or press Enter or F2 on it) to rename the notebook in place; not while a note is being
edited.

A notebook opens on the note it was last left on, at the place that note was left, or on
its first note at its first chapter the first time ("The first chapter" in Settings always
opens the first note). A notebook with no notes shows a PDF drop zone instead (task 5.3):
"Drop a lecture file here or choose a file" imports them (one or more, task 7.11) into the
notebook at once (``pdf_import_requested``), and a New note button beside it starts a blank note.

Settings (task 5.2) take effect at once, through ``AppSettings.changed``: text size, reader
width, line spacing, page tags, drag handles, select whole blocks and Escape on the open
page; Open notes at and Remember collapsed sections for the next note opened. Confirm before
deleting asks before Remove line and Drop block; deleting a note always asks.

The sidebar (task 9.3) closes by itself while Split, Version history or the editing guide
does not fit beside it, and opens again when there is room. Once the student opens or closes
it, it stays as they put it until a notebook is next opened from the Notebooks screen.

The screen holds what is open and the layout, and owns the parts with a job of their own, each
in a file of its own: ``finder``, ``links``, ``editing``, ``tools``, ``text_tools``,
``marks``, ``cards``, ``focus_mode``, ``outliner``, ``study``, ``versions``, ``pdf``,
``page_tools``, ``drawings``, ``note_list``, ``export``, ``guide``, ``more``.
It passes on only what starts and ends an edit.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Final

from PySide6.QtCore import (
    QSettings,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QHideEvent,
    QKeyEvent,
    QKeySequence,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core import toolbar as toolbar_choices
from notes_helper.core.blank_note import (
    is_new_note,
)
from notes_helper.core.hoist import path_to
from notes_helper.core.model import Note, TreeNode
from notes_helper.core.outline import chapters
from notes_helper.core.reading import EMPTY_STATS, ReadingStats, reading_stats
from notes_helper.core.scripts import Script
from notes_helper.core.tree import Tree, TreeError
from notes_helper.db.files import delete_note
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.importer.pipeline import library_path
from notes_helper.ui import full_screen, motion, shortcuts
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.editor.toolbar import FORMAT_SHORTCUTS, EditToolbar
from notes_helper.ui.help.editing_guide import EditingGuidePanel
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.practice_banner import PracticeBanner
from notes_helper.ui.help.tips import LeftOutBanner, NoticeBar
from notes_helper.ui.icon_motion import animate_icons
from notes_helper.ui.note_font import NoteFonts, resolve_fonts
from notes_helper.ui.overlay import (
    popup_open,
    show_not_saved,
)
from notes_helper.ui.reader.breadcrumb import HoistBar
from notes_helper.ui.reader.drop_zone import PdfDropZone
from notes_helper.ui.reader.edit_mode import EDIT_TEXT, UNDO_TIP, EditMode
from notes_helper.ui.reader.edit_tools import EditTools
from notes_helper.ui.reader.find_in_note import FindInNote
from notes_helper.ui.reader.focus_mode import FocusMode
from notes_helper.ui.reader.header import (
    EditButton,
    HeaderMenu,
    ReaderHeader,
)
from notes_helper.ui.reader.highlight_popup import ReadingMarker
from notes_helper.ui.reader.history_panel import HistoryPanel
from notes_helper.ui.reader.linked_scroll import LinkedScroll
from notes_helper.ui.reader.more_menu import RESET_STUDY_TEXT, REVEAL_ALL_TEXT, MoreMenu
from notes_helper.ui.reader.note_drawings import NoteDrawings
from notes_helper.ui.reader.note_export import NoteExport
from notes_helper.ui.reader.note_list import NoteList
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.notebook_title import (
    TITLE_MIN_WIDTH,
    NotebookTitle,
    ReadingPill,
    TitleField,
)
from notes_helper.ui.reader.outline_control import OutlineControl
from notes_helper.ui.reader.page_tools import PageTools
from notes_helper.ui.reader.pdf_pane import (
    PdfPane,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.pdf_side import MODE_BUTTONS, PdfSide
from notes_helper.ui.reader.reader_cards import ReaderCards
from notes_helper.ui.reader.reader_guide import ReaderGuide
from notes_helper.ui.reader.reader_links import BACK_TO_LINK_TEXT, ReaderLinks
from notes_helper.ui.reader.reading_marks import ReadingMarks
from notes_helper.ui.reader.row_look import COMPACT_LEADING, LEADING, TagMode
from notes_helper.ui.reader.selection_count import SelectionCount
from notes_helper.ui.reader.sidebar import SIDEBAR_WIDTH, ChapterSidebar
from notes_helper.ui.reader.sidebar_outline import SidebarOutline
from notes_helper.ui.reader.state import ReaderState
from notes_helper.ui.reader.study_mode import STUDY_TIP, StudyMode
from notes_helper.ui.reader.text_tools import TextTools
from notes_helper.ui.reader.version_view import VersionView
from notes_helper.ui.reader.view_sync import (
    nearest_page,
)
from notes_helper.ui.search_field import CountLabel, SearchBar
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import (
    AppSettings,
    LineSpacing,
    OpenAt,
    ReaderWidth,
)
from notes_helper.ui.shortcuts import (
    bind,
    insert_name,
    set_tip,
    tip_keys,
    type_name,
)
from notes_helper.ui.themed import search_field_icons, set_icon, theme_signal

NEW_NOTE_TEXT: Final = "New note"
IMPORT_TEXT: Final = "Import file…"
BACK_TO_REVIEW_TEXT: Final = "Back to review"
BACK_TO_BOX_TEXT: Final = "Back to the Card box"
MORE_TIP: Final = "More: collapse, expand, version history"
# The search box's hint leaves the keys out where it is narrow, so they are here too.
SEARCH_HINT: Final = "Find block or keyword (Enter / Shift+Enter)"
SHORT_SEARCH_HINT: Final = "Find block or keyword"
SEARCH_TIP: Final = (
    f"Find in this note\n{tip_keys('next_match')}: next match, "
    f"{tip_keys('previous_match')}: previous match"
)
HOIST_TIP: Final = "Focus mode: show only the selected row and what is under it"
# Study mode (task 6.17)
STUDY_TEXT: Final = "Study"
PAGE_BAR_MARGIN: Final = 18  # the edit bar lines up with the page's left edge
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


def native_keys(text: str) -> str:
    return QKeySequence(text).toString(QKeySequence.SequenceFormat.NativeText)


def _round_button(name: str, tip: str) -> QToolButton:
    button = QToolButton()
    button.setProperty("role", "iconRound")
    set_icon(button, name, "text")
    button.setIconSize(QSize(22, 22))
    button.setFixedSize(48, 48)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    return button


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
        self.library_dir = library_dir
        self._state = ReaderState(settings)
        self._prefs = prefs if prefs is not None else AppSettings(settings, self)
        self._notebook_id: int | None = None
        self._notebook_font: str | None = None  # the open notebook's own (task 9.8)
        self.notebook_name = ""
        self.notes: list[Note] = []
        self._note: Note | None = None
        self._shown_id: int | None = None  # the note on the page, kept while it is read again
        self.forest: list[TreeNode] = []
        self.pending_scroll = False
        self.from_start = False  # the next scroll restore goes to the first chapter
        self.open_at_top = False  # the next scroll restore goes to the top (6.8)
        self.new_note_id: int | None = None  # the open note, if it was never saved
        self.viewing: int | None = None  # the version on show read-only (task 6.1)
        self.url_opener: Callable[[QUrl], object] = QDesktopServices.openUrl

        # The parts, each with a job of its own
        self.finder = FindInNote(self)
        self.links = ReaderLinks(self)
        self.editing = EditMode(self)
        self.tools = EditTools(self)
        self.text_tools = TextTools(self)
        self.marks = ReadingMarks(self)
        self.cards = ReaderCards(self)
        self.focus_mode = FocusMode(self)
        self.outliner = OutlineControl(self)
        self.study = StudyMode(self)
        self.versions = VersionView(self)
        self.pdf = PdfSide(self)
        self.page_tools = PageTools(self)
        self.drawings = NoteDrawings(self)
        self.note_list = NoteList(self)
        self.export = NoteExport(self)
        self.guide = ReaderGuide(self)
        self.more = MoreMenu(self)

        # Header
        self.title_label = NotebookTitle()
        self.title_label.rename_requested.connect(self.note_list.start_notebook_rename)
        self.name_edit = TitleField()
        self.name_edit.setObjectName("titleEdit")
        self.name_edit.setAccessibleName("Notebook name")
        self.name_edit.setMinimumWidth(TITLE_MIN_WIDTH)
        self.name_edit.committed.connect(self.note_list.rename_notebook)
        self.name_edit.finished.connect(self.note_list.end_notebook_rename)
        self.name_edit.hide()
        self.reading_pill = ReadingPill()
        self.search = SearchBar(SEARCH_HINT, SHORT_SEARCH_HINT)
        self.search.setObjectName("readerSearch")
        self.search.setAccessibleName("Find in this note")
        self.search.setToolTip(SEARCH_TIP)
        self.search.setClearButtonEnabled(True)
        search_field_icons(self.search, "Find in this note")
        self.search.textChanged.connect(self.finder.on_search_changed)
        self.search.next_requested.connect(self.finder.next_match)
        self.search.previous_requested.connect(self.finder.previous_match)
        self.match_count = self.search.match_count
        self.previous_button = self.search.previous_button
        self.previous_button.clicked.connect(self.finder.previous_match)
        self.next_button = self.search.next_button
        self.next_button.clicked.connect(self.finder.next_match)
        self.hoist_button = _round_button("hoist", HOIST_TIP)
        self.hoist_button.setObjectName("hoistButton")
        set_tip(self.hoist_button, "hoist", f"{HOIST_TIP} ({{keys}})")
        self.hoist_button.clicked.connect(self.focus_mode.hoist_selected)
        self.study_button = QPushButton(STUDY_TEXT)
        self.study_button.setObjectName("studyToggle")
        self.study_button.setCheckable(True)
        self.study_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.study_button.setToolTip(STUDY_TIP)
        self.study_button.clicked.connect(self.study.set_study_mode)
        self.reset_study_button = QPushButton(RESET_STUDY_TEXT)
        self.reset_study_button.setObjectName("resetStudy")
        self.reset_study_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reset_study_button.setToolTip("Cover every blank again and clear the answers")
        self.reset_study_button.clicked.connect(self.study.reset_study)
        self.reveal_all_button = QPushButton(REVEAL_ALL_TEXT)
        self.reveal_all_button.setObjectName("revealAll")
        self.reveal_all_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reveal_all_button.setToolTip("Show every answer")
        self.reveal_all_button.clicked.connect(self.study.reveal_all_blanks)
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
            button.clicked.connect(lambda _=False, m=mode: self.pdf.set_pdf_mode(m))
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
        self.more_button.clicked.connect(self.more.open_header_menu)
        self.more_menu = HeaderMenu(self.more_button, self)
        self.more_menu.aboutToHide.connect(self._later(self.more.after_header_menu))
        self.reset_study_action = self.more.menu_action("eye_off", self.study.reset_study)
        self.reveal_all_action = self.more.menu_action("eye", self.study.reveal_all_blanks)
        self.hoist_action = self.more.menu_action("hoist", self.focus_mode.hoist_from_menu)
        self.full_action = self.more.menu_action(full_screen.NAME, self.full_screen_requested.emit)
        self.collapse_all_action = self.more.menu_action("collapse_all", self.collapse_all)
        self.expand_all_action = self.more.menu_action("expand_all", self.expand_all)
        self.drill_note_action = self.more.menu_action("cards", self.cards.drill_note)
        self.drill_notebook_action = self.more.menu_action("cards", self.cards.drill_notebook)
        self.open_original_action = self.more.menu_action("open_external", self.pdf.open_original)
        self.history_action = self.more.menu_action("history", self.versions.toggle_history)
        self.history_action.setCheckable(True)
        self.edit_button = EditButton()
        self.edit_button.setAccessibleName(EDIT_TEXT)
        set_tip(self.edit_button, "edit", f"{EDIT_TEXT} ({{keys}})")
        self.edit_button.clicked.connect(self.editing.on_edit_button)
        # Getting started only: back to where Help opened it from (the window sets the tip).
        self.close_guide_button = _round_button("close", "Close Getting started")
        self.close_guide_button.setObjectName("closeGuideButton")
        self.close_guide_button.clicked.connect(self.guide_close_requested)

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
        self.new_note_action = self.add_menu.addAction(NEW_NOTE_TEXT, self.note_list.new_note)
        self.import_action = self.add_menu.addAction(IMPORT_TEXT, self.note_list.on_add)
        self.add_menu.aboutToHide.connect(self._later(self.more.after_add_menu))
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
        self.full_screen = False  # only the header and the note show (task 9.26)
        self.sidebar.note_requested.connect(self.note_list.on_sidebar_note)
        self.sidebar.note_moved.connect(self.note_list.move_note)
        self.sidebar.rename_requested.connect(self.note_list.rename_from_sidebar)
        self.sidebar.delete_requested.connect(self.note_list.delete_note)
        self.sidebar.export_requested.connect(self.export.export_note)
        self.sidebar.note_renamed.connect(self.note_list.on_sidebar_rename)
        self.sidebar.rename_done.connect(self.note_list.on_rename_done)
        self.sidebar.outline_requested.connect(self.outliner.toggle_outline_for)
        self.outline = SidebarOutline()
        self.outline.jump_requested.connect(self.outliner.go_to_section)
        self.outline.focus_requested.connect(self.outliner.focus_on_section)
        self.outline.escape_pressed.connect(self.focus_note)
        self.sidebar.set_outline(self.outline)
        self.sidebar.set_outline_open(self._state.outline_open())
        self.note_view = NoteView()
        self.apply_view_settings()
        self.note_view.scroll_saver = self._save_scroll
        self.note_view.collapsed_changed.connect(self._on_collapsed_changed)
        self.note_view.page_requested.connect(self.pdf.open_page)
        self.note_view.hoist_changed.connect(self.focus_mode.on_hoist_changed)
        self.note_view.hoist_requested.connect(self.focus_mode.hoist)
        self.note_view.pill_requested.connect(self.tools.set_pill)
        self.note_view.callout_requested.connect(self.tools.set_callout)
        self.note_view.callout_state = self.tools.callout_state
        self.note_view.hide_requested.connect(self.text_tools.toggle_hidden)
        self.note_view.graph_requested.connect(self._later(self.drawings.edit_graph))
        self.note_view.new_graph_requested.connect(self._later(self.drawings.new_graph))
        self.note_view.graph_save_requested.connect(self._later(self.drawings.save_graph_copy))
        self.note_view.chart_requested.connect(self._later(self.drawings.edit_chart))
        self.note_view.new_chart_requested.connect(self._later(self.drawings.new_chart))
        self.note_view.table_chart_requested.connect(self._later(self.drawings.chart_from_table))
        self.note_view.diagram_requested.connect(self._later(self.drawings.edit_diagram))
        self.note_view.new_diagram_requested.connect(self._later(self.drawings.new_diagram))
        self.note_view.can_link_pages = self.page_tools.can_link_pages
        self.note_view.link_requested.connect(self._later(self.page_tools.link_page))
        self.note_view.unlink_requested.connect(self._later(self.page_tools.unlink_page))
        self.note_view.note_link_followed.connect(self._later(self.links.follow_link))
        self.note_view.link_choices = self.links.link_choices
        self.note_view.move_under_requested.connect(self._later(self.tools.move_under))
        self.note_view.can_make_cards = lambda: self._note is not None and self.viewing is None
        self.note_view.card_requested.connect(self._later(self.cards.toggle_card))
        self.note_view.drill_requested.connect(self._later(self.cards.drill_branch))
        self.selection_count = SelectionCount(self.note_view)
        self.marker = ReadingMarker(
            self.note_view, lambda: self.text_tools.highlight_colour, self.marks.can_highlight_text
        )
        self.marker.chosen.connect(self.marks.highlight_reading)
        self.marker.copy_asked.connect(self.tools.copy_rows)
        self.note_view.study_changed.connect(self.study.show_study)
        self.note_view.tree_shown.connect(self.outliner.show_outline)
        self.note_view.verticalScrollBar().valueChanged.connect(self.outliner.in_view_timer.start)
        self.hoist_bar = HoistBar()
        self.hoist_bar.crumb_chosen.connect(self.focus_mode.hoist)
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
        self.link_button.clicked.connect(self.links.back_from_link)
        self.link_notice.dismissed.connect(self.links.dismiss_link_notice)
        for notice in (self.link_notice, self.review_notice, self.box_notice, self.card_notice):
            notice_row = QHBoxLayout()
            notice_row.setContentsMargins(PAGE_BAR_MARGIN, 0, 18, 0)
            notice_row.addWidget(notice)
            inner.addLayout(notice_row)
        # Task 7.9: Getting started says it is a practice notebook, above its notes.
        self.practice_banner = PracticeBanner()
        self.practice_banner.hide()
        self.practice_banner.copy_requested.connect(self.guide.copy_guide)
        self.practice_banner.open_requested.connect(self.guide.open_guide_copy)
        self.practice_banner.link_requested.connect(self.guide.open_guide_link)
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
        self.editing_guide.closed.connect(lambda: self.guide.set_editing_guide_open(False))
        self.editing_guide.chapter_requested.connect(self.guide_chapter_requested)
        self.editing_guide.hide()
        self.history_panel = HistoryPanel()
        self.history_panel.closed.connect(lambda: self.versions.set_history_open(False))
        self.history_panel.version_chosen.connect(self.versions.view_version)
        self.history_panel.current_chosen.connect(self.versions.view_current)
        self.history_panel.rename_requested.connect(self.versions.rename_version)
        self.history_panel.restore_requested.connect(self.versions.restore_version)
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
        self.pdf_pane = PdfPane(self.pdf.pdf_pages)
        self.pdf_pane.area.set_drag_pan(self._prefs.get(store.PDF_DRAG_PAN))
        self.pdf_pane.place_changed.connect(self.pdf.on_pdf_place_changed)
        self.pdf_pane.go_to_selected_requested.connect(self.pdf.go_to_selected)
        self.pdf_pane.note_previous_requested.connect(self.note_list.previous_note)
        self.pdf_pane.note_next_requested.connect(self.note_list.next_note)
        self.note_view.note_nav.previous_requested.connect(self.note_list.previous_note)
        self.note_view.note_nav.next_requested.connect(self.note_list.next_note)
        self.pdf_pane.open_viewer_requested.connect(self.pdf.open_in_viewer)
        self.pdf_pane.preset_requested.connect(self.pdf.set_split_share)
        self.pdf_pane.crop_chosen.connect(self.page_tools.insert_crop)
        self.pdf_pane.crop_destination = self.page_tools.crop_destination
        self.pdf_pane.set_scroll_mode(self._state.pdf_scroll_mode())
        self.pdf_pane.scroll_mode_changed.connect(self._state.set_pdf_scroll_mode)
        self.linked_scroll = LinkedScroll(
            self.note_view,
            self.pdf_pane,
            active=self.pdf.scroll_linked,
            paused=self.pdf.link_paused,
            row_for_page=self.pdf.row_for_page,
            page_for_row=self.pdf.page_for_row,
            page_with_rows=lambda page: nearest_page(self.pdf.pages_with_rows(), page),
            parent=self,
        )
        self.pdf_pane.set_linked(self._prefs.get(store.LINK_SCROLL))
        self.pdf_pane.link_toggled.connect(self.pdf.set_scroll_linked)
        self.pdf_pane.hide()
        self.pdf.pdf_pages.failed.connect(self.pdf.on_pdf_failed)
        self.pdf.pdf_pages.opened.connect(self.pdf.on_pdf_opened)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("readerSplit")
        self.splitter.setChildrenCollapsible(False)  # the mode buttons hide a side instead
        self.splitter.setHandleWidth(PANE_GAP - 2 * DIVIDER_SIDE_MARGIN)
        self.splitter.addWidget(panel)
        self.splitter.addWidget(self.pdf_pane)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.splitterMoved.connect(self.pdf.on_divider_moved)
        self.note_view.current_changed.connect(self.pdf.show_go_button)
        self.note_view.selection_changed.connect(self.pdf.show_go_button)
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
                ("save", self.editing.save_key),
                ("undo", self.editing.undo),
                ("redo", self.editing.redo),
                ("copy_rows", self.tools.copy_rows),
                ("cut_rows", self.tools.cut_rows),
                ("paste_rows", self.tools.paste_rows),
                ("row_menu", self.note_view.menus.open_row_menu),
                ("move_under", self.tools.move_under_key),
                ("more_tools", self.tools.open_more_tools),
                ("insert_table", self.tools.insert_table),
                ("equation", self.tools.insert_equation),
                ("move_up", self.tools.move_up),
                ("move_down", self.tools.move_down),
                ("edit", self.editing.edit_key),
                ("flashcard", self.cards.card_key),
                ("pdf_mode", self.pdf.cycle_pdf_mode),
                ("pdf_crop", self.page_tools.toggle_crop),
                ("pdf_link", self.pdf.toggle_scroll_link),
                *(
                    (name, lambda f=fmt: self.text_tools.toggle_format(f))
                    for name, fmt in FORMAT_KEYS.items()
                ),
            )
        ]
        # Subscript and Superscript (task 7.20) on the note only: the PDF pane keeps its
        # own Ctrl/Cmd+= (zoom in) while it has the focus, and the two never both fire.
        self._shortcuts += [
            bind(
                self.note_view,
                kind.value,
                partial(self.text_tools.toggle_script, kind),
                guard=self._key_guard(kind.value),
            )
            for kind in (Script.SUB, Script.SUPER)
        ]
        # Symbol (task 7.22): the symbol picker beside the cursor, on the note only.
        self._shortcuts.append(
            bind(
                self.note_view,
                "symbol",
                self.text_tools.open_symbol_picker,
                guard=self._key_guard("symbol"),
            )
        )
        # Links between notes (task 9.9): make one while typing, follow one from its row.
        self._shortcuts += [
            bind(self.note_view, "link", self.links.open_links, guard=self._key_guard("link")),
            bind(
                self.note_view,
                "follow_link",
                self.note_view.links.follow_from_row,
                guard=self._key_guard("follow_link"),
            ),
        ]
        self._shortcuts += [
            bind(self, "note_previous", self.note_list.previous_note, guard=self._note_key_guard),
            bind(self, "note_next", self.note_list.next_note, guard=self._note_key_guard),
        ]
        self._shortcuts.append(
            bind(
                self,
                "find",
                self.finder.focus_search,
                context=Qt.ShortcutContext.WindowShortcut,
                guard=lambda: self.isVisible() and not popup_open(self),
            )
        )
        self._shortcuts += [
            bind(
                self,
                "hoist",
                self.focus_mode.hoist_selected,
                guard=self.focus_mode.hoist_key_allowed,
            ),
            bind(
                self, "step_out", self.focus_mode.step_out, guard=self.focus_mode.hoist_key_allowed
            ),
            bind(self, "outline", self.outliner.outline_key),
            bind(self, "highlight", self.text_tools.highlight_key),
        ]
        # Quick insert (task 6.6): Ctrl/Cmd+Alt and a digit, like Insert's items.
        row_guard = self._key_guard("insert_table")
        for node_type in toolbar_choices.INSERT_KEYS:
            self._shortcuts.append(
                bind(
                    self,
                    insert_name(node_type),
                    partial(self.tools.insert_node, node_type),
                    guard=row_guard,
                )
            )
        # Quick type switch (task 8.3): Ctrl/Cmd+Shift and a digit, like the type chooser.
        for node_type in toolbar_choices.TYPE_KEYS:
            self._shortcuts.append(
                bind(
                    self,
                    type_name(node_type),
                    partial(self.tools.change_type, node_type),
                    guard=row_guard,
                )
            )
        self.set_enabled(False)
        self.pdf.apply_pdf_mode()
        self._look_changed = False  # a LOOK_KEYS setting changed since the note opened
        self.guide.show_editing_guide()
        self._prefs.changed.connect(self._on_setting)
        self.note_view.edit_wanted_here.connect(self.editing.say_how_to_edit)
        theme_signal().changed.connect(self.note_view.restyle)

    def _build_empty_state(self) -> QWidget:
        """A notebook with no notes (task 5.3): a drop zone that imports a PDF into it, and
        beside it New note, to write one from scratch."""
        state = QWidget()
        state.setObjectName("readerEmptyState")
        self.drop_zone = PdfDropZone()
        self.drop_zone.pdf_dropped.connect(self.note_list.import_pdf)
        self.drop_zone.choose_clicked.connect(self.note_list.choose_pdf)
        self.empty_import_button = self.drop_zone.choose_button
        self.empty_new_button = QPushButton(NEW_NOTE_TEXT)
        self.empty_new_button.setProperty("role", "primary")
        self.empty_new_button.setToolTip("Write a note from scratch, with no file")
        self.empty_new_button.clicked.connect(self.note_list.new_note)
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

    def _build_edit_bar(self) -> EditToolbar:
        """The edit toolbar (task 4.2): shown in edit mode, acting on the selection."""
        bar = EditToolbar("Undo", "Redo", "Move under…")
        # The keys in these follow the keys the student records in Settings.
        set_tip(bar.undo_button, "undo", UNDO_TIP)
        set_tip(bar.redo_button, "redo", "Redo ({keys})")
        set_tip(bar.move_under_button, "move_under", "Move under… ({keys})")
        bar.format_chosen.connect(self.text_tools.toggle_format)
        bar.script_chosen.connect(self.text_tools.toggle_script)
        # After the Format menu has closed and given the focus back to the row.
        bar.symbol_clicked.connect(lambda: QTimer.singleShot(0, self.text_tools.open_symbol_picker))
        bar.link_clicked.connect(lambda: QTimer.singleShot(0, self.links.open_links))
        bar.equation_clicked.connect(lambda: QTimer.singleShot(0, self.tools.insert_equation))
        bar.highlight_chosen.connect(self.text_tools.highlight)
        bar.highlight_toggled.connect(self.text_tools.toggle_highlight)
        bar.hidden_toggled.connect(self.text_tools.toggle_hidden)
        bar.hidden_state = self.text_tools.hidden_state
        self.toolbar = bar
        animate_icons(*bar.findChildren(QToolButton))
        self.undo_button = bar.undo_button
        self.redo_button = bar.redo_button
        self.edit_status = bar.status
        bar.undo_clicked.connect(self.editing.undo)
        bar.redo_clicked.connect(self.editing.redo)
        bar.focus_return.connect(self.tools.return_focus_to_note)
        bar.type_chosen.connect(self.tools.change_type)
        bar.pill_toggled.connect(self.tools.toggle_pill)
        bar.callout_chosen.connect(lambda p: self.tools.set_callout(self.tools.selected_ids(), p))
        bar.callout_state = lambda: self.tools.callout_state(self.tools.selected_ids())
        bar.size_chosen.connect(
            lambda v: self.tools.on_selection(lambda e, ids: e.set_size(ids, v))
        )
        bar.colour_chosen.connect(
            lambda v: self.tools.on_selection(lambda e, ids: e.set_colour(ids, v))
        )
        bar.indent_clicked.connect(lambda: self.tools.on_selection(lambda e, ids: e.indent(ids)))
        bar.outdent_clicked.connect(lambda: self.tools.on_selection(lambda e, ids: e.outdent(ids)))
        bar.move_under_clicked.connect(lambda: self.tools.move_under())
        bar.remove_line_clicked.connect(self.tools.remove_lines)
        bar.drop_block_clicked.connect(self.tools.drop_blocks)
        bar.insert_chosen.connect(self.tools.insert_node)
        # After the menu has closed and given the focus back to the row.
        bar.graph_clicked.connect(lambda: QTimer.singleShot(0, self.drawings.new_graph))
        bar.chart_clicked.connect(lambda: QTimer.singleShot(0, self.drawings.new_chart))
        bar.diagram_clicked.connect(lambda: QTimer.singleShot(0, self.drawings.new_diagram))
        self.note_view.current_changed.connect(self.tools.show_selection)
        self.note_view.selection_changed.connect(self.tools.show_selection)
        bar.hide()
        return bar

    # Settings (task 5.2)

    @property
    def prefs(self) -> AppSettings:
        return self._prefs

    def note_fonts(self) -> NoteFonts:
        prefs, own = self._prefs, self._notebook_font
        return resolve_fonts(prefs.get(store.NOTE_FONT), prefs.get(store.LANGUAGE_FONTS), own)

    def apply_view_settings(self, *, opening: bool = False) -> None:
        """``opening``: a note is about to be shown, and takes the fonts with it."""
        prefs, view = self._prefs, self.note_view
        view.set_select_blocks(prefs.get(store.SELECT_BLOCKS))
        view.set_text_size(prefs.get(store.TEXT_SIZE))
        if not opening:
            view.set_fonts(self.note_fonts())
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
            self.guide.show_editing_guide()
            return
        if key.startswith(store.SHORTCUT_PREFIX):
            shortcuts.set_custom(self._prefs.custom_shortcuts())  # before the keys are shown
            self.editing_guide.refresh()
        self.apply_view_settings()
        if key == store.PDF_DRAG_PAN.key:
            self.pdf_pane.area.set_drag_pan(self._prefs.get(store.PDF_DRAG_PAN))
        if key == store.LINK_SCROLL.key:
            self.pdf.show_scroll_link()
        if key == store.SHOW_BREADCRUMB.key:
            self.focus_mode.show_hoist()
        if key == store.HOIST_SEARCH.key:
            self.finder.refresh_search()
        if key == store.OUTLINE_DEPTH.key:
            self.outliner.show_outline()
        if key in (store.BLANK_LENGTH.key, store.STUDY_TYPOS.key):
            self.study.apply_study_settings()
        if key == store.DRAG_HANDLES.key and self.editor is not None:
            self.note_view.set_editing(True, handles=self._prefs.get(store.DRAG_HANDLES))

    def show_import_notice(self, left_out: int, read: int, pages: int) -> None:
        """Say above the open note, just imported, how many items the import left out (0
        after a review, which showed them) and that the text of ``read`` of its ``pages``
        was read from pictures. It goes when dismissed, or when another note opens."""
        if self._note is not None:
            self.left_out_banner.show_import(
                left_out, read, pages, crop=self.pdf.pdf_path() is not None
            )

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
        self.fit_sidebar()

    @Slot(bool)
    def _on_sidebar_by_hand(self, _open: bool) -> None:
        self._sidebar_by_hand, self._sidebar_made_room = True, False

    def fit_sidebar(self) -> None:
        """Close the sidebar when what is open beside it does not fit, and open it again
        when there is room (task 9.3). Not once the student has opened or closed it, until
        a notebook is next opened; and never remembered as their choice."""
        layout = self.layout()
        if self.full_screen or self._sidebar_by_hand or layout is None or not self.isVisible():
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
        return self._note is not None and self.new_note_id == self._note.id

    def leaving_deletes(self) -> bool:
        """The open note is new and untouched: leaving edit mode deletes it (task 4.6)."""
        return self.is_new_note() and self.editor is not None and not self.editor.session.changed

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
        self.notes = self._repo.list_notes(notebook_id)
        self.notebook_name = notebook.name
        self._notebook_font = notebook.font
        self.set_title(notebook.name)
        self.sidebar.set_notes([self.note_list.sidebar_note(n) for n in self.notes])
        if note_id is None and self._prefs.get(store.OPEN_AT) is OpenAt.LAST_PLACE:
            note_id = self._state.last_note(notebook_id)  # where the notebook was left
        target = next((n for n in self.notes if n.id == note_id), None)
        if target is None and self.notes:
            target = self.notes[0]
        self.pdf.close_pages()
        self._note = None
        if target is None:
            self._show_empty()
        else:
            self.open(target)
        return True

    def close_notebook(self) -> None:
        """Let go of the open notebook, which is about to be deleted (the Getting started
        sandbox, task 5.3): leave edit mode and forget its notes, keeping nothing of them."""
        self.marker.stop_keeping()
        self.editing.end_edit_mode()
        self.pdf.close_pages()
        self.pdf.pdf_pages.close()
        self._note = None
        self._shown_id = None
        self.left_out_banner.hide()
        self.card_notice.hide()
        self.new_note_id = None
        self.viewing = None
        self._notebook_id = None
        self.notes = []

    def _show_empty(self) -> None:
        self.marker.stop_keeping()
        self.forest = []
        self._shown_id = None
        self.left_out_banner.hide()
        self.card_notice.hide()
        self.viewing = None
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
        self.note_list.show_note_nav()
        self.pdf.pdf_pages.close()
        self.pdf.apply_pdf_mode()
        self.set_enabled(False)

    def set_enabled(self, has_note: bool) -> None:
        """What needs a note; and, for all but the reading time, the note on show (not
        in PDF only)."""
        shown = has_note and self.pdf.effective_pdf_mode() is not PdfMode.PDF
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
        self.full_button.setEnabled(has_note or self.full_screen)
        self.edit_button.setEnabled(shown and self.viewing is None)  # a version is read-only
        self.study.show_study()
        self.finder.show_count()
        self.outliner.show_outline_state()

    def set_title(self, title: str) -> None:
        self.title_label.set_title(title)

    @Slot(int)
    def open_note(self, note_id: int) -> None:
        """Open one of the notebook's notes where it was left."""
        if self._note is not None and self._note.id == note_id:
            self.sidebar.set_current(note_id)
            return
        note = next((n for n in self.notes if n.id == note_id), None)
        if note is None or not self.leave_edit_mode():
            return
        self.save_view_state()
        self.pdf.close_pages()
        self.open(note)

    def open(self, note: Note) -> None:
        self.note_view.blanks.set_study(None)  # study mode is not kept (task 6.17)
        self._look_changed = False
        self.editing.reopen = False
        # Reading the same note again (after Save) keeps the current match where it was.
        again = self._shown_id == note.id
        follow = self.finder.current_match() if again else None
        if not again:
            self.left_out_banner.hide()  # it was about the note before
            self.card_notice.hide()
            self.save_banner.hide()
            self.marks.marks_made = self.marks.marks_undone = 0
            if not self.links.following:
                self.links.forget_link_trail()
        self.viewing = None
        self.note_view.text_select.allowed = True
        self._shown_id = note.id
        self._note = note
        self.guide.sync_guide_links()
        self._state.set_last_note(note.notebook_id, note.id)
        self.forest = self._repo.load_tree(note.id)
        self.new_note_id = note.id if is_new_note(note, self.forest) else None
        # Opened afresh, a note may start fully expanded and at its first chapter (the
        # settings); read again after Save it stays as it was.
        remember = again or self._prefs.get(store.REMEMBER_COLLAPSED)
        self.from_start = not again and self._prefs.get(store.OPEN_AT) is OpenAt.FIRST_CHAPTER
        self.apply_view_settings(opening=True)
        self.note_view.preset_hoist(self._state.hoist(note.id))
        self.links.read_links()
        self.note_view.links.preset_links(note.id, note.notebook_id, *self.links.links_shown())
        self.note_view.set_note(
            self.forest,
            self._state.collapsed(note.id) if remember else set(),
            text_size=self._prefs.get(store.TEXT_SIZE),
            show_pages=note.source_file is not None,
            pages_open=self.pdf.pdf_path() is not None,
            image_path=lambda stored: library_path(self.library_dir, stored),
            fonts=self.note_fonts(),
        )
        self._pages_stack.setCurrentWidget(self.note_view)
        self.focus_mode.show_hoist()
        self.reading_pill.set_stats(reading_stats(self.forest))
        self.pdf.open_pdf(note, again=again)
        self.set_enabled(True)
        self.sidebar.set_current(note.id)
        self.finder.find(follow, jump=False)
        self._restore_scroll()
        self.versions.show_versions()
        self.note_list.show_note_nav()
        draft = self._repo.load_draft(note.id)
        if draft is not None:  # an edit that never ended: carry on with it
            stored = {item.node.id for root in self.forest for item in root.walk()}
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
        if self.editor is not None:
            self.sidebar.commit_rename()
            self.editor.keep_draft()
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
        if self.editor is not None:
            return True
        if self.editing.reopen:
            return False
        if self._repo.get_note(note.id) is None or self._repo.load_draft(note.id) is not None:
            return False
        if [n.id for n in self._repo.list_notes(notebook_id)] != [n.id for n in self.notes]:
            return False  # one came back from the bin (task 10.2)
        if self._look_changed:
            # The rows took the new look in place while Settings was open (cleanup v2
            # item 2): only the saved place is found again, once the page is shown.
            self._look_changed = False
            self.pending_scroll = True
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

    # Edit mode, which ``EditMode`` runs

    @property
    def editor(self) -> NoteEditor | None:
        """The open note's edit session, while in edit mode."""
        return self.editing.editor

    def is_editing(self) -> bool:
        return self.editing.is_editing()

    def enter_edit_mode(self, *, draft: tuple[Tree, str] | None = None) -> bool:
        """Edit the open note. With ``draft`` (autosaved earlier), carry on with it and
        say so. False if no note is open, or it is already being edited."""
        return self.editing.enter_edit_mode(draft=draft)

    @Slot()
    def save_edits(self) -> bool:
        """Done, Ctrl/Cmd+S and Ctrl/Cmd+E: store the edited note and leave edit mode. False
        if not editing, or if it could not be stored (``save_banner`` says so): it is still
        being edited then."""
        return self.editing.save_edits()

    def leave_edit_mode(self) -> bool:
        """Leave edit mode for something else (another note, the side rail, closing): the
        edits are saved as Done saves them (task 8.29), and with nothing changed nothing is
        stored. A new note left untouched is deleted. False if the edits could not be
        stored: the note is still being edited then, so the caller stays on it."""
        return self.editing.leave_edit_mode()

    # Scroll position

    def _restore_scroll(self) -> None:
        self.pending_scroll = True
        if self.isVisible():
            self.apply_scroll()
        QTimer.singleShot(0, self.apply_scroll)  # again once the layout has settled

    @Slot()
    def apply_scroll(self) -> None:
        note = self._note
        if note is None or not self.pending_scroll or not self.isVisible():
            return
        if self.open_at_top:  # Previous / Next note: read it from the start
            self.open_at_top = self.from_start = self.pending_scroll = False
            self.note_view.scroll_to_top()
            self.pdf.keep_place_for_pane()
            self.linked_scroll.rebase()
            return
        saved = None if self.from_start else self._state.scroll(note.id)
        self.from_start = False
        if saved is None or not self.note_view.scroll_to(*saved):
            self._scroll_to_first_chapter()
        self.pending_scroll = False
        self.pdf.keep_place_for_pane()
        self.linked_scroll.rebase()

    def _scroll_to_first_chapter(self) -> None:
        first = chapters(self.forest)
        if not first or not self.note_view.scroll_to_chapter(first[0].node.id):
            self.note_view.scroll_to_top()

    def _save_scroll(self) -> None:
        if self._note is None or self.pending_scroll or self.viewing is not None:
            return
        position = self.note_view.scroll_position()
        if position is not None:
            self._state.set_scroll(self._note.id, *position)

    def save_view_state(self) -> None:
        """Keep the open note's scroll position now (also done while scrolling)."""
        if self._note is not None and not self.pending_scroll and self.viewing is None:
            self.note_view.flush_scroll()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous() and self._note is not None:
            self.pdf.pdf_pages.open(self.pdf.pdf_path())  # let go of while hidden
            self.pdf.apply_pdf_mode()
            self.links.refresh_links()  # another screen may have changed what they lead to
        self.fit_sidebar()
        if self.pending_scroll:
            QTimer.singleShot(0, self.apply_scroll)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit_sidebar()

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
        if self._note is not None and self.viewing is None:
            self._state.set_collapsed(self._note.id, self.note_view.collapsed)

    # Letting go of a note, and of the PDF

    def remove_note(self, note: Note) -> None:
        """Put the open ``note`` in the bin, or delete it (``deletes_for_good``). An edit is saved
        first, as on any way out of it; if it cannot be, the note stays. The next note opens, or
        the previous one if it was the last; with none left, the empty notebook shows."""
        if self._notebook_id is None:
            return
        ids = [n.id for n in self.notes]
        index = ids.index(note.id) if note.id in ids else 0
        rest = [i for i in ids if i != note.id]
        following = rest[min(index, len(rest) - 1)] if rest else None
        for_good = self.deletes_for_good(note)
        if for_good:
            self.editing.end_edit_mode()  # the draft goes with the note
        else:
            try:
                left = self.leave_edit_mode()
            except SAVE_ERRORS as error:  # nothing was typed, but the draft could not go
                show_not_saved(self, error).closed.connect(self.focus_note)
                return
            if not left:  # its banner says so
                self.focus_note()
                return
        self.save_view_state()  # a note that is restored opens where it was left
        self.pdf.close_pages()
        try:
            self.forget(note, for_good=for_good)
        except SAVE_ERRORS as error:
            self.show_notebook(self._notebook_id, note.id)
            show_not_saved(self, error).closed.connect(self.focus_note)
            return
        self.show_notebook(self._notebook_id, following)
        self.note_deleted.emit(note.id)

    def deletes_for_good(self, note: Note) -> bool:
        """Deleting ``note`` does not put it in the bin (task 10.2): a new one that is untouched,
        and those of Getting started, which is made again at each start."""
        if self._note is not None and self._note.id == note.id and self.leaving_deletes():
            return True
        return note.notebook_id == guide_id(self._repo, self._prefs)

    def forget(self, note: Note, *, for_good: bool) -> None:
        """Take ``note`` out of the library, to the bin or ``for_good``, and out of what the
        reader holds. Its reading place is kept as long as it is in the bin."""
        if self._note is not None and self._note.id == note.id:
            self.pdf.pdf_pages.close()  # the worker lets go of the file, so it can be deleted
            self._note = None
            self._shown_id = None
        if self.new_note_id == note.id:
            self.new_note_id = None
        if for_good:
            delete_note(self._repo, note.id, self.library_dir)
            self._state.forget_note(note.id)
        else:
            self._repo.bin_note(note.id)
        self.editing.kept.drop(note.id)
        self.notes = [n for n in self.notes if n.id != note.id]

    def shutdown(self) -> None:
        """Save the note being edited, keep the view state and let go of the PDF before the
        window closes. If it cannot be saved the draft is all that is kept (the window has
        asked by then)."""
        if not self.leave_edit_mode():
            self.editing.end_edit_mode()
        self.save_view_state()
        self.pdf.close_pages()
        self.pdf_pane.shutdown()
        self.pdf.pdf_pages.shutdown()

    def hideEvent(self, event: QHideEvent) -> None:
        """Leaving the reader lets go of the PDF, so the note or its notebook can be
        deleted from elsewhere; it opens again when the reader shows."""
        super().hideEvent(event)
        if not event.spontaneous():
            self.pdf.close_pages()  # now, not when Python frees it: the worker may be drawing then
            self.pdf_pane.shutdown()
            self.pdf.pdf_pages.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.pdf.close_pages()
        self.pdf_pane.shutdown()  # the worker threads must end before the reader goes
        self.pdf.pdf_pages.shutdown()
        super().closeEvent(event)

    # F2 and Escape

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
            if not (self.editor is not None and in_page):
                self.note_list.rename_from_sidebar(self._note.id)
                event.accept()
                return
        super().keyPressEvent(event)

    # The keyboard to the note

    @Slot()
    def focus_note(self) -> None:
        """The keyboard to the note: the row last used, else the first row in view, else
        the page. In PDF only, to the pane."""
        view = self.note_view
        if not self.pdf.note_shown():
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
        elif self.pdf.note_shown():
            row = self.note_view.current_row
            node_id = row.node_id if row is not None else None
            if not self.note_view.node_in_view(node_id):
                node_id = None
            self.note_view.focus_in_view(node_id)
        else:
            self.focus_note()

    # Full screen (task 9.26, ``ui.full_screen``)

    def can_fill_screen(self) -> bool:
        return self._note is not None

    def set_full_screen(self, on: bool) -> None:
        """Only the header and the note, or its PDF. The sidebar is hidden as it is: being
        open or closed, and the student's own choice of that, stay the same."""
        self.full_screen = on
        self.sidebar.setVisible(not on)
        full_screen.show_state(self.full_button, on)
        if not on:
            self.fit_sidebar()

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
            return self.focus_mode.step_out()
        return True

    # Asked for by a menu

    def _later(self, act: Callable[..., object]) -> Callable[..., None]:
        """``act`` once the menu that asked for it has closed and given the focus back."""
        return lambda *asked: QTimer.singleShot(0, self, lambda: act(*asked))

    # Keys

    def _note_key_guard(self) -> bool:
        """Previous / Next note: not under a pop-up, nor from the PDF pane in Split (its
        keys are its own) but from anywhere in PDF only."""
        if popup_open(self):
            return False
        return not self.pdf_pane.has_focus_inside() or self.pdf.effective_pdf_mode() is PdfMode.PDF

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
        if self.pdf.effective_pdf_mode() is PdfMode.SPLIT and not popup_open(self):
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
