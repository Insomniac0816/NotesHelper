"""Import screen: choose or drop files (PDF, PowerPoint or Word, task 8.5) for a notebook, and
watch them being read. "PDFs" in the names and comments here are any of these files.

An import starts inside a notebook (task 8.32), so the screen only names it
(``import_into``). Getting started is the exception, as nothing is imported into it: from
there ``ask_notebook`` shows a list to pick a real notebook from, or to name a new one.

With "Review before saving" on, reading ends in a draft for the review screen
(``drafted``), which saves it. With it off (the default), each PDF is read and saved in one
go and there is no review: ``imported`` follows for each note, and ``batch_finished`` once
several PDFs are done.

Several PDFs (task 7.11) make a batch: one notebook for all of them, read one after another
in natural order of their names ("Lecture 2" before "Lecture 10"), each draft then reviewed
in turn ("File 2 of 5"). A file that cannot be read does not stop the others; it is listed
with its reason when the batch ends, and "Open notebook" (task 8.24) opens the first note
saved. Cancel while reading stops the batch and keeps nothing. With no review each file is
saved as soon as it is read, so Cancel keeps the notes already saved, and the summary says so.

With ``AppSettings`` (task 5.2) the import follows the cleanup toggles (an item type that is
off stays in the note, still listed for review)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Final

from PySide6.QtCore import QMimeData, QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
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

from notes_helper.core.source_file import (
    CANNOT_IMPORT_MESSAGE,
    DIALOG_FILTER,
    PPTX,
    can_import,
    is_pdf,
    suffix,
    why_not,
)
from notes_helper.db import Repository
from notes_helper.importer.pipeline import ImportDraft, ImportOutcome, read_file, save_draft
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.tips import read_notice
from notes_helper.ui.library.import_worker import (
    PendingImport,
    ReadFunction,
    SaveFunction,
    WorkerRunner,
    import_task,
    read_task,
)
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.settings.store import REVIEW_IMPORTS, AppSettings
from notes_helper.ui.themed import set_icon

NEW_NOTEBOOK_LABEL: Final = "New notebook…"
CHOOSE_NOTEBOOK_TEXT: Final = "Choose a notebook"
CANCELLED_MESSAGE: Final = "Import cancelled. Nothing was saved."
NOT_SAVED_MESSAGE: Final = "The note was not saved. Import the file again to review it again."
CROP_BACK_TEXT: Final = "If something is missing, crop it from a note's original PDF."
COPY_BACK_TEXT: Final = "If something is missing, copy it from a note's original file."
NAMES_SHOWN: Final = 4  # files named on the file line before "and N more"
# Share of the progress bar for each stage: reading pages takes nearly all of the time.
_READ_END: Final = 80
_CLEAN_AT: Final = 82
_BUILD_AT: Final = 86
_SAVE_START: Final = 90


def files_from_mime(mime: QMimeData) -> list[Path]:
    """Every local file in a drag, whatever its type; none if anything in it is not a
    local file (a web link, text)."""
    urls = mime.urls() if mime.hasUrls() else []
    if not urls or not all(url.isLocalFile() for url in urls):
        return []
    return [Path(url.toLocalFile()) for url in urls]


def natural_key(path: Path) -> tuple[tuple[str | int, ...], str]:
    """Sort key for file names with numbers read as numbers: "Lecture 2" before
    "Lecture 10", case ignored."""
    parts = re.split(r"(\d+)", path.name.casefold())
    return tuple(int(part) if i % 2 else part for i, part in enumerate(parts)), path.name


def natural_sorted(paths: Iterable[Path]) -> list[Path]:
    return sorted(paths, key=natural_key)


def batch_percent(index: int, count: int, stage: str, done: int, total: int) -> int:
    """Where a batch is, from 0 to 100, while file ``index`` (from 0) of ``count`` is at
    ``stage``."""
    return round((100 * index + progress_percent(stage, done, total)) / max(count, 1))


def batch_file_text(position: int, count: int, name: str) -> str:
    return f"File {position} of {count}: {name}"


def files_text(paths: Sequence[Path]) -> str:
    """The file line: the one file's name, or how many and the first few names."""
    if len(paths) == 1:
        return paths[0].name
    names = ", ".join(path.name for path in paths[:NAMES_SHOWN])
    more = len(paths) - NAMES_SHOWN
    if more > 0:
        names += f" and {more} more"
    what = "PDFs" if all(is_pdf(path) for path in paths) else "files"
    return f"{len(paths)} {what}: {names}"


