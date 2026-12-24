"""Version 1.3 wrap-up (task 8.18): its shortcuts on the Shortcuts card, the Getting started
guide with its real callouts, the 1.3 changelog and the credits. Settings > Flashcards is in
``test_flashcards_review.py``."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from notes_helper.core import flashcards, notemate_idle, notemate_react
from notes_helper.core.callout import CALLOUT_TYPES, Callout
from notes_helper.core.guide import PACK_TREE, GuideNode, guide_notes
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.notemate_idle import State
from notes_helper.core.notemate_pack import plan_pack
from notes_helper.core.source_file import IMPORTABLE
from notes_helper.ui import shortcuts
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.shortcuts_popup import ShortcutsPopup
from notes_helper.ui.settings.changelog import CHANGELOG, release_text
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.shortcuts import SHORTCUTS, Group
from test_settings_screen import App, _theme, _window  # noqa: F401 (fixtures)

V13_SHORTCUTS = (
    "pdf_crop",
    "pdf_link",
    "type_chapter",
    "type_heading",
    "type_block",
    "type_line",
    "flashcard",
    "notemate",
    "find",
    "search_notes",
    "more_tools",
)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _settings(app: App) -> SettingsScreen:
    app.window._on_rail("settings")
    screen = app.screen
    screen.resize(1440, 900)
    QApplication.processEvents()
    return screen


def _walk(nodes: tuple[GuideNode, ...], *, boxed: bool = False) -> list[tuple[GuideNode, bool]]:
    """Every row, and whether it is inside a callout."""
    found = []
    for node in nodes:
        found.append((node, boxed))
        found += _walk(node.children, boxed=boxed or node.callout is not None)
    return found


def _guide(title: str = "") -> str:
    """The guide's text, or one note's; a shortcut shows as "<name>"."""
    notes = guide_notes(lambda name: f"<{name}>", lambda mouse: f"[{mouse}]")
    return "\n".join(
        node.content for note in notes if title in ("", note.title) for node, _ in _walk(note.nodes)
    )


# Shortcuts


def test_every_v13_shortcut_is_on_the_card_can_be_recorded_and_none_clash(app: App) -> None:
    screen = _settings(app)
    popup = ShortcutsPopup()
    for name in V13_SHORTCUTS:
        assert shortcuts.can_record(name) and name in screen.recorders, name
        assert name in popup.key_caps, name
    assert shortcuts.default_clashes() == []
    popup.deleteLater()


def test_v13_shortcuts_can_be_recorded_and_the_card_shows_it(app: App) -> None:
    screen = _settings(app)
    for number, name in enumerate(V13_SHORTCUTS, 1):
        text = f"Ctrl+Alt+F{number}"
        assert shortcuts.check_keys(name, text) is None, name
        screen.recorders[name].recorded.emit(text)
        assert shortcuts.keys(name) == (text,), name
    popup = ShortcutsPopup()
    assert set(V13_SHORTCUTS) <= set(popup.key_caps)
    popup.deleteLater()


def test_the_workshop_keys_are_listed_and_fixed() -> None:
    names = {s.name for s in SHORTCUTS if s.group is Group.WORKSHOP}
    assert {"review_show", "review_grade", "review_open", "board_new", "board_connect"} <= names
    assert not any(shortcuts.can_record(name) for name in names)


# The guide


def test_the_guide_describes_every_v13_feature() -> None:
    text = _guide()
    for name in V13_SHORTCUTS:
        assert f"<{name}>" in text, name
    for words in (
        "Insert as cropped image",  # 8.2
        "Text from picture",  # 8.4
        "Traditional",
        "vertical text",
        "PowerPoint",  # 8.5
        "Open original",
        "Speaker notes",
        "follow each other",  # 8.6
        "Workshop",  # 8.7
        "The row".lower(),  # 8.8
        "Drills count towards the schedule",
        "Postpone",  # 8.9
        "Bring forward",
        "Saved graphs",  # 8.10
        "Tidy as mind map",  # 8.11
        "Column width",  # 8.12
        "<scroll_table>",
        "Format > Callout",  # 8.13
        "bookmark",  # 8.14
        "Edit tags…",  # 8.15
        "Link to PDF page…",  # 8.16
        "Notemate",  # 8.20
        "Reactions",  # 8.22
        "text in every note",  # 8.23
        "the new note opens",  # 8.24
        "⋮ in the header",  # 8.27
        "Leaving a note saves it",  # 8.29
        "<more_tools>",  # 8.30
        "Open a notebook and drop",  # 8.32
        "like ink",  # 8.33
        "Review before saving",
        "New cards a day",
    ):
        assert words in text, words


def test_the_numbers_in_the_guide_are_the_ones_in_the_code() -> None:
    mate = _guide("Notemate")
    low, high = (round(n) for n in notemate_idle.FIRST_MINIMUM)
    assert f"{low} to {high} seconds" in mate
    low, high = (round(n) for n in notemate_idle.SHORT_TIMER)
    assert f"{low} to {high} seconds" in mate
    assert f"{notemate_idle.SHORT_LOOP:g} seconds or shorter" in mate
    assert f"{notemate_idle.CHANCE_START:.0%} at first" in mate
    sure = (1 - notemate_idle.CHANCE_START) * notemate_idle.CHANCE_RAMP
    assert f"about {sure:g} seconds later" in mate
    assert f"loop of {notemate_idle.STILL_LOOP_MS / 1000:g} seconds" in mate
    assert f"up to {notemate_idle.MAX_IDLE_PICTURES} pictures from a pack" in mate
    assert f"({notemate_idle.MAX_PICTURES} with Add…" in mate
    assert f"each reaction up to {notemate_idle.MAX_REACTION_PICTURES}" in mate
    assert f"after {notemate_react.SLEEP_AFTER / 60:g} minutes" in mate
    cards, rules = _guide("Flashcards"), flashcards.DEFAULT_RULES
    assert f"New cards a day ({rules.new_a_day})" in cards and rules.reviews_a_day == 0
    assert f"How well to remember ({rules.retention:.0%})" in cards and rules.longest_days == 365
    assert f"over the next {flashcards.POSTPONE_DAYS} days" in cards
    for suffix in IMPORTABLE[1:]:
        assert suffix in _guide("Import a lecture")


def test_the_pack_in_the_guide_is_one_the_app_reads(app: App) -> None:
    """The tree drawn in the Notemate note, read as a pack, fills every state, and is
    stored as one row in the code font."""
    names, folder = [], ""
    for text in PACK_TREE.splitlines()[1:]:
        name = text[4:].split()[0] if text[0] in "├└" else text[8:].split()[0]
        if name.endswith("/"):
            folder = name
        else:
            names.append(name if text[0] in "├└" else folder + name)
    plan = plan_pack((name, 1, False) for name in names)
    found = {state: [entry.name for entry in entries] for state, entries in plan.sets.items()}
    assert not plan.skipped
    assert found == {
        State.IDLE: ["main.gif", "yawn.gif"],
        State.TYPING: ["typing/main.gif", "typing/fast.gif"],
        State.HAPPY: ["happy/jump.gif"],
        State.SLEEPING: ["sleeping/main.webp"],
    }
    app.window.help_menu.getting_started_action.trigger()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None
    note = next(n for n in app.repo.list_notes(guide) if n.title == "Notemate")
    rows = [tn.node for root in app.repo.load_tree(note.id) for tn in root.walk()]
    row = next(node for node in rows if node.content == PACK_TREE)
    assert row.marks == (Mark(0, len(PACK_TREE), Format.CODE),)


def test_the_callouts_of_the_guide_are_few_and_never_nested() -> None:
    notes = guide_notes(lambda name: name, lambda mouse: mouse)
    found = []
    for note in notes:
        rows = [(node, boxed) for node, boxed in _walk(note.nodes) if node.callout is not None]
        assert len(rows) <= 1, note.title  # too many boxes and none stands out
        assert not any(boxed for _, boxed in rows)
        assert all(node.type in CALLOUT_TYPES for node, _ in rows)
        found += [node for node, _ in rows]
    by_text = {node.content: node.callout for node in found}
    assert next(c for t, c in by_text.items() if "read from a picture" in t) is Callout.WARNING
    assert next(c for t, c in by_text.items() if "does not open again" in t) is Callout.IMPORTANT
    assert all(node.type is NodeType.LINE for node in found)


def test_the_guide_opens_with_its_callouts(app: App) -> None:
    app.window.help_menu.getting_started_action.trigger()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None
    note = next(n for n in app.repo.list_notes(guide) if n.title == "Import a lecture")
    app.reader.open_note(note.id)
    boxed = [tn for root in app.repo.load_tree(note.id) for tn in root.walk()]
    boxed = [tn for tn in boxed if tn.node.style.callout is not None]
    assert len(boxed) == 1
    row = app.reader.note_view.row(boxed[0].node.id)
    assert row is not None and row.isVisible()


# About


def test_the_changelog_is_for_1_3_and_names_every_feature() -> None:
    assert [release.version for release in CHANGELOG] == ["1.3"]
    text = release_text(CHANGELOG[0])
    for words in (
        "PowerPoint", "Scanned", "Crop", "Link the note", "Workshop", "Flashcards", "Reschedule",
        "Concept maps", "Graph sketcher", "Callouts", "Search every note", "Bookmark", "tag",
        "Notemate", "Tables", "Ctrl+Shift+1", "Leaving a note", "Citrus", "Grimoire",
        "Review before saving", "Fixes",
    ):  # fmt: skip
        assert words in text, words


def test_about_credits_the_text_reader(app: App) -> None:
    screen = _settings(app)
    screen.show_category("about")
    texts = " ".join(label.text() for label in screen.ocr_credits_row.findChildren(QLabel))
    for name in ("PP-OCRv6", "PaddleOCR", "ONNX Runtime", "Apache", "MIT"):
        assert name in texts
    QTest.keyClicks(screen.search, "onnx")
    assert screen.ocr_credits_row in screen.matches
