"""Building the node tree from the real fixture PDFs. Skipped when a PDF is not on this machine.

Task 2.3's check: the fixtures produce trees matching their expected files at least 80
percent of the time (or the ``min_score`` an expected file sets, for a fixture whose hard
parts belong to a later task). A node counts as right when the result has a node with the same type,
text and page, under a parent with the same type, text and page (or at the top level), in
the same order among its siblings as the expected file. The score is the right nodes over
the expected nodes; for a file that is not partial, extra nodes on its pages count against
it too.

Task 2.4's check: slide fixtures no longer show a slide title twice in a row (merged with
its repeat), and fixtures that are not slide exports build the same tree with the merge
turned off.

Task 7.2's check: every sub- or superscript in an expected file is in the result as Unicode,
on its page, with the characters on either side of it in the same node ("H₂O", "x²+").

Task 7.3's check: every display equation an expected file lists under ``equations`` is an
image node on its page, with a saved picture and the equation's text in its caption, and
search finds it after the PDF is imported.

Task 9.4's check: every word with "ff", "fi" or "fl" in a PDF's own text is whole in one node.
In LaTeX PDFs these are ligatures, one glyph for two or three letters.

Run this file to see each fixture's score and what went wrong:

    uv run python tests/test_build_fixtures.py
"""

from __future__ import annotations

import bisect
import re
import tempfile
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import pytest

from fixture_loader import (
    FIXTURES_DIR,
    Expected,
    ExpectedNode,
    FixtureMissingError,
    NodeType,
    fixture_names,
    load_expected,
    load_fixture,
    require_fixture,
)
from notes_helper.core import model
from notes_helper.core.marks import Format
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.importer.build import BuildResult, DraftNode, build_tree, title_key
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import BuildConfig
from notes_helper.importer.pipeline import import_file
from pdf_builder import open_pdf

_QUOTES = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")

Key = tuple[str, str, int]  # type, text (empty for images), page


def _norm(text: str) -> str:
    return " ".join(text.translate(_QUOTES).split())


def _key(node: ExpectedNode | DraftNode) -> Key:
    text = "" if node.type == "image" else _norm(node.content)
    if node.type == "table" and isinstance(node, DraftNode):  # as SCHEMA.md writes a table
        rows = Table.from_json(node.content).rows
        text = _norm(" ".join(" | ".join(row) for row in rows))
    return (str(node.type), text, node.source_page)


def _label(key: Key | None) -> str:
    if key is None:
        return "(top level)"
    kind, text, page = key
    return f"{kind} p{page} {text[:60]!r}" if text else f"{kind} p{page}"


@dataclass
class Score:
    expected: int = 0
    right: int = 0
    failures: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.expected + len(self.extra)

    @property
    def value(self) -> float:
        return self.right / self.total if self.total else 1.0


def _walk_result(
    nodes: Sequence[DraftNode], parent: DraftNode | None = None
) -> Iterator[tuple[DraftNode, DraftNode | None, int]]:
    for position, node in enumerate(nodes):
        yield node, parent, position
        yield from _walk_result(node.children, node)


def _increasing(positions: Sequence[int]) -> set[int]:
    """Indexes into ``positions`` of one longest strictly increasing run (in order)."""
    tails: list[int] = []  # position values
    tail_index: list[int] = []
    previous = [-1] * len(positions)
    for i, value in enumerate(positions):
        j = bisect.bisect_left(tails, value)
        if j == len(tails):
            tails.append(value)
            tail_index.append(i)
        else:
            tails[j] = value
            tail_index[j] = i
        previous[i] = tail_index[j - 1] if j else -1
    keep: set[int] = set()
    i = tail_index[-1] if tail_index else -1
    while i >= 0:
        keep.add(i)
        i = previous[i]
    return keep


