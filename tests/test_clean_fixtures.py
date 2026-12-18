"""Cleaning the real fixture PDFs. Skipped when a PDF is not on this machine.

Task 2.2's checks:

- Every item an expected file lists as removed (watermark, header, footer, page number,
  repeated image, table of contents) is removed, with that reason, on that page.
- No body text is lost: every expected node is still on its page after cleaning, in order
  (compared without spaces and line-end hyphens, as in ``test_extract_fixtures.py``).
- On every fixture with a text layer, written or not, no page number, credit line or text
  repeated across the margins of many pages is left. An exercise labelled "(c)" is not a
  credit line.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pytest

from fixture_loader import FIXTURES_DIR, Fixture, fixture_names, load_expected, require_fixture
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import CleanConfig, ExtractResult, Image, Page, ScannedPdfError

_BULLETS = re.compile(r"[•▪▫◦●○■□►▸▶➢➤✓✔❖◆◇-]")
_QUOTES = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")
_WRAP_HYPHEN = re.compile(r"(?<=\w)-\s+(?=\w)")
_LIST_LABEL = re.compile(r"^\([a-z]\)\s+")  # "(c) Sketch the graphs ..."
_IMAGE = "\x00"  # stands for an image in the page text


def _norm(text: str) -> str:
    return " ".join(_BULLETS.sub(" ", text.translate(_QUOTES)).split())


def _squeeze(text: str) -> str:
    return "".join(text.split())


def _page_text(page: Page) -> str:
    """The page's text without spaces, and without hyphens that end a line inside a word.
    The hyphens go before ``_norm`` drops "-" with the bullets."""
    joined = " ".join(_IMAGE if isinstance(it, Image) else it.text for it in page.items)
    return _squeeze(_norm(_WRAP_HYPHEN.sub("", joined)))


_cache: dict[str, ExtractResult] = {}


def _cleaned(fixture: Fixture, tmp_path: Path) -> ExtractResult:
    if fixture.name not in _cache:
        _cache[fixture.name] = clean(extract(fixture.pdf_path, tmp_path / "images"))
    return _cache[fixture.name]


def _written() -> list[str]:
    """Fixtures with a written expected tree that are not scanned; PDFs may be missing."""
    names = []
    for name in fixture_names():
        expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        if expected.is_written and not expected.is_scanned:
            names.append(name)
    return names


def _with_text() -> list[str]:
    """Every fixture that is not scanned, written or not."""
    return [
        name
        for name in fixture_names()
        if not load_expected(FIXTURES_DIR / "expected" / f"{name}.json").is_scanned
    ]


@pytest.mark.parametrize("name", _written())
def test_expected_removed_items_are_removed(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    result = _cleaned(fixture, tmp_path)
    removed = {(r.page, r.reason, _norm(r.content)) for r in result.removed}
    images = {(r.page, r.reason) for r in result.removed if isinstance(r.item, Image)}
    missing = []
    for item in fixture.expected.removed or ():
        if item.reason == "hidden_text":
            continue  # checked by test_extract_fixtures
        if item.reason == "repeated_image":  # the content is the student's own words
            found = (item.page, item.reason) in images
        else:
            found = (item.page, item.reason, _norm(item.content)) in removed
        if not found:
            missing.append((item.page, item.reason, item.content))
    assert missing == []


def _lost_node(fixture: Fixture, result: ExtractResult) -> str | None:
    """The first expected text not on its page in order after cleaning; None if none."""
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
                        f"page {page.number}: {needle!r} missing after cleaning; text from "
                        f"there: {text[pos : pos + 200]!r}"
                    )
                pos = found + len(needle)
    return None


@pytest.mark.parametrize("name", _written())
def test_no_expected_node_is_removed(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    problem = _lost_node(fixture, _cleaned(fixture, tmp_path))
    if problem and fixture.expected.order_issue:
        pytest.xfail(f"{fixture.expected.order_issue}: {problem}")
    assert problem is None, problem


@pytest.mark.parametrize("name", _with_text())
def test_no_margin_repeat_or_page_number_is_left(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    try:
        result = _cleaned(fixture, tmp_path)
    except ScannedPdfError:
        pytest.skip("scanned")
    config = CleanConfig()
    credits = [re.compile(p, re.IGNORECASE) for p in config.credit_patterns]
    pages_of: dict[str, set[int]] = defaultdict(set)
    problems = []
    for page in result.pages:
        band = config.margin_band_share * page.height
        for line in page.lines:
            if band < line.box[3] and line.box[1] < page.height - band:
                continue  # not wholly in the top or bottom margin band
            text = line.text.strip()
            if text == str(page.number):
                problems.append(f"page {page.number}: page number {text!r}")
            if any(p.search(_LIST_LABEL.sub("", text)) for p in credits):
                problems.append(f"page {page.number}: credit line {text!r}")
            pages_of[text.casefold()].add(page.number)
    # Stricter than the cleaner's own 50%: nothing left repeats on a third of the pages.
    limit = max(3, len(result.pages) / 3)
    problems += [
        f"{text!r} left on {len(pages)} pages"
        for text, pages in pages_of.items()
        if len(pages) > limit
    ]
    assert problems == []
