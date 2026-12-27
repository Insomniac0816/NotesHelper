"""Notebook tags and the tag filter on the Notebooks screen (task 8.15), with real input."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.db import Repository, connect
from notes_helper.ui import animation
from notes_helper.ui.library.notebook_card import TAGS, NotebookCard
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.tags_popup import RenameTagPopup, TagsPopup
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import ConfirmPopup, NamePopup, PopupOverlay, popup_open
from notes_helper.ui.theme import DARK

WAIT_MS = 3_000


@dataclass
class Library:
    repo: Repository
    screen: NotebooksScreen
    window: MainWindow

    def ids(self) -> list[int]:
        return [card.notebook_id for card in self.screen.cards()]

    def card(self, notebook_id: int) -> NotebookCard:
        card = self.screen.card(notebook_id)
        assert card is not None
        return card


@pytest.fixture(autouse=True)
def in_front(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(animation, "app_in_front", lambda: True)


@pytest.fixture
def library(qtbot: QtBot, tmp_path: Path) -> Iterator[Library]:
    repo = Repository(connect(tmp_path / "library.db"))
    screen = NotebooksScreen(repo, tmp_path)
    window = MainWindow(notebooks_screen=screen)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    yield Library(repo, screen, window)
    for overlay in window.findChildren(PopupOverlay):
        overlay.popup.reject()


def _focus() -> QWidget | None:
    return QApplication.focusWidget()


def _top_popup(library: Library) -> object:
    overlays = [o for o in library.window.findChildren(PopupOverlay) if not o._closing]
    assert overlays
    return overlays[-1].popup


def _wait_closed(qtbot: QtBot, library: Library) -> None:
    qtbot.waitUntil(lambda: not popup_open(library.window), timeout=WAIT_MS)


def _open_tags(qtbot: QtBot, library: Library, notebook_id: int) -> TagsPopup:
    """Open Edit tags… from the card's ⋮ menu with the keyboard."""
    card = library.card(notebook_id)
    QTest.mouseClick(card.menu_button, Qt.MouseButton.LeftButton)
    menu = card.menu
    assert menu is not None
    for _ in range(4):  # Rename, Change cover, Colour, Font…, Edit tags…
        QTest.keyClick(menu, Qt.Key.Key_Down)
    with qtbot.waitSignal(card.action_chosen, timeout=WAIT_MS) as chosen:
        QTest.keyClick(menu, Qt.Key.Key_Return)
    assert chosen.args == [TAGS, notebook_id]
    popup = library.screen.tags_popup
    assert popup is not None
    qtbot.waitUntil(lambda: _focus() is popup.field, timeout=WAIT_MS)
    return popup


