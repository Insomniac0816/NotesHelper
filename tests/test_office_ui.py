"""PowerPoint and Word files in the app (task 8.5): imported beside PDFs, kept, with no PDF
pane, crop tool or page links, but Open original; and copied, backed up and exported."""

from __future__ import annotations

import os
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolTip, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import lecture_pdf
from notes_helper.core.drawing import is_chart
from notes_helper.core.markdown import to_markdown
from notes_helper.core.model import Note
from notes_helper.db import Repository, connect
from notes_helper.db.backup import create_backup
from notes_helper.db.files import duplicate_notebook
from notes_helper.importer.pipeline import library_path
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.review_screen import ReviewScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.more_menu import OPEN_ORIGINAL_TEXT
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.pdf_side import ORIGINAL_MISSING_MESSAGE
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from office_builder import Slide, make_docx, make_pptx, para, run, shape, wpara

WAIT_MS = 30_000
SLIDES = Path(__file__).parent / "data" / "office-slides.pptx"
HANDOUT = Path(__file__).parent / "data" / "office-handout.docx"


@dataclass
class App:
    window: MainWindow
    repo: Repository
    folder: Path
    prefs: AppSettings

    @property
    def screen(self) -> ImportScreen:
        screen = self.window.import_screen
        assert screen is not None
        return screen

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    folder = tmp_path / "library"
    folder.mkdir()
    db_path = folder / "library.db"
    conn = connect(db_path)
    repo = Repository(conn)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    prefs = AppSettings(settings)
    window = MainWindow(
        ImportScreen(repo, db_path, folder, prefs=prefs),
        notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
        prefs=prefs,
    )
    qtbot.addWidget(window)
    window.resize(1400, 860)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    yield App(window, repo, folder, prefs)
    window.close()
    conn.close()


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def import_files(qtbot: QtBot, app: App, *paths: Path) -> list[Note]:
    """Choose the files for a notebook of their own and import them. Its notes."""
    book = app.repo.create_notebook("Biology")
    app.window.show_import(book.id)
    assert app.screen.set_pdfs(paths)
    click(app.screen.import_button)
    qtbot.waitUntil(lambda: len(app.repo.list_notes(book.id)) == len(paths), timeout=WAIT_MS)
    qtbot.waitUntil(lambda: not app.screen.is_importing(), timeout=WAIT_MS)
    return app.repo.list_notes(book.id)


def open_review(qtbot: QtBot, app: App, path: Path) -> ReviewScreen:
    app.prefs.set(store.REVIEW_IMPORTS, True)
    book = app.repo.create_notebook("Biology")
    app.window.show_import(book.id)
    assert app.screen.set_pdfs([path])
    click(app.screen.import_button)
    qtbot.waitUntil(lambda: app.window.review_screen is not None, timeout=WAIT_MS)
    review = app.window.review_screen
    assert review is not None
    return review


def menu_texts(reader: ReaderScreen) -> list[str]:
    click(reader.more_button)
    return [action.text() for action in reader.more_menu.actions() if action.text()]


@pytest.mark.parametrize("source", [SLIDES, HANDOUT], ids=lambda path: path.suffix)
def test_the_note_keeps_its_original_and_has_no_pdf_tools(
    qtbot: QtBot, app: App, source: Path
) -> None:
    (note,) = import_files(qtbot, app, source)
    assert note.source_file == f"notes/{note.id}/source{source.suffix}"
    assert library_path(app.folder, note.source_file).read_bytes() == source.read_bytes()
    reader = app.reader
    assert app.window.current_page() is reader and reader.note_id == note.id
    assert reader.pdf.pdf_path() is None and reader.pdf.original_path() is not None
    assert not reader.pdf_pane.isVisible()
    assert not any(button.isVisible() for button in reader.mode_buttons.values())
    assert not reader.view_modes.isVisible()
    focus = app.window.focusWidget()
    assert focus is not None and reader.note_view.isAncestorOf(focus)


