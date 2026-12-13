"""Importing a PDF into the database, all or nothing (importer/pipeline.py)."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from fixture_loader import FIXTURES_DIR
from import_helpers import (
    LECTURE_NODES,
    LECTURE_PAGES,
    LECTURE_REMOVED,
    LECTURE_TITLE,
    files_in,
    is_empty,
    lecture_pdf,
    scanned_pdf,
)
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.importer import pipeline
from notes_helper.importer.build import build_tree
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import SCANNED_MESSAGE, ScannedPdfError
from notes_helper.importer.pipeline import (
    DAMAGED_MESSAGE,
    MISSING_MESSAGE,
    PASSWORD_MESSAGE,
    ImportCancelledError,
    PdfImportError,
    Stage,
    import_pdf,
    library_path,
)
from pdf_builder import encrypted_pdf


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect()
    yield connection
    connection.close()


@pytest.fixture
def repo(conn: sqlite3.Connection) -> Repository:
    return Repository(conn)


@pytest.fixture
def library(tmp_path: Path) -> Path:
    return tmp_path / "library"


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return lecture_pdf(tmp_path / "in")


def test_import_saves_the_tree_under_a_new_notebook(
    pdf: Path, repo: Repository, library: Path
) -> None:
    outcome = import_pdf(pdf, repo, "Computer organisation", library)

    (notebook,) = repo.list_notebooks()
    assert notebook.name == outcome.notebook_name == "Computer organisation"
    note = outcome.note
    assert repo.list_notes(notebook.id) == [note]
    assert note.title == LECTURE_TITLE
    assert (outcome.pages, outcome.nodes, outcome.removed) == (
        LECTURE_PAGES,
        LECTURE_NODES,
        LECTURE_REMOVED,
    )

    (chapter,) = repo.load_tree(note.id)
    assert chapter.node.type == NodeType.CHAPTER
    assert chapter.node.content == LECTURE_TITLE
    nodes = [t.node for t in chapter.walk()]
    assert len(nodes) == LECTURE_NODES
    assert [t.node.content for t in chapter.children if t.node.type == NodeType.BLOCK] == [
        f"Topic {n}" for n in range(1, 5)
    ]
    assert all(n.source_page is not None for n in nodes)
    # Siblings are numbered 0, 1, 2, ... in order.
    for tree in chapter.walk():
        assert [c.node.position for c in tree.children] == list(range(len(tree.children)))


def test_import_keeps_the_pdf_and_images_in_the_note_folder(
    pdf: Path, repo: Repository, library: Path
) -> None:
    note = import_pdf(pdf, repo, "Notebook", library).note

    assert note.source_pdf == f"notes/{note.id}/source.pdf"
    assert library_path(library, note.source_pdf).read_bytes() == pdf.read_bytes()
    images = [t.node for t in repo.load_tree(note.id)[0].walk() if t.node.type == NodeType.IMAGE]
    assert len(images) == 1
    stored = images[0].image_path
    assert stored is not None and stored.startswith(f"notes/{note.id}/images/")
    assert library_path(library, stored).is_file()
    # Nothing is left in the staging folder.
    assert not (library / pipeline.STAGING_DIR).exists()


def test_import_into_an_existing_notebook(pdf: Path, repo: Repository, library: Path) -> None:
    book = repo.create_notebook("Existing")
    first = import_pdf(pdf, repo, book.id, library).note
    second = import_pdf(pdf, repo, book.id, library).note

    assert [n.id for n in repo.list_notes(book.id)] == [first.id, second.id]
    assert len(repo.list_notebooks()) == 1
    # Each note has its own folder; images are not shared between notes.
    assert first.source_pdf != second.source_pdf


def test_import_into_a_notebook_that_is_gone(pdf: Path, repo: Repository, library: Path) -> None:
    with pytest.raises(PdfImportError, match="no longer exists"):
        import_pdf(pdf, repo, 42, library)
    assert is_empty(repo)
    assert files_in(library) == []


def test_progress_runs_through_every_stage_in_order(
    pdf: Path, repo: Repository, library: Path
) -> None:
    seen: list[tuple[Stage, int, int]] = []
    import_pdf(pdf, repo, "N", library, progress=lambda *args: seen.append(args))

    stages = [stage for stage, _, _ in seen]
    assert stages == sorted(stages, key=["reading", "cleaning", "building", "saving"].index)
    reading = [(done, total) for stage, done, total in seen if stage == "reading"]
    assert reading == [(n, LECTURE_PAGES) for n in range(1, LECTURE_PAGES + 1)]
    assert "cleaning" in stages and "building" in stages
    saving = [(done, total) for stage, done, total in seen if stage == "saving"]
    assert saving[0] == (0, LECTURE_NODES)
    assert saving[-1] == (LECTURE_NODES, LECTURE_NODES)


def _cancel_at(stage: Stage, done: int) -> tuple[list[bool], pipeline.ImportProgress]:
    """A cancel flag that turns on once ``progress`` reports ``stage`` with ``done``."""
    flag = [False]

    def progress(s: Stage, d: int, total: int) -> None:
        if (s, d) == (stage, done):
            flag[0] = True

    return flag, progress


@pytest.mark.parametrize(
    ("stage", "done"),
    [
        ("reading", 1),
        ("reading", LECTURE_PAGES),
        ("cleaning", 0),
        ("building", 0),
        ("saving", 0),
        ("saving", LECTURE_NODES),  # every node saved, files not yet in place
    ],
)
def test_cancel_at_any_stage_leaves_nothing_behind(
    stage: Stage, done: int, pdf: Path, repo: Repository, library: Path
) -> None:
    assert LECTURE_NODES < pipeline.SAVE_REPORT_EVERY  # "saving" reports 0 and the total
    flag, progress = _cancel_at(stage, done)

    with pytest.raises(ImportCancelledError):
        import_pdf(pdf, repo, "New", library, progress=progress, is_cancelled=lambda: flag[0])

    assert is_empty(repo)
    assert files_in(library) == []


def test_cancel_keeps_an_existing_notebook_and_its_notes(
    pdf: Path, repo: Repository, library: Path
) -> None:
    book = repo.create_notebook("Existing")
    kept = import_pdf(pdf, repo, book.id, library).note
    before = files_in(library)
    flag, progress = _cancel_at("saving", 0)

    with pytest.raises(ImportCancelledError):
        import_pdf(pdf, repo, book.id, library, progress=progress, is_cancelled=lambda: flag[0])

    assert repo.list_notebooks() == [book]
    assert repo.list_notes(book.id) == [kept]
    assert files_in(library) == before


def test_cancel_before_starting(pdf: Path, repo: Repository, library: Path) -> None:
    with pytest.raises(ImportCancelledError):
        import_pdf(pdf, repo, "New", library, is_cancelled=lambda: True)
    assert is_empty(repo)
    assert files_in(library) == []


def test_a_failure_while_copying_the_pdf_rolls_everything_back(
    pdf: Path, repo: Repository, library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(src: Path, dst: Path) -> None:
        dst.write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copyfile", fail)
    with pytest.raises(OSError, match="disk full"):
        import_pdf(pdf, repo, "New", library)
    assert is_empty(repo)
    assert files_in(library) == [library / pipeline.NOTES_DIR]


def test_a_left_over_folder_for_a_reused_note_id_is_replaced(
    pdf: Path, repo: Repository, library: Path
) -> None:
    stale = library / "notes" / "1"
    stale.mkdir(parents=True)
    (stale / "old.png").write_bytes(b"old")

    note = import_pdf(pdf, repo, "New", library).note

    assert note.id == 1
    assert not (stale / "old.png").exists()
    assert (stale / "source.pdf").is_file()


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda folder: scanned_pdf(folder), SCANNED_MESSAGE),
        (lambda folder: encrypted_pdf(folder / "locked.pdf"), PASSWORD_MESSAGE),
        (
            lambda folder: _write(folder / "notes.pdf", b"This is not a PDF at all."),
            DAMAGED_MESSAGE,
        ),
        (
            lambda folder: _write(folder / "cut.pdf", b"%PDF-1.4\n1 0 obj\n<< /Type"),
            DAMAGED_MESSAGE,
        ),
        (lambda folder: folder / "gone.pdf", MISSING_MESSAGE),
    ],
    ids=["scanned", "password", "not-a-pdf", "truncated", "missing"],
)
def test_pdfs_that_cannot_be_imported_get_a_friendly_message(
    make: Callable[[Path], Path],
    message: str,
    tmp_path: Path,
    repo: Repository,
    library: Path,
) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    with pytest.raises(PdfImportError) as error:
        import_pdf(make(folder), repo, "New", library)
    assert str(error.value) == message
    assert is_empty(repo)
    assert files_in(library) == []


def _write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def test_a_file_database_is_rolled_back_too(pdf: Path, tmp_path: Path, library: Path) -> None:
    db = tmp_path / "library.db"
    conn = connect(db)
    flag, progress = _cancel_at("saving", LECTURE_NODES)
    try:
        with pytest.raises(ImportCancelledError):
            import_pdf(
                pdf,
                Repository(conn),
                "New",
                library,
                progress=progress,
                is_cancelled=lambda: flag[0],
            )
    finally:
        conn.close()
    other = connect(db)
    try:
        assert other.execute("SELECT COUNT(*) FROM nodes").fetchone() == (0,)
        assert other.execute("SELECT COUNT(*) FROM notes").fetchone() == (0,)
        assert other.execute("SELECT COUNT(*) FROM notebooks").fetchone() == (0,)
    finally:
        other.close()


def _fixture_pdfs() -> list[Path]:
    return sorted(FIXTURES_DIR.glob("*.pdf"))


@pytest.mark.parametrize("fixture", _fixture_pdfs(), ids=lambda p: p.stem)
def test_fixture_imports_with_every_node_and_image_or_says_scanned(
    fixture: Path, tmp_path: Path, repo: Repository, library: Path
) -> None:
    try:
        drafts = build_tree(clean(extract(fixture, tmp_path / "check")))
    except ScannedPdfError:
        with pytest.raises(PdfImportError, match="Scanned PDF not supported yet"):
            import_pdf(fixture, repo, "Fixtures", library)
        assert is_empty(repo)
        assert files_in(library) == []
        return
    expected = sum(1 for top in drafts.nodes for _ in top.walk())

    outcome = import_pdf(fixture, repo, "Fixtures", library)

    nodes = [t.node for top in repo.load_tree(outcome.note.id) for t in top.walk()]
    assert len(nodes) == outcome.nodes == expected
    for node in nodes:
        if node.image_path is not None:
            assert library_path(library, node.image_path).is_file()