def left_out_files_text(paths: Sequence[Path]) -> str:
    """Files chosen with others that cannot be imported, and why (each reason once)."""
    names = ", ".join(path.name for path in paths)
    reasons = " ".join(dict.fromkeys(why_not(path) for path in paths))
    return f"Left out: {names}. {reasons}"


def batch_summary(
    total: int,
    saved: Sequence[ImportOutcome],
    skipped: Sequence[str],
    failed: Sequence[tuple[str, str]],
    *,
    reviewed: bool = True,
    cancelled: bool = False,
) -> str:
    """What a batch of ``total`` files came to: the notes saved, the files left without
    saving at review, and each file that could not be imported with its reason. Not
    ``reviewed``: it also says how to get back what was left out. ``cancelled``: it was
    stopped after these notes were saved."""
    files = "1 file" if total == 1 else f"{total} files"
    if saved:
        lines = [f"Imported {len(saved)} of {files} into {saved[-1].notebook_name}."]
        removed = sum(outcome.removed for outcome in saved)
        if removed:
            items = "1 item" if removed == 1 else f"{removed} items"
            lines[0] += f" Left out {items} such as page numbers, headers and watermarks."
            if not reviewed:
                pdfs = all(is_pdf(outcome.note.source_file or "") for outcome in saved)
                lines[0] += f" {CROP_BACK_TEXT if pdfs else COPY_BACK_TEXT}"
        read = sum(outcome.read > 0 for outcome in saved)
        if read:
            lines[0] += f" {read_in_batch_text(read)}"
        if cancelled:
            lines[0] = f"Import cancelled. {lines[0]}"
    else:
        lines = [f"None of the {files} was imported."]
    if skipped:
        lines.append("Not saved at review: " + ", ".join(skipped) + ".")
    if failed:
        lines.append("Could not import:")
        lines.extend(f"• {name}: {reason}" for name, reason in failed)
    return "\n".join(lines)


def progress_percent(stage: str, done: int, total: int) -> int:
    """Where the whole import is, from 0 to 100, given one stage's progress."""
    share = done / total if total > 0 else 0.0
    if stage == "opening":
        return 0
    if stage in ("reading", "slides", "recognising"):  # a scan is gone through twice
        return round(_READ_END * share)
    if stage == "cleaning":
        return _CLEAN_AT
    if stage == "building":
        return _BUILD_AT
    return _SAVE_START + round((100 - _SAVE_START) * share)


def progress_text(stage: str, done: int, total: int) -> str:
    if stage == "reading":
        return f"Reading page {done} of {total}"
    if stage == "slides":
        return f"Reading slide {done} of {total}"
    if stage == "opening":
        return "Reading the file"
    if stage == "recognising":
        return f"Reading the text in pictures: page {min(done + 1, total)} of {total}"
    if stage == "cleaning":
        return "Removing headers, footers and watermarks"
    if stage == "building":
        return "Building the outline"
    return f"Saving {done} of {total} items"


def outcome_text(outcome: ImportOutcome) -> str:
    text = f"Imported “{outcome.note.title}” into {outcome.notebook_name}"
    if outcome.pages:  # a Word file has none
        unit = "slide" if suffix(outcome.note.source_file or "") == PPTX else "page"
        text += f" ({outcome.pages} {unit}{'' if outcome.pages == 1 else 's'})"
    text += "."
    if outcome.removed:
        items = "1 item" if outcome.removed == 1 else f"{outcome.removed} items"
        text += f" Left out {items} such as page numbers, headers and watermarks."
    if outcome.read:
        text += f" {read_notice(outcome.read, outcome.pages)}"
    return text


