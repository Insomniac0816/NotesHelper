"""Scanned PDFs read by OCR, scored against their expected tree (task 8.4).

The made-up scan in ``tests/data`` is in the repository, so it is always checked. A scanned
fixture is checked when its PDF is on this machine and its tree is written; only the pages in
its ``pages`` are read, as reading takes a few seconds a page.

Two scores. The characters: how many of the expected ones were read, wherever they ended up.
The tree, as for every fixture (``min_score``), with a character or two misread forgiven, as
the first score covers those.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path

import pytest

from fixture_loader import (
    FIXTURES_DIR,
    Expected,
    fixture_names,
    load_expected,
    require_fixture,
)
from notes_helper.importer.build import BuildResult, DraftNode, build_tree
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import ExtractResult
from notes_helper.importer.scan import read_scanned_pages
from test_build_fixtures import score

DATA = Path(__file__).parent / "data"
MIN_READ = 0.95  # of the expected characters
ALIKE = 0.9  # text this like the expected text is that text, a little misread


def _read(pdf: Path, expected: Expected, image_dir: Path) -> tuple[ExtractResult, BuildResult]:
    found = extract(pdf, image_dir, scans=True)
    pages = tuple(page for page in found.pages if expected.covers_page(page.number))
    cleaned = clean(read_scanned_pages(pdf, replace(found, pages=pages)))
    return cleaned, build_tree(cleaned)


def _squeeze(text: str) -> str:
    return "".join(text.split()).casefold()


def _characters_read(expected: Expected, cleaned: ExtractResult) -> float:
    """The share of the expected characters read on their page, in order within a node. A run
    of one or two that match by chance does not count."""
    pages = {
        page.number: "".join(_squeeze(line.text) for line in page.lines) for page in cleaned.pages
    }
    read = total = 0
    for node in expected.all_nodes():
        if node.type == "image":
            continue
        text = _squeeze(node.content)
        match = SequenceMatcher(None, text, pages[node.source_page], autojunk=False)
        total += len(text)
        read += sum(b.size for b in match.get_matching_blocks() if b.size >= min(3, len(text)))
    return read / total


def _forgiven(node: DraftNode, texts: dict[int, list[str]]) -> DraftNode:
    """``node`` and all under it, each with the expected text it is nearly the same as."""

    def alike(text: str) -> float:
        a, b = _squeeze(text), _squeeze(node.content)
        return SequenceMatcher(None, a, b, autojunk=False).ratio()

    best = max(texts.get(node.source_page, []), key=alike, default=node.content)
    return replace(
        node,
        content=best if alike(best) >= ALIKE else node.content,
        children=[_forgiven(child, texts) for child in node.children],
    )


def _check_score(pdf: Path, expected: Expected, image_dir: Path) -> ExtractResult:
    cleaned, built = _read(pdf, expected, image_dir)
    read = _characters_read(expected, cleaned)
    assert read >= MIN_READ, f"only {read:.1%} of the characters were read"
    texts: dict[int, list[str]] = defaultdict(list)
    for node in expected.all_nodes():
        texts[node.source_page].append(node.content)
    result = score(expected, [_forgiven(node, texts) for node in built.nodes])
    print(f"characters {read:.1%}, tree {result.value:.0%}")
    assert result.value >= expected.min_score, "\n".join(
        [f"score {result.value:.0%}", *result.failures, *result.extra]
    )
    return cleaned


def test_made_up_scan_in_english_and_chinese(tmp_path: Path) -> None:
    expected = load_expected(DATA / "scan-en-zh.json")
    cleaned = _check_score(DATA / "scan-en-zh.pdf", expected, tmp_path)
    assert expected.removed is not None
    listed = {(r.page, r.content, r.reason) for r in expected.removed}
    found = {(r.page, r.content, r.reason) for r in cleaned.removed}
    assert listed <= found
    # Only the page pictures go besides, each flagged.
    assert {(page, reason) for page, _, reason in found - listed} == {
        (page, "scanned_page") for page in range(1, 5)
    }


def _scanned() -> list[str]:
    names = []
    for name in fixture_names():
        expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        if expected.is_scanned and expected.nodes:
            names.append(name)
    return names


@pytest.mark.parametrize("name", _scanned())
def test_scanned_fixture_matches_expected(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    _check_score(fixture.pdf_path, fixture.expected, tmp_path)
