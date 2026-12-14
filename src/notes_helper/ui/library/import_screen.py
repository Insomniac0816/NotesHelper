"""Import screen: choose or drop a PDF, choose the notebook, watch the PDF being read.

Reading ends in a draft for the review screen (``drafted``); nothing is saved here.

With ``AppSettings`` (task 5.2) the import follows the cleanup toggles (an item type that is
off stays in the note, still listed for review) and ``choose_default_notebook()`` picks the
default notebook for imports, or leaves the notebook unchosen ("Ask each time")."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QMimeData, QSize, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.db import Repository
from notes_helper.importer.pipeline import ImportDraft, ImportOutcome, read_pdf
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.library.import_worker import (
    PendingImport,
    ReadFunction,
    WorkerRunner,
    read_task,
)
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.themed import set_icon

NEW_NOTEBOOK_LABEL: Final = "New notebook…"
CHOOSE_NOTEBOOK_TEXT: Final = "Choose a notebook"
NOT_A_PDF_MESSAGE: Final = "Only PDF files can be imported. Choose a file that ends in .pdf."
CANCELLED_MESSAGE: Final = "Import cancelled. Nothing was saved."
NOT_SAVED_MESSAGE: Final = "The note was not saved. Import the PDF again to review it again."
# Share of the progress bar for each stage: reading pages takes nearly all of the time.
_READ_END: Final = 80
_CLEAN_AT: Final = 82
_BUILD_AT: Final = 86
_SAVE_START: Final = 90


def pdf_from_mime(mime: QMimeData) -> Path | None:
    """The one local file in a drag, whatever its type; None for anything else."""
    urls = mime.urls() if mime.hasUrls() else []
    if len(urls) != 1 or not urls[0].isLocalFile():
        return None
    return Path(urls[0].toLocalFile())


def is_pdf(path: Path) -> bool:
    return path.suffix.lower() == ".pdf"


def progress_percent(stage: str, done: int, total: int) -> int:
    """Where the whole import is, from 0 to 100, given one stage's progress."""
    share = done / total if total > 0 else 0.0
    if stage == "reading":
        return round(_READ_END * share)
    if stage == "cleaning":
        return _CLEAN_AT
    if stage == "building":
        return _BUILD_AT
    return _SAVE_START + round((100 - _SAVE_START) * share)


def progress_text(stage: str, done: int, total: int) -> str:
    if stage == "reading":
        return f"Reading page {done} of {total}"
    if stage == "cleaning":
        return "Removing headers, footers and watermarks"
    if stage == "building":
        return "Building the outline"
    return f"Saving {done} of {total} items"


def outcome_text(outcome: ImportOutcome) -> str:
    pages = "1 page" if outcome.pages == 1 else f"{outcome.pages} pages"
    text = f"Imported “{outcome.note.title}” into {outcome.notebook_name} ({pages})."
    if outcome.removed:
        items = "1 item" if outcome.removed == 1 else f"{outcome.removed} items"
        text += f" Left out {items} such as page numbers, headers and watermarks."
    return text


def _discard_draft(result: object) -> None:
    if isinstance(result, ImportDraft):
        result.discard()


