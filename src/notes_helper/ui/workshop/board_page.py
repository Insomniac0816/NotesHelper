"""An open board in the Workshop (task 8.11): the board, the tools beside the tool switch, and
the panels beside the board (Add from notes, Version history).

There is no edit mode. A board is changed as it is, and stored with a version by Ctrl/Cmd+S
and by leaving it (``leave``), whichever way: undo, also past a save, and the version history
are the ways back. While it is being changed a draft is written, for a crash only. A save that
fails keeps the board open, with the draft, and says so. A new board left with nothing done to
it is deleted, as a new note is.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.bin import to_bin_text
from notes_helper.core.board import DEFAULT_TITLE, Board, BoardHistory, export_forest
from notes_helper.core.hoist import find
from notes_helper.db.export import ExportResult, write_markdown
from notes_helper.db.files import copy_picture, delete_note
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.importer.pipeline import library_path
from notes_helper.ui import shortcuts
from notes_helper.ui.chart.drawing import drawing_png
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.help.tips import NoticeBar
from notes_helper.ui.library.notebooks_screen import PressButton
from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.overlay import ConfirmPopup, popup_open, show_not_saved, show_popup
from notes_helper.ui.reader.export_popup import ExportPopup, exported_message
from notes_helper.ui.reader.history_panel import HistoryPanel
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.reader.pdf_export import paper_tokens
from notes_helper.ui.reader.state import ReaderState
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.themed import set_icon
from notes_helper.ui.workshop.canvas import BoardCanvas, bind_undo
from notes_helper.ui.workshop.preview import PreviewPopup
from notes_helper.ui.workshop.rows_panel import RowsPanel

DRAFT_MS: Final = 800  # after the last change, a draft is written
KEPT_BOARDS: Final = 10  # boards that keep their undo steps after they are left
TIDY_TIP: Final = "Lay the board out as a mind map around the chosen card"
TIDY_FIRST: Final = "Choose the card for the middle first"
TIDY_LINES: Final = "Connect some cards first"
CONNECT_TIP: Final = "Draw a line from the chosen card to another (C)"
CONNECT_FIRST: Final = "Needs two cards"
NEW_CARD_TIP: Final = "New card, joined to the chosen one (N)"
RECOVERED_TEXT: Final = (
    "These changes were not saved last time, so they were brought back. Undo takes them out."
)
NOT_SAVED: Final = "This board could not be saved: {error}. "
NOT_RESTORED: Final = "This version could not be restored: {error}"
NOT_KEPT: Final = "The card could not be kept, because its picture could not be copied: {error}"
DRAFT_KEPT: Final = "Your changes are still here, and a copy is kept for the next start. "
NO_DRAFT: Final = "Your changes are only on this screen. "
TRY_AGAIN: Final = "Leave the board or press {keys} to try again."
EMPTY_TITLE: Final = "Nothing on this board yet"
EMPTY_TEXT: Final = (
    "Place rows from any note of {notebook}, or write cards of your own. You draw the lines."
)
EMPTY_HINT: Final = "Double-click the board to write a card right there."
EXPORT_TITLE: Final = "Export board"
EXPORT_ABOUT: Final = (
    "The cards are written as a list, each placed row with its note, then the lines between "
    "them. Pictures are copied to an images folder beside the file."
)
TIDY, WHOLE, RENAME, HISTORY, EXPORT, DELETE = (
    "tidy",
    "whole",
    "rename",
    "history",
    "export",
    "delete",
)
PREVIEW, OPEN_NOTE, WRITE, KEEP_OWN, CONNECT, REMOVE = (
    "preview",
    "open_note",
    "write",
    "keep_own",
    "connect",
    "remove",
)


def delete_message(title: str, days: int) -> str:
    """``days``: how long the bin keeps it, 0 for ever."""
    return f"{to_bin_text(title, days)} Rows placed on it stay in their notes."


class BoardPage(QWidget):
    title_changed = Signal()
    rename_requested = Signal()
    deleted = Signal()  # the open board
    row_open_requested = Signal(int, int)  # a note, and its row to show in focus mode
    panels_changed = Signal()  # Add from notes opened or closed, or a version is on show

    def __init__(
        self,
        repo: Repository,
        library_dir: Path,
        prefs: AppSettings,
        state: ReaderState,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo, self._library_dir = repo, library_dir
        self._prefs, self._state = prefs, state
        self._note_id: int | None = None
        self._notebook_id = 0
        self._new = False  # made just now, and nothing done to it yet
        self._kept: OrderedDict[int, BoardHistory] = OrderedDict()
        self._viewing: int | None = None  # the version on show
        self.save_problem = ""
        self.editing_note: Callable[[], int | None] = lambda: None  # the reader's open edit

        def image(stored: str) -> Path:
            return library_path(library_dir, stored)

        self._image_path = image
        self.canvas = BoardCanvas(repo.placed_rows, image)
        self.canvas.keep_picture = self._keep_picture
        self.canvas.changed.connect(self._on_changed)
        self.canvas.state_changed.connect(self._show_state)
        self.canvas.editor.textChanged.connect(self._draft_later)
        self.canvas.preview_requested.connect(self.preview)
        self.canvas.menu_requested.connect(self.open_card_menu)
        self.canvas.rows_dropped.connect(self._on_dropped)
        self.notice = NoticeBar("saveBanner", "Dismiss the message")
        self.rows_panel = RowsPanel(repo)
        self.rows_panel.closed.connect(self.close_rows)
        self.rows_panel.place_requested.connect(self._place)
        self.rows_panel.hide()
        self.history_panel = HistoryPanel(
            current_text="Current board",
            empty_text="No versions yet. Leaving the board after a change adds one.",
        )
        self.history_panel.closed.connect(self.close_history)
        self.history_panel.version_chosen.connect(self.view_version)
        self.history_panel.current_chosen.connect(self.view_current)
        self.history_panel.rename_requested.connect(self._rename_version)
        self.history_panel.restore_requested.connect(self.restore_version)
        self.history_panel.hide()
        self.empty = self._build_empty()
        beside = QHBoxLayout()
        beside.setSpacing(16)
        beside.addWidget(self.canvas, 1)
        beside.addWidget(self.rows_panel)
        beside.addWidget(self.history_panel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 24)
        layout.setSpacing(12)
        layout.addWidget(self.notice)
        layout.addLayout(beside, 1)
        self.bar = self._build_bar()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DRAFT_MS)
        self._timer.timeout.connect(self._write_draft)
        shortcuts.bind(self, "save", self.save_now, guard=lambda: not popup_open(self))
        bind_undo(self, self.canvas)

    def _build_empty(self) -> QWidget:
        """What an empty board shows in its middle, over the board."""
        box = QWidget(self.canvas)
        box.setObjectName("boardEmpty")
        self.empty_text = QLabel()
        self.empty_text.setProperty("role", "muted")
        self.empty_text.setWordWrap(True)
        title = QLabel(EMPTY_TITLE)
        title.setObjectName("workshopEmptyTitle")
        self.empty_add_button = NavButton(" Add from notes")
        self.empty_add_button.setProperty("role", "primary")
        set_icon(self.empty_add_button, "plus", "on_accent", 18)
        self.empty_add_button.clicked.connect(self.open_rows)
        self.empty_new_button = NavButton(" New card")
        set_icon(self.empty_new_button, "plus", "text", 18)
        self.empty_new_button.clicked.connect(lambda: self.canvas.new_card())
        hint = QLabel(EMPTY_HINT)
        hint.setProperty("role", "muted")
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        buttons.addWidget(self.empty_add_button)
        buttons.addWidget(self.empty_new_button)
        buttons.addStretch()
        column = QVBoxLayout(box)
        column.setSpacing(12)
        for label in (title, self.empty_text):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(label)
        column.addSpacing(6)
        column.addLayout(buttons)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(hint)
        for button in (self.empty_add_button, self.empty_new_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        return box

    def _build_bar(self) -> QWidget:
        bar = _Bar()
        self.new_button = self._tool("plus", "New card", NEW_CARD_TIP)
        self.connect_button = self._tool("connect", "Connect", CONNECT_TIP)
        self.connect_button.setCheckable(True)
        self.tidy_button = self._tool("concept_map", "Tidy as mind map", TIDY_TIP)
        self.undo_button = self._tool("undo", "", "Undo")
        self.redo_button = self._tool("redo", "", "Redo")
        self.more_button = self._tool("more", "", "More")
        shortcuts.set_tip(self.undo_button, "undo", "Undo ({keys})")
        shortcuts.set_tip(self.redo_button, "redo", "Redo ({keys})")
        self.new_button.clicked.connect(lambda: self.canvas.new_card())
        self.connect_button.clicked.connect(self._on_connect)
        self.tidy_button.clicked.connect(self._on_tidy)
        self.undo_button.clicked.connect(self._on_undo)
        self.redo_button.clicked.connect(self._on_redo)
        self.more_button.clicked.connect(self.open_menu)
        bar.take(
            [
                self.new_button,
                self.connect_button,
                self.tidy_button,
                self.undo_button,
                self.redo_button,
                self.more_button,
            ],
            can_go=self.tidy_button,
        )
        return bar

    def _tool(self, icon: str, text: str, tip: str) -> QToolButton:
        button = PressButton()
        button.setObjectName("boardTool")
        button.setProperty("label", text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setText(f" {text}" if text else "")
        button.setIconSize(QSize(20, 20))
        button.setFixedHeight(40)
        button.setToolTip(tip)
        button.setAccessibleName(text or tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        set_icon(button, icon, "text")
        return button

    # The open board

    @property
    def note_id(self) -> int | None:
        """The board shown, or None."""
        return self._note_id

    @property
    def title(self) -> str:
        return self.canvas.history.board.title

    def open(self, note_id: int, *, new: bool = False, card: int | None = None) -> bool:
        """Show a board, whole; ``card`` gets the focus on it. False if it is gone."""
        info = self._repo.get_board(note_id)
        if info is None:
            self.forget()
            return False
        stored = self._repo.load_board(note_id)
        same = note_id == self._note_id and self.canvas.history.board == stored
        self._note_id, self._notebook_id, self._new = note_id, info.notebook_id, new
        self.view_current()
        if same:  # as it was left: only the notes may have changed
            self.canvas.read_again()
        else:
            self.close_history()
            self.rows_panel.hide()
            self.notice.hide()
            self.canvas.open(self._history_for(note_id, stored))
            self._recover()
        notebook = self._repo.get_notebook(info.notebook_id)
        name = notebook.name if notebook is not None else "this notebook"
        self.empty_text.setText(EMPTY_TEXT.format(notebook=name))
        if self.rows_panel.isVisibleTo(self):
            self._fill_rows_panel()
        if card is not None and card in self.canvas.board:
            self.canvas.focus_card(card)
        self._show_state()
        return True

    def _history_for(self, note_id: int, stored: Board) -> BoardHistory:
        """The undo steps kept for the board, if it is still as it was left."""
        kept = self._kept.pop(note_id, None)
        return kept if kept is not None and kept.board == stored else BoardHistory(stored)

    def _recover(self) -> None:
        """Changes a crash or a failed save left in a draft."""
        assert self._note_id is not None
        draft = self._repo.load_board_draft(self._note_id)
        if draft is None:
            return
        if self.canvas.history.push("Recovered changes", draft.board):
            self.canvas.read_again()
            self.canvas.fit()
            self.notice.show_text(RECOVERED_TEXT)
        else:
            self._repo.delete_draft(self._note_id)

    def forget(self) -> None:
        """No board is open any more."""
        self._timer.stop()
        self._note_id, self._new = None, False
        self.canvas.open(BoardHistory(Board()))
        self.rows_panel.hide()
        self.history_panel.hide()
        self.notice.hide()

    def rename(self, title: str) -> None:
        """The board's name, as an edit like any other."""
        self.canvas.rename(title)

    # Saving

    @Slot()
    def _on_changed(self) -> None:
        self._draft_later()
        if self.rows_panel.isVisibleTo(self):
            self.rows_panel.set_on_board(self._placed_ids())
        self.title_changed.emit()

    @Slot()
    def _draft_later(self) -> None:
        if self._note_id is not None:
            self._timer.start()

    @Slot()
    def _write_draft(self) -> None:
        self._timer.stop()
        if self._note_id is None:
            return
        board = self.canvas.with_writing()
        try:
            if board == self.canvas.history.saved:
                self._repo.delete_draft(self._note_id)
            else:
                self._repo.save_board_draft(self._note_id, board)
        except SAVE_ERRORS:
            pass  # the save on leaving tries again, and says so if it fails

    @Slot()
    def save_now(self) -> None:
        """Ctrl/Cmd+S. The keyboard stays where it is."""
        if self.canvas.read_only:
            return
        writing = self.canvas.writing
        self.canvas.finish_writing(writing)
        self.save()

    def save(self) -> bool:
        """Store the board, with a version, if it changed. False if that failed: the board
        stays as it is, and ``save_problem`` says why."""
        note_id, history = self._note_id, self.canvas.history
        if note_id is None:
            return True
        self.canvas.finish_writing(False)
        self.canvas.finish_label()
        self._timer.stop()
        if not history.changed:
            self._repo.delete_draft(note_id)
            self._saved()
            return True
        self.canvas.follow(history.returning())
        try:
            ids = self._repo.save_board(note_id, history.board)
        except SAVE_ERRORS as error:
            self._not_saved(note_id, error)
            return False
        history.stored(ids)
        self.canvas.follow(ids)
        self._new = False
        self._saved()
        self._show_versions()
        return True

    def _saved(self) -> None:
        """What went wrong before is over."""
        if self.save_problem:
            self.save_problem = ""
            self.notice.hide()

    def _not_saved(self, note_id: int, error: Exception) -> None:
        self.save_problem = NOT_SAVED.format(error=error)
        try:
            self._repo.save_board_draft(note_id, self.canvas.history.board)
        except SAVE_ERRORS:
            self.save_problem += NO_DRAFT
        else:
            self.save_problem += DRAFT_KEPT
        keys = shortcuts.tip_keys("save")
        self.notice.show_text(self.save_problem + TRY_AGAIN.format(keys=keys))

    def leave(self) -> bool:
        """Leaving the board by any way: it is stored, or deleted if it is new and nothing
        was done to it. False if it could not be stored: it has to stay on screen."""
        note_id = self._note_id
        if note_id is None:
            return True
        self.canvas.finish_writing(False)
        self.canvas.stop_joining()
        if self._new and not self.canvas.history.changed:
            self.forget()
            delete_note(self._repo, note_id, self._library_dir)
            return True
        if not self.save():
            return False
        self._kept.pop(note_id, None)
        self._kept[note_id] = self.canvas.history
        while len(self._kept) > KEPT_BOARDS:
            self._kept.popitem(last=False)
        return True

    # The tools

    @Slot()
    def _show_state(self) -> None:
        canvas = self.canvas
        history, looking = canvas.history, canvas.read_only
        enough = len(canvas.board.cards) > 1
        self.new_button.setEnabled(not looking)
        self.connect_button.setEnabled(enough and not looking)
        self.connect_button.setToolTip(CONNECT_TIP if enough else CONNECT_FIRST)
        self.connect_button.setChecked(canvas.connecting)
        can_tidy = canvas.can_tidy()
        self.tidy_button.setEnabled(can_tidy)
        tip = TIDY_LINES if not canvas.board.lines else TIDY_FIRST
        self.tidy_button.setToolTip(TIDY_TIP if can_tidy else tip)
        self.undo_button.setEnabled(history.can_undo and not looking)
        self.redo_button.setEnabled(history.can_redo and not looking)
        undo, redo = history.undo_label, history.redo_label
        shortcuts.set_tip(self.undo_button, "undo", f"Undo {_said(undo)}({{keys}})")
        shortcuts.set_tip(self.redo_button, "redo", f"Redo {_said(redo)}({{keys}})")
        empty = not canvas.board.cards and not canvas.writing and not looking
        self.empty.setVisible(empty)
        self.empty_add_button.setVisible(not self.rows_panel.isVisibleTo(self))
        if empty:
            self._place_empty()
        # A tool that greys out while it has the focus hands it to the board.
        focus = QApplication.focusWidget()
        if focus is not None and self.bar.isAncestorOf(focus) and not focus.isEnabled():
            self.focus_board()

    def _place_empty(self) -> None:
        width = min(self.canvas.width() - 120, 560)
        height = max(self.empty.heightForWidth(width), self.empty.sizeHint().height())
        self.empty.setGeometry(
            (self.canvas.width() - width) // 2,
            max((self.canvas.height() - height) // 2, 8),
            width,
            height,
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self._place_empty)

    def focus_board(self) -> None:
        self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _on_connect(self) -> None:
        if self.canvas.connecting:
            self.canvas.stop_joining()
        else:
            self.canvas.start_joining()
        self.focus_board()

    @Slot()
    def _on_tidy(self) -> None:
        self.canvas.tidy()
        self.focus_board()

    @Slot()
    def _on_undo(self) -> None:
        self.canvas.undo()
        self.focus_board()

    @Slot()
    def _on_redo(self) -> None:
        self.canvas.redo()
        self.focus_board()

    @Slot()
    def open_menu(self) -> MoreMenu:
        actions = []
        if self.tidy_button.isHidden() and self.canvas.can_tidy():
            actions.append(MenuAction(TIDY, "concept_map", "Tidy as mind map"))
        actions.append(MenuAction(WHOLE, "locate", "Show the whole board"))
        if not self.canvas.read_only:
            actions.append(MenuAction(RENAME, "rename", "Rename board"))
        actions += [
            MenuAction(HISTORY, "history", "Version history"),
            MenuAction(EXPORT, "export", "Export as Markdown…"),
            MenuAction(DELETE, "delete", "Delete board", danger=True),
        ]
        menu = MoreMenu(actions, self)
        menu.closed.connect(lambda: self.more_button.setFocus(Qt.FocusReason.PopupFocusReason))
        menu.chosen.connect(self._on_menu)
        button = self.more_button
        corner = QPoint(button.width() - menu.sizeHint().width(), button.height() + 8)
        menu.popup_at(button.mapToGlobal(corner))
        return menu

    @Slot(str)
    def _on_menu(self, key: str) -> None:
        if key == TIDY:
            self._on_tidy()
        elif key == WHOLE:
            self.canvas.fit()
            self.focus_board()
        elif key == RENAME:
            self.rename_requested.emit()
        elif key == HISTORY:
            self.open_history()
        elif key == EXPORT and self._note_id is not None:
            if self.canvas.read_only or self.save():
                self.focus_board()
                self.export_board(self._note_id)
        elif key == DELETE and self._note_id is not None:
            self.focus_board()
            self.delete_board(self._note_id)

    # A card's menu

    @Slot(QPoint)
    def open_card_menu(self, point: QPoint) -> MoreMenu | None:
        canvas = self.canvas
        card_id = canvas.focused
        if card_id is None or (canvas.read_only and canvas.board[card_id].own):
            return None
        card, actions = canvas.board[card_id], []
        if len(canvas.chosen) > 1 and not canvas.read_only:
            many = f"Remove {len(canvas.chosen)} cards from board"
            actions.append(MenuAction(REMOVE, "delete", many, danger=True))
        else:
            if card.own and canvas.can_write(card_id):
                actions.append(MenuAction(WRITE, "edit", "Edit text"))
            elif not card.own and not canvas.deleted(card_id):
                actions.append(MenuAction(PREVIEW, "eye", "Preview"))
                actions.append(MenuAction(OPEN_NOTE, "hoist", "Open in focus mode"))
            elif not card.own and not canvas.read_only:
                actions.append(MenuAction(KEEP_OWN, "save", "Keep as my own card"))
            if not canvas.read_only:
                if len(canvas.board.cards) > 1:
                    actions.append(MenuAction(CONNECT, "connect", "Connect"))
                actions.append(MenuAction(REMOVE, "delete", "Remove from board", danger=True))
        if not actions:
            return None
        menu = MoreMenu(actions, self)
        menu.closed.connect(self.focus_board)
        menu.chosen.connect(self._on_card_menu)
        menu.popup_at(point)
        return menu

    @Slot(str)
    def _on_card_menu(self, key: str) -> None:
        card_id = self.canvas.focused
        if card_id is None:
            return
        if key == PREVIEW:
            self.preview(card_id)
        elif key == OPEN_NOTE:
            self._open_row(card_id)
        elif key == WRITE:
            self.canvas.write_card(card_id)
        elif key == KEEP_OWN:
            self.canvas.keep_own(card_id)
        elif key == CONNECT:
            self.canvas.start_joining()
        elif key == REMOVE:
            self.canvas.remove_chosen()

    def _keep_picture(self, stored: str) -> str | None:
        """Copy a picture into the open board's folder, where nothing else deletes it."""
        assert self._note_id is not None
        try:
            return copy_picture(self._library_dir, stored, self._note_id)
        except OSError as error:
            self.notice.show_text(NOT_KEPT.format(error=error))
            return None

    # A placed row, and its note

    @Slot(int)
    def preview(self, card_id: int) -> PreviewPopup | None:
        """The row's branch, read-only. Nothing for a row that was deleted."""
        canvas = self.canvas
        row = canvas.rows.get(canvas.board[card_id].source or 0)
        if row is None or row.deleted or popup_open(self):
            return None
        branch = find(self._repo.load_tree(row.note_id), row.node_id)
        if branch is None:
            return None
        popup = PreviewPopup(
            row, branch, text_size=self._prefs.get(store.TEXT_SIZE), image_path=self._image_path
        )
        show_popup(self, popup)
        popup.accepted.connect(lambda: self._open_row(card_id))  # last: it moves the focus
        return popup

    def _open_row(self, card_id: int) -> None:
        row = self.canvas.rows.get(self.canvas.board[card_id].source or 0)
        if row is not None and not row.deleted:
            self.row_open_requested.emit(row.note_id, row.node_id)

    # Add from notes

    def _placed_ids(self) -> set[int]:
        return {row.node_id for row in self.canvas.rows_on_board() if not row.deleted}

    def _fill_rows_panel(self) -> None:
        notes = self._repo.list_notes(self._notebook_id)
        first = notes[0].id if notes else None
        self.rows_panel.open(self._notebook_id, first, self._placed_ids(), self.editing_note())

    @Slot()
    def open_rows(self) -> None:
        if self.canvas.read_only:
            self.close_history()
        self.canvas.finish_writing(False)
        self.history_panel.hide()
        self._fill_rows_panel()
        self.rows_panel.show()
        self.rows_panel.focus_start()
        self._show_state()
        self.panels_changed.emit()

    @Slot()
    def close_rows(self) -> None:
        inside = self.rows_panel.isAncestorOf(QApplication.focusWidget() or self)
        if inside:
            self.focus_board()
        self.rows_panel.hide()
        self._show_state()
        self.panels_changed.emit()

    @Slot(object)
    def _place(self, node_ids: list[int]) -> None:
        if self.canvas.place_rows(node_ids):
            self.focus_board()

    @Slot(object, QPointF)
    def _on_dropped(self, node_ids: list[int], place: QPointF) -> None:
        if self.canvas.place_rows(node_ids, place):
            self.window().activateWindow()
            self.focus_board()

    # Version history

    @Slot()
    def open_history(self) -> None:
        if not self.save():  # a version of the board as it is now, to come back to
            self.focus_board()
            return
        self.rows_panel.hide()
        self.history_panel.show()
        self._show_versions()
        self.history_panel.list.setFocus(Qt.FocusReason.OtherFocusReason)
        self._show_state()
        self.panels_changed.emit()

    def _show_versions(self) -> None:
        if self.history_panel.isVisibleTo(self) and self._note_id is not None:
            versions = self._repo.list_versions(self._note_id)
            self.history_panel.set_versions(versions, self._viewing)

    @Slot()
    def close_history(self) -> None:
        inside = self.history_panel.isAncestorOf(QApplication.focusWidget() or self)
        self.view_current()
        if inside:
            self.focus_board()
        self.history_panel.hide()
        self._show_state()
        self.panels_changed.emit()

    @Slot(int)
    def view_version(self, version_id: int) -> bool:
        """Show a version of the board, to look at only."""
        if self._viewing is None and not self.save():
            self._show_versions()
            return False
        board = self._repo.version_board(version_id)
        if board is None:
            return False
        self._viewing = version_id
        self.canvas.show_version(board)
        self._show_versions()  # a save just now may have added one
        self.title_changed.emit()
        self.panels_changed.emit()
        return True

    @Slot()
    def view_current(self) -> None:
        if self._viewing is None:
            return
        self._viewing = None
        self.canvas.show_version(None)
        self.title_changed.emit()
        self.panels_changed.emit()

    @Slot(int, str)
    def _rename_version(self, version_id: int, name: str) -> None:
        self.history_panel.update_version(self._repo.rename_version(version_id, name))

    @Slot(int)
    def restore_version(self, version_id: int) -> None:
        """Copy a version back as the board, recorded as a new version. As in a note, undo
        starts again from there."""
        note_id = self._note_id
        if note_id is None:
            return
        try:
            self._repo.restore_version(version_id)
        except SAVE_ERRORS as error:
            self.notice.show_text(NOT_RESTORED.format(error=error))
            return
        self._viewing = None
        self._kept.pop(note_id, None)
        self.canvas.open(BoardHistory(self._repo.load_board(note_id)))
        self._show_versions()
        self.history_panel.list.setFocus(Qt.FocusReason.OtherFocusReason)
        self._show_state()
        self.title_changed.emit()
        self.panels_changed.emit()

    # Of any board of the list too

    def rename_board(self, note_id: int, title: str) -> None:
        """Rename a board that is not open."""
        clean = Board().renamed(title).title if title.strip() else ""
        if clean:
            self._kept.pop(note_id, None)
            if note_id == self._note_id:
                self.forget()
            self._repo.update_note(note_id, title=clean)

    def delete_board(self, note_id: int) -> ConfirmPopup | None:
        """Ask, then put the board in the bin (task 10.2). What changed on it is saved first; if
        it cannot be, the board stays."""
        info = self._repo.get_board(note_id)
        if info is None or popup_open(self):
            return None
        title = info.title if note_id != self._note_id else self.title
        untouched = note_id == self._note_id and self._new and not self.canvas.history.changed
        if untouched:  # as on leaving it: there is nothing to keep
            message = f"“{title}” will be deleted. It is empty."
        else:
            message = delete_message(title, self._prefs.get(store.BIN_KEEP))
        popup = ConfirmPopup("Delete board?", message, "Delete board")

        def delete() -> None:
            try:
                if untouched:
                    delete_note(self._repo, note_id, self._library_dir)
                else:
                    if note_id == self._note_id:
                        self.close_history()  # a version on show is not what is saved
                        if not self.save():
                            return  # its banner says so
                    self._repo.bin_note(note_id)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self._kept.pop(note_id, None)
            if note_id == self._note_id:
                self.forget()
            self.deleted.emit()

        show_popup(self, popup)
        popup.accepted.connect(delete)  # last: it moves the focus
        return popup

    def export_board(self, note_id: int) -> ExportPopup | None:
        """Ask for a name and a folder, then write the board as Markdown, as last saved."""
        info = self._repo.get_board(note_id)
        if info is None or popup_open(self):
            return None

        def export(target: Path) -> ExportResult:
            board = self._repo.load_board(note_id)
            forest = export_forest(board, self._repo.placed_rows(board.sources()))
            paper = GraphLook.of(
                paper_tokens(self._prefs.get(store.STYLE), self._prefs.get(store.ACCENT))
            )
            return write_markdown(
                forest, self._library_dir, target, lambda graph: drawing_png(graph, paper)
            )

        folder = self._prefs.export_folder(self._state.export_folder())
        popup = ExportPopup(
            info.title or DEFAULT_TITLE, folder, export, heading=EXPORT_TITLE, about=EXPORT_ABOUT
        )
        popup.exported.connect(self._on_exported)
        show_popup(self, popup)
        return popup

    def _on_exported(self, result: ExportResult) -> None:
        folder = result.markdown.parent
        self._state.set_export_folder(folder)
        popup = ConfirmPopup(
            "Board exported",
            exported_message(result),
            "Show in folder",
            danger=False,
            cancel_label="Close",
        )
        popup.accepted.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
        show_popup(self, popup)


def _said(label: str | None) -> str:
    return f"{label[0].lower()}{label[1:]} " if label else ""


class _Bar(QWidget):
    """The tools on one row: with their names if there is room, else as icons, and at last
    without the one the ⋯ menu then holds."""

    GAP: Final = 8

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("boardBar")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(self.GAP)
        self._buttons: list[QToolButton] = []
        self._can_go: QToolButton | None = None

    def take(self, buttons: list[QToolButton], *, can_go: QToolButton) -> None:
        self._buttons, self._can_go = buttons, can_go
        for button in buttons:
            self._row.addWidget(button)
        self._row.addStretch(1)
        self._fit()

    def minimumSizeHint(self) -> QSize:
        return QSize(40 * 5 + self.GAP * 4, 40)

    def sizeHint(self) -> QSize:
        return QSize(self._wanted(names=True, all_=True), 40)

    def _wanted(self, *, names: bool, all_: bool) -> int:
        shown = [b for b in self._buttons if all_ or b is not self._can_go]
        return sum(self._width(b, names) for b in shown) + self.GAP * max(len(shown) - 1, 0)

    def _width(self, button: QToolButton, names: bool) -> int:
        label = button.property("label")
        if not label or not names:
            return 40
        return button.fontMetrics().horizontalAdvance(f" {label}") + 54

    def _fit(self) -> None:
        room = self.width()
        names = self._wanted(names=True, all_=True) <= room
        all_ = names or self._wanted(names=False, all_=True) <= room
        for button in self._buttons:
            label = button.property("label")
            with_name = bool(label) and names
            style = Qt.ToolButtonStyle
            button.setToolButtonStyle(
                style.ToolButtonTextBesideIcon if with_name else style.ToolButtonIconOnly
            )
            button.setFixedWidth(self._width(button, names))
            button.setVisible(all_ or button is not self._can_go)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()
