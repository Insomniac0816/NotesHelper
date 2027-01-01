"""Edit (task 4.1) puts the open note in edit mode (``docs/design/General Notes — Edit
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
"""

from __future__ import annotations

from dataclasses import replace
from enum import Enum, auto
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Qt,
    QTimer,
    Slot,
)
from PySide6.QtWidgets import (
    QToolTip,
)

from notes_helper.core.blank_note import (
    BLOCK_ID,
    starting_tree,
)
from notes_helper.core.editing import EditSummary
from notes_helper.core.history import BEFORE_SAVE, relinked
from notes_helper.core.kept_history import KeptHistories
from notes_helper.core.model import Note
from notes_helper.core.tree import Tree
from notes_helper.db.repository import SAVE_ERRORS
from notes_helper.ui.editor.note_editor import KeptEdit, NoteEditor
from notes_helper.ui.help.tips import EDIT_TIP, offer_tip
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.header import (
    EditState,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import (
    set_tip,
    tip_keys,
)

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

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
UNDO_TIP: Final = "Undo ({keys})"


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


class Stored(Enum):
    """What storing an edit did (``EditMode._store_edits``)."""

    SAVED = auto()
    UNCHANGED = auto()  # nothing differed from the stored note
    FAILED = auto()


class EditMode(ReaderPart):
    """The edit session: how it starts, is saved and ends, and what the header says of it."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self._editor: NoteEditor | None = None
        # Undo history kept after Save, for the next time a note is edited (task 6.10)
        self.kept: KeptHistories[KeptEdit] = KeptHistories()
        self._undo_notice = ""  # the edit status, if it says an undo went back past a Save
        self.reopen = False  # leaving saved an edit the page still shows (task 8.29)
        self.new_ids: dict[int, int] = {}  # the last save's: new nodes' real ids
        self.save_problem = ""  # why the note being edited could not be saved, if so
        self._draft_failing = False  # the timed draft cannot be stored, which the banner said
        self._saved_timer = QTimer(self.reader)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.setInterval(SAVED_MS)
        self._saved_timer.timeout.connect(self._hide_saved)

    def kept_edit(self, tree: Tree, note: Note) -> KeptEdit | None:
        """The note's undo history kept at its last save, if the note is still as saved. The
        titles its links show may have changed since, in other notes."""

        def fresh(kept_tree: Tree, kept: KeptEdit) -> tuple[Tree, KeptEdit]:
            found = self.reader.repo.link_targets(kept.history.outside_links())
            history = relinked(kept.history, found)
            return (history.tree if found else kept_tree), replace(kept, history=history)

        self.kept.change(note.id, fresh)
        return self.kept.get(note.id, tree, note.title)

    # Edit mode

    @property
    def editor(self) -> NoteEditor | None:
        """The open note's edit session, while in edit mode."""
        return self._editor

    def is_editing(self) -> bool:
        return self._editor is not None

    @Slot()
    def on_edit_button(self) -> None:
        if self._editor is None:
            self.enter_edit_mode()
        else:
            self.save_edits()

    def edit_key(self) -> None:
        """Ctrl/Cmd+E: what the Edit button does, while it can be pressed."""
        if self.reader.edit_button.isEnabled() and self.reader.isVisible():
            self.on_edit_button()

    def enter_edit_mode(self, *, draft: tuple[Tree, str] | None = None) -> bool:
        """Edit the open note. With ``draft`` (autosaved earlier), carry on with it and
        say so. False if no note is open, or it is already being edited."""
        note = self.reader.note
        if note is None or self._editor is not None or popup_open(self.reader):
            return False
        if self.reader.viewing is not None:  # a version is read-only: edit the note as it is
            self.reader.versions.view_current()
        focused = self.reader.note_view.focused_node()  # keeps the focus if the student sees it
        kept_row = focused if self.reader.note_view.node_in_view(focused) else None
        self.reader.note_view.blanks.set_study(None)  # study mode is for reading (task 6.17)
        self.reader.marker.stop_keeping()
        self.reader.marks.marks_made = self.reader.marks.marks_undone = (
            0  # from here undo is the edit's
        )
        new = self.reader.is_new_note()
        tree = starting_tree(note.id) if new else Tree.from_forest(self.reader.forest)
        kept = None
        if new or draft is not None:  # a draft goes on from its own edits, not a Save
            self.kept.drop(note.id)
        else:  # the history kept at the last Save, if the note is still as saved
            kept = self.kept_edit(tree, note)
        editor = NoteEditor(
            self.reader.repo,
            note,
            tree,
            self.reader.note_view,
            draft=draft,
            kept=kept,
            library_dir=self.reader.library_dir,
            parent=self.reader,
        )
        editor.edited.connect(self._on_edited)
        editor.save_requested.connect(self.save_edits)
        editor.undone.connect(self._on_undone)
        editor.draft_failed.connect(self._on_draft_failed)
        editor.draft_stored.connect(self._on_draft_stored)
        self._editor = editor
        self.reader.save_banner.hide()  # a restore that failed, while reading
        self.reader.forest = editor.forest
        self.reader.apply_view_settings()
        handles = self.reader.prefs.get(store.DRAG_HANDLES)
        self.reader.note_view.set_editing(True, handles=handles, forest=self.reader.forest)
        self._show_edit_ui(True)
        self.reader.edit_status.setText("")
        offer_tip(self.reader.toolbar.tip_banner, self.reader.prefs, EDIT_TIP)
        self.reader.finder.refresh_search()
        if draft is not None:
            self.reader.note_list.show_sidebar()
            changes = editor.session.summary()
            renamed = editor.title != note.title
            self.reader.edit_status.setText(recovered_text(changes, renamed))
            first = self.reader.note_view.first_changed()
            if first is not None:
                self.reader.pending_scroll = False  # show the change, not the place left
                self.reader.note_view.reveal(first)
                return True
        if new and BLOCK_ID in editor.tree:
            self.reader.note_view.edit(BLOCK_ID)  # straight to typing
        elif len(editor.tree) == 1 and not any(n.content for n in editor.tree.walk()):
            self.reader.note_view.edit(next(editor.tree.walk()).id)  # somewhere to type
        elif self.reader.pdf.note_shown():  # where the student was reading (task 9.27)
            self.reader.note_view.focus_in_view(kept_row)
        else:
            self.reader.note_view.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _show_edit_ui(self, editing: bool) -> None:
        self.reader.edit_bar.setVisible(editing)
        self.reader.guide.guide_while_reading = False
        self.reader.guide.show_editing_guide()  # for editing: it goes with the edit bar
        self.reader.title_label.set_renamable(not editing)
        self.reader.sidebar.set_renaming(
            self.reader.note.id if editing and self.reader.note is not None else None
        )
        self._saved_timer.stop()  # "Saved" is about the edit before
        self._show_edit_state()
        text = STOP_EDIT_TEXT if editing else EDIT_TEXT
        set_tip(self.reader.edit_button, "edit", f"{text} ({{keys}})")
        self.reader.edit_button.setAccessibleName(text)
        self.reader.history_panel.set_editing(editing)
        self.reader.study.show_study()
        self._show_history()
        self.reader.note_list.show_note_nav()

    def _show_history(self) -> None:
        editor = self._editor
        self.reader.toolbar.set_history(
            editor is not None and editor.can_undo, editor is not None and editor.can_redo
        )
        label = editor.session.history.undo_label if editor is not None else None
        # "Undo Typing (Ctrl+Z)"; "Undo Typing (before last Save) (Ctrl+Z)" past a Save
        set_tip(self.reader.undo_button, "undo", f"Undo {label} ({{keys}})" if label else UNDO_TIP)
        self.reader.tools.show_selection()

    @Slot(str)
    def _on_undone(self, label: str) -> None:
        """An undo that went back past the last Save says so in the edit bar (task
        6.10); the next undo that does not takes the message away."""
        if label.endswith(BEFORE_SAVE):
            self._undo_notice = f"Undo {label}"
            self.reader.edit_status.setText(self._undo_notice)
        elif self._undo_notice and self.reader.edit_status.text() == self._undo_notice:
            self.reader.edit_status.clear()

    @Slot(bool)
    def _on_edited(self, title_changed: bool) -> None:
        editor = self._editor
        if editor is None:
            return
        self.reader.forest = editor.forest
        self.reader.note_view.links.set_links(*self.reader.links.links_shown())
        self.reader.finder.refresh_search()
        self._show_history()
        self.reader.focus_mode.show_hoist()  # the breadcrumb follows renamed or moved ancestors
        self.reader.outliner.show_outline()  # a heading's text as it is typed
        self.reader.pdf.show_go_button()  # the selected row may have got or lost its page (8.16)
        if title_changed:
            self.reader.note_list.show_sidebar()

    @Slot()
    def undo(self) -> None:
        if popup_open(self.reader):
            return
        if self._editor is not None:
            self._editor.undo()
        else:
            self.reader.marks.undo_reading()

    @Slot()
    def redo(self) -> None:
        if popup_open(self.reader):
            return
        if self._editor is not None:
            self._editor.redo()
        else:
            self.reader.marks.undo_reading(redo=True)

    def save_key(self) -> None:
        if self._editor is not None:
            self.save_edits()

    @Slot()
    def save_edits(self) -> bool:
        """Done, Ctrl/Cmd+S and Ctrl/Cmd+E: store the edited note and leave edit mode. False
        if not editing, or if it could not be stored (``save_banner`` says so): it is still
        being edited then."""
        if self._editor is None or self.reader.note is None:
            return False
        self.reader.sidebar.commit_rename()
        row = self.reader.note_view.editing_row or self.reader.note_view.current_row
        node_id = row.node_id if row is not None else None
        if not self.reader.note_view.node_in_view(node_id):
            node_id = None
        stored = self._store_edits()
        if stored is Stored.FAILED:
            return False
        self.end_edit_mode()
        self.reader.reload_note()
        self._focus_after_save(node_id)
        if stored is Stored.SAVED:
            self._show_saved()
        self.reader.saved.emit()
        return True

    def _focus_after_save(self, node_id: int | None) -> None:
        """The keyboard back to the note, on the row it was on if that was in view, else on
        one that is (task 9.27): the page was made again, so nothing has the focus (or the
        side rail got it)."""
        if not self.reader.isVisible() or popup_open(self.reader):
            return
        if self.reader.pdf.note_shown():
            kept = self.new_ids.get(node_id, node_id) if node_id is not None else None
            self.reader.note_view.focus_in_view(kept)
        else:
            self.reader.focus_note()

    def leave_edit_mode(self) -> bool:
        """Leave edit mode for something else (another note, the side rail, closing): the
        edits are saved as Done saves them (task 8.29), and with nothing changed nothing is
        stored. A new note left untouched is deleted. False if the edits could not be
        stored: the note is still being edited then, so the caller stays on it."""
        editor = self._editor
        note = self.reader.note
        if editor is None or note is None:
            return True
        self.reader.sidebar.commit_rename()
        if self.reader.leaving_deletes():
            self.end_edit_mode()
            self.reader.pdf.close_pages()
            self.reader.forget(note, for_good=True)
            if self.reader.notebook_id is not None:
                self.reader.note_list.show_sidebar()
            self.reader.note_deleted.emit(note.id)
            return True
        stored = self._store_edits()
        if stored is Stored.FAILED:
            return False
        self.end_edit_mode()
        if stored is Stored.SAVED:
            self.reopen = True  # the page still shows the edit's own ids and no new title
            if self.reader.notebook_id is not None:
                self.reader.notes = self.reader.repo.list_notes(self.reader.notebook_id)
                self.reader.note_list.show_sidebar()
            self._show_saved()
            self.reader.saved.emit()
        return True

    def _store_edits(self) -> Stored:
        """Store the open edit, with a version, and keep its undo history. Nothing is stored
        if nothing changed; a new note is stored even so. If it cannot be stored, the edit
        goes on as it was, with a draft of it if that can be written."""
        editor, note = self._editor, self.reader.note
        assert editor is not None and note is not None
        session, new = editor.session, self.reader.is_new_note()
        self.new_ids = {}
        if not session.changed and not new:
            self.reader.repo.delete_draft(note.id)
            session.save()  # nothing to store; undo and redo may have moved
            self._keep_history(note.id, editor)
            editor.tidy_pictures()
            return Stored.UNCHANGED
        title = session.title if session.title != note.title else None
        try:
            tree = session.save()
            ids = self.reader.repo.save_tree(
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
        self.new_ids = ids
        self.reader.links.link_trail = [
            replace(p, node_id=ids.get(p.node_id, p.node_id)) if p.note_id == note.id else p
            for p in self.reader.links.link_trail
        ]
        session.renumber(ids)
        self._keep_view_state(note.id, ids)
        self._keep_history(note.id, editor)
        editor.saved()
        self.reader.new_note_id = None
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
        self.reader.save_banner.show_text(self.save_problem + TRY_AGAIN_TEXT)
        if (
            not self.reader.pdf.note_shown()
        ):  # PDF only: the message and the edit are beside the PDF
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        if self.reader.isVisible() and not popup_open(self.reader):
            self.reader.focus_note()

    @Slot(str)
    def _on_draft_failed(self, error: str) -> None:
        """Say once that no draft can be kept, not again at each try (task 9.1). A note that
        could not be saved says so already: only its draft is out of date."""
        if self._draft_failing:
            return
        self._draft_failing = True
        if self.save_problem:
            self.save_problem = self.save_problem.replace(DRAFT_KEPT_TEXT, NO_DRAFT_TEXT)
            self.reader.save_banner.show_text(self.save_problem + TRY_AGAIN_TEXT)
        else:
            self.reader.save_banner.show_text(NO_DRAFT_NOW_TEXT.format(error=error))

    @Slot()
    def _on_draft_stored(self) -> None:
        """A draft is kept again: the message that none could be is over."""
        if not self._draft_failing:
            return
        self._draft_failing = False
        if self.save_problem:
            self.save_problem = self.save_problem.replace(NO_DRAFT_TEXT, DRAFT_KEPT_TEXT)
            if self.reader.save_banner.isVisibleTo(self.reader):
                self.reader.save_banner.show_text(self.save_problem + TRY_AGAIN_TEXT)
        else:
            self.reader.save_banner.hide()

    def says_saved(self) -> bool:
        """The Edit button says "Saved" now."""
        return self.reader.edit_button.state is EditState.SAVED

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
        self.reader.edit_button.show_state(state)

    def end_edit_mode(self) -> None:
        editor = self._editor
        if editor is None:
            return
        editor.stop()
        self._editor = None
        editor.deleteLater()
        self.reader.note_view.close_editor()
        self.reader.note_view.set_editing(False)
        self.reader.edit_status.clear()  # the edit ended: its messages are done
        self.reader.toolbar.tip_banner.hide()
        self.reader.save_banner.hide()
        self.reader.card_notice.hide()
        self.save_problem = ""
        self._draft_failing = False
        self._show_edit_ui(False)

    def _keep_history(self, note_id: int, editor: NoteEditor) -> None:
        """Save: keep the note's undo history for the next time it is edited (task
        6.10), with the note as saved, so any change made outside edit mode drops it."""
        kept = editor.kept()
        if kept is None:
            self.kept.drop(note_id)
        else:
            self.kept.put(note_id, kept.history.tree, kept.history.title, kept)

    def _keep_view_state(self, note_id: int, ids: dict[int, int]) -> None:
        """New nodes got real ids on Save: what was collapsed and the scroll position
        follow them."""
        collapsed = {ids.get(i, i) for i in self.reader.note_view.collapsed}
        self.reader.state.set_collapsed(note_id, {i for i in collapsed if i > 0})
        hoist = self.reader.note_view.hoist
        if hoist is not None:  # a hoisted new node keeps its hoist under its real id
            self.reader.state.set_hoist(note_id, ids.get(hoist, hoist))
        position = self.reader.note_view.scroll_position()
        if position is not None:
            node_id, offset = position
            self.reader.state.set_scroll(note_id, ids.get(node_id, node_id), offset)
            self.reader.pending_scroll = True  # so nothing saves the old id meanwhile

    @Slot()
    def say_how_to_edit(self) -> None:
        """Under Edit, for a student who double-clicks a note to change it (task 9.17)."""
        button = self.reader.edit_button
        if self._editor is None and button.isEnabled() and button.isVisible():
            text = f"Press Edit ({tip_keys('edit')}) to change this note"
            at = button.mapToGlobal(button.rect().bottomLeft())
            QToolTip.showText(at, text, button)