def score(expected: Expected, nodes: Sequence[DraftNode]) -> Score:
    """How much of the expected tree the result gets right (see the module docstring)."""
    result = Score()
    # Result nodes by (key, parent key), with their parent and position among siblings.
    found: dict[tuple[Key, Key | None], list[tuple[DraftNode, DraftNode | None, int]]] = (
        defaultdict(list)
    )
    for node, parent, position in _walk_result(nodes):
        found[(_key(node), _key(parent) if parent else None)].append((node, parent, position))
    used: set[int] = set()

    def check(siblings: Sequence[ExpectedNode], parent_key: Key | None) -> None:
        matched: list[tuple[ExpectedNode, DraftNode | None, int]] = []
        for node in siblings:
            result.expected += 1
            candidates = [
                c for c in found.get((_key(node), parent_key), []) if id(c[0]) not in used
            ]
            if candidates:
                hit, hit_parent, position = candidates[0]
                used.add(id(hit))
                matched.append((node, hit_parent, position))
            else:
                result.failures.append(
                    f"missing or misplaced: {_label(_key(node))} under {_label(parent_key)}"
                )
        # Order is compared among the matches that share one parent node.
        by_parent: dict[int, list[tuple[ExpectedNode, int]]] = defaultdict(list)
        for node, hit_parent, position in matched:
            by_parent[id(hit_parent)].append((node, position))
        for group in by_parent.values():
            keep = _increasing([position for _, position in group])
            for i, (node, _) in enumerate(group):
                if i in keep:
                    result.right += 1
                else:
                    result.failures.append(
                        f"out of order: {_label(_key(node))} under {_label(parent_key)}"
                    )
        for node in siblings:
            check(node.children, _key(node))

    check(expected.nodes or (), None)
    if not expected.partial:
        for node, _, _ in _walk_result(nodes):
            if id(node) not in used and expected.covers_page(node.source_page):
                result.extra.append(f"extra: {_label(_key(node))}")
    return result


# --- The scorer on its own -------------------------------------------------------------


def _e(kind: NodeType, text: str, page: int, *children: ExpectedNode) -> ExpectedNode:
    return ExpectedNode(type=kind, content=text, source_page=page, children=children)


def _d(kind: NodeType, text: str, page: int, *children: DraftNode) -> DraftNode:
    return DraftNode(
        type=model.NodeType(kind), content=text, source_page=page, children=list(children)
    )


def _expected(*nodes: ExpectedNode, partial: bool = False) -> Expected:
    return Expected(
        categories=("slide_export",), pages=(1,), nodes=nodes, removed=(), partial=partial
    )


def test_score_counts_nodes_under_the_right_parent() -> None:
    expected = _expected(_e("chapter", "C", 1, _e("block", "B", 1, _e("line", "x", 1))))
    assert (
        score(expected, [_d("chapter", "C", 1, _d("block", "B", 1, _d("line", "x", 1)))]).value == 1
    )
    wrong = score(expected, [_d("chapter", "C", 1, _d("block", "B", 1), _d("line", "x", 1))])
    assert (wrong.right, wrong.expected) == (2, 3)


def test_score_counts_order_and_extras_unless_partial() -> None:
    expected = _expected(_e("chapter", "C", 1, _e("line", "a", 1), _e("line", "b", 1)))
    swapped = [_d("chapter", "C", 1, _d("line", "b", 1), _d("line", "a", 1), _d("line", "z", 1))]
    full = score(expected, swapped)
    assert (full.right, full.total) == (2, 4)  # one out of order, one extra
    partial = score(_expected(*expected.nodes or (), partial=True), swapped)
    assert (partial.right, partial.total) == (2, 3)


def test_score_ignores_image_captions_and_quote_style() -> None:
    expected = _expected(_e("chapter", "It\u2019s", 1, _e("image", "my words", 1)))
    assert score(expected, [_d("chapter", "It's", 1, _d("image", "", 1))]).value == 1


def test_score_compares_the_cells_of_a_table() -> None:
    expected = _expected(_e("chapter", "C", 1, _e("table", "Name | Count\nApple | 3", 1)))
    right = Table((("Name", "Count"), ("Apple", "3")), header=True).to_json()
    wrong = Table((("Name", "Count"), ("Apple", "")), header=True).to_json()
    assert score(expected, [_d("chapter", "C", 1, _d("table", right, 1))]).value == 1
    assert score(expected, [_d("chapter", "C", 1, _d("table", wrong, 1))]).right == 1


# --- The fixtures ----------------------------------------------------------------------


def _written() -> list[str]:
    """Fixtures with a written expected tree that are not scanned; PDFs may be missing."""
    names = []
    for name in fixture_names():
        expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        if expected.is_written and not expected.is_scanned:
            names.append(name)
    return names


def _build(pdf: Path, image_dir: Path) -> BuildResult:
    return build_tree(clean(extract(pdf, image_dir)))


