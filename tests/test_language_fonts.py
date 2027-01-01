"""Task 9.7: fonts for other languages. The font each character is really drawn in (rows,
tables, the editor while typing, PDF), that reading and editing lay text out alike, and the
list in Settings, driven with real input."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QFont, QInputMethodEvent, QTextCursor, QTextDocument, QTextLayout
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.languages import ABOUT, Language, read_fonts, write_fonts
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db.backup import create_backup
from notes_helper.ui.note_font import NoteFonts, families_for, resolve_fonts, system_family
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.pdf_export import build_document
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.settings import store
from notes_helper.ui.settings.language_fonts import MISSING_TEXT, LanguageFontList
from notes_helper.ui.settings.page_appearance import LANGUAGE_FONTS_TITLE
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.text_formats import code_family
from test_edit_mode import (
    CJK,
    CTRL,
    MIXED,
    _edit,
    _key,
    _start,
    test_the_editor_lays_long_cjk_text_out_exactly_as_the_row,
)
from test_edit_mode import _theme as _theme  # the dark theme fixture, as in edit mode
from test_edit_mode import setup as setup
from test_reader_screen import Setup
from test_settings_screen import App, _window
from test_settings_v11 import _open, _restart

C, J, K, R = Language.CHINESE, Language.JAPANESE, Language.KOREAN, Language.CYRILLIC
MISSING = "No Such Font Family 9.7"
# It has Cyrillic of its own, as Segoe UI does: a font only listed after it is never used.
NOTE_FONT = "Arial"
LEFT = Qt.MouseButton.LeftButton
SENTENCE = "Hi 講義 Привет 강의 end"


def _runs(layout: QTextLayout, text: str | None = None) -> dict[str, str]:
    """Each visible character of a laid-out text -> the font it is drawn in (``text``: a
    document's block, whose layout does not say it)."""
    fonts = {}
    text = layout.text() if text is None else text
    for run in layout.glyphRuns(0, len(text), QTextLayout.GlyphRunRetrievalFlag.RetrieveAll):
        for index in run.stringIndexes():
            # At the edge of a fallback font Qt gives a character to both runs: it is drawn
            # by the one that has it.
            if not text[index].isspace() and run.rawFont().supportsCharacter(ord(text[index])):
                fonts[text[index]] = run.rawFont().familyName()
    return fonts


def _drawn(row: NodeRow) -> dict[str, str]:
    return _runs(row._text_layout(row._text_width(row.width()))[0])


def _document(document: QTextDocument) -> dict[str, str]:
    fonts: dict[str, str] = {}
    block = document.begin()
    while block.isValid():
        fonts |= _runs(block.layout(), block.text())
        block = block.next()
    return fonts


def _pick(language: Language, *without: str) -> str:
    """An installed font that holds ``language`` and really draws its sample (a family that
    is a weight of another reports the other's name)."""
    for family in families_for(language):
        layout = QTextLayout(ABOUT[language].sample, QFont(family))
        layout.beginLayout()
        layout.createLine()
        layout.endLayout()
        if family not in without and set(_runs(layout).values()) == {family}:
            return family
    pytest.skip(f"no other font for {language}")


@pytest.fixture
def fonts(qapp: QApplication) -> dict[Language, str]:
    """A font for each of four languages: none the note font, Chinese and Japanese apart."""
    chinese = _pick(C, NOTE_FONT, *families_for(J))
    japanese = _pick(J, NOTE_FONT, chinese)
    return {C: chinese, J: japanese, K: _pick(K, NOTE_FONT), R: _pick(R, NOTE_FONT)}


def _choose(prefs: AppSettings, fonts: dict[Language, str]) -> None:
    prefs.set(store.NOTE_FONT, NOTE_FONT)
    prefs.set(store.LANGUAGE_FONTS, write_fonts(fonts.items()))
    QApplication.processEvents()


def _row(setup: Setup, node_id: int) -> NodeRow:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    return row


def _type_in(setup: Setup, node_id: int, text: str) -> None:
    editor = _edit(setup, node_id)
    editor.selectAll()
    editor.textCursor().insertText(text)
    QApplication.processEvents()


def _assert_sentence(drawn: dict[str, str], fonts: dict[Language, str]) -> None:
    assert {drawn["講"], drawn["義"]} == {fonts[C]}
    assert {drawn[c] for c in "Привет"} == {fonts[R]}
    assert {drawn["강"], drawn["의"]} == {fonts[K]}
    assert not {drawn[c] for c in "Hiend"} & {fonts[C], fonts[R], fonts[K]}


# Drawing


def test_only_installed_fonts_that_hold_the_language_are_used(qapp: QApplication) -> None:
    for language in (C, J, K, R):
        for family in families_for(language):
            assert not family.startswith(("@", "."))
    stored = write_fonts(((R, _pick(R)), (K, MISSING)))
    assert resolve_fonts("", stored) == NoteFonts(None, ((R, _pick(R)),))
    assert resolve_fonts(MISSING, "{broken") == NoteFonts()


def test_a_mixed_row_draws_each_language_in_its_font(
    setup: Setup, fonts: dict[Language, str]
) -> None:
    ids, _ = _start(setup)
    _type_in(setup, ids["Location"], SENTENCE)
    setup.reader.note_view.close_editor()
    row = _row(setup, ids["Location"])
    _choose(setup.reader.prefs, {})
    before = _drawn(row)
    assert before["П"] == NOTE_FONT
    _choose(setup.reader.prefs, fonts)
    _assert_sentence(_drawn(row), fonts)
    _choose(setup.reader.prefs, {})  # all removed: as it was
    assert _drawn(row) == before


def test_shared_ideographs_follow_the_kana_of_their_row(
    setup: Setup, fonts: dict[Language, str]
) -> None:
    ids, _ = _start(setup)
    _type_in(setup, ids["Location"], "人大の")
    _type_in(setup, ids["Capacity"], "人大")
    setup.reader.note_view.close_editor()
    _choose(setup.reader.prefs, fonts)
    assert set(_drawn(_row(setup, ids["Location"])).values()) == {fonts[J]}
    assert set(_drawn(_row(setup, ids["Capacity"])).values()) == {fonts[C]}


def test_code_keeps_its_font_and_bold_takes_the_language_font(
    setup: Setup, fonts: dict[Language, str]
) -> None:
    ids, _ = _start(setup)
    editor = _edit(setup, ids["Location"])
    text = "Привет ЖЩЫ"
    editor.selectAll()
    editor.textCursor().insertText(text)
    for start, end, look in ((0, 6, Format.CODE), (7, 10, Format.BOLD)):
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        assert editor.toggle_format(look)
    marks = editor.marks
    assert len(marks) == 2
    _choose(setup.reader.prefs, fonts)
    editor_drawn = _document(editor.document())
    assert editor.marks == marks  # a look only
    row_drawn = _drawn(_row(setup, ids["Location"]))
    for drawn in (editor_drawn, row_drawn):
        assert {drawn[c] for c in "ЖЩЫ"} == {fonts[R]}
        if code_family() != fonts[R]:
            assert fonts[R] not in {drawn[c] for c in "Привет"}


def test_a_missing_font_falls_back(setup: Setup, fonts: dict[Language, str]) -> None:
    ids, _ = _start(setup)
    _type_in(setup, ids["Location"], SENTENCE)
    setup.reader.note_view.close_editor()
    _choose(setup.reader.prefs, {})
    before = _drawn(_row(setup, ids["Location"]))
    _choose(setup.reader.prefs, {C: MISSING})
    assert _drawn(_row(setup, ids["Location"])) == before


def test_table_cells_and_their_editor_use_the_fonts(
    setup: Setup, fonts: dict[Language, str]
) -> None:
    book = setup.repo.create_notebook("Tables")
    note = setup.repo.create_note(book.id, "Words")
    table = Table((("Word", "語"), ("Привет", "講義")), header=True)
    node = setup.repo.add_node(note.id, NodeType.TABLE, table.to_json())
    assert setup.reader.show_notebook(book.id, note.id)
    _choose(setup.reader.prefs, fonts)

    def cell(r: int, c: int) -> set[str]:
        row = _row(setup, node.id)
        assert isinstance(row, TableRow)
        return set(_runs(row._current_grid().cells[r][c].layout).values())

    assert cell(1, 0) == {fonts[R]} and cell(1, 1) == cell(0, 1) == {fonts[C]}
    swapped = {**fonts, C: fonts[J], J: fonts[C]}
    _choose(setup.reader.prefs, swapped)  # the same fonts, for other languages
    assert cell(1, 1) == {fonts[J]}
    assert setup.reader.enter_edit_mode()
    assert setup.reader.note_view.typing._open_editor(_row(setup, node.id), (1, 0)) is not None
    editor = setup.reader.note_view.editor
    assert editor is not None
    assert set(_document(editor.document()).values()) == {fonts[R]}
    QTest.keyClicks(editor, "x")
    drawn = _document(editor.document())
    assert drawn["П"] == fonts[R] and drawn["x"] != fonts[R]


# Typing


def _commit(widget: QWidget, text: str = "", preedit: str = "") -> None:
    event = QInputMethodEvent(preedit, [])
    event.setCommitString(text)
    QApplication.sendEvent(widget, event)


def test_typing_changes_font_with_the_language_and_undo_is_untouched(
    setup: Setup, fonts: dict[Language, str]
) -> None:
    _choose(setup.reader.prefs, fonts)
    ids, note = _start(setup)
    editor = _edit(setup, ids["Location"], len("Location"))
    assert not note.session.history.can_undo
    for text in (" 講義", " Привет", " 강의"):  # as an input method sends them
        _commit(editor, preedit="jiang")
        _commit(editor, text)
    QTest.keyClicks(editor, " end")
    drawn = _document(editor.document())
    _assert_sentence({**drawn, "H": drawn["L"]}, fonts)
    assert editor.marks == ()
    assert _drawn(_row(setup, ids["Location"])) == drawn
    # Kana typed later makes the row Japanese, and deleting it Chinese again.
    _commit(editor, "の")
    assert _document(editor.document())["講"] == fonts[J]
    _key(editor, Qt.Key.Key_Backspace)
    assert _document(editor.document())["講"] == fonts[C]
    while note.session.history.can_undo:
        _key(editor, Qt.Key.Key_Z, CTRL)
    assert editor.text == "Location"
    assert not set(_document(editor.document()).values()) & set(fonts.values())


def test_a_typed_symbol_name_is_in_its_languages_font_at_once(setup: Setup) -> None:
    greek = _pick(Language.GREEK, NOTE_FONT)
    _choose(setup.reader.prefs, {Language.GREEK: greek})
    ids, _ = _start(setup)
    editor = _edit(setup, ids["Location"], len("Location"))
    QTest.keyClicks(editor, " \\sigma ")
    assert editor.text == "Location \u03c3 "
    drawn = _document(editor.document())
    assert drawn["\u03c3"] == greek and drawn["L"] == NOTE_FONT


def test_opening_a_row_or_changing_a_font_is_not_an_edit(
    setup: Setup, fonts: dict[Language, str]
) -> None:
    book = setup.repo.create_notebook("Words")
    note = setup.repo.create_note(book.id, "Mixed")
    node = setup.repo.add_node(note.id, NodeType.LINE, SENTENCE)
    assert setup.reader.show_notebook(book.id, note.id)
    assert setup.reader.enter_edit_mode()
    editor = _edit(setup, node.id, 3)
    _choose(setup.reader.prefs, fonts)
    _assert_sentence(_document(editor.document()), fonts)
    assert editor.position == 3
    _choose(setup.reader.prefs, {})
    assert not set(_document(editor.document()).values()) & {fonts[R]}
    assert setup.reader.editor is not None
    assert not setup.reader.editor.session.history.can_undo


@pytest.mark.parametrize("width", [520, 1000])
@pytest.mark.parametrize("text", [CJK, MIXED, SENTENCE * 12])
def test_read_and_edit_layout_match_with_language_fonts(
    setup: Setup, fonts: dict[Language, str], text: str, width: int
) -> None:
    _choose(setup.reader.prefs, fonts)
    test_the_editor_lays_long_cjk_text_out_exactly_as_the_row(setup, 16, text, width)


# PDF


def test_a_pdf_draws_each_language_in_its_font(
    setup: Setup, fonts: dict[Language, str], tmp_path: Path
) -> None:
    book = setup.repo.create_notebook("Words")
    note = setup.repo.create_note(book.id, "Mixed")
    marks = (Mark(0, 5, Format.BOLD),)
    setup.repo.add_node(note.id, NodeType.LINE, SENTENCE, marks=marks)
    table = Table((("щит", "の"),))
    setup.repo.add_node(note.id, NodeType.TABLE, table.to_json())
    _choose(setup.reader.prefs, fonts)
    look = setup.reader.export.pdf_look()
    assert look.languages == tuple(fonts.items())
    document, _ = build_document(setup.repo.load_tree(note.id), tmp_path, look)
    document.documentLayout().documentSize()  # lays it out
    assert SENTENCE in document.toPlainText()
    drawn = _document(document)
    _assert_sentence(drawn, fonts)
    assert drawn["щ"] == fonts[R] and drawn["の"] == fonts[J]


# Settings


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _list(app: App) -> tuple[SettingsScreen, LanguageFontList]:
    screen = _open(app)
    screen.page_scroll.ensureWidgetVisible(screen.appearance.language_fonts.add)
    QApplication.processEvents()
    return screen, screen.appearance.language_fonts


def _settle(fonts: LanguageFontList) -> None:
    """After the menu closed: off-screen, Qt leaves no window active then."""
    fonts.window().activateWindow()
    QApplication.processEvents()


def _add(fonts: LanguageFontList, language: Language) -> None:
    """Add ``language`` with the mouse, as a student does."""
    QTest.mouseClick(fonts.add, LEFT)
    menu = fonts.menu
    assert menu.isVisible()
    action = next(a for a in menu.actions() if a.text() == ABOUT[language].label)
    QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(action).center())
    _settle(fonts)