@pytest.mark.parametrize("source", [SLIDES, HANDOUT], ids=lambda path: path.suffix)
def test_open_original_opens_a_read_only_copy(
    qtbot: QtBot, app: App, source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "temp"))
    (note,) = import_files(qtbot, app, source)
    reader = app.reader
    opened: list[QUrl] = []
    reader.url_opener = opened.append
    assert OPEN_ORIGINAL_TEXT in menu_texts(reader)
    QTest.mouseClick(
        reader.more_menu,
        Qt.MouseButton.LeftButton,
        pos=reader.more_menu.actionGeometry(reader.open_original_action).center(),
    )
    qtbot.waitUntil(lambda: len(opened) == 1)
    copy = Path(opened[0].toLocalFile())
    assert copy.suffix == source.suffix and copy.read_bytes() == source.read_bytes()
    assert copy.stem == note.title.replace(":", "_") and not os.access(copy, os.W_OK)
    qtbot.waitUntil(lambda: _focus_on_note(app))


def _focus_on_note(app: App) -> bool:
    focus = app.window.focusWidget()
    return focus is not None and app.reader.note_view.isAncestorOf(focus)


def test_open_original_says_why_it_cannot(qtbot: QtBot, app: App) -> None:
    import_files(qtbot, app, HANDOUT)
    reader = app.reader
    reader.url_opener = lambda _url: False  # no program for this kind of file
    reader.pdf.open_original()
    assert ".docx" in QToolTip.text()
    path = reader.pdf.original_path()
    assert path is not None
    path.unlink()
    assert reader.pdf.open_original() is None
    assert QToolTip.text() == ORIGINAL_MISSING_MESSAGE


def test_pdf_notes_have_no_open_original(qtbot: QtBot, app: App, tmp_path: Path) -> None:
    import_files(qtbot, app, lecture_pdf(tmp_path / "in"))
    reader = app.reader
    assert reader.mode_buttons[PdfMode.SPLIT].isVisible()
    assert OPEN_ORIGINAL_TEXT not in menu_texts(reader)
    reader.more_menu.close()


def test_a_slide_number_is_only_a_label(qtbot: QtBot, app: App) -> None:
    import_files(qtbot, app, SLIDES)
    view = app.reader.note_view
    requested: list[int] = []
    view.page_requested.connect(requested.append)
    row = next(row for row in view.visible_rows() if row.page is not None)
    row.setFocus()
    assert row.tag_visible()  # the number is still shown
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.tag_rect().toRect().center())
    QTest.keyClick(row, Qt.Key.Key_Return)
    assert requested == [] and not app.reader.pdf_pane.isVisible()
    assert _focus_on_note(app)


def test_word_rows_have_no_page(qtbot: QtBot, app: App) -> None:
    (note,) = import_files(qtbot, app, HANDOUT)
    nodes = [item.node for root in app.repo.load_tree(note.id) for item in root.walk()]
    assert nodes and all(node.source_page is None for node in nodes)


def test_a_chart_is_drawn_in_the_note(qtbot: QtBot, app: App) -> None:
    (note,) = import_files(qtbot, app, SLIDES)
    nodes = [item.node for root in app.repo.load_tree(note.id) for item in root.walk()]
    (chart,) = [node for node in nodes if is_chart(node.graph)]
    row = app.reader.note_view.row(chart.id)
    assert isinstance(row, GraphRow) and row.is_chart and row.isVisible()
    assert "Cells" in row.accessibleName() and "Mon, 1; Tue, 2" in row.accessibleName()


def test_the_new_note_points_to_open_original(qtbot: QtBot, app: App) -> None:
    import_files(qtbot, app, SLIDES)
    banner = app.reader.left_out_banner
    assert banner.isVisible()
    assert "Open original" in banner.label.text() and "Crop" not in banner.label.text()


