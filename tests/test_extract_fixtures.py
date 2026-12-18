"""Extraction on the real fixture PDFs. Skipped when a PDF is not on this machine.

Task 2.1 only orders lines; joining wrapped lines, dropping bullets and building the tree
come later. So the check is: on each page an expected file covers, the text of every
expected node (and every image node) appears in the extracted page, with each parent's
children in the expected order. Spaces are left out of the comparison, and so is a hyphen
that ends a line inside a word ("inter-" / "sects"): this checks order, and maths in LaTeX
fixtures (task 7.2) is spaced differently from how the expected files write it. Word
spacing is checked by the tree scores (``test_build_fixtures.py``).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fixture_loader import FIXTURES_DIR, Fixture, fixture_names, load_expected, require_fixture
from notes_helper.importer.extract import extract
from notes_helper.importer.items import ExtractResult, Image, Page, ScannedPdfError

_BULLETS = re.compile(r"[•▪▫◦●○■□►▸▶➢➤✓✔❖◆◇\ue000-\uf8ff]")
_WRAP_HYPHEN = re.compile(r"(?<=\w)-\s+(?=\w)")
_IMAGE = "\x00"  # stands for an image in the page text


def _norm(text: str) -> str:
    return " ".join(_BULLETS.sub(" ", text).split())


def _squeeze(text: str) -> str:
    """``text`` without spaces, for comparing order (see the module docstring)."""
    return "".join(text.split())


def _page_text(page: Page) -> str:
    joined = " ".join(_IMAGE if isinstance(it, Image) else _norm(it.text) for it in page.items)
    return _squeeze(_WRAP_HYPHEN.sub("", joined))


_cache: dict[str, ExtractResult] = {}


def _extract(fixture: Fixture, tmp_path: Path) -> ExtractResult:
    if fixture.name not in _cache:
        _cache[fixture.name] = extract(fixture.pdf_path, tmp_path / "images")
    return _cache[fixture.name]


def _written(scanned: bool) -> list[str]:
    """Fixtures with a written expected tree (or a scanned verdict); PDFs may be missing."""
    names = []
    for name in fixture_names():
        expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        if expected.is_written and expected.is_scanned == scanned:
            names.append(name)
    return names


def _order_problem(fixture: Fixture, result: ExtractResult) -> str | None:
    """The first expected text not found in order, as a message; None if all are."""
    for page in result.pages:
        if not fixture.expected.covers_page(page.number):
            continue
        text = _page_text(page)
        for siblings in fixture.expected.sibling_lists():
            pos = 0
            for node in (n for n in siblings if n.source_page == page.number):
                needle = _IMAGE if node.type == "image" else _squeeze(_norm(node.content))
                found = text.find(needle, pos)
                if found < 0:
                    return (
                        f"page {page.number}: {needle!r} not found in order; text from "
                        f"there: {text[pos : pos + 200]!r}"
                    )
                pos = found + len(needle)
    return None


@pytest.mark.parametrize("name", _written(scanned=False))
def test_reading_order_matches_expected(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    problem = _order_problem(fixture, _extract(fixture, tmp_path))
    if problem and fixture.expected.order_issue:
        pytest.xfail(f"{fixture.expected.order_issue}: {problem}")
    assert problem is None, problem


@pytest.mark.parametrize("name", _written(scanned=False))
def test_hidden_text_in_expected_is_removed(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    result = _extract(fixture, tmp_path)
    hidden = {(r.page, _norm(r.content)) for r in result.removed if r.reason == "hidden_text"}
    for item in fixture.expected.removed or ():
        if item.reason == "hidden_text":
            assert (item.page, _norm(item.content)) in hidden


@pytest.mark.parametrize("name", _written(scanned=True))
def test_scanned_fixture_is_reported(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    image_dir = tmp_path / "images"
    with pytest.raises(ScannedPdfError):
        extract(fixture.pdf_path, image_dir)
    assert not image_dir.exists() or list(image_dir.iterdir()) == []


def _tagged_hidden_text() -> list[str]:
    names = []
    for name in fixture_names():
        expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        if "hidden_text" in expected.categories and not expected.is_scanned:
            names.append(name)
    return names


@pytest.mark.parametrize("name", _tagged_hidden_text())
def test_hidden_text_fixture_flags_covered_text(name: str, tmp_path: Path) -> None:
    result = _extract(require_fixture(name), tmp_path)
    assert any(r.reason == "hidden_text" for r in result.removed)
    assert any(page.scanned for page in result.pages)