def test_languages_are_added_changed_and_removed_with_real_input(app: App) -> None:
    screen, fonts = _list(app)
    assert not fonts.entries and not fonts.isVisible()
    _add(fonts, R)
    entry = fonts.entry(R)
    assert entry is not None and entry.isVisible()
    assert entry.combo.hasFocus()
    assert entry.sample.text() == ABOUT[R].sample
    # It starts as the system draws it: adding alone changes nothing.
    first = entry.combo.currentData()
    assert first == system_family(R, screen.font())
    assert [entry.combo.itemData(i) for i in range(entry.combo.count())] == families_for(R)

    _key(entry.combo, Qt.Key.Key_Down if entry.combo.currentIndex() == 0 else Qt.Key.Key_Up)
    second = entry.combo.currentData()
    assert second != first
    assert dict(read_fonts(app.prefs.get(store.LANGUAGE_FONTS))) == {R: second}
    assert second in entry.sample.styleSheet() and entry.combo.hasFocus()

    # A language is offered once, and only if this computer has a font for it.
    _add(fonts, C)
    _add(fonts, J)
    assert fonts.hint.isVisible()
    QTest.mouseClick(fonts.add, LEFT)
    labels = [a.text() for a in fonts.menu.actions()]
    fonts.menu.close()
    _settle(fonts)
    offered = [x for x in Language if x not in (R, C, J) and families_for(x)]
    assert labels == [ABOUT[x].label for x in offered]

    # Remove: the focus goes to the next entry, the one before, then Add.
    middle = fonts.entry(C)
    last = fonts.entry(J)
    assert middle is not None and last is not None
    screen.page_scroll.ensureWidgetVisible(middle.remove)
    QTest.mouseClick(middle.remove, LEFT)
    assert last.remove.hasFocus() and not fonts.hint.isVisible()
    _key(last.remove, Qt.Key.Key_Space)
    assert entry.remove.hasFocus()
    _key(entry.remove, Qt.Key.Key_Space)
    assert fonts.add.hasFocus() and not fonts.entries and not fonts.isVisible()
    assert app.prefs.get(store.LANGUAGE_FONTS) == ""


