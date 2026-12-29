"""Import one file into a notebook: read it into a draft, let the student review it, save.
Must not import Qt.

``read_file()`` reads a PDF, or a PowerPoint or Word file (task 8.5, ``office/``). For a PDF it
extracts, cleans and builds the tree into an ``ImportDraft``: nothing is in
the database yet, and the draft's pictures wait in a staging folder under ``.importing/``.
The student reviews it (``ImportDraft.review``, see ``review.py``) and restores what should
not have been removed. ``save_draft()`` then saves the note, or ``ImportDraft.discard()``
throws the draft away. ``import_file()`` does both steps at once, with no review.

Saving is all or nothing. Until the transaction that saves the note commits, nothing of it
is left behind: cancelling or failing at any step rolls the database back and deletes every
file the save wrote (the copies of the pictures and the original, a notebook created for it).
The draft is kept, so saving can be tried again.

Files live in the library folder, next to the database:

- ``notes/<note id>/source.pdf`` (or ``.pptx``, ``.docx``): the original, copied as it is
  (``Note.source_file``)
- ``notes/<note id>/images/``: the pictures of its image nodes (``Node.image_path``). Only
  pictures the note uses are copied; those of items still left out are not.

Both paths are stored relative to the library folder, with forward slashes, so the folder
can be moved or backed up as a whole. ``library_path()`` turns one back into a full path.
"""

from __future__ import annotations

import contextlib
import shutil
import tempfile
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from notes_helper.core.model import Note
from notes_helper.core.source_file import PPTX, can_import, is_pdf, suffix, why_not
from notes_helper.core.versions import IMPORTED_NAME
from notes_helper.db.files import FILES_LOCK, NOTES_DIR
from notes_helper.db.files import STAGING_DIR as STAGING_DIR  # re-exported
from notes_helper.db.repository import Repository
from notes_helper.importer.build import DraftNode
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract, is_scan
from notes_helper.importer.items import SCANNED_MESSAGE
from notes_helper.importer.ocr import Reader, read_picture
from notes_helper.importer.office.outline import OutlineReview
from notes_helper.importer.office.package import OfficeError
from notes_helper.importer.office.reader import read_outline
from notes_helper.importer.review import Review
from notes_helper.importer.scan import read_scanned_pages

Stage = Literal["opening", "reading", "slides", "recognising", "cleaning", "building", "saving"]
ImportProgress = Callable[[Stage, int, int], None]
"""``progress(stage, done, total)``: pages or slides read so far, or nodes saved so far.
``read_file()`` reports, for a PDF, reading, recognising (only for pages that need OCR),
cleaning and building; for a PowerPoint file slides, and for a Word file opening;
``save_draft()`` reports saving."""

SOURCE_NAME: Final = "source"  # the kept original, with its own ending
IMAGES_DIR_NAME: Final = "images"
SAVE_REPORT_EVERY: Final = 25  # nodes saved between two "saving" progress reports

MISSING_MESSAGE: Final = "This file could not be found. It may have been moved or deleted."
PASSWORD_MESSAGE: Final = (
    "This PDF is protected by a password, so it cannot be imported. "
    "Save a copy without the password and import that instead."
)
DAMAGED_MESSAGE: Final = (
    "This file could not be read as a PDF. It may be damaged, or not be a PDF at all."
)
EMPTY_MESSAGE: Final = "No text was found in this PDF, so there is nothing to import."
OFFICE_PASSWORD_MESSAGE: Final = (
    "This file is protected by a password, so it cannot be imported. "
    "Save a copy without the password and import that instead."
)
OFFICE_DAMAGED_MESSAGE: Final = (
    "This file could not be read as a {program} file. It may be damaged, or be another kind "
    "of file with its name changed."
)
OFFICE_EMPTY_MESSAGE: Final = (
    "No text or pictures were found in this file, so there is nothing to import."
)


