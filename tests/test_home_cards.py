"""Home cards that say more (task 9.6): what a card says, its plain cover's colour, how many
fit on the screen, and the student's own initials, with real input."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations, pairwise
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.cover_colours import COVER_HUES, cover_fill, cover_hue, hue_colour, ink_on
from notes_helper.core.customise import PANEL_SWATCHES, READABLE, card_tint
from notes_helper.core.library import changed_day, initials, shown_initials
from notes_helper.core.model import normalise_initials
from notes_helper.core.theme_styles import STYLES, StyleName, contrast, distance, mix
from notes_helper.db import Repository, connect
from notes_helper.db.files import duplicate_notebook
from notes_helper.db.migrations import MIGRATIONS, migrate
from notes_helper.ui.library.notebook_card import RENAME, NotebookCard
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.rename_popup import RenameNotebookPopup
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import PopupOverlay, popup_open
from notes_helper.ui.theme import DARK, LIGHT
from notes_helper.ui.workshop.screen import NotebookRow

WAIT_MS = 3_000
LEFT = Qt.MouseButton.LeftButton
VERSIONS = [(style, light) for style in StyleName for light in (False, True)]
# One name for each of the five colours.
NAMES = {cover_hue(name): name for name in ("Economics", "Physics I", "Maths", "Law", "History")}


# Initials


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Programming II", "PR"),
        ("Programming 2", "PR"),
        ("Physics I", "PH"),
        ("Calculus (IV)", "CA"),
        ("Discrete Maths XII", "DM"),
        ("Data Structures 101", "DS"),
        ("(Biology) 101", "BI"),
        ("Unit XXXIX", "UN"),
        # Not numbers: these stay as they were.
        ("Vitamin C", "VC"),
        ("Programming ii", "PI"),
        ("Physics IIII", "PI"),
        ("Physics 2B", "P2"),
        ("II", "II"),
        ("101", "10"),
        ("3 Kingdoms", "3K"),
        ("Bahasa Inggeris", "BI"),
        ("Biology", "BI"),
    ],
)
def test_a_number_at_the_end_is_skipped(name: str, expected: str) -> None:
    assert initials(name) == expected


@pytest.mark.parametrize(
    ("typed", "kept"),
    [("bin", "BIN"), (" b i ", "BI"), ("C++", "C"), ("abcd", "ABC"), ("数学", "数学"), ("", None),
     ("--", None), (None, None)],
)  # fmt: skip
def test_own_initials_as_stored(typed: str | None, kept: str | None) -> None:
    assert normalise_initials(typed) == kept


# Storage


def test_upgrade_leaves_notebooks_with_automatic_initials(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    migrate(conn, MIGRATIONS[:19])
    conn.execute("INSERT INTO notebooks(name) VALUES ('Old')")
    assert migrate(conn) == len(MIGRATIONS) - 19
    assert conn.execute("SELECT initials FROM notebooks").fetchall() == [(None,)]
    for wrong in ("", "ABCD"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE notebooks SET initials = ?", (wrong,))
    conn.close()


def test_own_initials_are_stored_copied_and_cleared(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    book = repo.create_notebook("Bahasa Inggeris")
    assert book.initials is None and shown_initials(book) == "BI"
    book = repo.update_notebook(book.id, initials="bin")
    assert book.initials == "BIN" and shown_initials(book) == "BIN"
    assert repo.notebook_summaries()[0].notebook == book
    assert duplicate_notebook(repo, book.id, tmp_path).initials == "BIN"
    assert repo.update_notebook(book.id, name="English").initials == "BIN"  # left alone
    assert repo.update_notebook(book.id, initials=None).initials is None
    repo.close()


# The date


def test_the_year_shows_only_when_it_is_another_one() -> None:
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    assert changed_day("2026-12-23T12:00:00Z", now) == "23 Dec"
    assert changed_day("2026-01-02T12:00:00Z", now) == "2 Jan"
    assert changed_day("2025-12-14T12:00:00Z", now) == "14 Dec 2025"
    assert changed_day("2026-12-12 garbled", now) == "2026-12-12"


# The cover's colour


def test_a_name_always_gets_the_same_colour() -> None:
    assert cover_hue("Biology") == cover_hue(" BIOLOGY ") == "yellow"  # also after a restart
    assert cover_hue("Bahasa Inggeris") == "green"
    assert cover_hue("Programming I") != cover_hue("Programming II")
    assert set(NAMES) == set(COVER_HUES)


@pytest.mark.parametrize("version", VERSIONS, ids=lambda v: f"{v[0].value}-{v[1]}")
def test_plain_covers_show_and_read_in_every_style(version: tuple[StyleName, bool]) -> None:
    tokens = STYLES[version[0]].tokens(light=version[1])
    fills = [cover_fill(tokens, name) for name in NAMES.values()]
    for fill in fills:
        assert contrast(tokens.text, fill) >= READABLE and ink_on(tokens, fill) == tokens.text
        assert distance(fill, tokens.surface) >= 60  # it shows on the card
    for one, other in combinations(fills, 2):
        assert distance(one, other) >= 15
    for swatch in PANEL_SWATCHES:  # the card's own colour: readable, and not its tint
        fill = cover_fill(tokens, "Biology", swatch.colour)
        assert contrast(tokens.text, fill) >= READABLE
        tint = card_tint(tokens, swatch.colour)
        if tint is not None:
            assert fill != mix(tint.colour, tokens.surface, tint.opacity / 100)


def test_ink_reads_on_any_chosen_cover_colour() -> None:
    for tokens in (DARK, LIGHT):
        for fill in ("#ffffff", "#000000", "#ffd84d", "#1a2b3c"):
            assert contrast(ink_on(tokens, fill), fill) >= READABLE


# The screen


@dataclass
class Library:
    repo: Repository
    screen: NotebooksScreen
    window: MainWindow
    qtbot: QtBot

    def add(self, *names: str) -> list[int]:
        ids = [self.repo.create_notebook(name).id for name in names]
        self.screen.reload()
        return ids

    def card(self, notebook_id: int) -> NotebookCard:
        card = self.screen.card(notebook_id)
        assert card is not None
        return card

    def rename(self, notebook_id: int) -> RenameNotebookPopup:
        """Open Rename from the card's menu, by mouse."""
        card = self.card(notebook_id)
        QTest.mouseClick(card.menu_button, LEFT)
        assert card.menu is not None
        QTest.mouseClick(card.menu.buttons[RENAME], LEFT)
        popup = self.window.findChildren(PopupOverlay)[-1].popup
        assert isinstance(popup, RenameNotebookPopup)
        return popup

    def wait_closed(self) -> None:
        self.qtbot.waitUntil(lambda: not popup_open(self.window), timeout=WAIT_MS)


