"""Task 9.8: a font for one notebook. How it is stored, copied and backed up, the font its
notes are really drawn in beside the fonts in Settings, and its pop-up, with real input."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont, QRawFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.languages import Language, write_fonts
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.db.backup import DATABASE, create_backup
from notes_helper.db.files import duplicate_notebook
from notes_helper.db.migrations import MIGRATIONS, migrate
from notes_helper.ui.library.font_popup import SAME_TEXT, NotebookFontPopup
from notes_helper.ui.library.notebook_card import FONT, NotebookCard
from notes_helper.ui.note_font import NoteFonts, families_for, installed_families, resolve_fonts
from notes_helper.ui.overlay import PopupOverlay, popup_open
from notes_helper.ui.reader.pdf_export import build_document
from notes_helper.ui.settings import store
from notes_helper.ui.settings.language_fonts import MISSING_TEXT
from test_backup import _restore
from test_edit_mode import _theme as _theme  # the dark theme fixture, as in edit mode
from test_edit_mode import setup as setup
from test_language_fonts import MISSING, NOTE_FONT, C, J, K, R, _document, _drawn, _pick, _row
from test_language_fonts import fonts as fonts
from test_reader_screen import Setup
from test_settings_screen import App, _window

WAIT_MS = 3_000
LEFT = Qt.MouseButton.LeftButton
SENTENCE = "Hi 講義 Привет 강의 end"


# Storage


def test_upgrade_leaves_notebooks_with_the_settings_font(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    migrate(conn, MIGRATIONS[:20])
    conn.execute("INSERT INTO notebooks(name) VALUES ('Old')")
    assert migrate(conn) == len(MIGRATIONS) - 20
    assert conn.execute("SELECT font FROM notebooks").fetchall() == [(None,)]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE notebooks SET font = ''")
    conn.close()


def test_the_font_is_stored_copied_and_cleared(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    book = repo.create_notebook("Mandarin")
    assert book.font is None
    book = repo.update_notebook(book.id, font=" KaiTi ")
    assert book.font == "KaiTi"
    [summary] = repo.notebook_summaries()
    assert summary.notebook == book and (summary.notes, summary.figures) == (0, 0)
    assert duplicate_notebook(repo, book.id, tmp_path).font == "KaiTi"
    assert repo.update_notebook(book.id, name="Chinese").font == "KaiTi"  # left alone
    assert repo.update_notebook(book.id, font="").font is None
    repo.close()


def test_a_backup_keeps_the_font_even_one_not_installed(tmp_path: Path) -> None:
    library = tmp_path / "lib"
    library.mkdir()
    repo = Repository(connect(library / DATABASE))
    book = repo.create_notebook("Mandarin")
    repo.update_notebook(book.id, font=MISSING)
    made = create_backup(library, tmp_path / "b.zip")
    repo.update_notebook(book.id, font=None)
    repo.close()
    _restore(made, library)
    repo = Repository(connect(library / DATABASE))
    [restored] = repo.list_notebooks()
    assert restored.font == MISSING
    repo.close()


# Which font wins


def test_the_notebooks_font_goes_before_those_of_settings(
    qapp: QApplication, fonts: dict[Language, str]
) -> None:
    stored = write_fonts(fonts.items())
    plain = resolve_fonts(NOTE_FONT, stored)
    assert plain == NoteFonts(NOTE_FONT, tuple(fonts.items()))
    for none in (None, "", MISSING):
        assert resolve_fonts(NOTE_FONT, stored, none) == plain
    # A font for Chinese draws Chinese; the languages it lacks keep theirs.
    other = _pick(C, NOTE_FONT, fonts[C], *fonts.values())
    found = resolve_fonts(NOTE_FONT, stored, other)
    assert found.family == other and dict(found.languages).get(C, other) == other
    assert not {f for x, f in found.languages if x is C} & {fonts[C]}
    # With nothing set in Settings it is all there is.
    assert resolve_fonts("", "", other) == NoteFonts(other)


def test_shared_characters_stay_in_the_notebooks_font(
    qapp: QApplication, fonts: dict[Language, str]
) -> None:
    """The ideographs of a Chinese notebook do not go to a Japanese font set in Settings, nor
    a Japanese notebook's rows of kanji alone to a Chinese one."""
    chinese, japanese = fonts[C], fonts[J]

    def font_of(text: str, found: NoteFonts) -> str | None:
        parts = {font for _, _, font in found.stretches(text)}
        assert len(parts) <= 1
        return parts.pop() if parts else found.family

    found = resolve_fonts("", write_fonts([(J, japanese)]), chinese)
    assert font_of("人大", found) == chinese and font_of("人大の", found) == japanese
    found = resolve_fonts("", write_fonts([(C, chinese), (K, fonts[K])]), japanese)
    assert font_of("東京", found) == font_of("東京の", found) == japanese