def test_the_add_menu_works_from_the_keyboard(app: App) -> None:
    _, fonts = _list(app)
    fonts.add.setFocus()
    _key(fonts.add, Qt.Key.Key_Space)
    assert fonts.menu.isVisible()
    _key(fonts.menu, Qt.Key.Key_Down)
    _key(fonts.menu, Qt.Key.Key_Return)
    _settle(fonts)
    assert len(fonts.entries) == 1 and fonts.entries[0].combo.hasFocus()


def test_a_font_not_installed_here_is_named_and_kept(app: App) -> None:
    _, fonts = _list(app)
    _choose(app.prefs, {C: MISSING})
    entry = fonts.entry(C)
    assert entry is not None
    assert entry.combo.currentText() == MISSING_TEXT.format(font=MISSING)
    assert entry.sample.styleSheet() == ""
    assert dict(read_fonts(app.prefs.get(store.LANGUAGE_FONTS))) == {C: MISSING}


def test_listing_every_language_never_makes_the_page_wider(app: App) -> None:
    """At 960 px the page is close to its narrowest: more would run past the edge."""
    screen, fonts = _list(app)
    page = screen.page_scroll.widget()
    assert page is not None
    before = page.minimumSizeHint().width()
    _choose(app.prefs, {x: MISSING for x in Language})
    assert len(fonts.entries) == len(Language)
    assert page.minimumSizeHint().width() <= before


