"""The import form: choose or drop files (PDF, PowerPoint or Word, task 8.5) for a notebook, and
watch them being read. "PDFs" in the names and comments here are any of these files.

It is a pop-up over the open notebook (task 9.29, ``docs/design/Import — Pop-up.svg``), one
for the whole run of the app: the window opens it again with ``show_popup(..., keep=True)``.
It has one size: Import keeps its place, and the room on its left holds the progress, a
message or a batch's summary, which scrolls if it is longer. File names are shown by their
length, so that they never take more than their two lines.

Closing it with its button during an import is the same as Cancel. Escape and a click outside
do nothing then, nor on a batch's summary, so that neither is lost by accident (``dismiss``).

An import starts inside a notebook (task 8.32), the one seen behind the pop-up, so it is not
named (``import_into``). Getting started is the exception, as nothing is imported into it:
from there ``ask_notebook`` says so, and shows a list to pick a real notebook from, or to name
a new one.

With "Review before saving" on, reading ends in a draft for the review screen
(``drafted``), which saves it. With it off (the default), each PDF is read and saved in one
go and there is no review: ``imported`` follows for each note, and ``batch_finished`` once
several PDFs are done.

Several PDFs (task 7.11) make a batch: one notebook for all of them, read one after another
in natural order of their names ("Lecture 2" before "Lecture 10"), each draft then reviewed
in turn ("File 2 of 5"). A file that cannot be read does not stop the others; it is listed
with its reason when the batch ends, and "Open first note" (task 8.24) opens the first note
saved. Cancel while reading stops the batch and keeps nothing. With no review each file is
saved as soon as it is read, so Cancel keeps the notes already saved, and the summary says so.

With ``AppSettings`` (task 5.2) the import follows the cleanup toggles (an item type that is
off stays in the note, still listed for review)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QMimeData, QRect, QSize, Qt, Signal, Slot
from PySide6.QtGui import QFontMetrics, QKeyEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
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
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.tips import read_notice
from notes_helper.ui.icons import icon
from notes_helper.ui.library.import_worker import (
    PendingImport,
    ReadFunction,
    SaveFunction,
    WorkerRunner,
    import_task,
    read_task,
)
from notes_helper.ui.library.notebook_field import NEW_NOTEBOOK_LABEL, NotebookBox
from notes_helper.ui.overlay import Popup
from notes_helper.ui.settings.store import REVIEW_IMPORTS, AppSettings
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

CANCELLED_MESSAGE: Final = "Import cancelled. Nothing was saved."
NOT_SAVED_MESSAGE: Final = "The note was not saved. Import the file again to review it again."
CROP_BACK_TEXT: Final = "If something is missing, crop it from a note's original PDF."
COPY_BACK_TEXT: Final = "If something is missing, copy it from a note's original file."
NO_FILE_TEXT: Final = "No file chosen"
GUIDE_TITLE: Final = "Nothing can be imported into Getting started"
GUIDE_PICK_TEXT: Final = (
    "It is a practice notebook. Choose one of your notebooks, or make a new one."
)
GUIDE_NEW_TEXT: Final = "A new notebook with this name will be made for it."
WIDTH: Final = 640  # the pop-up's, in every window
_SIDE: Final = 28  # its margins
_FILES_PAD: Final = 20  # inside the drop zone
FILES_WIDTH: Final = WIDTH - 2 * (1 + _SIDE + 2 + _FILES_PAD)  # and the two borders
FILES_LINES: Final = 2  # what the names of the files may take
SAY_HEIGHT: Final = 84  # beside Import: the progress, a message or the summary
BUTTON_WIDTH: Final = 134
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


def files_text(names: Sequence[str], what: str, fits: Callable[[str], bool]) -> str:
    """The file line: the one file's name, or how many files and as many of their names as
    fit, then how many more."""
    if len(names) == 1:
        return names[0]
    head = f"{len(names)} {what}"
    for shown in range(len(names), 0, -1):
        more = len(names) - shown
        text = f"{head}: {', '.join(names[:shown])}" + (f" and {more} more" if more else "")
        if fits(text):
            return text
    return head


def shorten_words(text: str, metrics: QFontMetrics, width: int) -> str:
    """``text`` with any word too long for a line (a file's name) cut in its middle: a label
    only breaks lines between words."""
    return re.sub(
        r"\S+",
        lambda word: metrics.elidedText(word[0], Qt.TextElideMode.ElideMiddle, width),
        text,
    )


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


class FilesLabel(QLabel):
    """The files chosen, on two lines at most whatever their names are. The tooltip has them
    all, whole."""

    def __init__(self) -> None:
        super().__init__(NO_FILE_TEXT)
        self._paths: list[Path] = []
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setFixedWidth(FILES_WIDTH)
        self._refresh()

    def set_paths(self, paths: Sequence[Path]) -> None:
        self._paths = list(paths)
        self._refresh()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._refresh()

    def fits(self, text: str) -> bool:
        flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
        metrics = self.fontMetrics()
        used = metrics.boundingRect(QRect(0, 0, FILES_WIDTH, 10_000), flags, text)
        room = metrics.height() + (FILES_LINES - 1) * metrics.lineSpacing()
        return used.height() <= room and used.width() <= FILES_WIDTH

    def _refresh(self) -> None:
        metrics, paths = self.fontMetrics(), self._paths
        self.setFixedHeight(FILES_LINES * metrics.lineSpacing() + 2)
        if not paths:
            self.setText(NO_FILE_TEXT)
            self.setToolTip("")
            return
        # A long name keeps its start and its end, with room for "and 12 more" beside it.
        room = FILES_WIDTH
        if len(paths) > 1:
            room -= metrics.horizontalAdvance(f" and {len(paths)} more,")
        middle = Qt.TextElideMode.ElideMiddle
        names = [metrics.elidedText(path.name, middle, room) for path in paths]
        what = "PDFs" if all(is_pdf(path) for path in paths) else "files"
        self.setText(files_text(names, what, self.fits))
        self.setToolTip("\n".join(str(path) for path in paths))


class BatchLabel(QLabel):
    """ "File 2 of 5: Lecture 2.pdf" on one line, a long name cut in its middle."""

    def __init__(self) -> None:
        super().__init__()
        self._file = (0, 0, "")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(320)

    def set_file(self, position: int, count: int, name: str) -> None:
        self._file = (position, count, name)
        self._refresh()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        position, count, name = self._file
        metrics = self.fontMetrics()
        room = self.width() - metrics.horizontalAdvance(batch_file_text(position, count, ""))
        shown = metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, max(room, 1))
        self.setText(batch_file_text(position, count, shown))
        self.setToolTip(name if shown != name else "")


class MessageArea(QScrollArea):
    """The message beside Import. Longer than its room it scrolls, with the keyboard too."""

    def __init__(self, label: QLabel) -> None:
        super().__init__()
        self.setObjectName("importMessage")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Import message")
        self.setWidget(label)
        self._label = label
        self.verticalScrollBar().rangeChanged.connect(self._on_range)
        self._on_range(0, 0)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # Whole lines only: a line cut in half looks like a fault.
        line = self._label.fontMetrics().lineSpacing()
        self.setFixedHeight(SAY_HEIGHT // line * line)
        # Text set while this was hidden did not size the label: do it now, or a long message
        # is cut off with nothing to scroll.
        QApplication.sendEvent(self, QEvent(QEvent.Type.LayoutRequest))

    def _on_range(self, _low: int, high: int) -> None:
        # In the Tab order only when there is something to scroll to.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if high else Qt.FocusPolicy.NoFocus)


class ImportScreen(Popup):
    """Choose files (button or drop), choose a notebook, read them with progress and Cancel.

    Reading runs on its own thread (``WorkerRunner``), so the window never waits on it.
    When it ends, ``drafted`` hands a ``PendingImport`` on for review; the review screen
    then saves it, or throws it away, and the window calls ``show_saved()`` or
    ``show_not_saved()``. Call ``shutdown()`` before the form goes away: it cancels a
    running import and waits for its thread to end.

    In a batch (several PDFs) every file is read first, then each draft goes to ``drafted``
    in turn: ``show_saved()`` or ``show_not_saved()`` hands on the next one, and after the
    last the status sums the batch up, with "Open first note" under it if a note was saved
    (``open_requested``). A new notebook is made by the first note saved, and
    the rest go into it.

    With "Review before saving" off, the same worker saves each PDF as it is read, and
    ``imported`` comes with no ``drafted`` before it. A batch emits ``imported`` for each
    note while the rest are still being read. Any batch ends with ``batch_finished``. Without
    ``AppSettings`` every import is reviewed.

    The student closes it with ``close_requested``, never ``rejected``: the window closes it,
    and gives the note its place and focus back.
    """

    drafted = Signal(object)  # PendingImport, once the PDF is read
    imported = Signal(object)  # ImportOutcome, once the note is saved
    batch_finished = Signal()  # a batch is done, reviewed or not, and its summary is ready
    open_requested = Signal(int, int)  # notebook id, note id: "Open first note" after a batch
    close_requested = Signal()  # closed by the student, with no import running any more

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
        self._closing = False  # closed during an import: it closes once that has stopped
        self._shows_summary = False  # of a batch: not to be closed by accident
        self._auto_name = ""  # the notebook name filled in from the PDF, until edited
        self._notebook: int | str = ""  # what the running import was started with
        self._notebook_label = ""
        self._runner = WorkerRunner(self, abandon=_discard_draft)
        self._runner.progressed.connect(self._on_progress)
        self._runner.succeeded.connect(self._on_succeeded)
        self._runner.failed.connect(self._on_failed)
        self._runner.cancelled.connect(self._on_cancelled)
        self._runner.finished.connect(self._on_thread_finished)

        self._build()
        theme_signal().changed.connect(self._restyle)
        self._restyle()
        self.refresh_notebooks()
        self._show_progress(False)
        self._update_controls()

    def _build(self) -> None:
        self.setFixedWidth(WIDTH)
        title = QLabel("Import a lecture")
        title.setProperty("role", "popupTitle")
        intro = QLabel(
            "Turn a PDF, PowerPoint or Word file into an editable tree of notes. The original "
            "file is kept."
        )
        intro.setWordWrap(True)
        intro.setProperty("role", "muted")
        # The size of the one in Settings: easy to hit
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconRound")
        set_icon(self.close_button, "close", "text")
        self.close_button.setIconSize(QSize(22, 22))
        self.close_button.setFixedSize(48, 48)
        self.close_button.setToolTip("Close")
        self.close_button.setAccessibleName("Close")
        self.close_button.clicked.connect(self.leave)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 16 - _SIDE, 0)  # nearer to the corner than the rest
        top.addWidget(title, 1)
        top.addWidget(self.close_button)

        body = QVBoxLayout(self)
        body.setContentsMargins(_SIDE, 14, _SIDE, 24)
        body.setSpacing(0)
        body.addLayout(top)
        body.addWidget(intro)
        body.addSpacing(14)
        body.addWidget(self._build_files())
        body.addSpacing(18)
        body.addWidget(self._build_guide_box())
        body.addLayout(self._build_actions())

    def _build_files(self) -> QFrame:
        self.drop_hint = QLabel("Drop one or more files anywhere on this window, or")
        self.drop_hint.setProperty("role", "muted")
        self.choose_button = QPushButton("Choose files…")
        self.choose_button.setObjectName("importChoose")
        self.choose_button.setToolTip("Pick one or more PDF, PowerPoint or Word files to import")
        self.choose_button.clicked.connect(self.choose_pdf)
        self.file_label = FilesLabel()
        self.file_label.setObjectName("importFile")
        pick_row = QHBoxLayout()
        pick_row.addWidget(self.drop_hint)
        pick_row.addWidget(self.choose_button)
        pick_row.addStretch()
        drop_zone = QFrame()
        drop_zone.setProperty("role", "dropzone")
        zone = QVBoxLayout(drop_zone)
        zone.setContentsMargins(_FILES_PAD, 14, _FILES_PAD, 8)
        zone.setSpacing(8)
        zone.addLayout(pick_row)
        zone.addWidget(self.file_label)
        return drop_zone

    def _build_guide_box(self) -> QWidget:
        """From Getting started: that nothing goes into it, and the notebook to use."""
        self.guide_icon = QLabel()
        self.guide_icon.setFixedSize(20, 20)
        guide_title = QLabel(GUIDE_TITLE)
        guide_title.setObjectName("importGuideTitle")
        self.guide_text = QLabel(GUIDE_PICK_TEXT)
        self.guide_text.setProperty("role", "muted")
        self.guide_text.setWordWrap(True)
        self.notebook_box = NotebookBox()
        self.notebook_combo = self.notebook_box.combo
        self.notebook_combo.currentIndexChanged.connect(self._update_controls)
        self.notebook_name = self.notebook_box.name_field
        self.notebook_name.textChanged.connect(self._update_controls)
        self.notebook_name.returnPressed.connect(self.start_import)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(guide_title)
        texts.addWidget(self.guide_text)
        texts.addSpacing(6)
        texts.addWidget(self.notebook_box)
        box = QFrame()
        box.setObjectName("importGuideBox")
        row = QHBoxLayout(box)
        row.setContentsMargins(14, 12, 16, 14)
        row.setSpacing(10)
        row.addWidget(self.guide_icon, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(texts, 1)
        self.guide_box = QWidget()  # with the gap under it, which goes when it does
        self.guide_box.setObjectName("importGuide")
        around = QVBoxLayout(self.guide_box)
        around.setContentsMargins(0, 0, 0, 16)
        around.addWidget(box)
        return self.guide_box

    def _build_actions(self) -> QHBoxLayout:
        """Import, which never moves, and on its left what there is to say."""
        # A batch: which file, and how far through all of them; then the one being read
        self.batch_label = BatchLabel()
        self.batch_label.setObjectName("importBatch")
        self.batch_bar = QProgressBar()
        self.batch_bar.setAccessibleName("All files")
        self.stage_label = QLabel()
        self.stage_label.setProperty("role", "muted")
        self.progress_bar = QProgressBar()
        self.progress_bar.setAccessibleName("This file")
        for bar in (self.batch_bar, self.progress_bar):
            bar.setRange(0, 100)
            bar.setTextVisible(False)
        self.status_label = QLabel()
        self.status_label.setObjectName("importStatus")
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.message_area = MessageArea(self.status_label)
        self.message_area.hide()
        say = QWidget()
        say.setObjectName("importSay")
        say.setFixedHeight(SAY_HEIGHT)
        said = QVBoxLayout(say)
        said.setContentsMargins(0, 0, 0, 0)
        said.setSpacing(6)
        said.addWidget(self.batch_label)
        said.addWidget(self.batch_bar)
        said.addWidget(self.stage_label)
        said.addWidget(self.progress_bar)
        said.addWidget(self.message_area)
        said.addStretch()

        self.import_button = QPushButton("Import")
        self.import_button.setProperty("role", "primary")
        self.import_button.clicked.connect(self.start_import)
        # Under Import, not in its place: a double click on Import must not cancel.
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setProperty("role", "danger")
        self.cancel_button.clicked.connect(self.cancel_import)
        self.open_button = QPushButton("Open first note")
        self.open_button.setProperty("role", "primary")
        self.open_button.setToolTip("Open the first note imported")
        self.open_button.clicked.connect(self._open_first_saved)
        self.open_button.hide()
        buttons = QVBoxLayout()
        buttons.setSpacing(8)
        for button in (self.import_button, self.cancel_button, self.open_button):
            buttons.addWidget(button)
        buttons.addStretch()
        row = QHBoxLayout()
        row.setSpacing(24)
        row.addWidget(say, 1)
        row.addLayout(buttons)
        return row

    def _restyle(self) -> None:
        self.guide_icon.setPixmap(icon("info", current_tokens().accent, 20).pixmap(20, 20))

    # The pop-up

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        # One width for the three, so that Import stays put when another shows under it.
        buttons = (self.import_button, self.cancel_button, self.open_button)
        width = max(BUTTON_WIDTH, *(button.sizeHint().width() for button in buttons))
        for button in buttons:
            button.setFixedWidth(width)

    def preferred_size(self, window: QSize) -> QSize:
        layout = self.layout()
        height = self.sizeHint().height()
        if layout is not None and layout.hasHeightForWidth():
            height = layout.totalHeightForWidth(WIDTH)
        return QSize(WIDTH, height).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        """The widget to go on with."""
        if not self.open_button.isHidden():
            return self.open_button
        if not self.cancel_button.isHidden() and self.cancel_button.isEnabled():
            return self.cancel_button
        if self.import_button.isEnabled():
            return self.import_button
        if self._busy():
            return self
        if self._pdfs and self._target is None:
            return self.notebook_box.focus_box()
        return self.choose_button

    def take_focus(self) -> None:
        """The keyboard to what comes next, if the form is on show."""
        if self.isVisible() and not self.finished:
            self.initial_focus().setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
            return
        super().keyPressEvent(event)

    def enter_pressed(self) -> None:
        self.start_import()

    def clicked_outside(self) -> None:
        self.dismiss()

    def dismiss(self) -> None:
        """Escape, or a click outside: close, but never stop an import or lose the summary of
        a batch, as either is easily done by accident."""
        if not self._busy() and not self._shows_summary:
            self.close_requested.emit()

    @Slot()
    def leave(self) -> None:
        """The close button. During an import it is the same as Cancel, and the pop-up closes
        once the import has stopped; notes that a batch had already saved are summed up
        first."""
        if self.is_importing():
            self._closing = True
            self.cancel_import()
        else:
            self.close_requested.emit()

    def start_over(self) -> None:
        """Nothing chosen and nothing said, as it opens (not during an import)."""
        if not self._busy():
            self._clear_files()
            self._set_status("", error=False)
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
    def more_reviews(self) -> bool:
        """Another draft of the batch follows the review open now."""
        return bool(self._drafts)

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

    @property
    def target_notebook(self) -> int | None:
        """The notebook imports go into, or None while the student picks one."""
        return self._target

    def import_into(self, notebook_id: int) -> None:
        """Import into ``notebook_id`` (not during an import)."""
        if not self._busy():
            self._target = notebook_id
            self.refresh_notebooks()

    def ask_notebook(self) -> None:
        """From Getting started: show the list to pick a notebook from, with none picked yet,
        or a new one's name if there are no notebooks (not during an import)."""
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
        unchosen = select_id is None and self.notebook_combo.currentIndex() < 0
        unchosen = unchosen and self.notebook_combo.count() > 0
        current = select_id if select_id is not None else self.notebook_box.notebook_id()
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
        self.notebook_box.sync()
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
        self.file_label.set_paths(pdfs)
        if self.notebook_name.text() in ("", self._auto_name):
            self._auto_name = _notebook_name_for(pdfs)
            self.notebook_name.setText(self._auto_name)
        if others:
            self._set_status(left_out_files_text(others), error=True)
        else:
            self._set_status("", error=False)
        self._update_controls()
        self.take_focus()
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
            book = self._repo.get_notebook(self._target)
            self._notebook_label = book.name if book is not None else ""  # the save says so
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
        self.take_focus()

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
        self._closing = False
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
        if self._batch_cancelled:  # Cancel came just as the file was read
            draft.discard()
            self._on_cancelled()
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
            elif self._batch_cancelled:
                self._discard_drafts()
                self._batch = False
                self._set_status(CANCELLED_MESSAGE, error=False)
            else:
                self._review_count = len(self._drafts)
                self._review_position = 0
                self._review_next()
        self._update_controls()
        closing, self._closing = self._closing, False
        if closing and not self.finished and not self._busy() and not self._shows_summary:
            self.close_requested.emit()
        else:
            self.take_focus()

    # The batch

    def _read_next(self) -> None:
        path = self._queue.pop(0)
        self._reading = path
        self.progress_bar.setValue(0)
        self.stage_label.setText("Opening the file")
        if self._batch:
            position, count = self._read_position(), len(self._pdfs)
            self.batch_label.set_file(position, count, path.name)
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
        self._shows_summary = True
        self._update_controls()
        self.open_button.setVisible(bool(saved))
        self.take_focus()
        self.batch_finished.emit()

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
        self.file_label.set_paths([])
        self._auto_name = ""
        self.notebook_name.clear()

    def _chosen_notebook(self) -> int | str | None:
        """The notebook's id, the new notebook's name, or None if none is chosen or no
        name is given."""
        if self._target is not None:
            return self._target
        if self.notebook_combo.currentIndex() < 0:
            return None
        selected = self.notebook_box.notebook_id()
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
        self._shows_summary = False
        room = WIDTH - 2 * _SIDE - 24 - BUTTON_WIDTH - 16  # beside Import and a scroll bar
        self.status_label.setText(shorten_words(text, self.status_label.fontMetrics(), room))
        self.status_label.setProperty("role", "error" if error else "")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        self.message_area.setVisible(bool(text))
        self.message_area.verticalScrollBar().setValue(0)

    @Slot()
    def _update_controls(self) -> None:
        busy = self._busy()
        asking = self._target is None
        self.guide_box.setVisible(asking)
        new = self.notebook_box.is_new()
        self.guide_text.setText(GUIDE_NEW_TEXT if new else GUIDE_PICK_TEXT)
        for widget in (self.choose_button, self.notebook_box):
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