# Drawing


def _notebook(setup: Setup | App, name: str, font: str | None, text: str) -> tuple[int, int, int]:
    """A notebook with one note of one line: their ids."""
    book = setup.repo.create_notebook(name, font=font)
    note = setup.repo.create_note(book.id, name)
    return book.id, note.id, setup.repo.add_node(note.id, NodeType.LINE, text).id


def test_only_the_notebooks_own_notes_use_it(setup: Setup, tmp_path: Path) -> None:
    own = _pick(R, NOTE_FONT)
    setup.reader.prefs.set(store.NOTE_FONT, NOTE_FONT)
    text = "Привет Location"
    book, note, line = _notebook(setup, "Russian", own, text)
    other, _, other_line = _notebook(setup, "History", None, text)
    gone, _, gone_line = _notebook(setup, "Restored", MISSING, text)
    reader = setup.reader
    assert reader.show_notebook(book)
    assert set(_drawn(_row(setup, line)).values()) == {own}
    # Settings change under it: the notebook keeps its own.
    reader.prefs.set(store.NOTE_FONT, "Courier New")
    assert set(_drawn(_row(setup, line)).values()) == {own}
    reader.prefs.set(store.NOTE_FONT, NOTE_FONT)
    # Typing draws as reading does.
    assert reader.enter_edit_mode()
    assert reader.note_view.edit(line)
    editor = reader.note_view.editor
    assert editor is not None
    QTest.keyClicks(editor, " more")
    assert set(_document(editor.document()).values()) == {own}
    assert reader.leave_edit_mode()
    document, _ = build_document(setup.repo.load_tree(note), tmp_path, reader.export.pdf_look())
    document.documentLayout().documentSize()  # lays it out
    assert set(_document(document).values()) == {own}

    for each, row in ((other, other_line), (gone, gone_line)):
        assert reader.show_notebook(each)
        assert set(_drawn(_row(setup, row)).values()) == {NOTE_FONT}
        assert reader.export.pdf_look().family == NOTE_FONT
    assert reader.show_notebook(book)
    assert reader.note_view.font_family == own


def test_a_mixed_row_beside_the_fonts_of_settings(setup: Setup, fonts: dict[Language, str]) -> None:
    own = _pick(C, NOTE_FONT, *fonts.values())
    prefs = setup.reader.prefs
    prefs.set(store.NOTE_FONT, NOTE_FONT)
    prefs.set(store.LANGUAGE_FONTS, write_fonts([(C, fonts[C]), (K, fonts[K])]))
    book, _, line = _notebook(setup, "Mandarin", own, SENTENCE)
    assert setup.reader.show_notebook(book)
    drawn = _drawn(_row(setup, line))
    assert {drawn[c] for c in "講義"} == {own}
    assert drawn["H"] == own
    if own not in families_for(K):
        assert drawn["강"] == fonts[K]
    elif QRawFont.fromFont(QFont(own)).supportsCharacter("강"):
        assert drawn["강"] == own
    # else it says it holds Korean and does not (Heiti SC on a Mac): the system picks a font


# The pop-up


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _card(app: App, book: int) -> NotebookCard:
    screen = app.window.notebooks_screen
    assert screen is not None
    screen.reload()
    card = screen.card(book)
    assert card is not None
    return card


