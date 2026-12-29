"""The import review screen (ui/library/review_screen.py) and the window's import flow.

Task 2.6's check: nothing is saved until the student confirms (Save note), and restoring an
item puts it back in the right place.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import (
    LECTURE_NODES,
    LECTURE_PAGES,
    LECTURE_REMOVED,
    LECTURE_TITLE,
    files_in,
    is_empty,
    lecture_pdf,
)
from notes_helper.app import apply_theme
from notes_helper.db import Repository, connect
from notes_helper.db.files import NOTES_DIR
from notes_helper.importer import pipeline
from notes_helper.importer.items import Removed
from notes_helper.importer.pipeline import (
    ImportDraft,
    ImportOutcome,
    ImportProgress,
    read_file,
    save_draft,
)
from notes_helper.ui.library.import_screen import NOT_SAVED_MESSAGE, ImportScreen
from notes_helper.ui.library.import_worker import PendingImport, SaveFunction
from notes_helper.ui.library.review_screen import (
    REMOVE_AGAIN_LABEL,
    RESTORE_LABEL,
    SAVE_CANCELLED_MESSAGE,
    RemovedGroup,
    ReviewScreen,
)
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.settings.store import REVIEW_IMPORTS
from notes_helper.ui.theme import DARK

WAIT_MS = 30_000


@dataclass
class Library:
    db_path: Path
    folder: Path
    repo: Repository


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    db_path = tmp_path / "db" / "library.db"
    db_path.parent.mkdir()
    conn = connect(db_path)
    yield Library(db_path, tmp_path / "library", Repository(conn))
    conn.close()


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return lecture_pdf(tmp_path / "in")


@pytest.fixture
def make_review(qtbot: QtBot, library: Library, pdf: Path) -> Iterator[Callable[..., ReviewScreen]]:
    screens: list[ReviewScreen] = []

    def make(notebook: int | str = "Computer", save_fn: SaveFunction = save_draft) -> ReviewScreen:
        draft = read_file(pdf, library.folder)
        name = notebook if isinstance(notebook, str) else "Existing"
        screen = ReviewScreen(
            PendingImport(draft, notebook, name), library.db_path, library.folder, save_fn=save_fn
        )
        qtbot.addWidget(screen)
        screen.resize(1200, 700)
        screens.append(screen)
        return screen

    yield make
    for screen in screens:  # never leave a save running, or a draft behind, after a test
        screen.shutdown()


def texts(screen: ReviewScreen) -> list[tuple[str, int]]:
    """Every node in the tree as (text, page), depth first."""
    return [(node.content, node.source_page) for _, node in screen.node_items()]


def row_on_page(screen: ReviewScreen, page: int) -> int:
    return next(i for i, row in enumerate(screen.rows()) if row.removed.page == page)


# What is shown


def test_the_tree_the_first_page_and_what_was_left_out_are_shown(
    make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    screen = make_review()
    screen.show()

    items = screen.node_items()
    assert len(items) == LECTURE_NODES
    assert items[0][0].text(0) == LECTURE_TITLE
    assert items[0][0].text(1) == "1"
    assert screen.tree.currentItem() is items[0][0]

    rows = screen.rows()
    assert len(rows) == LECTURE_REMOVED
    assert rows[0].show_button.text() == "Page 1"
    assert rows[0].show_button.accessibleName() == "Page 1, Page number"
    assert rows[0].summary_label.text() == "1"
    assert all(row.action_button.text() == RESTORE_LABEL for row in rows)
    assert screen.removed_title.text() == f"Left out ({LECTURE_REMOVED})"

    assert screen.current_page == 1
    assert screen.page_label.text() == f"Page 1 of {LECTURE_PAGES}"
    chapter = items[0][1]
    assert screen.page_view.focus_boxes == [line.box for line in chapter.sources]
    assert screen.page_view.left_out_boxes == [rows[0].removed.item.box]
    assert is_empty(library.repo)


def test_selecting_a_node_shows_its_page_with_the_node_outlined(
    make_review: Callable[..., ReviewScreen],
) -> None:
    screen = make_review()
    item, node = next((i, n) for i, n in screen.node_items() if n.content == "Topic 3")

    screen.tree.setCurrentItem(item)

    assert screen.current_page == 3
    assert screen.page_view.focus_boxes == [line.box for line in node.sources]


def test_showing_a_left_out_item_outlines_it_on_its_page(
    make_review: Callable[..., ReviewScreen],
) -> None:
    screen = make_review()
    row = screen.rows()[row_on_page(screen, 3)]

    row.show_button.click()

    assert screen.current_page == 3
    assert screen.page_view.focus_boxes == [row.removed.item.box]
    assert screen.tree.currentItem() is None


def test_previous_and_next_turn_the_pages(make_review: Callable[..., ReviewScreen]) -> None:
    screen = make_review()
    assert not screen.prev_button.isEnabled() and screen.next_button.isEnabled()
    screen.next_button.click()
    assert screen.current_page == 2
    for _ in range(LECTURE_PAGES):
        screen.next_button.click()
    assert screen.current_page == LECTURE_PAGES
    assert not screen.next_button.isEnabled()
    screen.prev_button.click()
    assert screen.current_page == LECTURE_PAGES - 1


def test_the_page_is_drawn_in_theme_colours(
    qtbot: QtBot, qapp: QApplication, make_review: Callable[..., ReviewScreen]
) -> None:
    apply_theme(qapp, DARK)
    try:
        screen = make_review()
        screen.show()
        qtbot.waitExposed(screen)
        screen.page_view.ensurePolished()
        assert screen.page_view.property("nodeColour") == QColor(DARK.accent)
        assert screen.page_view.property("removedColour") == QColor(DARK.danger)

        image = screen.page_view.grab().toImage()
        page = screen.page_view.page_rect()
        ratio = image.width() / screen.page_view.width()
        # Blank paper in the middle of the first slide, under the topic's lines.
        middle = image.pixelColor(
            round((page.x() + page.width() / 2) * ratio),
            round((page.y() + page.height() * 0.75) * ratio),
        )
        assert middle.name() == "#ffffff"
    finally:
        qapp.setStyleSheet("")


# Restoring


def test_restoring_puts_the_item_back_where_it_was_and_saves_nothing(
    make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    screen = make_review()
    index = row_on_page(screen, 3)

    screen.rows()[index].action_button.click()

    nodes = texts(screen)
    assert len(nodes) == LECTURE_NODES + 1
    at = nodes.index(("3", 3))
    assert nodes[at - 1] == ("First point about topic 3 Second point about topic 3", 3)
    assert nodes[at + 1] == ("Topic 4", 4)
    current = screen.tree.currentItem()
    assert current is not None and current.text(0) == "3"
    row = screen.rows()[index]
    assert row.action_button.text() == REMOVE_AGAIN_LABEL
    assert row.property("restored") is True
    assert screen.removed_title.text() == f"Left out ({LECTURE_REMOVED - 1})"
    assert screen.page_view.left_out_boxes == []  # page 3 has nothing left out now
    assert is_empty(library.repo)
    assert not (library.folder / NOTES_DIR).exists()


def test_remove_again_takes_it_back_out(make_review: Callable[..., ReviewScreen]) -> None:
    screen = make_review()
    before = texts(screen)
    index = row_on_page(screen, 2)
    screen.rows()[index].action_button.click()

    screen.rows()[index].action_button.click()

    assert texts(screen) == before
    assert screen.rows()[index].action_button.text() == RESTORE_LABEL
    assert screen.current_page == 2
    assert screen.page_view.focus_boxes == [screen.rows()[index].removed.item.box]


# Groups by reason (task 9.13), with real clicks and keys


@pytest.fixture
def shown(qtbot: QtBot, make_review: Callable[..., ReviewScreen]) -> ReviewScreen:
    """A review with the keyboard, on the screen."""
    screen = make_review()
    screen.show()
    qtbot.waitExposed(screen)
    screen.activateWindow()
    qtbot.waitUntil(screen.isActiveWindow, timeout=WAIT_MS)
    return screen


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def only_group(screen: ReviewScreen) -> RemovedGroup:
    (group,) = screen.groups()
    assert group.reason == "page_number"
    return group


def test_groups_start_closed_with_their_count_and_no_rows(shown: ReviewScreen) -> None:
    group = only_group(shown)
    assert group.header.text() == "Page number"
    assert group.count_label.text() == str(LECTURE_REMOVED)
    assert group.header.accessibleName() == f"Page number, {LECTURE_REMOVED} left out"
    assert group.header.accessibleDescription() == "collapsed"
    assert not group.is_open and group.made_rows == []
    assert group.restore_all_button.isVisible() and not group.remove_all_button.isVisible()


def test_a_click_opens_a_group_and_an_item_is_restored_on_its_own(shown: ReviewScreen) -> None:
    group = only_group(shown)

    click(group.header)

    assert group.is_open and group.header.hasFocus()
    assert group.header.accessibleDescription() == "expanded"
    rows = group.made_rows
    assert [row.removed.page for row in rows] == list(range(1, LECTURE_REMOVED + 1))
    assert all(row.isVisible() for row in rows)
    tops = [row.y() for row in rows]  # laid out at once, one under the other
    assert tops == sorted(set(tops)) and rows[0].height() > 0

    shown.removed_scroll.ensureWidgetVisible(rows[1])
    click(rows[1].action_button)

    assert rows[1].action_button.hasFocus()  # the same row, now restored
    assert group.made_rows == rows and rows[1].action_button.text() == REMOVE_AGAIN_LABEL
    assert group.count_label.text() == f"{LECTURE_REMOVED - 1} of {LECTURE_REMOVED}"
    assert group.restore_all_button.isVisible() and group.remove_all_button.isVisible()

    shown.removed_scroll.ensureWidgetVisible(group.header)
    click(group.header)
    assert not group.is_open and not rows[0].isVisible() and group.header.hasFocus()


def test_keys_open_and_close_a_group_and_reach_its_rows(shown: ReviewScreen) -> None:
    group = only_group(shown)
    group.header.setFocus()
    for key, is_open in (
        (Qt.Key.Key_Return, True),
        (Qt.Key.Key_Space, False),
        (Qt.Key.Key_Right, True),
        (Qt.Key.Key_Right, True),
        (Qt.Key.Key_Left, False),
        (Qt.Key.Key_Left, False),
        (Qt.Key.Key_Enter, True),
    ):
        QTest.keyClick(group.header, key)
        assert group.is_open is is_open and group.header.hasFocus()

    first, second = group.made_rows[:2]
    for widget in (
        group.restore_all_button,
        first.show_button,
        first.action_button,
        second.show_button,
    ):
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is widget
    QTest.keyClick(second.show_button, Qt.Key.Key_Return)
    assert shown.current_page == second.removed.page and second.show_button.hasFocus()


def test_restore_all_and_remove_all_again_keep_the_keyboard_on_the_group(
    shown: ReviewScreen, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = only_group(shown)
    before = texts(shown)
    review = shown.pending.draft.review
    calls: list[int] = []

    def counted(name: str) -> None:
        real = getattr(review, name)

        def call(items: list[Removed]) -> None:
            calls.append(len(items))
            real(items)

        monkeypatch.setattr(review, name, call)

    counted("restore_all")
    counted("remove_all_again")
    shown.show_page(3)

    click(group.restore_all_button)

    assert calls == [LECTURE_REMOVED]
    assert len(texts(shown)) > len(before)
    assert group.count_label.text() == f"0 of {LECTURE_REMOVED}"
    assert shown.removed_title.text() == "Left out (0)"
    assert not group.restore_all_button.isVisible() and group.remove_all_button.hasFocus()
    assert not group.is_open and group.made_rows == []
    assert shown.current_page == 3 and shown.page_view.left_out_boxes == []

    click(group.header)  # rows made now know they are restored
    assert all(row.action_button.text() == REMOVE_AGAIN_LABEL for row in group.made_rows)
    group.remove_all_button.setFocus()
    QTest.keyClick(group.remove_all_button, Qt.Key.Key_Return)

    assert calls == [LECTURE_REMOVED, LECTURE_REMOVED]
    assert texts(shown) == before
    assert not group.remove_all_button.isVisible() and group.restore_all_button.hasFocus()
    assert group.is_open and shown.current_page == 3
    assert all(row.action_button.text() == RESTORE_LABEL for row in group.made_rows)


def test_a_restored_group_can_be_followed_in_the_outline_while_closed(shown: ReviewScreen) -> None:
    group = only_group(shown)
    click(group.restore_all_button)
    item, node = next(
        (i, n) for i, n in shown.node_items() if (n.content, n.source_page) == ("4", 4)
    )

    shown.tree.setCurrentItem(item)
    assert shown.current_page == 4
    assert shown.page_view.focus_boxes == [source.box for source in node.sources]

    click(group.remove_all_button)  # what was selected is left out now, still outlined
    assert shown.current_page == 4 and not group.is_open
    assert shown.page_view.focus_boxes == [source.box for source in node.sources]
    assert shown.tree.currentItem() is None


# Saving, going back


def test_save_note_saves_the_tree_as_reviewed(
    qtbot: QtBot, make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    screen = make_review()
    draft = screen.pending.draft
    screen.rows()[row_on_page(screen, 3)].action_button.click()

    with qtbot.waitSignal(screen.saved, timeout=WAIT_MS) as signal:
        screen.save_button.click()
    qtbot.waitUntil(lambda: not screen.is_saving(), timeout=WAIT_MS)

    outcome: ImportOutcome = signal.args[0]
    assert (outcome.nodes, outcome.removed) == (LECTURE_NODES + 1, LECTURE_REMOVED - 1)
    (book,) = library.repo.list_notebooks()
    assert book.name == "Computer"
    (chapter,) = library.repo.load_tree(outcome.note.id)
    saved = [(t.node.content, t.node.source_page) for t in chapter.walk()]
    assert saved == texts(screen)
    assert not draft.staging.exists()
    assert not screen.save_button.isEnabled()  # it is saved: no second note from it


def test_ctrl_s_saves_the_note(
    qtbot: QtBot, make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    screen = make_review()
    shortcut = screen.save_shortcut
    assert shortcut.key() == QKeySequence(QKeySequence.StandardKey.Save)  # Ctrl/Cmd+S
    assert shortcut.context() == Qt.ShortcutContext.WidgetWithChildrenShortcut

    with qtbot.waitSignal(screen.saved, timeout=WAIT_MS):
        shortcut.activated.emit()  # what Qt does on the key press
    qtbot.waitUntil(lambda: not screen.is_saving(), timeout=WAIT_MS)
    assert len(library.repo.list_notebooks()) == 1


def test_back_throws_the_draft_away(
    qtbot: QtBot, make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    screen = make_review()
    screen.rows()[0].action_button.click()

    with qtbot.waitSignal(screen.closed, timeout=WAIT_MS):
        screen.back_button.click()

    assert is_empty(library.repo)
    assert files_in(library.folder) == []
    assert not screen.save_button.isEnabled()
    assert not any(row.action_button.isEnabled() for row in screen.rows())


def _waits_in_save(
    draft: ImportDraft,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    *,
    progress: ImportProgress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> ImportOutcome:
    """Saves for real, but waits at the first "saving" report until cancelled."""
    assert progress is not None and is_cancelled is not None

    def wait_in_save(stage: str, done: int, total: int) -> None:
        progress(stage, done, total)  # type: ignore[arg-type]
        deadline = time.monotonic() + WAIT_MS / 1000
        while not is_cancelled() and time.monotonic() < deadline:
            time.sleep(0.01)

    return save_draft(
        draft, repo, notebook, library_dir, progress=wait_in_save, is_cancelled=is_cancelled
    )


def test_cancelling_a_save_keeps_nothing_but_the_draft(
    qtbot: QtBot, make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    screen = make_review(save_fn=_waits_in_save)
    screen.show()
    screen.save_button.click()
    qtbot.waitUntil(lambda: screen.stage_label.text().startswith("Saving 0 of"), timeout=WAIT_MS)
    assert screen.progress_bar.isVisible() and screen.cancel_button.isVisible()
    assert not screen.save_button.isEnabled() and not screen.back_button.isEnabled()
    assert not any(row.action_button.isEnabled() for row in screen.rows())

    screen.cancel_button.click()
    qtbot.waitUntil(lambda: not screen.is_saving(), timeout=WAIT_MS)

    assert screen.status_label.text() == SAVE_CANCELLED_MESSAGE
    assert is_empty(library.repo)  # not even the new notebook
    assert screen.pending.draft.staging.is_dir()
    assert screen.save_button.isEnabled() and screen.back_button.isEnabled()
    assert all(row.action_button.isEnabled() for row in screen.rows())


def test_a_failed_save_is_shown_and_can_be_tried_again(
    qtbot: QtBot, make_review: Callable[..., ReviewScreen], library: Library
) -> None:
    book = library.repo.create_notebook("Existing")
    screen = make_review(notebook=book.id)
    library.repo.delete_notebook(book.id)

    screen.save_button.click()
    qtbot.waitUntil(lambda: not screen.is_saving(), timeout=WAIT_MS)

    assert "no longer exists" in screen.status_label.text()
    assert screen.status_label.property("role") == "error"
    assert screen.save_button.isEnabled()
    assert screen.pending.draft.staging.is_dir()


# The window's import flow


def _open_review(qtbot: QtBot, window: MainWindow, pdf: Path) -> ReviewScreen:
    screen = window.import_screen
    assert screen is not None
    screen.set_pdf(pdf)
    screen.notebook_name.setText("Computer")
    screen.import_button.click()
    qtbot.waitUntil(lambda: window.review_screen is not None, timeout=WAIT_MS)
    review = window.review_screen
    assert review is not None
    return review


@pytest.fixture
def window(qtbot: QtBot, library: Library) -> Iterator[MainWindow]:
    screen = ImportScreen(library.repo, library.db_path, library.folder)
    win = MainWindow(screen)
    assert screen.prefs is not None
    screen.prefs.set(REVIEW_IMPORTS, True)
    qtbot.addWidget(win)
    win.show()
    yield win
    win.close()


def test_import_opens_the_review_and_back_returns_with_nothing_saved(
    qtbot: QtBot, window: MainWindow, library: Library, pdf: Path
) -> None:
    review = _open_review(qtbot, window, pdf)
    assert review.isVisible()
    assert window.import_screen is not None and not window.import_screen.isVisible()
    assert is_empty(library.repo)

    review.back_button.click()

    assert window.review_screen is None
    assert window.import_screen.isVisible()
    assert window.import_screen.status_label.text() == NOT_SAVED_MESSAGE
    assert window.import_screen.file_label.text() == "lecture.pdf"
    assert is_empty(library.repo)
    assert files_in(library.folder) == []


def test_with_no_reader_save_note_returns_to_the_import_screen(
    qtbot: QtBot, window: MainWindow, library: Library, pdf: Path
) -> None:
    review = _open_review(qtbot, window, pdf)
    screen = window.import_screen
    assert screen is not None

    with qtbot.waitSignal(screen.imported, timeout=WAIT_MS):
        review.save_button.click()

    assert window.review_screen is None and screen.isVisible()
    assert screen.status_label.text().startswith(f"Imported “{LECTURE_TITLE}” into Computer")
    (book,) = library.repo.list_notebooks()
    assert len(library.repo.list_notes(book.id)) == 1
    assert files_in(library.folder / pipeline.STAGING_DIR) == []


def test_drops_are_refused_during_review(qtbot: QtBot, window: MainWindow, pdf: Path) -> None:
    _open_review(qtbot, window, pdf)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(pdf))])
    event = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dragEnterEvent(event)
    assert not event.isAccepted()


def test_closing_the_window_during_review_keeps_nothing(
    qtbot: QtBot, window: MainWindow, library: Library, pdf: Path
) -> None:
    _open_review(qtbot, window, pdf)

    window.close()

    assert is_empty(library.repo)
    assert files_in(library.folder) == []
