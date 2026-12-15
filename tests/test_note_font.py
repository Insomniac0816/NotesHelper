"""Task 6.11: the font family note text is drawn in."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from notes_helper.core.model import NodeType
from notes_helper.ui.note_font import PREVIEW_TEXT, installed_families, resolve_family
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.settings import store
from test_edit_mode import (
    CJK,
    MIXED,
    _edit,
    _start,
    test_the_editor_lays_long_cjk_text_out_exactly_as_the_row,
)
from test_edit_mode import _theme as _theme  # the dark theme fixture, as in edit mode
from test_edit_mode import setup as setup
from test_reader_screen import Setup

# Fonts with CJK glyphs on Windows and macOS; any other installed family will do.
CANDIDATES = ("Microsoft JhengHei", "Microsoft YaHei", "SimSun", "PingFang TC", "Songti TC")
MISSING = "No Such Font Family 6.11"


def _other_family(default: str) -> str:
    for family in CANDIDATES:
        if family != default and QFontDatabase.hasFamily(family):
            return family
    for family in installed_families():
        if family != default:
            return family
    pytest.skip("only one font installed")


def _set_font(setup: Setup, name: str) -> None:
    setup.reader.prefs.set(store.NOTE_FONT, name)
    QApplication.processEvents()


def _rows(setup: Setup) -> list[NodeRow]:
    return setup.reader.note_view.rows()


def test_resolve_family_keeps_installed_fonts_only(qapp: QApplication) -> None:
    family = installed_families()[0]
    assert resolve_family(family) == family
    assert resolve_family(f"  {family} ") == family
    assert resolve_family("") is None
    assert resolve_family(MISSING) is None


def test_installed_families_are_sorted_and_the_preview_mixes_scripts(qapp: QApplication) -> None:
    families = installed_families()
    assert families and families == sorted(families, key=str.casefold)
    assert any(c.isascii() and c.isalpha() for c in PREVIEW_TEXT)
    assert any("一" <= c <= "鿿" for c in PREVIEW_TEXT)


def test_the_default_is_the_current_font(setup: Setup) -> None:
    _start(setup)
    assert setup.reader.prefs.get(store.NOTE_FONT) == ""
    assert setup.reader.note_view.font_family is None


def test_changing_the_font_redraws_every_row_and_the_editor(setup: Setup) -> None:
    ids, _ = _start(setup)
    default = _rows(setup)[0].text_font.family()
    looks = [(r.text_font.pixelSize(), r.text_font.weight()) for r in _rows(setup)]
    editor = _edit(setup, ids["Location"])
    family = _other_family(default)
    _set_font(setup, family)
    assert all(r.text_font.family() == family for r in _rows(setup))
    assert editor.font().family() == family
    assert editor.document().defaultFont().family() == family
    # Headings and chapters keep their size and weight: only the family changed.
    assert [(r.text_font.pixelSize(), r.text_font.weight()) for r in _rows(setup)] == looks
    assert any(r.item.node.type is NodeType.CHAPTER for r in _rows(setup))
    _set_font(setup, "")
    assert all(r.text_font.family() == default for r in _rows(setup))
    assert editor.font().family() == default


def test_a_missing_font_falls_back_to_the_default(setup: Setup) -> None:
    _start(setup)
    default = _rows(setup)[0].text_font.family()
    _set_font(setup, _other_family(default))
    _set_font(setup, MISSING)
    assert setup.reader.note_view.font_family is None
    assert all(r.text_font.family() == default for r in _rows(setup))


@pytest.mark.parametrize("width", [520, 1000])
@pytest.mark.parametrize("text", [CJK, MIXED])
@pytest.mark.parametrize("size", [14, 18])
def test_read_and_edit_layout_match_with_another_font(
    setup: Setup, size: int, text: str, width: int
) -> None:
    default = setup.reader.note_view.font().family()
    _set_font(setup, _other_family(default))
    test_the_editor_lays_long_cjk_text_out_exactly_as_the_row(setup, size, text, width)
    assert all(r.text_font.family() != default for r in _rows(setup))