def _choose_font(app: App, card: NotebookCard, *, by_key: bool = False) -> NotebookFontPopup:
    """Open Font… from the card's ⋮ menu."""
    if by_key:
        card.setFocus()
        QTest.keyClick(card, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    else:
        QTest.mouseClick(card.menu_button, LEFT)
    menu = card.menu
    assert menu is not None
    if by_key:
        for _ in range(list(menu.buttons).index(FONT)):
            QTest.keyClick(menu, Qt.Key.Key_Down)
        QTest.keyClick(menu, Qt.Key.Key_Return)
    else:
        QTest.mouseClick(menu.buttons[FONT], LEFT)
    popup = app.window.findChildren(PopupOverlay)[-1].popup
    assert isinstance(popup, NotebookFontPopup)
    assert QApplication.focusWidget() is popup.combo
    return popup


def _wait_closed(qtbot: QtBot, app: App) -> None:
    qtbot.waitUntil(lambda: not popup_open(app.window), timeout=WAIT_MS)


def _type_font(popup: NotebookFontPopup, family: str) -> None:
    """Type the font's name in the closed list, as a student can."""
    QTest.keyClicks(popup.combo, family)
    assert popup.combo.currentData() == family


def test_set_and_clear_it_from_the_card(qtbot: QtBot, app: App) -> None:
    book, _, line = _notebook(app, "Russian", None, "Привет")
    card = _card(app, book)
    popup = _choose_font(app, card)
    assert popup.combo.currentText() == SAME_TEXT and popup.font_name is None
    assert popup.combo.count() == 1 + len(installed_families())
    _type_font(popup, NOTE_FONT)
    assert NOTE_FONT in popup.sample.styleSheet()
    QTest.mouseClick(popup.confirm_button, LEFT)
    _wait_closed(qtbot, app)
    assert QApplication.focusWidget() is card
    [stored] = app.repo.list_notebooks()
    assert stored.font == NOTE_FONT

    # Enter on the card opens the notebook, in its font.
    QTest.keyClick(card, Qt.Key.Key_Return)
    reader = app.window.reader
    assert reader is not None and reader.isVisible()
    assert reader.note_view.font_family == NOTE_FONT
    row = reader.note_view.row(line)
    assert row is not None and set(_drawn(row).values()) == {NOTE_FONT}

    # Off again, by keys alone.
    app.window.show_notebooks()
    card = _card(app, book)
    popup = _choose_font(app, card, by_key=True)
    assert popup.font_name == NOTE_FONT
    QTest.keyClick(popup.combo, Qt.Key.Key_Home)
    QTest.keyClick(popup.combo, Qt.Key.Key_Return)
    _wait_closed(qtbot, app)
    assert QApplication.focusWidget() is card
    assert app.repo.list_notebooks()[0].font is None
    QTest.keyClick(card, Qt.Key.Key_Return)
    assert reader.note_view.font_family is None


@pytest.mark.parametrize("how", ["escape", "cancel", "outside", "unchanged"])
def test_closing_it_with_nothing_changed_keeps_the_card(qtbot: QtBot, app: App, how: str) -> None:
    book, _, _ = _notebook(app, "Russian", NOTE_FONT, "Привет")
    before = app.repo.list_notebooks()
    card = _card(app, book)
    popup = _choose_font(app, card)
    if how != "unchanged":
        QTest.keyClick(popup.combo, Qt.Key.Key_Home)
        assert popup.font_name is None
    if how == "escape":
        QTest.keyClick(popup.combo, Qt.Key.Key_Escape)
    elif how == "cancel":
        QTest.mouseClick(popup.cancel_button, LEFT)
    elif how == "outside":
        overlay = app.window.findChildren(PopupOverlay)[-1]
        QTest.mouseClick(overlay, LEFT, pos=QPoint(5, 5))
    else:
        QTest.mouseClick(popup.confirm_button, LEFT)
    _wait_closed(qtbot, app)
    assert QApplication.focusWidget() is card
    assert app.repo.list_notebooks() == before


def test_a_font_not_installed_here_is_named_and_kept(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.NOTE_FONT, NOTE_FONT)
    book, _, _ = _notebook(app, "Restored", MISSING, "Привет")
    card = _card(app, book)
    popup = _choose_font(app, card)
    assert popup.combo.currentText() == MISSING_TEXT.format(font=MISSING)
    assert NOTE_FONT in popup.sample.styleSheet()  # what its notes are drawn in here
    assert popup.width() <= 440
    QTest.keyClick(popup.combo, Qt.Key.Key_Return)
    _wait_closed(qtbot, app)
    assert QApplication.focusWidget() is card
    assert app.repo.list_notebooks()[0].font == MISSING


def test_it_is_there_after_a_restart(app: App, qtbot: QtBot) -> None:
    book, note, _ = _notebook(app, "Russian", NOTE_FONT, "Привет")
    again = _window(qtbot, app.folder)
    again.window.open_notebook(book, note)
    assert again.window.reader is not None
    assert again.window.reader.note_view.font_family == NOTE_FONT


def test_a_font_that_cannot_be_stored_says_so(
    qtbot: QtBot, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    book, _, _ = _notebook(app, "Russian", None, "Привет")
    popup = _choose_font(app, _card(app, book))
    _type_font(popup, NOTE_FONT)

    def fail(*_: object, **__: object) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(app.repo, "update_notebook", fail)
    QTest.keyClick(popup.combo, Qt.Key.Key_Return)
    message = app.window.findChildren(PopupOverlay)[-1].popup
    assert message is not popup and message.isVisible()
    QTest.keyClick(message, Qt.Key.Key_Escape)
    _wait_closed(qtbot, app)
    card = _card(app, book)
    assert QApplication.focusWidget() is card
    assert app.repo.list_notebooks()[0].font is None