@pytest.mark.parametrize("name", _written())
def test_fixture_tree_matches_expected(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    result = score(fixture.expected, _build(fixture.pdf_path, tmp_path).nodes)
    assert result.value >= fixture.expected.min_score, "\n".join(
        [f"score {result.value:.0%}", *result.failures, *result.extra]
    )


_SCRIPTS = frozenset("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁽⁾ⁿ₀₁₂₃₄₅₆₇₈₉₊₋₍₎")


def _script_pieces(text: str) -> list[str]:
    """Each run of sub- and superscripts in ``text`` with the character before and after it
    ("H₂O", "O₄²⁻", "x²+"), spaces left out: maths is often spaced differently."""
    text = "".join(text.split())
    pieces = []
    i = 0
    while i < len(text):
        if text[i] not in _SCRIPTS:
            i += 1
            continue
        j = i
        while j < len(text) and text[j] in _SCRIPTS:
            j += 1
        pieces.append(text[max(i - 1, 0) : j + 1])
        i = j
    return pieces


def scripts_missing(expected: Expected, nodes: Sequence[DraftNode]) -> list[str]:
    """Sub- and superscripts of the expected tree (see ``_script_pieces``) that no result
    node on the same page holds."""
    texts: dict[int, list[str]] = defaultdict(list)
    for top in nodes:
        for node in top.walk():
            texts[node.source_page].append("".join(node.content.split()))
    return [
        f"p{node.source_page} {piece!r}"
        for node in expected.all_nodes()
        for piece in _script_pieces(node.content)
        if not any(piece in text for text in texts[node.source_page])
    ]


def _with_scripts() -> list[str]:
    """Written fixtures whose expected text holds sub- or superscripts; PDFs may be missing."""
    return [
        name
        for name in _written()
        if any(
            _SCRIPTS.intersection(node.content)
            for node in load_expected(FIXTURES_DIR / "expected" / f"{name}.json").all_nodes()
        )
    ]


@pytest.mark.parametrize("name", _with_scripts())
def test_scripts_import_as_unicode_in_their_line(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    assert scripts_missing(fixture.expected, _build(fixture.pdf_path, tmp_path).nodes) == []


def equations_missing(expected: Expected, nodes: Sequence[DraftNode]) -> list[str]:
    """Display equations of the expected file (task 7.3) that no image node on their page
    holds in its caption, compared without spaces, or whose picture was not saved."""
    captions: dict[int, list[str]] = defaultdict(list)
    for top in nodes:
        for node in top.walk():
            if node.type == "image" and node.image_path is not None and node.image_path.is_file():
                captions[node.source_page].append("".join(node.content.split()))
    return [
        f"p{equation.page} {equation.text!r}"
        for equation in expected.equations
        if not any("".join(equation.text.split()) in text for text in captions[equation.page])
    ]


def _with_equations() -> list[str]:
    """Fixtures whose expected file lists display equations; PDFs may be missing."""
    return [
        name
        for name in fixture_names()
        if load_expected(FIXTURES_DIR / "expected" / f"{name}.json").equations
    ]


@pytest.mark.parametrize("name", _with_equations())
def test_display_equations_import_as_pictures_found_by_search(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    assert equations_missing(fixture.expected, _build(fixture.pdf_path, tmp_path).nodes) == []
    connection = connect()
    try:
        repo = Repository(connection)
        import_file(fixture.pdf_path, repo, "Fixture", tmp_path / "library")
        for equation in fixture.expected.equations:
            found = [(node.type, node.source_page) for node in repo.search(equation.text)]
            assert (model.NodeType.IMAGE, equation.page) in found, equation
    finally:
        connection.close()


def formulas_missing(expected: Expected, nodes: Sequence[DraftNode]) -> list[str]:
    """The expected inline formulas (task 7.23) that no Formula mark on their page holds."""
    marked: dict[int, list[str]] = defaultdict(list)
    for top in nodes:
        for node in top.walk():
            for mark in node.marks:
                if mark.format is Format.MATH:
                    text = node.content[mark.start : mark.end]
                    marked[node.source_page].append("".join(text.split()))
    return [
        f"p{formula.page} {formula.text!r}"
        for formula in expected.formulas
        if not any("".join(formula.text.split()) in text for text in marked[formula.page])
    ]


def _with_formulas() -> list[str]:
    """Fixtures whose expected file lists inline formulas; PDFs may be missing."""
    return [
        name
        for name in fixture_names()
        if load_expected(FIXTURES_DIR / "expected" / f"{name}.json").formulas
    ]


@pytest.mark.parametrize("name", _with_formulas())
def test_maths_font_text_imports_as_formulas(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    assert formulas_missing(fixture.expected, _build(fixture.pdf_path, tmp_path).nodes) == []


_LIGATURE_WORD = re.compile(r"[A-Za-z]*(?:ff|fi|fl)[a-z]*")


def broken_ligature_words(pdf: Path, image_dir: Path) -> list[str]:
    """Words with "ff", "fi" or "fl" in the PDF's own text that no node holds whole. A node
    begun on the page before counts too. Not on a contents page, which is removed. The parts
    of a word that wraps at a hyphen count as two words."""
    cleaned = clean(extract(pdf, image_dir))
    contents = {item.page for item in cleaned.removed if item.reason == "table_of_contents"}
    texts: dict[int, list[str]] = defaultdict(list)
    for top in build_tree(cleaned).nodes:
        for node in top.walk():
            texts[node.source_page].append(node.content)
    broken = []
    with open_pdf(pdf) as document:
        for number in range(1, len(document) + 1):
            page = document[number - 1]
            textpage = page.get_textpage()
            words = _LIGATURE_WORD.findall(textpage.get_text_range())
            textpage.close()
            page.close()
            if number in contents:
                continue
            here = texts[number - 1] + texts[number]
            broken += [f"p{number} {w!r}" for w in words if not any(w in text for text in here)]
    return broken


def _latex() -> list[str]:
    """Fixtures with maths set in a maths font (LaTeX): their ligatures are single glyphs."""
    return [name for name in _written() if name in _with_formulas()]


@pytest.mark.parametrize("name", _latex())
def test_words_with_ligatures_import_whole(name: str, tmp_path: Path) -> None:
    assert broken_ligature_words(require_fixture(name).pdf_path, tmp_path) == []


@pytest.mark.parametrize("name", _written())
def test_every_node_keeps_its_source_page(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    result = _build(fixture.pdf_path, tmp_path)
    for top in result.nodes:
        for node in top.walk():
            assert node.source_page >= 1
            assert all(item.page == node.source_page for item in node.sources[:1])


def _text_fixtures(*, slides: bool) -> list[str]:
    """Fixtures that are (or are not) slide exports and not scanned; PDFs may be missing."""
    names = []
    for name in fixture_names():
        expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        if not expected.is_scanned and ("slide_export" in expected.categories) == slides:
            names.append(name)
    return names


def _repeated_titles(nodes: Sequence[DraftNode]) -> list[str]:
    """Titles followed straight away, among their siblings, by a title with the same words
    from another page: a slide title and its unmerged repeat."""
    found = []
    for node, _, _ in _walk_result(nodes):
        titles = [
            c for c in node.children if c.type in (model.NodeType.HEADING, model.NodeType.BLOCK)
        ]
        for a, b in pairwise(titles):
            if a.source_page != b.source_page and title_key(a.content) == title_key(b.content):
                found.append(f"{_label(_key(a))} then {_label(_key(b))}")
    return found


@pytest.mark.parametrize("name", _text_fixtures(slides=True))
def test_slide_fixtures_show_no_repeated_titles(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    assert _repeated_titles(_build(fixture.pdf_path, tmp_path).nodes) == []


@pytest.mark.parametrize("name", _text_fixtures(slides=False))
def test_other_fixtures_are_unchanged_by_the_merge(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    cleaned = clean(extract(fixture.pdf_path, tmp_path))
    merged = build_tree(cleaned).nodes
    unmerged = build_tree(cleaned, BuildConfig(merge_repeated_titles=False)).nodes
    assert [_key(n) for n, _, _ in _walk_result(merged)] == [
        _key(n) for n, _, _ in _walk_result(unmerged)
    ]


def report() -> str:
    lines = []
    right = total = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name in _written():
            try:
                fixture = load_fixture(name)
            except FixtureMissingError:
                lines.append(f"{name}: PDF missing, skipped")
                continue
            nodes = _build(fixture.pdf_path, Path(tmp) / name).nodes
            result = score(fixture.expected, nodes)
            right += result.right
            total += result.total
            lines.append(
                f"{name}: {result.value:.0%} ({result.right} of {result.total} right"
                f"{', partial' if fixture.expected.partial else ''})"
            )
            lines += [f"  {line}" for line in [*result.failures, *result.extra]]
            lines += [
                f"  script missing: {word}" for word in scripts_missing(fixture.expected, nodes)
            ]
            lines += [
                f"  equation missing: {eq}" for eq in equations_missing(fixture.expected, nodes)
            ]
    if total:
        lines.append(f"All fixtures: {right / total:.0%} ({right} of {total})")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())


@pytest.mark.parametrize("name", _text_fixtures(slides=True))
def test_slide_exports_gain_few_formulas(name: str, tmp_path: Path) -> None:
    """PowerPoint maths (Cambria Math) counts, but slides without maths gain next to no
    marks: no more than one node in twenty."""
    fixture = require_fixture(name)
    nodes = [n for top in _build(fixture.pdf_path, tmp_path).nodes for n in top.walk()]
    marked = [n for n in nodes if any(m.format is Format.MATH for m in n.marks)]
    assert len(marked) <= max(1, len(nodes) // 20), [n.content for n in marked]