def test_mixed_files_import_together(qtbot: QtBot, app: App, tmp_path: Path) -> None:
    pdf = lecture_pdf(tmp_path / "in", "Lecture 1.pdf")
    slides = make_pptx(
        tmp_path / "in" / "Lecture 2.pptx",
        [Slide([shape(para("Genes"), kind="title", box=(50, 30, 800, 80)), shape(para("DNA"))])],
    )
    paper = make_docx(tmp_path / "in" / "Lecture 3.docx", [wpara(run("Reading"), style="Titel")])
    old = tmp_path / "in" / "Lecture 4.doc"
    old.write_bytes(b"old")
    book = app.repo.create_notebook("Biology")
    app.window.show_import(book.id)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in (paper, old, slides, pdf)])
    app.window.dropEvent(
        QDropEvent(
            QPointF(10, 10),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert app.screen.file_label.text().startswith("3 files: Lecture 1.pdf, Lecture 2.pptx")
    assert "Lecture 4.doc" in app.screen.status_label.text()
    click(app.screen.import_button)
    qtbot.waitUntil(lambda: len(app.repo.list_notes(book.id)) == 3, timeout=WAIT_MS)
    qtbot.waitUntil(lambda: not app.screen.is_importing(), timeout=WAIT_MS)
    endings = {Path(n.source_file or "").suffix for n in app.repo.list_notes(book.id)}
    assert endings == {".pdf", ".pptx", ".docx"}
    summary = app.screen.status_label.text()
    assert summary.startswith("Imported 3 of 4 files into Biology.")
    assert "Lecture 4.doc: This is an older Word file (.doc)" in summary


def test_the_review_has_no_page_picture_and_restores(qtbot: QtBot, app: App) -> None:
    review = open_review(qtbot, app, SLIDES)
    assert not review.page_view.isVisible()
    assert review.summary_label.text().startswith("9 slides · ")
    footers = next(group for group in review.groups() if group.reason == "footer")
    review.removed_scroll.ensureWidgetVisible(footers.header)
    click(footers.header)
    footer = footers.made_rows[0]
    review.removed_scroll.ensureWidgetVisible(footer)
    assert footer.show_button.text() == "Slide 1"
    click(footer.show_button)  # nothing to show, and nothing breaks
    click(footer.action_button)
    assert review.pending.draft.review.node_for(footer.removed.item) is not None
    with qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        click(review.save_button)
    (note,) = app.repo.list_notes(review.pending.notebook)  # type: ignore[arg-type]
    texts = [i.node.content for root in app.repo.load_tree(note.id) for i in root.walk()]
    assert "BIO101 Cells" in texts


def test_a_group_of_the_review_is_restored_and_removed_again(qtbot: QtBot, app: App) -> None:
    review = open_review(qtbot, app, SLIDES)
    draft = review.pending.draft.review
    before = draft.nodes
    group = next(group for group in review.groups() if group.reason == "footer")
    review.removed_scroll.ensureWidgetVisible(group.restore_all_button)
    click(group.restore_all_button)
    assert all(draft.node_for(r.item) is not None for r in group.items)
    click(group.remove_all_button)
    assert all(draft.node_for(r.item) is None for r in group.items)
    assert draft.nodes == before


def test_the_review_of_a_word_file_names_no_pages(qtbot: QtBot, app: App) -> None:
    review = open_review(qtbot, app, HANDOUT)
    assert "page" not in review.summary_label.text().lower()
    assert review.rows()
    for row in review.rows():
        assert not row.show_button.text().startswith(("Page 1", "Slide 1"))


def test_speaker_notes_are_kept_when_the_setting_says_so(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.REMOVE_SPEAKER_NOTES, False)
    (note,) = import_files(qtbot, app, SLIDES)
    texts = [i.node.content for root in app.repo.load_tree(note.id) for i in root.walk()]
    assert "Pass the model round" in texts and "BIO101 Cells" not in texts


def test_copies_backups_and_exports_work(qtbot: QtBot, app: App, tmp_path: Path) -> None:
    (note,) = import_files(qtbot, app, SLIDES)
    copy = duplicate_notebook(app.repo, note.notebook_id, app.folder)
    (twin,) = app.repo.list_notes(copy.id)
    assert twin.source_file == f"notes/{twin.id}/source.pptx"
    assert library_path(app.folder, twin.source_file).read_bytes() == SLIDES.read_bytes()

    target = tmp_path / "library-backup.zip"
    create_backup(app.folder, target)
    with zipfile.ZipFile(target) as backup:
        names = [name for name in backup.namelist() if name.endswith("source.pptx")]
        assert len(names) == 2
        assert backup.getinfo(names[0]).compress_type == zipfile.ZIP_STORED
        assert backup.read(names[0]) == SLIDES.read_bytes()

    text = to_markdown(app.repo.load_tree(note.id))
    assert "Lets H₂O through" in text and "| Bacterium | 2 µm |" in text