@pytest.fixture
def library(qtbot: QtBot, qapp: QApplication, tmp_path: Path) -> Iterator[Library]:
    apply_theme(qapp, DARK)
    repo = Repository(connect(tmp_path / "library.db"))
    screen = NotebooksScreen(repo, tmp_path)
    window = MainWindow(notebooks_screen=screen)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    yield Library(repo, screen, window, qtbot)
    for overlay in window.findChildren(PopupOverlay):
        overlay.popup.reject()


def test_a_card_says_how_many_notes_and_when_it_changed(library: Library) -> None:
    one, none = library.add("Programming II", "Biology")
    library.repo.create_note(one, "Lecture 1")
    library.repo._conn.execute(
        "UPDATE notebooks SET updated_at = '2020-05-04T12:00:00Z' WHERE id = ?", (none,)
    )
    library.screen.reload()
    today = datetime.now().astimezone()
    assert library.card(one).about_label.full_text() == (
        f"1 note  ·  Changed {today.day} {today:%b}"
    )
    assert library.card(none).about_label.full_text() == "0 notes  ·  Changed 4 May 2020"
    assert library.card(none).accessibleName() == "Biology, 0 notes, changed 4 May 2020"
    assert library.card(one).cover.shown_initials == "PR"


def test_a_plain_cover_is_painted_in_its_colour_and_follows_the_style(
    library: Library, qapp: QApplication
) -> None:
    [book] = library.add("Biology")
    cover = library.card(book).cover

    def painted() -> str:
        return cover.grab().toImage().pixelColor(cover.width() // 2, 20).name()

    assert painted() == cover_fill(DARK, "Biology")
    apply_theme(qapp, LIGHT)
    assert painted() == cover_fill(LIGHT, "Biology")
    apply_theme(qapp, DARK)
    library.repo.update_notebook(book, card_colour="#3b82f6")
    library.screen.reload()
    cover = library.card(book).cover
    assert painted() == cover_fill(DARK, "Biology", "#3b82f6")
    library.repo.update_notebook(book, cover="color:#224466")
    library.screen.reload()
    cover = library.card(book).cover
    assert painted() == "#224466"  # a cover colour that was chosen stays
    assert hue_colour(DARK, "yellow") == DARK.note_yellow


@pytest.mark.parametrize(
    ("width", "height", "per_row", "whole"),
    [(1536, 784, 5, 10), (960, 784, 3, 6)],  # 816 px less Windows' title bar
)
def test_how_many_cards_fit(
    library: Library, width: int, height: int, per_row: int, whole: int
) -> None:
    ids = library.add(*(f"Notebook {n}" for n in "ABCDEFGHIJ"))
    for tag in ("Sem 2", "A tag with a very long name", "Labs"):
        library.repo.set_notebook_tag(ids[0], library.repo.create_tag(tag, "tag_blue").id, True)
    library.screen.reload()
    library.window.setMinimumSize(width, height)  # past the edge of a small screen, to stay
    library.window.resize(width, height)
    cards = library.screen.cards()
    library.qtbot.waitUntil(lambda: len({c.x() for c in cards}) == per_row, timeout=WAIT_MS)
    library.qtbot.wait(20)
    view = library.screen.scroll_area.viewport()

    def shown(card: NotebookCard) -> bool:
        top_left = card.mapTo(view, card.rect().topLeft())
        return view.rect().contains(card.rect().translated(top_left))

    assert sum(shown(card) for card in cards) == whole
    for card in cards:
        inside: list[QWidget] = [card.cover, card.name_label, card.menu_button, card.about_label]
        inside += [w for w in (*card.tag_pills, card.more_tags_pill) if w.isVisible()]
        for widget in inside:
            assert card.rect().contains(widget.geometry()), widget
        # Tags or not, everything above them is at the same height.
        assert card.menu_button.y() == cards[0].menu_button.y()
        assert card.about_label.y() == cards[0].about_label.y()
    pills = [*library.card(ids[0]).tag_pills, library.card(ids[0]).more_tags_pill]
    for left, right in pairwise(pills):
        assert left.geometry().right() < right.x()


# Own initials


def test_type_initials_in_rename(library: Library) -> None:
    [book] = library.add("Bahasa Inggeris")
    popup = library.rename(book)
    library.qtbot.waitUntil(lambda: QApplication.focusWidget() is popup.name_edit)
    assert popup.initials_edit.text() == "" and popup.initials_edit.placeholderText() == "BI"
    QTest.keyClick(popup.name_edit, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is popup.initials_edit
    QTest.keyClicks(popup.initials_edit, "b-i ng")
    assert popup.initials_edit.text() == "BIN"
    QTest.keyClick(popup.initials_edit, Qt.Key.Key_Return)
    library.wait_closed()
    assert library.card(book).cover.shown_initials == "BIN"
    [stored] = library.repo.list_notebooks()
    assert (stored.name, stored.initials) == ("Bahasa Inggeris", "BIN")
    # Emptied: they come from the name again, here a new one.
    popup = library.rename(book)
    assert popup.initials_edit.text() == "BIN"
    popup.name_edit.selectAll()
    QTest.keyClicks(popup.name_edit, "English")
    assert popup.initials_edit.placeholderText() == "EN" and "(EN)" in popup.hint_label.text()
    popup.initials_edit.selectAll()
    QTest.keyClick(popup.initials_edit, Qt.Key.Key_Backspace)
    QTest.mouseClick(popup.confirm_button, LEFT)
    library.wait_closed()
    [stored] = library.repo.list_notebooks()
    assert (stored.name, stored.initials) == ("English", None)
    assert library.card(book).cover.shown_initials == "EN"


def test_initials_typed_with_an_input_method(library: Library) -> None:
    [book] = library.add("Mathematics")
    popup = library.rename(book)
    popup.initials_edit.setFocus()
    composing = QInputMethodEvent("shu'xue", [])
    QApplication.sendEvent(popup.initials_edit, composing)
    assert popup.initials_edit.text() == ""  # still composing: left alone
    done = QInputMethodEvent()
    done.setCommitString("数学")
    QApplication.sendEvent(popup.initials_edit, done)
    assert popup.initials_edit.text() == "数学"
    popup.accept()
    assert library.card(book).cover.shown_initials == "数学"


def test_cancel_keeps_the_initials_and_a_blank_name_the_name(library: Library) -> None:
    [book] = library.add("Biology")
    popup = library.rename(book)
    popup.initials_edit.setFocus()
    QTest.keyClicks(popup.initials_edit, "bio")
    QTest.keyClick(popup.initials_edit, Qt.Key.Key_Escape)
    library.wait_closed()
    assert library.repo.list_notebooks()[0].initials is None
    popup = library.rename(book)
    popup.name_edit.clear()
    assert popup.initials_edit.placeholderText() == "BI"
    popup.initials_edit.setFocus()
    QTest.keyClicks(popup.initials_edit, "bio")
    popup.accept()
    [stored] = library.repo.list_notebooks()
    assert (stored.name, stored.initials) == ("Biology", "BIO")


def test_the_workshop_shows_them_too(library: Library) -> None:
    [book] = library.add("Programming II")

    def tile() -> str:
        row = NotebookRow(library.repo.notebook_summaries()[0])
        library.qtbot.addWidget(row)
        found = row.findChild(QLabel, "workshopTile")
        assert found is not None
        return found.text()

    assert tile() == "PR"
    library.repo.update_notebook(book, initials="P2")
    assert tile() == "P2"
