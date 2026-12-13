"""Import one PDF into a notebook: extract, clean, build the tree, save. Must not import Qt.

The import is all or nothing. Until the transaction that saves the note commits, nothing of
it is left behind: cancelling or failing at any step rolls the database back and deletes
every file the import wrote (images, the copy of the PDF, a notebook created for it).

Files live in the library folder, next to the database:

- ``notes/<note id>/source.pdf``: the copy of the original PDF (``Note.source_pdf``)
- ``notes/<note id>/images/``: the pictures of its image nodes (``Node.image_path``)

Both paths are stored relative to the library folder, with forward slashes, so the folder
can be moved or backed up as a whole. ``library_path()`` turns one back into a full path.

Images are first written to a staging folder under ``.importing/`` and moved into place
only once the note has its id.
"""

from __future__ import annotations

import contextlib
import shutil
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from notes_helper.core.model import Note
from notes_helper.db.repository import Repository
from notes_helper.importer.build import BuildResult, DraftNode, build_tree
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import SCANNED_MESSAGE, ScannedPdfError

Stage = Literal["reading", "cleaning", "building", "saving"]
ImportProgress = Callable[[Stage, int, int], None]
"""``progress(stage, done, total)``: pages read so far, or nodes saved so far."""

NOTES_DIR: Final = "notes"
STAGING_DIR: Final = ".importing"
SOURCE_PDF_NAME: Final = "source.pdf"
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


class ImportCancelledError(Exception):
    """The student cancelled the import. Nothing of it was kept."""


class PdfImportError(Exception):
    """The PDF cannot be imported. ``str(error)`` is a message for the student."""


@dataclass(frozen=True)
class ImportOutcome:
    note: Note
    notebook_name: str
    pages: int
    nodes: int
    removed: int  # items left out (watermarks, page numbers, ...), restorable in review


def library_path(library_dir: Path, stored: str) -> Path:
    """The full path of a ``source_pdf`` or ``image_path`` stored by the import."""
    return library_dir / Path(stored)


def import_pdf(
    pdf_path: Path,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    *,
    progress: ImportProgress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> ImportOutcome:
    """Import ``pdf_path`` as a new note.

    ``notebook`` is the id of an existing notebook, or the name of a new notebook to create
    with the note (it is not created if the import does not finish). ``is_cancelled`` is
    asked between pages and between saved nodes; once it returns True the import stops and
    raises ``ImportCancelledError``.

    Raises ``PdfImportError`` with a friendly message for a missing, scanned, protected or
    damaged PDF. Either way nothing is left in the database or the library folder.
    """
    report: ImportProgress = progress or (lambda stage, done, total: None)

    def check() -> None:
        if is_cancelled is not None and is_cancelled():
            raise ImportCancelledError()

    if not pdf_path.is_file():
        raise PdfImportError(MISSING_MESSAGE)
    check()
    staging_root = library_dir / STAGING_DIR
    staging_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="import-", dir=staging_root))
    try:
        built, pages = _read(pdf_path, staging / IMAGES_DIR_NAME, report, check)
        return _save(pdf_path, built, pages, repo, notebook, library_dir, staging, report, check)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        _remove_if_empty(staging_root)


def _read(
    pdf_path: Path,
    image_dir: Path,
    report: ImportProgress,
    check: Callable[[], None],
) -> tuple[BuildResult, int]:
    def on_page(done: int, total: int) -> None:
        report("reading", done, total)
        check()

    try:
        extracted = extract(pdf_path, image_dir, progress=on_page)
    except ScannedPdfError as error:
        raise PdfImportError(SCANNED_MESSAGE) from error
    except pdfium.PdfiumError as error:
        if getattr(error, "err_code", None) == raw.FPDF_ERR_PASSWORD:
            raise PdfImportError(PASSWORD_MESSAGE) from error
        raise PdfImportError(DAMAGED_MESSAGE) from error
    except FileNotFoundError as error:
        raise PdfImportError(MISSING_MESSAGE) from error
    pages = len(extracted.pages)
    report("cleaning", 0, 1)
    check()
    cleaned = clean(extracted)
    report("building", 0, 1)
    check()
    built = build_tree(cleaned)
    if not built.nodes:
        raise PdfImportError(EMPTY_MESSAGE)
    check()
    return built, pages


def _save(
    pdf_path: Path,
    built: BuildResult,
    pages: int,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    staging: Path,
    report: ImportProgress,
    check: Callable[[], None],
) -> ImportOutcome:
    total = sum(1 for top in built.nodes for _ in top.walk())
    note_dir: Path | None = None
    ids: dict[int, int] = {}  # database id of each saved draft node, by id() of the draft
    try:
        with repo.transaction():
            if isinstance(notebook, str):
                book = repo.create_notebook(notebook)
            else:
                found = repo.get_notebook(notebook)
                if found is None:
                    raise PdfImportError("That notebook no longer exists. Choose another one.")
                book = found
            note = repo.create_note(book.id, _title(built, pdf_path))
            note_dir = library_dir / NOTES_DIR / str(note.id)
            # A folder left by an earlier note with this id (deleted since) is not ours.
            shutil.rmtree(note_dir, ignore_errors=True)
            relative = Path(NOTES_DIR) / str(note.id)
            image_dir = relative / IMAGES_DIR_NAME

            report("saving", 0, total)
            for saved, (parent_id, position, draft) in enumerate(
                _in_order(built.nodes, ids), start=1
            ):
                check()
                image = None
                if draft.image_path is not None:
                    image = (image_dir / draft.image_path.name).as_posix()
                node = repo.add_node(
                    note.id,
                    draft.type,
                    draft.content,
                    parent_id=parent_id,
                    position=position,
                    source_page=draft.source_page,
                    image_path=image,
                )
                ids[id(draft)] = node.id
                if saved % SAVE_REPORT_EVERY == 0 or saved == total:
                    report("saving", saved, total)
            check()

            # Last step: the files. If this fails, the transaction rolls back too.
            note_dir.mkdir(parents=True)
            shutil.copyfile(pdf_path, note_dir / SOURCE_PDF_NAME)
            staged_images = staging / IMAGES_DIR_NAME
            if staged_images.is_dir():
                shutil.move(staged_images, note_dir / IMAGES_DIR_NAME)
            note = repo.update_note(note.id, source_pdf=(relative / SOURCE_PDF_NAME).as_posix())
    except BaseException:
        if note_dir is not None:
            shutil.rmtree(note_dir, ignore_errors=True)
        raise
    return ImportOutcome(
        note=note,
        notebook_name=book.name,
        pages=pages,
        nodes=total,
        removed=len(built.removed),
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


def _title(built: BuildResult, pdf_path: Path) -> str:
    """The chapter's title, or the file name when the chapter has no text."""
    for top in built.nodes:
        text = " ".join(top.content.split())
        if text:
            return text
    return pdf_path.stem


def _remove_if_empty(folder: Path) -> None:
    # Not empty: another import is staging there. Or it is already gone.
    with contextlib.suppress(OSError):
        folder.rmdir()