def read_in_batch_text(notes: int) -> str:
    """How many of a batch's notes hold text read from pictures (OCR, task 8.4)."""
    if notes == 1:
        return "1 note was read from pictures, so check it against the original PDF."
    return f"{notes} notes were read from pictures, so check them against the original PDFs."


def _discard_draft(result: object) -> None:
    if isinstance(result, ImportDraft):
        result.discard()


class ImportScreen(QWidget):
    """Choose files (button or drop), choose a notebook, read them with progress and Cancel.

    Reading runs on its own thread (``WorkerRunner``), so the window never waits on it.
    When it ends, ``drafted`` hands a ``PendingImport`` on for review; the review screen
    then saves it, or throws it away, and the window calls ``show_saved()`` or
    ``show_not_saved()``. Call ``shutdown()`` before the screen goes away: it cancels a
    running import and waits for its thread to end.

    In a batch (several PDFs) every file is read first, then each draft goes to ``drafted``
    in turn: ``show_saved()`` or ``show_not_saved()`` hands on the next one, and after the
    last the status sums the batch up, with "Open notebook" under it if a note was saved
    (``open_requested``). A new notebook is made by the first note saved, and
    the rest go into it.

    With "Review before saving" off, the same worker saves each PDF as it is read, and
    ``imported`` comes with no ``drafted`` before it. A batch emits ``imported`` for each
    note while the rest are still being read, then ``batch_finished``. Without
    ``AppSettings`` every import is reviewed.
    """

    drafted = Signal(object)  # PendingImport, once the PDF is read
    imported = Signal(object)  # ImportOutcome, once the note is saved
    batch_finished = Signal()  # a batch with no review is done, and the summary shows
    open_requested = Signal(int, int)  # notebook id, note id: "Open notebook" after a batch
    back_requested = Signal()  # the Back button, shown only with set_back_visible()

    def __init__(
        self,
        repo: Repository,
        db_path: Path,
        library_dir: Path,
        parent: QWidget | None = None,
        *,
        read_fn: ReadFunction = read_file,
        prefs: AppSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("importScreen")
        self._prefs = prefs
        self._repo = repo
        self._db_path = db_path
        self._library_dir = library_dir
        self._read_fn = read_fn
        self.save_fn: SaveFunction = save_draft  # for imports with no review
        self._review_first = True  # the running import's drafts are reviewed
        self._outcome: ImportOutcome | None = None  # saved with no review, not told yet
        self._target: int | None = None  # the notebook to import into; None: ask for one
        self._pdfs: list[Path] = []  # the PDFs chosen, in natural order
        self._not_pdfs: list[Path] = []  # other files chosen with them, listed as failed
        # The running batch (task 7.11)
        self._batch = False
        self._batch_total = 0  # files chosen for it, PDFs or not
        self._queue: list[Path] = []  # PDFs still to read
        self._reading: Path | None = None
        self._batch_cancelled = False
        self._drafts: list[tuple[Path, ImportDraft]] = []  # read, waiting for review
        self._reviewing: Path | None = None  # in review now
        self._review_count = 0
        self._review_position = 0
        self._saved: list[ImportOutcome] = []
        self._skipped: list[str] = []
        self._failed: list[tuple[str, str]] = []  # file name, reason
        self._auto_name = ""  # the notebook name filled in from the PDF, until edited
        self._notebook: int | str = ""  # what the running import was started with
        self._notebook_label = ""
        self._runner = WorkerRunner(self, abandon=_discard_draft)
        self._runner.progressed.connect(self._on_progress)
        self._runner.succeeded.connect(self._on_succeeded)
        self._runner.failed.connect(self._on_failed)
        self._runner.cancelled.connect(self._on_cancelled)
        self._runner.finished.connect(self._on_thread_finished)

        title = QLabel("Import a lecture")
        title.setProperty("role", "title")
        intro = QLabel(
            "Turn a PDF, PowerPoint or Word file into an editable tree of notes. The original "
            "file is kept."
        )
        intro.setWordWrap(True)
        intro.setProperty("role", "muted")

        self.drop_hint = QLabel("Drop one or more files anywhere on this window, or")
        self.drop_hint.setProperty("role", "muted")
        self.choose_button = QPushButton("Choose files…")
        self.choose_button.setProperty("role", "plainLarge")
        self.choose_button.setToolTip("Pick one or more PDF, PowerPoint or Word files to import")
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
        self.target_label = ElidedLabel()
        self.target_label.setObjectName("importNotebook")
        self.target_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notebook_combo = Dropdown()
        self.notebook_combo.setAccessibleName("Notebook")
        self.notebook_combo.setMinimumWidth(240)
        self.notebook_combo.setPlaceholderText(CHOOSE_NOTEBOOK_TEXT)
        self.notebook_combo.currentIndexChanged.connect(self._update_controls)
        self.notebook_name = QLineEdit()
        self.notebook_name.setPlaceholderText("Name of the new notebook")
        self.notebook_name.setAccessibleName("Name of the new notebook")
        self.notebook_name.textChanged.connect(self._update_controls)
        self.notebook_name.returnPressed.connect(self.start_import)
        notebook_row = QHBoxLayout()
        notebook_row.addWidget(notebook_label)
        notebook_row.addWidget(self.target_label, 1)
        notebook_row.addWidget(self.notebook_combo)
        notebook_row.addWidget(self.notebook_name, 1)

        self.import_button = QPushButton("Import")
        self.import_button.setProperty("role", "primaryLarge")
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
        # A batch: which file, and how far through all of them
        self.batch_label = QLabel()
        self.batch_label.setObjectName("importBatch")
        self.batch_bar = QProgressBar()
        self.batch_bar.setRange(0, 100)
        self.batch_bar.setTextVisible(False)
        self.batch_bar.setAccessibleName("All files")
        self.progress_bar.setAccessibleName("This file")
        progress_layout = QVBoxLayout()
        progress_layout.addWidget(self.batch_label)
        progress_layout.addWidget(self.batch_bar)
        progress_layout.addLayout(progress_row)
        progress_layout.addWidget(self.stage_label)

        self.status_label = QLabel()
        self.status_label.setObjectName("importStatus")
        self.status_label.setWordWrap(True)
        self.status_label.hide()  # empty, it still took a line of the card
        self.open_button = QPushButton("Open notebook")
        self.open_button.setProperty("role", "plainLarge")
        self.open_button.setToolTip("Open the first note imported")
        self.open_button.clicked.connect(self._open_first_saved)
        self.open_button.hide()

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
        body.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignLeft)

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
        # In the middle, with its top in place: it grows as an import runs.
        middle = QHBoxLayout()
        middle.addStretch(1)
        middle.addWidget(card, 100)  # as wide as it may be before the space beside it grows
        middle.addStretch(1)
        outer.addLayout(middle)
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
        """Reading a PDF, or a batch of them."""
        return self._runner.busy or bool(self._queue)

    def is_reviewing_batch(self) -> bool:
        """A batch's drafts are being reviewed one after another."""
        return self._reviewing is not None

    def is_saving_batch(self) -> bool:
        """A batch with no review is running: its notes are saved as they are read."""
        return self._batch and not self._review_first

    @property
    def reviews_first(self) -> bool:
        """Whether the running or last import was handed on for review."""
        return self._review_first

    @property
    def chosen_pdfs(self) -> list[Path]:
        return list(self._pdfs)

    @property
    def prefs(self) -> AppSettings | None:
        return self._prefs

    def set_prefs(self, prefs: AppSettings) -> None:
        self._prefs = prefs

    def set_back_visible(self, visible: bool) -> None:
        self.back_button.setVisible(visible)

    @property
    def target_notebook(self) -> int | None:
        """The notebook imports go into, or None while the student picks one."""
        return self._target

    def import_into(self, notebook_id: int) -> None:
        """Import into ``notebook_id``, and name it (not during an import)."""
        if not self._busy():
            self._target = notebook_id
            self.refresh_notebooks()

    def ask_notebook(self) -> None:
        """Show the list to pick a notebook from, with none picked yet, or a new one's name
        if there are no notebooks (not during an import)."""
        if self._busy():
            return
        self._target = None
        self.refresh_notebooks()
        if self.notebook_combo.count() > 1:
            self.notebook_combo.setCurrentIndex(-1)
            self._update_controls()

    def show_saved(self, outcome: ImportOutcome) -> None:
        """The reviewed note was saved: say so, and get ready for the next file. In a
        batch, hand on the next draft, or sum the batch up after the last."""
        if self._reviewing is not None:
            self._add_saved(outcome)
            self._review_next()
            return
        self._clear_files()
        self.refresh_notebooks(select_id=outcome.note.notebook_id)
        self._set_status(outcome_text(outcome), error=False)
        self.imported.emit(outcome)

    def _add_saved(self, outcome: ImportOutcome) -> None:
        """One more note of a batch is saved."""
        self._saved.append(outcome)
        if isinstance(self._notebook, str):  # made by this save: the rest go in it
            self._notebook = outcome.note.notebook_id
            self._notebook_label = outcome.notebook_name
        self.imported.emit(outcome)

    def clear_status(self) -> None:
        self._set_status("", error=False)

    def show_not_saved(self) -> None:
        """The student left the review without saving. The file and notebook stay chosen.
        In a batch, that file is skipped and the next draft handed on."""
        if self._reviewing is not None:
            self._skipped.append(self._reviewing.name)
            self._review_next()
            return
        self.refresh_notebooks()
        self._set_status(NOT_SAVED_MESSAGE, error=False)

    def refresh_notebooks(self, select_id: int | None = None) -> None:
        """Reload the notebooks' names; in the list, keep the selection, or select
        ``select_id``."""
        target = self._repo.get_notebook(self._target) if self._target is not None else None
        if target is not None:  # deleted meanwhile: its last name stays, and the save says so
            self.target_label.set_full_text(target.name)
        unchosen = select_id is None and self.notebook_combo.currentIndex() < 0
        unchosen = unchosen and self.notebook_combo.count() > 0
        current = select_id if select_id is not None else self._selected_notebook_id()
        self.notebook_combo.blockSignals(True)
        self.notebook_combo.clear()
        hidden = guide_id(self._repo, self._prefs)  # the Getting started sandbox
        # Bookmarked notebooks first (task 8.14), each group in id order.
        for notebook in sorted(self._repo.list_notebooks(), key=lambda n: not n.pinned):
            if notebook.id != hidden:
                self.notebook_combo.addItem(notebook.name, notebook.id)
        self.notebook_combo.addItem(NEW_NOTEBOOK_LABEL, None)
        index = self.notebook_combo.findData(current) if current is not None else -1
        self.notebook_combo.setCurrentIndex(-1 if unchosen else index if index >= 0 else 0)
        self.notebook_combo.blockSignals(False)
        self._update_controls()

    @Slot()
    def choose_pdf(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Choose files", "", DIALOG_FILTER)
        if names:
            self.set_pdfs([Path(name) for name in names])

    def set_pdf(self, path: Path) -> bool:
        """Make ``path`` the file to import (from the file dialog or a drop)."""
        return self.set_pdfs([path])

    def set_pdfs(self, paths: Sequence[Path]) -> bool:
        """Make ``paths`` the files to import, in natural order of their names. Files that
        cannot be imported are left out, and said why; with no other, the choice stays.
        True if the files were taken."""
        if self._busy():
            return False
        pdfs = natural_sorted(path for path in paths if can_import(path))
        others = [path for path in paths if not can_import(path)]
        if not pdfs:
            reasons = dict.fromkeys(why_not(path) for path in others)
            self._set_status(" ".join(reasons) or CANNOT_IMPORT_MESSAGE, error=True)
            return False
        self._pdfs, self._not_pdfs = pdfs, others
        self.file_label.setText(files_text(pdfs))
        self.file_label.setToolTip("\n".join(str(path) for path in pdfs))
        if self.notebook_name.text() in ("", self._auto_name):
            self._auto_name = _notebook_name_for(pdfs)
            self.notebook_name.setText(self._auto_name)
        if others:
            self._set_status(left_out_files_text(others), error=True)
        else:
            self._set_status("", error=False)
        self._update_controls()
        return True

    @Slot()
    def start_import(self) -> None:
        notebook = self._chosen_notebook()
        if self._busy() or not self._pdfs or notebook is None:
            return
        self._notebook = notebook
        if isinstance(notebook, str):
            self._notebook_label = notebook
        elif self._target is not None:
            self._notebook_label = self.target_label.full_text()
        else:
            self._notebook_label = self.notebook_combo.currentText()
        # Read once: a change of the setting takes effect at the next import.
        self._review_first = self._prefs is None or self._prefs.get(REVIEW_IMPORTS)
        self._batch = len(self._pdfs) > 1
        self._batch_total = len(self._pdfs) + len(self._not_pdfs)
        self._queue = list(self._pdfs)
        self._batch_cancelled = False
        self._saved, self._skipped = [], []
        self._failed = [(path.name, why_not(path)) for path in self._not_pdfs]
        self._set_status("", error=False)
        self.cancel_button.setEnabled(True)
        self._show_progress(True)
        self._read_next()

    @Slot()
    def cancel_import(self) -> None:
        """Stop: the file being read and, in a batch, the rest. Nothing is kept, except
        the notes a batch with no review has already saved."""
        if not self.is_importing():
            return
        self._batch_cancelled = True
        self._queue.clear()
        self._runner.cancel()
        self.cancel_button.setEnabled(False)
        self.stage_label.setText("Cancelling…")

    def shutdown(self) -> None:
        """Cancel a running import and wait for its thread to end. A draft read just
        before, and a batch's drafts still waiting for review, are thrown away."""
        self._queue.clear()
        self._runner.shutdown()
        self._discard_drafts()
        self._reviewing = None

    # Worker signals (queued onto the UI thread)

    @Slot(str, int, int)
    def _on_progress(self, stage: str, done: int, total: int) -> None:
        if self._runner.cancel_requested:
            return  # keep showing "Cancelling…"
        self.progress_bar.setValue(progress_percent(stage, done, total))
        self.stage_label.setText(progress_text(stage, done, total))
        if self._batch:
            index = self._read_position() - 1
            self.batch_bar.setValue(batch_percent(index, len(self._pdfs), stage, done, total))

    @Slot(object)
    def _on_succeeded(self, draft: ImportDraft | ImportOutcome) -> None:
        self.progress_bar.setValue(100)
        if isinstance(draft, ImportOutcome):
            self._outcome = draft  # told once the thread has ended
            return
        if self._batch:
            assert self._reading is not None
            self._drafts.append((self._reading, draft))
            return
        self.drafted.emit(PendingImport(draft, self._notebook, self._notebook_label))

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        if self._batch:
            assert self._reading is not None
            self._failed.append((self._reading.name, message))
            return
        self._set_status(message, error=True)

    @Slot()
    def _on_cancelled(self) -> None:
        self._set_status(CANCELLED_MESSAGE, error=False)

    @Slot()
    def _on_thread_finished(self) -> None:
        self._reading = None
        outcome, self._outcome = self._outcome, None
        if outcome is not None and self._batch:
            self._add_saved(outcome)
        if self._batch and not self._batch_cancelled and self._queue:
            self._read_next()  # the next file, on a new thread
            return
        self._show_progress(False)
        if outcome is not None and not self._batch:
            self.show_saved(outcome)
        elif self._batch:
            if self._saved or (not self._review_first and not self._batch_cancelled):
                self._finish_batch()
                self.batch_finished.emit()
            elif self._batch_cancelled:
                self._discard_drafts()
                self._batch = False
                self._set_status(CANCELLED_MESSAGE, error=False)
            else:
                self._review_count = len(self._drafts)
                self._review_position = 0
                self._review_next()
        self._update_controls()

    # The batch

    def _read_next(self) -> None:
        path = self._queue.pop(0)
        self._reading = path
        self.progress_bar.setValue(0)
        self.stage_label.setText("Opening the file")
        if self._batch:
            position, count = self._read_position(), len(self._pdfs)
            self.batch_label.setText(batch_file_text(position, count, path.name))
            self.batch_bar.setValue(round(100 * (position - 1) / count))
        keep = self._prefs.removed_kept() if self._prefs is not None else frozenset()
        if self._review_first:
            task = read_task(path, self._library_dir, self._read_fn, keep)
        else:
            task = import_task(
                path,
                self._notebook,
                self._db_path,
                self._library_dir,
                self._read_fn,
                self.save_fn,
                keep,
            )
        self._runner.start(task)
        self._update_controls()

    def _read_position(self) -> int:
        """The file being read, counted from 1."""
        return len(self._pdfs) - len(self._queue)

    def _review_next(self) -> None:
        """Hand on the next draft for review, or sum the batch up after the last."""
        if not self._drafts:
            self._finish_batch()
            return
        path, draft = self._drafts.pop(0)
        self._reviewing = path
        self._review_position += 1
        self._update_controls()
        self.drafted.emit(
            PendingImport(
                draft,
                self._notebook,
                self._notebook_label,
                self._review_position,
                self._review_count,
            )
        )

    def _finish_batch(self) -> None:
        self._reviewing = None
        self._batch = False
        saved = self._saved
        text = batch_summary(
            self._batch_total,
            saved,
            self._skipped,
            self._failed,
            reviewed=self._review_first,
            cancelled=self._batch_cancelled,
        )
        if saved:
            self._clear_files()
            self.refresh_notebooks(select_id=saved[-1].note.notebook_id)
        else:
            self.refresh_notebooks()
        self._set_status(text, error=not saved)
        self._update_controls()
        if saved:
            self.open_button.show()
            self.open_button.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _open_first_saved(self) -> None:
        if self._saved:
            note = self._saved[0].note
            self.open_requested.emit(note.notebook_id, note.id)

    def _discard_drafts(self) -> None:
        drafts, self._drafts = self._drafts, []
        for _path, draft in drafts:
            draft.discard()

    # Helpers

    def _busy(self) -> bool:
        return self.is_importing() or self._reviewing is not None

    def _clear_files(self) -> None:
        self._pdfs, self._not_pdfs = [], []
        self.file_label.setText("No file chosen")
        self.file_label.setToolTip("")
        self._auto_name = ""
        self.notebook_name.clear()

    def _selected_notebook_id(self) -> int | None:
        data = self.notebook_combo.currentData()
        return data if isinstance(data, int) else None

    def _chosen_notebook(self) -> int | str | None:
        """The notebook's id, the new notebook's name, or None if none is chosen or no
        name is given."""
        if self._target is not None:
            return self._target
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
        for widget in (self.batch_label, self.batch_bar):
            widget.setVisible(visible and self._batch)

    def _set_status(self, text: str, *, error: bool) -> None:
        self.open_button.hide()  # it belongs to a batch's summary, shown after this
        self.status_label.setText(text)
        self.status_label.setProperty("role", "error" if error else "")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        self.status_label.setVisible(bool(text))

    @Slot()
    def _update_controls(self) -> None:
        busy = self._busy()
        asking = self._target is None
        chosen = self.notebook_combo.currentIndex() >= 0
        new = chosen and self._selected_notebook_id() is None
        self.target_label.setVisible(not asking)
        self.notebook_combo.setVisible(asking)
        self.notebook_name.setVisible(asking and new)
        for widget in (
            self.choose_button,
            self.notebook_combo,
            self.notebook_name,
            self.back_button,
        ):
            widget.setEnabled(not busy)
        ready = bool(self._pdfs) and self._chosen_notebook() is not None
        self.import_button.setEnabled(ready and not busy)


def _notebook_name_for(pdfs: Sequence[Path]) -> str:
    """A new notebook's name from the PDFs: the one PDF's name, or the folder they all
    came from (a course or a week), else the first PDF's name."""
    if len(pdfs) > 1:
        folders = {path.parent for path in pdfs}
        if len(folders) == 1 and pdfs[0].parent.name:
            return pdfs[0].parent.name
    return pdfs[0].stem