class ImportScreen(QWidget):
    """Choose a PDF (button or drop), choose a notebook, read it with progress and Cancel.

    Reading runs on its own thread (``WorkerRunner``), so the window never waits on it.
    When it ends, ``drafted`` hands a ``PendingImport`` on for review; the review screen
    then saves it, or throws it away, and the window calls ``show_saved()`` or
    ``show_not_saved()``. Call ``shutdown()`` before the screen goes away: it cancels a
    running import and waits for its thread to end.
    """

    drafted = Signal(object)  # PendingImport, once the PDF is read
    imported = Signal(object)  # ImportOutcome, once the reviewed note is saved
    back_requested = Signal()  # the Back button, shown only with set_back_visible()

    def __init__(
        self,
        repo: Repository,
        db_path: Path,
        library_dir: Path,
        parent: QWidget | None = None,
        *,
        read_fn: ReadFunction = read_pdf,
        prefs: AppSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("importScreen")
        self._prefs = prefs
        self._repo = repo
        self._db_path = db_path
        self._library_dir = library_dir
        self._read_fn = read_fn
        self._pdf: Path | None = None
        self._auto_name = ""  # the notebook name filled in from the PDF, until edited
        self._notebook: int | str = ""  # what the running import was started with
        self._notebook_label = ""
        self._runner = WorkerRunner(self, abandon=_discard_draft)
        self._runner.progressed.connect(self._on_progress)
        self._runner.succeeded.connect(self._on_succeeded)
        self._runner.failed.connect(self._on_failed)
        self._runner.cancelled.connect(self._on_cancelled)
        self._runner.finished.connect(self._on_thread_finished)

        title = QLabel("Import a lecture PDF")
        title.setProperty("role", "title")
        intro = QLabel("Turn a PDF into an editable tree of notes. The original PDF is kept.")
        intro.setProperty("role", "muted")

        self.drop_hint = QLabel("Drop a PDF anywhere on this window, or")
        self.drop_hint.setProperty("role", "muted")
        self.choose_button = QPushButton("Choose PDF…")
        self.choose_button.setToolTip("Pick a PDF file to import")
        self.choose_button.clicked.connect(self.choose_pdf)
        self.file_label = QLabel("No file chosen")
        self.file_label.setObjectName("importFile")
        self.file_label.setWordWrap(True)
        drop_zone = QFrame()
        drop_zone.setProperty("role", "dropzone")
        zone = QVBoxLayout(drop_zone)
        zone.setContentsMargins(24, 24, 24, 24)
        pick_row = QHBoxLayout()
        pick_row.addWidget(self.drop_hint)
        pick_row.addWidget(self.choose_button)
        pick_row.addStretch()
        zone.addLayout(pick_row)
        zone.addWidget(self.file_label)

        notebook_label = QLabel("Notebook")
        self.notebook_combo = QComboBox()
        self.notebook_combo.setMinimumWidth(240)
        self.notebook_combo.setPlaceholderText(CHOOSE_NOTEBOOK_TEXT)
        self.notebook_combo.currentIndexChanged.connect(self._update_controls)
        self.notebook_name = QLineEdit()
        self.notebook_name.setPlaceholderText("Name of the new notebook")
        self.notebook_name.textChanged.connect(self._update_controls)
        self.notebook_name.returnPressed.connect(self.start_import)
        notebook_row = QHBoxLayout()
        notebook_row.addWidget(notebook_label)
        notebook_row.addWidget(self.notebook_combo)
        notebook_row.addWidget(self.notebook_name, 1)

        self.import_button = QPushButton("Import")
        self.import_button.setProperty("role", "primary")
        self.import_button.clicked.connect(self.start_import)
        action_row = QHBoxLayout()
        action_row.addStretch()
        action_row.addWidget(self.import_button)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.stage_label = QLabel()
        self.stage_label.setProperty("role", "muted")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setProperty("role", "danger")
        self.cancel_button.clicked.connect(self.cancel_import)
        progress_row = QHBoxLayout()
        progress_row.addWidget(self.progress_bar, 1)
        progress_row.addWidget(self.cancel_button)
        progress_layout = QVBoxLayout()
        progress_layout.addLayout(progress_row)
        progress_layout.addWidget(self.stage_label)

        self.status_label = QLabel()
        self.status_label.setObjectName("importStatus")
        self.status_label.setWordWrap(True)

        card = QFrame()
        card.setProperty("role", "card")
        card.setMaximumWidth(720)
        body = QVBoxLayout(card)
        body.setContentsMargins(32, 32, 32, 32)
        body.setSpacing(16)
        body.addWidget(title)
        body.addWidget(intro)
        body.addWidget(drop_zone)
        body.addLayout(notebook_row)
        body.addLayout(action_row)
        body.addLayout(progress_layout)
        body.addWidget(self.status_label)

        self.back_button = QToolButton()
        self.back_button.setProperty("role", "iconRound")
        set_icon(self.back_button, "back", "text")
        self.back_button.setIconSize(QSize(22, 22))
        self.back_button.setFixedSize(48, 48)
        self.back_button.setToolTip("Back")
        self.back_button.setAccessibleName("Back")
        self.back_button.clicked.connect(self.back_requested)
        self.back_button.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 48, 48, 48)
        outer.setSpacing(16)
        outer.addWidget(self.back_button)
        outer.addWidget(card)
        outer.addStretch()

        self.refresh_notebooks()
        self._show_progress(False)
        self._update_controls()

    # Public API

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def library_dir(self) -> Path:
        return self._library_dir

    def is_importing(self) -> bool:
        return self._runner.busy

    @property
    def prefs(self) -> AppSettings | None:
        return self._prefs

    def set_prefs(self, prefs: AppSettings) -> None:
        self._prefs = prefs

    def set_back_visible(self, visible: bool) -> None:
        self.back_button.setVisible(visible)

    def select_notebook(self, notebook_id: int) -> None:
        """Choose ``notebook_id`` as the notebook to import into (not during an import)."""
        if not self.is_importing():
            self.refresh_notebooks(select_id=notebook_id)

    def show_saved(self, outcome: ImportOutcome) -> None:
        """The reviewed note was saved: say so, and get ready for the next file."""
        self._pdf = None
        self.file_label.setText("No file chosen")
        self.file_label.setToolTip("")
        self._auto_name = ""
        self.notebook_name.clear()
        self.refresh_notebooks(select_id=outcome.note.notebook_id)
        self._set_status(outcome_text(outcome), error=False)
        self.imported.emit(outcome)

    def show_not_saved(self) -> None:
        """The student left the review without saving. The file and notebook stay chosen."""
        self.refresh_notebooks()
        self._set_status(NOT_SAVED_MESSAGE, error=False)

    def choose_default_notebook(self) -> None:
        """Choose the default notebook for imports (a setting), or none, so the student
        picks one ("Ask each time"). Not during an import."""
        if self.is_importing() or self._prefs is None:
            return
        default = self._prefs.default_notebook()
        self.refresh_notebooks(select_id=default)
        if default is None or self._selected_notebook_id() != default:
            self.notebook_combo.setCurrentIndex(-1)
            self._update_controls()

    def refresh_notebooks(self, select_id: int | None = None) -> None:
        """Reload the notebook list; keep the selection, or select ``select_id``."""
        unchosen = select_id is None and self.notebook_combo.currentIndex() < 0
        unchosen = unchosen and self.notebook_combo.count() > 0
        current = select_id if select_id is not None else self._selected_notebook_id()
        self.notebook_combo.blockSignals(True)
        self.notebook_combo.clear()
        hidden = guide_id(self._repo, self._prefs)  # the Getting started sandbox
        for notebook in self._repo.list_notebooks():
            if notebook.id != hidden:
                self.notebook_combo.addItem(notebook.name, notebook.id)
        self.notebook_combo.addItem(NEW_NOTEBOOK_LABEL, None)
        index = self.notebook_combo.findData(current) if current is not None else -1
        self.notebook_combo.setCurrentIndex(-1 if unchosen else index if index >= 0 else 0)
        self.notebook_combo.blockSignals(False)
        self._update_controls()

    @Slot()
    def choose_pdf(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Choose a PDF", "", "PDF files (*.pdf)")
        if name:
            self.set_pdf(Path(name))

    def set_pdf(self, path: Path) -> None:
        """Make ``path`` the file to import (from the file dialog or a drop)."""
        if self.is_importing():
            return
        if not is_pdf(path):
            self._set_status(NOT_A_PDF_MESSAGE, error=True)
            return
        self._pdf = path
        self.file_label.setText(path.name)
        self.file_label.setToolTip(str(path))
        if self.notebook_name.text() in ("", self._auto_name):
            self._auto_name = path.stem
            self.notebook_name.setText(path.stem)
        self._set_status("", error=False)
        self._update_controls()

    @Slot()
    def start_import(self) -> None:
        notebook = self._chosen_notebook()
        if self.is_importing() or self._pdf is None or notebook is None:
            return
        self._notebook = notebook
        self._notebook_label = (
            notebook if isinstance(notebook, str) else self.notebook_combo.currentText()
        )
        self._set_status("", error=False)
        self.progress_bar.setValue(0)
        self.stage_label.setText("Opening the PDF")
        self.cancel_button.setEnabled(True)
        self._show_progress(True)
        keep = self._prefs.removed_kept() if self._prefs is not None else frozenset()
        self._runner.start(read_task(self._pdf, self._library_dir, self._read_fn, keep))
        self._update_controls()

    @Slot()
    def cancel_import(self) -> None:
        if not self.is_importing():
            return
        self._runner.cancel()
        self.cancel_button.setEnabled(False)
        self.stage_label.setText("Cancelling…")

    def shutdown(self) -> None:
        """Cancel a running import and wait for its thread to end. A draft read just
        before is thrown away."""
        self._runner.shutdown()

    # Worker signals (queued onto the UI thread)

    @Slot(str, int, int)
    def _on_progress(self, stage: str, done: int, total: int) -> None:
        if self._runner.cancel_requested:
            return  # keep showing "Cancelling…"
        self.progress_bar.setValue(progress_percent(stage, done, total))
        self.stage_label.setText(progress_text(stage, done, total))

    @Slot(object)
    def _on_succeeded(self, draft: ImportDraft) -> None:
        self.progress_bar.setValue(100)
        self.drafted.emit(PendingImport(draft, self._notebook, self._notebook_label))

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._set_status(message, error=True)

    @Slot()
    def _on_cancelled(self) -> None:
        self._set_status(CANCELLED_MESSAGE, error=False)

    @Slot()
    def _on_thread_finished(self) -> None:
        self._show_progress(False)
        self._update_controls()

    # Helpers

    def _selected_notebook_id(self) -> int | None:
        data = self.notebook_combo.currentData()
        return data if isinstance(data, int) else None

    def _chosen_notebook(self) -> int | str | None:
        """The notebook's id, the new notebook's name, or None if none is chosen or no
        name is given."""
        if self.notebook_combo.currentIndex() < 0:
            return None
        selected = self._selected_notebook_id()
        if selected is not None:
            return selected
        name = self.notebook_name.text().strip()
        return name or None

    def _show_progress(self, visible: bool) -> None:
        for widget in (self.progress_bar, self.cancel_button, self.stage_label):
            widget.setVisible(visible)

    def _set_status(self, text: str, *, error: bool) -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("role", "error" if error else "")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        self.status_label.setVisible(bool(text))

    @Slot()
    def _update_controls(self) -> None:
        busy = self.is_importing()
        chosen = self.notebook_combo.currentIndex() >= 0
        new = chosen and self._selected_notebook_id() is None
        self.notebook_name.setVisible(new)
        for widget in (
            self.choose_button,
            self.notebook_combo,
            self.notebook_name,
            self.back_button,
        ):
            widget.setEnabled(not busy)
        ready = self._pdf is not None and self._chosen_notebook() is not None
        self.import_button.setEnabled(ready and not busy)