class ImportCancelledError(Exception):
    """The student cancelled the import. Nothing of it was kept."""


class PdfImportError(Exception):
    """The file cannot be imported. ``str(error)`` is a message for the student."""


@dataclass(frozen=True)
class ImportOutcome:
    note: Note
    notebook_name: str
    pages: int  # or slides; 0 for a Word file, which has no fixed pages
    nodes: int
    # Items left out (watermarks, page numbers, ...) and not restored. The pictures of pages
    # read with OCR, and text hidden under them, are not counted: ``read`` covers those pages.
    removed: int
    read: int = 0  # pages whose text was read from their picture (task 8.4)


@dataclass
class ImportDraft:
    """A file read into a tree, not saved yet. ``discard()`` it when it is not saved."""

    path: Path  # the file itself, where the student has it
    pages: int  # or slides; 0 for a Word file, whose nodes then get no page
    review: Review | OutlineReview
    staging: Path  # this draft's own folder under ``.importing/``; its pictures are in it

    @property
    def title(self) -> str:
        """The note's title: see ``_title``."""
        return _title(self.review.nodes, self.path)

    def discard(self) -> None:
        """Delete the draft's staged files. Safe to call more than once."""
        shutil.rmtree(self.staging, ignore_errors=True)
        _remove_if_empty(self.staging.parent)


def library_path(library_dir: Path, stored: str) -> Path:
    """The full path of a ``source_file`` or ``image_path`` stored by the import."""
    return library_dir / Path(stored)


def import_file(
    path: Path,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    *,
    progress: ImportProgress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    reader: Reader = read_picture,
) -> ImportOutcome:
    """Read and save ``path`` as a new note in one go, with nothing restored. See
    ``read_file()`` and ``save_draft()``; the draft is discarded either way."""
    draft = read_file(
        path, library_dir, progress=progress, is_cancelled=is_cancelled, reader=reader
    )
    try:
        return save_draft(
            draft, repo, notebook, library_dir, progress=progress, is_cancelled=is_cancelled
        )
    finally:
        draft.discard()


def read_file(
    path: Path,
    library_dir: Path,
    *,
    progress: ImportProgress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    keep: Collection[str] = (),
    reader: Reader = read_picture,
) -> ImportDraft:
    """Read the PDF, PowerPoint or Word file ``path`` into a draft for review. Nothing is saved:
    only the draft's pictures are written, to a staging folder in ``library_dir``.

    ``keep`` names removal reasons (``RemovedReason``: "watermark", "header", ...) whose
    items stay in the note, as if restored: still listed on the review screen, so they can
    be removed again (the import's cleanup settings, task 5.2).

    Pages of a PDF with no text of their own (scans) are read with OCR, by ``reader``.

    ``is_cancelled`` is asked between pages and steps, and often while a page is read by
    OCR; once it returns True reading stops and raises ``ImportCancelledError``. Raises
    ``PdfImportError`` with a friendly message
    for a missing, protected, damaged or empty file, one of another type, or a PDF with no
    text even in its pictures. On any error no file is left.
    """
    report: ImportProgress = progress or (lambda stage, done, total: None)
    check = _checker(is_cancelled)
    if not can_import(path):
        raise PdfImportError(why_not(path))
    if not path.is_file():
        raise PdfImportError(MISSING_MESSAGE)
    check()
    staging_root = library_dir / STAGING_DIR
    with FILES_LOCK:  # the clean-up at the start may be removing the empty folder
        staging_root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="import-", dir=staging_root))
    image_dir = staging / IMAGES_DIR_NAME
    review: Review | OutlineReview
    try:
        if is_pdf(path):
            review, pages = _read_pdf(path, image_dir, report, check, keep, reader)
        else:
            review, pages = _read_office(path, image_dir, report, check, keep)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        _remove_if_empty(staging_root)
        raise
    return ImportDraft(path=path, pages=pages, review=review, staging=staging)