def test_create_put_on_and_take_off_tags_with_keyboard(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    popup = _open_tags(qtbot, library, book.id)
    QTest.keyClicks(popup.field, "Sem 2")
    assert popup.create_button.isVisible()
    QTest.keyClick(popup.field, Qt.Key.Key_Return)  # creates it and puts it on
    QTest.keyClicks(popup.field, "Exam soon")
    QTest.keyClick(popup.field, Qt.Key.Key_Return)
    assert _focus() is popup.field and popup.field.text() == ""
    assert [r.text() for r in popup.rows] == ["Exam soon", "Sem 2"]
    assert all(r.isChecked() for r in popup.rows)
    QTest.keyClicks(popup.field, "sem")  # typing finds it; Enter picks the match
    assert [r.text() for r in popup.rows] == ["Sem 2"] and popup.create_button.isVisible()
    QTest.keyClick(popup.field, Qt.Key.Key_Return)
    assert len(library.repo.list_tags()) == 2
    QTest.keyClick(popup.field, Qt.Key.Key_Down)
    assert _focus() is popup.rows[0]
    QTest.keyClick(popup.rows[0], Qt.Key.Key_Space)  # untick Exam soon
    assert [t.name for t in library.repo.notebook_tags(book.id)] == ["Sem 2"]
    QTest.keyClick(popup.rows[0], Qt.Key.Key_Escape)
    _wait_closed(qtbot, library)
    card = library.card(book.id)
    qtbot.waitUntil(lambda: _focus() is card, timeout=WAIT_MS)
    assert [p.text() for p in card.tag_pills] == ["Sem 2"]


def test_tags_by_mouse_and_card_shows_two_then_more(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    for name in ("A", "B", "C", "D"):
        library.repo.create_tag(name, "tag_blue")
    library.screen.reload()
    popup = _open_tags(qtbot, library, book.id)
    for row in popup.rows:
        QTest.mouseClick(row, Qt.MouseButton.LeftButton)
    QTest.mouseClick(popup.rows[2], Qt.MouseButton.LeftButton)  # C off again
    QTest.mouseClick(popup.done_button, Qt.MouseButton.LeftButton)
    _wait_closed(qtbot, library)
    card = library.card(book.id)
    assert [p.text() for p in card.tag_pills] == ["A", "B"]
    assert card.more_tags_pill.text() == "+1" and card.more_tags_pill.toolTip() == "D"
    qtbot.waitUntil(lambda: _focus() is card, timeout=WAIT_MS)


def test_rename_recolour_and_delete_tags(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    other = library.repo.create_notebook("Physics")
    sem = library.repo.create_tag("Sem 2", "tag_blue")
    labs = library.repo.create_tag("Labs", "tag_green")
    for tag in (sem, labs):
        library.repo.set_notebook_tag(other.id, tag.id, True)
    library.screen.reload()
    popup = _open_tags(qtbot, library, book.id)
    QTest.keyClick(popup.field, Qt.Key.Key_Down)
    QTest.keyClick(popup.rows[0], Qt.Key.Key_Down)
    assert _focus() is popup.rows[1] and popup.rows[1].text() == "Sem 2"
    QTest.keyClick(popup.rows[1], Qt.Key.Key_F2)  # rename
    rename = _top_popup(library)
    assert isinstance(rename, NamePopup)
    qtbot.waitUntil(lambda: _focus() is rename.name_edit, timeout=WAIT_MS)
    QTest.keyClicks(rename.name_edit, "LABS")  # taken: refused
    QTest.keyClick(rename.name_edit, Qt.Key.Key_Return)
    assert isinstance(rename, RenameTagPopup) and not rename.finished
    assert rename.error_label.isVisible() and "already" in rename.error_label.text()
    assert _focus() is rename.name_edit
    QTest.keyClicks(rename.name_edit, "Sem 3")
    QTest.keyClick(rename.name_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: len(library.window.findChildren(PopupOverlay)) == 1, timeout=WAIT_MS)
    assert popup.rows[1].text() == "Sem 3" and _focus() is popup.rows[1]

    # Recolour from the row's ⋯ menu, with the keyboard.
    QTest.keyClick(popup.rows[1], Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    menu = popup.row_menu
    assert menu is not None
    qtbot.waitUntil(menu.isVisible, timeout=WAIT_MS)
    QTest.keyClick(menu, Qt.Key.Key_Down)  # Rename
    QTest.keyClick(menu, Qt.Key.Key_Down)  # Colour
    QTest.keyClick(menu, Qt.Key.Key_Right)
    colours = menu.findChild(QMenu, "tagColourMenu")
    assert colours is not None
    qtbot.waitUntil(colours.isVisible, timeout=WAIT_MS)
    QTest.keyClick(colours, Qt.Key.Key_Down)  # Red (Grey is first)
    QTest.keyClick(colours, Qt.Key.Key_Return)
    assert library.repo.list_tags()[1].colour == "tag_red"
    qtbot.waitUntil(lambda: _focus() is popup.rows[1], timeout=WAIT_MS)

    # Delete Labs: asked first, off every notebook, no notebook deleted.
    QTest.keyClick(popup.rows[1], Qt.Key.Key_Up)
    QTest.keyClick(popup.rows[0], Qt.Key.Key_Delete)
    confirm = _top_popup(library)
    assert isinstance(confirm, ConfirmPopup)
    assert confirm.message_label.text() == (
        "“Labs” is removed from 1 notebook. No notebook is deleted."
    )
    QTest.mouseClick(confirm.confirm_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: len(library.window.findChildren(PopupOverlay)) == 1, timeout=WAIT_MS)
    assert [r.text() for r in popup.rows] == ["Sem 3"] and _focus() is popup.rows[0]
    assert library.repo.get_notebook(other.id) is not None
    QTest.keyClick(popup.rows[0], Qt.Key.Key_Escape)
    _wait_closed(qtbot, library)
    assert [p.text() for p in library.card(other.id).tag_pills] == ["Sem 3"]


def _choose_in_funnel(qtbot: QtBot, library: Library, label: str) -> None:
    """Click the funnel and pick ``label`` from its menu with the keyboard."""
    menu = library.screen.sort_menu
    done: list[bool] = []

    def pick() -> None:
        if not menu.isVisible():
            QTimer.singleShot(20, pick)
            return
        target = next(a for a in menu.actions() if a.text() == label)
        menu.setActiveAction(target)
        QTest.keyClick(menu, Qt.Key.Key_Return)
        done.append(True)

    QTimer.singleShot(0, pick)
    QTest.mouseClick(library.screen.sort_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: bool(done) and not menu.isVisible(), timeout=WAIT_MS)


def _tagged_library(library: Library) -> tuple[int, int, int, int, int]:
    repo = library.repo
    a = repo.create_notebook("Alpha")
    b = repo.create_notebook("Beta")
    c = repo.create_notebook("Gamma")
    sem = repo.create_tag("Sem 2", "tag_blue")
    exam = repo.create_tag("Exam soon", "tag_red")
    repo.set_notebook_tag(a.id, sem.id, True)
    repo.set_notebook_tag(b.id, exam.id, True)
    library.screen.reload()
    return a.id, b.id, c.id, sem.id, exam.id


def test_funnel_filters_by_any_tag_with_chips(qtbot: QtBot, library: Library) -> None:
    a, b, c, _, _ = _tagged_library(library)
    screen = library.screen
    assert screen.sort_button.toolTip() == "Sort and filter notebooks"
    assert screen.sort_button.accessibleName() == "Sort and filter notebooks"
    _choose_in_funnel(qtbot, library, "Sem 2")
    assert library.ids() == [a] and [ch.text() for ch in screen.chips] == ["Sem 2  ✕"]
    assert screen.chips_row.isVisible()
    _choose_in_funnel(qtbot, library, "Exam soon")
    assert sorted(library.ids()) == [a, b]  # any of them
    QTest.keyClicks(screen.search, "bet")  # combines with search
    assert library.ids() == [b]
    screen.search.clear()
    # The chip's ✕: the focus goes to the chip left in its place.
    first = screen.chips[0]
    QTest.mouseClick(first, Qt.MouseButton.LeftButton)
    assert [ch.text() for ch in screen.chips] == ["Sem 2  ✕"]
    assert _focus() is screen.chips[0]
    QTest.keyClick(screen.chips[0], Qt.Key.Key_Space)  # the last chip, by keyboard
    assert not screen.chips_row.isVisible() and sorted(library.ids()) == [a, b, c]
    focused = _focus()
    assert focused is not None and focused.isVisible() and screen.isAncestorOf(focused)


def test_no_match_offers_clear_filters(qtbot: QtBot, library: Library) -> None:
    _, _, c, _, _ = _tagged_library(library)
    screen = library.screen
    _choose_in_funnel(qtbot, library, "Sem 2")
    QTest.keyClicks(screen.search, "gamma")
    assert library.ids() == []
    # Said once the notes were searched too, after a pause in typing (task 8.23).
    qtbot.waitUntil(screen.no_match_row.isVisible, timeout=WAIT_MS)
    assert screen.clear_filters_button.isVisible()
    assert "these tags" in screen.empty_label.text()
    QTest.mouseClick(screen.clear_filters_button, Qt.MouseButton.LeftButton)
    assert screen.tag_filter == frozenset() and library.ids() == [c]
    assert _focus() is library.card(c)
    _choose_in_funnel(qtbot, library, "Exam soon")
    _choose_in_funnel(qtbot, library, "Clear filters")
    assert screen.tag_filter == frozenset()


def test_untagging_a_filtered_card_focuses_the_nearest(qtbot: QtBot, library: Library) -> None:
    _, b, c, _, exam = _tagged_library(library)
    library.repo.set_notebook_tag(c, exam, True)
    library.screen.reload()
    _choose_in_funnel(qtbot, library, "Exam soon")
    shown = library.ids()
    assert sorted(shown) == [b, c]
    popup = _open_tags(qtbot, library, shown[0])
    QTest.keyClick(popup.field, Qt.Key.Key_Down)
    exam_row = next(r for r in popup.rows if r.text() == "Exam soon")
    exam_row.setFocus()
    QTest.keyClick(exam_row, Qt.Key.Key_Space)
    QTest.keyClick(exam_row, Qt.Key.Key_Escape)
    _wait_closed(qtbot, library)
    assert library.ids() == [shown[1]]
    qtbot.waitUntil(lambda: _focus() is library.card(shown[1]), timeout=WAIT_MS)


def test_new_notebook_clears_the_filter(qtbot: QtBot, library: Library) -> None:
    *_, sem, _ = _tagged_library(library)
    _choose_in_funnel(qtbot, library, "Sem 2")
    assert library.screen.tag_filter == frozenset({sem})
    library.repo.create_notebook("Imported")  # as an import does, then reload
    library.screen.reload()
    assert library.screen.tag_filter == frozenset()
    assert len(library.ids()) == 4


def test_filter_is_not_remembered_but_tags_are(qtbot: QtBot, tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    book = repo.create_notebook("Computer")
    repo.set_notebook_tag(book.id, repo.create_tag("Sem 2", "tag_blue").id, True)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    screen = NotebooksScreen(repo, tmp_path, settings=settings)
    qtbot.addWidget(screen)
    screen.set_tag_filter({99})
    settings.sync()
    assert not any("tag" in key for key in settings.allKeys())
    again = NotebooksScreen(
        Repository(connect(tmp_path / "library.db")), tmp_path, settings=settings
    )
    qtbot.addWidget(again)
    assert again.tag_filter == frozenset()
    card = again.card(book.id)
    assert card is not None and [p.text() for p in card.tag_pills] == ["Sem 2"]


def test_funnel_without_tags_shows_a_hint(library: Library) -> None:
    library.repo.create_notebook("Computer")
    library.screen.reload()
    library.screen.sort_menu.aboutToShow.emit()
    texts = [a.text() for a in library.screen.sort_menu.actions()]
    assert any("menu" in t and "tags" in t for t in texts)
    assert not library.screen.clear_filters_action.isEnabled()


def test_no_match_text_is_backed_only_over_a_wallpaper() -> None:
    """Over a wallpaper the no-match line and the chips' Clear filters get the theme's
    glass surface; without one they stay plain text (task 8.15 follow-up)."""
    from notes_helper.core.theme_tokens import THEMES
    from notes_helper.ui.theme.qss import build_qss

    for tokens in THEMES.values():
        plain = build_qss(tokens)
        glass = build_qss(tokens, glass=True)
        assert "QLabel#libraryNoMatch" not in plain
        rule = glass[glass.index("QLabel#libraryNoMatch") :]
        assert "QPushButton#chipsClearFilters" in rule.split("{")[0]
        red, green, blue = (int(tokens.surface[i : i + 2], 16) for i in (1, 3, 5))
        assert f"background-color: rgba({red}, {green}, {blue}," in rule.split("}")[0]


def test_the_whole_tag_row_ticks_with_the_app_themed(
    qtbot: QtBot, library: Library, qapp: QApplication
) -> None:
    """As in the app (Fusion and the theme's sheet): a click on the empty right part of a
    row ticks it too, not only a click on its box or name."""
    apply_theme(qapp, DARK)
    try:
        book = library.repo.create_notebook("Computer")
        library.repo.create_tag("A", "tag_blue")
        library.screen.reload()
        popup = _open_tags(qtbot, library, book.id)
        row = popup.rows[0]
        right = QPoint(row.width() - 6, row.height() // 2)
        QTest.mouseClick(row, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, right)
        assert row.isChecked()
        assert [t.name for t in library.repo.notebook_tags(book.id)] == ["A"]
    finally:
        qapp.setStyleSheet("")