def test_the_note_font_preview_shows_them_too(app: App, fonts: dict[Language, str]) -> None:
    screen, _ = _list(app)
    assert "<span" not in screen.appearance.font_preview.text()
    _choose(app.prefs, fonts)
    assert (
        fonts[J] in screen.appearance.font_preview.text()
        and fonts[K] in screen.appearance.font_preview.text()
    )


def test_the_choice_is_found_kept_backed_up_and_reset(
    app: App, fonts: dict[Language, str], tmp_path: Path
) -> None:
    screen, shown = _list(app)
    screen.search.setText("japanese")
    assert LANGUAGE_FONTS_TITLE in [r.title for r in screen.finder.matches]
    screen.search.clear()
    _choose(app.prefs, fonts)
    assert dict(read_fonts(_restart(app).get(store.LANGUAGE_FONTS))) == fonts
    made = create_backup(app.folder, tmp_path / "out.zip")
    with zipfile.ZipFile(made) as archive:
        archive.extract("settings.ini", tmp_path / "out")
    path = str(tmp_path / "out" / "settings.ini")
    restored = AppSettings(QSettings(path, QSettings.Format.IniFormat))
    assert dict(read_fonts(restored.get(store.LANGUAGE_FONTS))) == fonts
    app.prefs.reset()
    assert not shown.entries and app.prefs.get(store.LANGUAGE_FONTS) == ""