def save_draft(
    draft: ImportDraft,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    *,
    progress: ImportProgress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> ImportOutcome:
    """Save ``draft`` as a new note, as the student left it in review.

    ``notebook`` is the id of an existing notebook, or the name of a new notebook to create
    with the note (it is not created if the save does not finish). ``is_cancelled`` is
    asked between saved nodes; once it returns True the save stops and raises
    ``ImportCancelledError``. On a cancel or an error nothing is left in the database or
    the library folder, and the draft is unchanged. The draft is not discarded.
    """
    report: ImportProgress = progress or (lambda stage, done, total: None)
    return _save(draft, repo, notebook, library_dir, report, _checker(is_cancelled))


def _checker(is_cancelled: Callable[[], bool] | None) -> Callable[[], None]:
    def check() -> None:
        if is_cancelled is not None and is_cancelled():
            raise ImportCancelledError()

    return check


def _read_pdf(
    pdf_path: Path,
    image_dir: Path,
    report: ImportProgress,
    check: Callable[[], None],
    keep: Collection[str] = (),
    reader: Reader = read_picture,
) -> tuple[Review, int]:
    def on_page(done: int, total: int) -> None:
        report("reading", done, total)
        check()

    try:
        extracted = extract(pdf_path, image_dir, progress=on_page, scans=True)
        extracted = read_scanned_pages(
            pdf_path,
            extracted,
            reader=reader,
            progress=lambda done, total: report("recognising", done, total),
            check=check,
        )
    except pdfium.PdfiumError as error:
        if getattr(error, "err_code", None) == raw.FPDF_ERR_PASSWORD:
            raise PdfImportError(PASSWORD_MESSAGE) from error
        raise PdfImportError(DAMAGED_MESSAGE) from error
    except FileNotFoundError as error:
        raise PdfImportError(MISSING_MESSAGE) from error
    if is_scan(extracted.pages):
        raise PdfImportError(SCANNED_MESSAGE)
    pages = len(extracted.pages)
    report("cleaning", 0, 1)
    check()
    cleaned = clean(extracted)
    report("building", 0, 1)
    check()
    review = Review(extracted, cleaned)
    if keep:
        review.restore_all(r for r in review.removed if r.reason in keep)
    if not review.nodes:
        raise PdfImportError(EMPTY_MESSAGE)
    check()
    return review, pages


def _read_office(
    path: Path,
    image_dir: Path,
    report: ImportProgress,
    check: Callable[[], None],
    keep: Collection[str] = (),
) -> tuple[OutlineReview, int]:
    def on_slide(done: int, total: int) -> None:
        report("slides", done, total)
        check()

    report("opening", 0, 1)
    try:
        outline = read_outline(path, image_dir, progress=on_slide, check=check)
    except OfficeError as error:
        if error.problem == "password":
            raise PdfImportError(OFFICE_PASSWORD_MESSAGE) from error
        program = "PowerPoint" if suffix(path) == PPTX else "Word"
        raise PdfImportError(OFFICE_DAMAGED_MESSAGE.format(program=program)) from error
    except FileNotFoundError as error:
        raise PdfImportError(MISSING_MESSAGE) from error
    review = OutlineReview(outline)
    review.restore_all(r for r in review.removed if r.reason in keep)
    if not review.nodes:
        raise PdfImportError(OFFICE_EMPTY_MESSAGE)
    check()
    return review, outline.slides


def _save(
    draft: ImportDraft,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    report: ImportProgress,
    check: Callable[[], None],
) -> ImportOutcome:
    nodes = draft.review.nodes
    total = sum(1 for top in nodes for _ in top.walk())
    note_dir: Path | None = None
    ids: dict[int, int] = {}  # database id of each saved draft node, by id() of the draft
    pictures: dict[str, Path] = {}  # file name in the note's images folder: staged file
    try:
        with repo.transaction():
            if isinstance(notebook, str):
                book = repo.create_notebook(notebook)
            else:
                found = repo.get_notebook(notebook)
                if found is None:
                    raise PdfImportError("That notebook no longer exists. Choose another one.")
                book = found
            note = repo.create_note(book.id, draft.title)
            note_dir = library_dir / NOTES_DIR / str(note.id)
            # A folder left by an earlier note with this id (deleted since) is not ours.
            shutil.rmtree(note_dir, ignore_errors=True)
            relative = Path(NOTES_DIR) / str(note.id)
            image_dir = relative / IMAGES_DIR_NAME

            report("saving", 0, total)
            for saved, (parent_id, position, node_draft) in enumerate(
                _in_order(nodes, ids), start=1
            ):
                check()
                image = None
                if node_draft.image_path is not None:
                    image = (image_dir / node_draft.image_path.name).as_posix()
                    pictures[node_draft.image_path.name] = node_draft.image_path
                node = repo.add_node(
                    note.id,
                    node_draft.type,
                    node_draft.content,
                    parent_id=parent_id,
                    position=position,
                    source_page=node_draft.source_page if draft.pages else None,
                    image_path=image,
                    marks=node_draft.marks,
                    graph=node_draft.graph,
                )
                ids[id(node_draft)] = node.id
                if saved % SAVE_REPORT_EVERY == 0 or saved == total:
                    report("saving", saved, total)
            check()

            # Last step: the files. If this fails, the transaction rolls back too. They are
            # copied, not moved, so the draft stays whole if the save does not finish.
            note_dir.mkdir(parents=True)
            source_name = SOURCE_NAME + suffix(draft.path)
            shutil.copyfile(draft.path, note_dir / source_name)
            if pictures:
                (note_dir / IMAGES_DIR_NAME).mkdir()
            for name, staged in pictures.items():
                shutil.copyfile(staged, note_dir / IMAGES_DIR_NAME / name)
            note = repo.update_note(note.id, source_file=(relative / source_name).as_posix())
            # The note as imported: the first of its history, named so it is never pruned.
            repo.add_version(note.id, name=IMPORTED_NAME)
    except BaseException:
        if note_dir is not None:
            shutil.rmtree(note_dir, ignore_errors=True)
        raise
    return ImportOutcome(
        note=note,
        notebook_name=book.name,
        pages=draft.pages,
        nodes=total,
        removed=_left_out_count(draft.review),
        read=sum(page.read for page in draft.review.pages),
    )


def _left_out_count(review: Review | OutlineReview) -> int:
    """The items left out, for the student: see ``ImportOutcome.removed``."""
    read = {page.number for page in review.pages if page.read}
    return sum(
        r.reason != "scanned_page" and not (r.reason == "hidden_text" and r.page in read)
        for r in review.left_out
    )


def _in_order(
    nodes: tuple[DraftNode, ...], ids: dict[int, int]
) -> Iterator[tuple[int | None, int, DraftNode]]:
    """``(parent id, position, node)`` for every node, parents before their children.
    A parent's id is looked up in ``ids`` (by ``id()`` of the draft) when its first child
    is reached, so the caller must record each node's id before asking for the next."""
    stack: list[tuple[DraftNode | None, int, DraftNode]] = [
        (None, i, node) for i, node in reversed(list(enumerate(nodes)))
    ]
    while stack:
        parent, position, node = stack.pop()
        yield (None if parent is None else ids[id(parent)]), position, node
        stack.extend((node, i, child) for i, child in reversed(list(enumerate(node.children))))


def _title(nodes: tuple[DraftNode, ...], path: Path) -> str:
    """The chapter's title, or the file name when the chapter has no text or there are several."""
    if len(nodes) > 1:
        return path.stem
    for top in nodes:
        text = " ".join(top.content.split())
        if text:
            return text
    return path.stem


def _remove_if_empty(folder: Path) -> None:
    # Not empty: another import is staging there. Or it is already gone.
    with contextlib.suppress(OSError):
        folder.rmdir()
