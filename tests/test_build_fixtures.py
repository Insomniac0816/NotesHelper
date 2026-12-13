"""Building the node tree from the real fixture PDFs. Skipped when a PDF is not on this machine.

Task 2.3's check: the fixtures produce trees matching their expected files at least 80
percent of the time. A node counts as right when the result has a node with the same type,
text and page, under a parent with the same type, text and page (or at the top level), in
the same order among its siblings as the expected file. The score is the right nodes over
the expected nodes; for a file that is not partial, extra nodes on its pages count against
it too.

Run this file to see each fixture's score and what went wrong:

    uv run python tests/test_build_fixtures.py
"""

from __future__ import annotations

import bisect
import tempfile
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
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
from notes_helper.importer.build import BuildResult, DraftNode, build_tree
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract

PASS_SCORE = 0.8

_QUOTES = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")

Key = tuple[str, str, int]  # type, text (empty for images), page


def _norm(text: str) -> str:
    return " ".join(text.translate(_QUOTES).split())


def _key(node: ExpectedNode | DraftNode) -> Key:
    text = "" if node.type == "image" else _norm(node.content)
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
    assert result.value >= PASS_SCORE, "\n".join(
        [f"score {result.value:.0%}", *result.failures, *result.extra]
    )


@pytest.mark.parametrize("name", _written())
def test_every_node_keeps_its_source_page(name: str, tmp_path: Path) -> None:
    fixture = require_fixture(name)
    result = _build(fixture.pdf_path, tmp_path)
    for top in result.nodes:
        for node in top.walk():
            assert node.source_page >= 1
            assert all(item.page == node.source_page for item in node.sources[:1])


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
            result = score(fixture.expected, _build(fixture.pdf_path, Path(tmp) / name).nodes)
            right += result.right
            total += result.total
            lines.append(
                f"{name}: {result.value:.0%} ({result.right} of {result.total} right"
                f"{', partial' if fixture.expected.partial else ''})"
            )
            lines += [f"  {line}" for line in [*result.failures, *result.extra]]
    if total:
        lines.append(f"All fixtures: {right / total:.0%} ({right} of {total})")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
