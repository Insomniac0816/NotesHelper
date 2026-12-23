"""Version 1.2 wrap-up (task 7.14): its shortcuts on the Shortcuts card, the Getting started
guide (with its LaTeX page and links), the Saving rows of the editing guide, the 1.2
changelog, and Report a problem under Settings > About.
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.equation import problem
from notes_helper.core.guide import (
    EDITING_GUIDE,
    GUIDE_LINKS,
    LATEX_TITLE,
    GuideNode,
    guide_notes,
    latex_sources,
)
from notes_helper.core.model import NodeType
from notes_helper.ui import shortcuts
from notes_helper.ui.help.editing_guide import EditingGuidePanel
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.settings.changelog import CHANGELOG, release_text
from notes_helper.ui.settings.screen import ISSUES_URL, SettingsScreen
from test_settings_screen import App, _theme, _window  # noqa: F401 (fixtures)

V12_SHORTCUTS = ("subscript", "superscript", "symbol", "equation")


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _settings(app: App) -> SettingsScreen:
    app.window._on_rail("settings")
    screen = app.screen
    screen.resize(1440, 900)
    QApplication.processEvents()
    return screen


def _texts(nodes: tuple[GuideNode, ...]) -> list[str]:
    return [t for n in nodes for t in (n.content, *_texts(n.children))]


def _guide_text() -> str:
    notes = guide_notes(lambda name: f"<{name}>", lambda mouse: f"[{mouse}]")
    return "\n".join(t for n in notes for t in (n.title, *_texts(n.nodes)))


# Shortcuts


def test_every_v12_shortcut_is_on_the_card_and_none_clash(app: App) -> None:
    screen = _settings(app)
    for name in V12_SHORTCUTS:
        assert name in screen.recorders, name
    assert shortcuts.default_clashes() == []


# The guide


def test_the_guide_documents_every_v12_feature() -> None:
    text = _guide_text()
    for name in V12_SHORTCUTS:
        assert f"<{name}>" in text, name
    for words in (
        "H₂O",  # 7.2, 7.20
        "picture cut from the page",  # 7.3
        "Rotation",  # 7.5
        "eight colour schemes",  # 7.6
        "brush",  # 7.7
        "Interface motion",  # 7.8
        "Customise",  # 7.9
        "Copy to my notebooks",  # 7.10
        "several PDFs at once",  # 7.11
        "PDF: the note as it looks",  # 7.13
        "Import theme",  # 7.19
        "symbol picker",  # 7.22
        "$x^2+1$",  # 7.23
        "Type maths as in LaTeX",  # 7.22, 7.23 setting
        "equation editor",  # 7.24
        "Report a problem",  # 7.14
    ):
        assert words in text, words


def test_every_latex_guide_example_draws() -> None:
    sources = latex_sources()
    for command in ("\\frac", "^", "_", "\\sqrt", "\\sum", "\\int", "\\alpha", "\\left("):
        assert any(command in s for s in sources), command
    assert any("pmatrix" in s for s in sources) and any("cases" in s for s in sources)
    assert any("\\text{" in s for s in sources)
    for source in sources:
        assert problem(source) == "", source


def test_the_latex_guide_shows_each_source_beside_its_equation() -> None:
    note = next(
        n for n in guide_notes(lambda name: name, lambda mouse: mouse) if n.title == LATEX_TITLE
    )
    pairs = []
    for heading in note.nodes:
        rows = heading.children
        pairs += [
            (a.content, b.content)
            for a, b in pairwise(rows)
            if a.type is NodeType.LINE and b.type is NodeType.EQUATION
        ]
    assert {source for source, _ in pairs} == set(latex_sources())
    assert all(source == drawn for source, drawn in pairs)
    assert "symbol" in "\n".join(_texts(note.nodes))  # the note on Ctrl+Shift+G
    urls = [link.url for link in GUIDE_LINKS[LATEX_TITLE]]
    assert urls == [
        "https://en.wikibooks.org/wiki/LaTeX/Mathematics",
        "https://www.latex-project.org/help/documentation/",
    ]


def test_latex_guide_links_open_only_on_a_click(app: App) -> None:
    opened: list[QUrl] = []
    reader = app.reader
    reader.url_opener = opened.append
    app.window.help_menu.getting_started_action.trigger()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None
    banner = reader.practice_banner
    assert banner.link_buttons == []  # the Welcome note has none
    latex = next(n for n in app.repo.list_notes(guide) if n.title == LATEX_TITLE)
    reader.open_note(latex.id)
    assert len(banner.link_buttons) == 2 and opened == []  # nothing opens by itself
    QTest.mouseClick(banner.link_buttons[0], Qt.MouseButton.LeftButton)
    assert opened == [QUrl("https://en.wikibooks.org/wiki/LaTeX/Mathematics")]
    focus = QApplication.focusWidget()
    assert focus is reader.note_view or (focus is not None and reader.note_view.isAncestorOf(focus))
    welcome = app.repo.list_notes(guide)[0]
    reader.open_note(welcome.id)
    assert banner.link_buttons == []


# Editing guide > Saving


def test_saving_rows_are_two_lines_at_full_width(qtbot: QtBot) -> None:
    saving = next(g for g in EDITING_GUIDE if g.title == "Saving")
    assert all(row.label for row in saving.rows)
    assert saving.rows[0].label == "Done" and saving.rows[0].text.startswith("Save the changes")
    panel = EditingGuidePanel()
    qtbot.addWidget(panel)
    panel.resize(panel.width(), 900)
    panel.show()
    qtbot.waitExposed(panel)
    labels = {label.text(): label for label in panel.label_labels}
    assert set(labels) == {row.label for row in saving.rows}
    body_width = panel.scroll_area.viewport().width()
    for row in saving.rows:
        description = next(t for t in panel.row_labels if t.text() == row.text)
        label = labels[row.label]
        assert description.y() > label.y()  # under its label
        assert description.width() >= body_width - 40  # the whole panel width
        # one line: no word-a-line squeeze
        assert description.height() <= 2 * description.fontMetrics().lineSpacing()


# About: changelog and Report a problem


def test_the_changelog_has_a_1_2_entry_with_its_fixes() -> None:
    release = CHANGELOG[0]
    assert release.version == "1.2" and len(CHANGELOG) == 1  # 1.1's are on GitHub
    text = release_text(release)
    for words in ("Symbol picker", "equations", "several PDFs", "as a PDF", "Fixes"):
        assert words in text, words
    assert any("last page" in fix for fix in release.fixes)


def test_report_a_problem_opens_issues_only_on_a_click(app: App) -> None:
    screen = _settings(app)
    opened: list[QUrl] = []
    screen.url_opener = opened.append
    screen.show_category("about")
    assert opened == []
    for button in (screen.report_button,):
        screen.page_scroll.ensureWidgetVisible(button)
        assert button.focusPolicy() & Qt.FocusPolicy.TabFocus  # keyboard reachable
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert opened[-1] == QUrl(ISSUES_URL)
        assert QApplication.focusWidget() is button
    assert ISSUES_URL == "https://github.com/Insomniac0816/NotesHelper/issues"
    assert "version" in screen.report_row.description_label.text()


def test_the_issue_templates_exist() -> None:
    folder = Path(__file__).resolve().parents[1] / ".github" / "ISSUE_TEMPLATE"
    bug = (folder / "bug_report.md").read_text(encoding="utf-8")
    for words in ("Version", "Operating system", "What I did", "What I expected"):
        assert words in bug, words
    assert (folder / "feature_request.md").exists() and (folder / "config.yml").exists()


def test_the_editing_guide_fits_its_panel(qtbot: QtBot) -> None:
    """Nothing is cut off at the panel's right edge: keys and buttons included."""
    panel = EditingGuidePanel()
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitExposed(panel)
    viewport = panel.scroll_area.viewport().width()
    body = panel.scroll_area.widget()
    assert body is not None and body.minimumSizeHint().width() <= viewport


def test_the_banner_button_keeps_to_its_text(qtbot: QtBot) -> None:
    from notes_helper.ui.help.practice_banner import PracticeBanner

    banner = PracticeBanner()
    qtbot.addWidget(banner)
    banner.resize(900, 80)
    banner.show()
    qtbot.waitExposed(banner)
    assert banner.copy_button.width() == banner.copy_button.sizeHint().width()
    assert banner.message_label.width() > banner.copy_button.width()


def test_one_button_covers_problems_and_features(app: App) -> None:
    screen = _settings(app)
    assert screen.report_button.text() == "Report a problem or request a feature"
    assert not screen.report_button.isFlat()
