"""Version 1.4 wrap-up (task 9.18): the Card size setting, the search bar Settings shares with
a note, every 1.4 setting and shortcut in its place, and the guide and changelog for 1.4."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.guide import LATEX_TITLE, GuideNode, guide_notes
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import ALL_SETTINGS, LOCAL_PREFIXES, CardSize
from notes_helper.core.table import Table
from notes_helper.ui import shortcuts
from notes_helper.ui.help.guide_notebook import PICTURES_DIR, keys_text, mouse_text
from notes_helper.ui.help.shortcuts_popup import ShortcutsPopup
from notes_helper.ui.library.cover_dialog import preview_size
from notes_helper.ui.library.notebook_card import CARD_SHAPES
from notes_helper.ui.search_field import SearchBar
from notes_helper.ui.settings import store
from notes_helper.ui.settings.changelog import CHANGELOG, release_text
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import DARK, LIGHT
from notes_helper.ui.themed import apply_theme
from test_settings_screen import App, _theme, _window  # noqa: F401 (fixtures)

LEFT = Qt.MouseButton.LeftButton
V14_SETTINGS = (
    store.CARD_SIZE,
    store.LANGUAGE_FONTS,
    store.READER_WIDTH,
    store.NOTEMATE_LIVELINESS,
)
V14_SHORTCUTS = ("full_screen", "link", "follow_link")


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _settings(app: App, width: int = 1536) -> SettingsScreen:
    app.window.resize(width, 816)
    app.window._on_rail("settings")
    QApplication.processEvents()
    return app.screen


# Settings and shortcuts


def test_every_v14_setting_is_stored_reset_and_in_the_backup() -> None:
    for setting in V14_SETTINGS:
        assert setting in ALL_SETTINGS  # so Reset to defaults and tokens.json know it
        assert not setting.key.startswith(LOCAL_PREFIXES)  # a restore brings it back


def test_every_v14_shortcut_is_on_the_card_can_be_recorded_and_none_clash(app: App) -> None:
    screen = _settings(app)
    popup = ShortcutsPopup()
    for name in V14_SHORTCUTS:
        assert shortcuts.can_record(name) and name in screen.shortcuts.recorders, name
        assert name in popup.key_caps, name
    assert shortcuts.default_clashes() == []
    popup.deleteLater()


# Card size


def test_card_size_changes_home_at_once_and_is_kept(app: App, tmp_path: Path) -> None:
    home = app.window._notebooks
    assert home is not None
    for n in range(5):
        home.repo.create_notebook(f"Notebook {n}")
    home.reload()
    compact, large = CARD_SHAPES[CardSize.COMPACT], CARD_SHAPES[CardSize.LARGE]
    assert {card.height() for card in home.cards()} == {compact.size.height()}

    screen = _settings(app)
    control = screen.kit.controls[store.CARD_SIZE.key]
    QTest.mouseClick(control.button("large"), LEFT)  # type: ignore[attr-defined]
    assert app.prefs.get(store.CARD_SIZE) is CardSize.LARGE
    assert {card.height() for card in home.cards()} == {large.size.height()}
    app.window.show_notebooks()
    QApplication.processEvents()
    for card in home.cards():
        assert card.cover.height() == large.cover_height
        assert large.min_width <= card.width() <= large.size.width()
        assert card.about_label.isVisible()  # what 9.6 added stays
    popup = home.change_cover(home.cards()[0].notebook_id)
    assert popup is not None and popup.position_view.size() == preview_size(CardSize.LARGE)
    popup.reject()

    home.repo.create_notebook("One more")  # a card made later has the size too
    home.reload()
    assert {card.height() for card in home.cards()} == {large.size.height()}

    qsettings = app.prefs.qsettings
    assert qsettings is not None
    qsettings.sync()
    kept = AppSettings(QSettings(qsettings.fileName(), QSettings.Format.IniFormat))
    assert kept.get(store.CARD_SIZE) is CardSize.LARGE
    app.prefs.reset()
    assert {card.height() for card in home.cards()} == {compact.size.height()}


def test_card_size_is_found_by_searching(app: App) -> None:
    screen = _settings(app)
    for words in ("card size", "compact", "cover"):
        screen.search.setText(words)
        assert "Card size" in {row.title for row in screen.finder.matches}, words


# The search bar in Settings


@pytest.mark.parametrize("tokens", [DARK, LIGHT])
@pytest.mark.parametrize("width", [960, 1536])
def test_the_settings_search_is_the_bar_of_a_note(
    app: App, width: int, tokens: object, qapp: QApplication
) -> None:
    apply_theme(qapp, tokens)  # type: ignore[arg-type]
    screen = _settings(app, width)
    bar = screen.search
    assert type(bar) is SearchBar and type(app.reader.search) is SearchBar
    assert bar.placeholderText().startswith("Find a setting")
    before = bar.geometry()
    assert not screen.search.match_count.isVisible() and not screen.search.next_button.isVisible()
    QTest.mouseClick(bar, LEFT)
    QTest.keyClicks(bar, "page")
    assert bar.geometry() == before  # a search moves nothing
    count = len(screen.finder.matches)
    assert count > 2 and screen.search.match_count.toolTip() == f"1 of {count}"
    assert screen.search.match_count.text() in (f"1 of {count}", f"1/{count}")
    tail = screen.search.next_button.parentWidget()
    assert tail is not None and tail.parentWidget() is bar
    assert tail.x() >= 100 and tail.x() + tail.width() <= bar.width()
    QTest.mouseClick(screen.search.next_button, LEFT)
    assert screen.finder.current_match == 1 and bar.hasFocus()  # typing goes on
    QTest.mouseClick(screen.search.previous_button, LEFT)
    assert screen.finder.current_match == 0 and bar.hasFocus()
    QTest.keyClick(bar, Qt.Key.Key_Return)
    QTest.keyClick(bar, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert screen.finder.current_match == 0
    QTest.keyClick(bar, Qt.Key.Key_Escape)
    assert bar.text() == "" and not screen.search.next_button.isVisible() and bar.hasFocus()


def test_no_match_in_settings_turns_the_buttons_off(app: App) -> None:
    screen = _settings(app)
    QTest.keyClicks(screen.search, "zzzz")
    assert screen.search.match_count.text() == "No matches"
    assert (
        not screen.search.next_button.isEnabled() and not screen.search.previous_button.isEnabled()
    )


# The guide and the changelog


def _guide(title: str = "") -> str:
    def texts(nodes: tuple[GuideNode, ...]) -> list[str]:
        return [t for node in nodes for t in (node.content, *texts(node.children))]

    notes = guide_notes(lambda name: f"<{name}>", lambda mouse: f"[{mouse}]")
    chosen = [note for note in notes if not title or note.title == title]
    assert chosen, title
    return "\n".join(text for note in chosen for text in (note.title, *texts(note.nodes)))


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Welcome", ("errors.log", "Settings > Storage > Open folder")),  # 9.1
        ("Organise your notebooks", ("Rename and initials…", "Card size", "Large")),  # 9.6, 9.18
        ("Organise your notebooks", ("Font…",)),  # 9.8
        ("Read and search", ("Font for other languages", "<full_screen>")),  # 9.7, 9.26
        ("Read and search", ("small icon", "Keep highlighting", "Reader width")),  # 9.28, 9.16
        ("Links between notes", ("[[", "<link>", "<follow_link>", "small chip")),  # 9.9
        ("Import a lecture", ("Open first note", "✕ stops the import", "charts")),  # 9.29, 9.22
        ("Import a lecture", ("draws lines around the cells",)),  # 9.15
        ("Review and restore", ("sorted by reason", "Restore all", "Remove all again")),  # 9.13
        ("Charts and diagrams", ("Chart…", "Bar, Line or Pie", "Make chart…", "Other")),  # 9.21
        ("Charts and diagrams", ("Diagram…", "never measures", "TikZ")),  # 9.25
        ("Graph sketcher", ("Shade", "Best fit", "Add normal curve", "<full_screen>")),  # 9.23-9.26
        ("Flashcards", ("Card box", "Move to day", "Pause", "Start again as new")),  # 9.12
        ("Notemate", ("Liveliness", "Lively", "half as long", "Calm doubles")),  # 9.14
    ],
)
def test_the_guide_describes_every_v14_feature(title: str, words: tuple[str, ...]) -> None:
    text = _guide(title)
    for word in words:
        assert word in text, word


def test_the_guide_sets_the_five_study_words_side_by_side() -> None:
    """From 9.17: Study, Review, Drill, Card box and Reschedule, explained once in one table."""
    workshop = next(n for n in guide_notes(str, str) if n.title == "Workshop")
    tables = [c for n in workshop.nodes for c in n.children if c.type is NodeType.TABLE]
    assert len(tables) == 1
    rows = Table.from_json(tables[0].content).rows
    assert [row[0] for row in rows[1:]] == ["Study", "Review", "Drill", "Card box", "Reschedule"]
    assert "nothing to do with flashcards" in rows[1][1]


def test_the_guide_does_not_fall_into_one_pattern() -> None:
    """The user found the old guide "pretty robotic": "Name: explanation" in line after line."""
    notes = guide_notes(keys_text, mouse_text)
    lines = [
        node.content
        for note in notes
        if note.title != LATEX_TITLE
        for node in _all_nodes(note.nodes)
        if node.type is not NodeType.TABLE and not node.picture and "\n" not in node.content
    ]
    assert len(lines) > 150
    assert sum(bool(re.match(r"[^.?!]{1,40}: ", line)) for line in lines) <= 5
    assert sum(bool(re.match(r"[^.!]{1,60}\? ", line)) for line in lines) <= 10
    assert not [line for line in lines if "!" in line]


def test_the_changelog_is_for_1_4_and_names_every_feature() -> None:
    assert [release.version for release in CHANGELOG] == ["1.4"]
    release = CHANGELOG[0]
    features = " ".join(release.features)
    for words in (
        "Link a heading", "Highlight while you read", "Full screen", "pie charts", "Geometry",
        "best fit", "normal curve", "shade", "Card box", "Chinese", "each notebook", "initials",
        "Large", "small window over the notebook", "by reason", "numbered headings",
        "PowerPoint and Word", "Liveliness", "open faster", "calmer look", "search bar",
        "errors.log", "guide",
    ):  # fmt: skip
        assert words in features, words
    assert "concept map" in release.fixes[0]  # the worst one first, as the task asks
    assert "\nFixes\n" in release_text(release)


# The guide's pictures


def _all_nodes(nodes: tuple[GuideNode, ...]) -> list[GuideNode]:
    return [n for node in nodes for n in (node, *_all_nodes(node.children))]


def _pictures(nodes: tuple[GuideNode, ...]) -> list[GuideNode]:
    return [node for node in _all_nodes(nodes) if node.picture]


def test_the_guides_pictures_are_there_small_and_all_used() -> None:
    """Taken by ``tools/guide_pictures.py``: one set, 2 MB at most."""
    notes = guide_notes(lambda name: name, lambda mouse: mouse)
    named = {p.picture for note in notes for p in _pictures(note.nodes)}
    files = {path.name: path for path in PICTURES_DIR.iterdir()}
    assert named == files.keys()
    assert sum(path.stat().st_size for path in files.values()) < 2 * 1024 * 1024
    for name, path in files.items():
        assert not QImage(str(path)).isNull(), name
    captions = [p.content for note in notes for p in _pictures(note.nodes)]
    assert all(captions) and len(captions) == len(set(captions))
