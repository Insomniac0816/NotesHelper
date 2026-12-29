"""Load the sample PDFs in fixtures/ together with their hand-written expected files.

The expected-file format is described in fixtures/expected/SCHEMA.md.
PDFs are not committed to git, so a test that needs one should call `require_fixture`,
which skips the test on machines that do not have that PDF.

Run this file to see which fixtures are present and what is still missing:

    uv run python tests/fixture_loader.py
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, get_args

import pytest

FIXTURES_DIR: Final = Path(__file__).resolve().parents[1] / "fixtures"

NodeType = Literal["chapter", "heading", "block", "line", "image", "table"]
Category = Literal[
    "slide_export",
    "word_export",
    "watermarked",
    "page_numbers",
    "two_column",
    "images",
    "scanned",
    "hidden_text",
]
RemovedReason = Literal[
    "watermark",
    "header",
    "footer",
    "page_number",
    "repeated_image",
    "table_of_contents",
    "hidden_text",
]

NODE_TYPES: Final[tuple[NodeType, ...]] = get_args(NodeType)
CATEGORIES: Final[tuple[Category, ...]] = get_args(Category)
REMOVED_REASONS: Final[tuple[RemovedReason, ...]] = get_args(RemovedReason)


class FixtureError(ValueError):
    """An expected file is missing or malformed."""


class FixtureMissingError(FileNotFoundError):
    """A fixture's PDF is not on this machine (PDFs are kept out of git)."""


@dataclass(frozen=True)
class ExpectedNode:
    type: NodeType
    content: str
    source_page: int
    children: tuple[ExpectedNode, ...] = ()

    @property
    def printed(self) -> str:
        """Its text as the page shows it: a table's without the marks between its cells."""
        return self.content.replace("|", " ") if self.type == "table" else self.content

    def walk(self) -> Iterator[ExpectedNode]:
        """This node, then its descendants, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass(frozen=True)
class RemovedItem:
    """One item removed from one page. An entry that lists several pages becomes one each."""

    content: str
    page: int
    reason: RemovedReason


@dataclass(frozen=True)
class ExpectedEquation:
    """A display equation the import takes as a picture (task 7.3): its page, and text its
    caption must hold. Also an inline formula (task 7.23): text a Formula mark must hold."""

    page: int
    text: str


@dataclass(frozen=True)
class Expected:
    categories: tuple[Category, ...]
    # Pages the expected tree covers; None means the whole document.
    pages: tuple[int, ...] | None
    # None while the student has not written the expected output yet.
    nodes: tuple[ExpectedNode, ...] | None
    removed: tuple[RemovedItem, ...] | None
    notes: str = ""
    # True when some content on the covered pages was left out on purpose. Tests then
    # check that everything written appears, in order and under the right parent, but
    # allow extra nodes in the import result. Unlisted removed items are not checked.
    partial: bool = False
    # The score the import must reach on this fixture (task 2.3's 80% by default). A
    # fixture whose hard parts belong to a later task records its current score here, so
    # that it cannot drop.
    min_score: float = 0.8
    # Why the reading-order check (test_extract_fixtures.py) is known to fail on this
    # fixture, for a problem a later task fixes; empty if it must pass.
    order_issue: str = ""
    # Display equations that must import as pictures with this text in their caption. They
    # may be on any page, not only those in ``pages``.
    equations: tuple[ExpectedEquation, ...] = ()
    # Inline formulas that must import with the Formula mark (task 7.23), same shape.
    formulas: tuple[ExpectedEquation, ...] = ()

    @property
    def is_written(self) -> bool:
        return self.nodes is not None

    @property
    def is_scanned(self) -> bool:
        return "scanned" in self.categories

    def all_nodes(self) -> Iterator[ExpectedNode]:
        for node in self.nodes or ():
            yield from node.walk()

    def sibling_lists(self) -> Iterator[tuple[ExpectedNode, ...]]:
        """The top-level nodes, then each node's children: the lists whose order is
        checked. Order is compared within a parent, not across the whole tree, so a label
        drawn above its parent's title (a kicker above a chapter title) can be its child."""
        if self.nodes:
            yield self.nodes
        for node in self.all_nodes():
            if node.children:
                yield node.children

    def covers_page(self, page: int) -> bool:
        return self.pages is None or page in self.pages


@dataclass(frozen=True)
class Fixture:
    name: str
    pdf_path: Path
    expected: Expected


# --- Loading ---------------------------------------------------------------------------


def fixture_names(root: Path = FIXTURES_DIR) -> list[str]:
    """Names of all fixtures that have an expected file (`_`-prefixed examples excluded)."""
    expected_dir = root / "expected"
    if not expected_dir.is_dir():
        return []
    return sorted(
        path.stem for path in expected_dir.glob("*.json") if not path.name.startswith("_")
    )


def pdf_paths(root: Path = FIXTURES_DIR) -> dict[str, Path]:
    """PDFs present in the fixtures folder, by name (file name without `.pdf`)."""
    if not root.is_dir():
        return {}
    return {
        path.stem: path
        for path in sorted(root.iterdir())
        if path.is_file() and path.suffix.lower() == ".pdf"
    }


def load_expected(path: Path) -> Expected:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FixtureError(f"{path.name}: file not found") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FixtureError(
            f"{path.name}: not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc
    return parse_expected(data, where=path.name)


def load_fixture(name: str, root: Path = FIXTURES_DIR) -> Fixture:
    """Load a fixture's PDF path and expected file.

    Raises FixtureError if the expected file is missing or malformed, and
    FixtureMissingError if the PDF is not in the fixtures folder.
    """
    expected_path = root / "expected" / f"{name}.json"
    if not expected_path.is_file():
        raise FixtureError(
            f"No expected file for {name!r}: create fixtures/expected/{name}.json "
            "(see fixtures/expected/SCHEMA.md)"
        )
    expected = load_expected(expected_path)
    pdf_path = pdf_paths(root).get(name)
    if pdf_path is None:
        raise FixtureMissingError(
            f"fixtures/{name}.pdf is not on this machine. PDFs are not committed to git; "
            "copy it into fixtures/ from your own files."
        )
    return Fixture(name=name, pdf_path=pdf_path, expected=expected)


def require_fixture(name: str, root: Path = FIXTURES_DIR) -> Fixture:
    """Like `load_fixture`, but skips the calling test if the PDF is not on this machine."""
    try:
        return load_fixture(name, root)
    except FixtureMissingError as exc:
        pytest.skip(str(exc))


# --- Validation ------------------------------------------------------------------------


def parse_expected(data: object, where: str = "expected") -> Expected:
    obj = _object(
        data,
        where,
        required={"categories"},
        optional={
            "pages",
            "partial",
            "min_score",
            "order_issue",
            "nodes",
            "removed",
            "notes",
            "equations",
            "formulas",
        },
    )

    categories = _categories(obj["categories"], f"{where}: categories")

    pages: tuple[int, ...] | None = None
    if obj.get("pages") is not None:
        pages = _pages(obj["pages"], f"{where}: pages")

    notes = obj.get("notes", "")
    if not isinstance(notes, str):
        raise FixtureError(f"{where}: notes: expected a string, got {_kind(notes)}")

    partial = obj.get("partial", False)
    if not isinstance(partial, bool):
        raise FixtureError(f"{where}: partial: expected true or false, got {_kind(partial)}")

    min_score = obj.get("min_score", 0.8)
    if (
        isinstance(min_score, bool)
        or not isinstance(min_score, int | float)
        or not 0 <= min_score <= 1
    ):
        raise FixtureError(f"{where}: min_score: expected a number from 0 to 1")

    order_issue = obj.get("order_issue", "")
    if not isinstance(order_issue, str):
        raise FixtureError(f"{where}: order_issue: expected a string, got {_kind(order_issue)}")

    equations = tuple(
        _equation(item, f"{where}: equations[{i}]")
        for i, item in enumerate(_list(obj.get("equations", []), f"{where}: equations"))
    )

    formulas = tuple(
        _equation(item, f"{where}: formulas[{i}]")
        for i, item in enumerate(_list(obj.get("formulas", []), f"{where}: formulas"))
    )

    has_nodes = obj.get("nodes") is not None
    has_removed = obj.get("removed") is not None
    if has_nodes != has_removed:
        raise FixtureError(
            f"{where}: write 'nodes' and 'removed' together "
            "(use [] for 'removed' if nothing should be removed)"
        )

    nodes: tuple[ExpectedNode, ...] | None = None
    removed: tuple[RemovedItem, ...] | None = None
    if has_nodes:
        nodes = tuple(
            _node(item, f"{where}: nodes[{i}]")
            for i, item in enumerate(_list(obj["nodes"], f"{where}: nodes"))
        )
        removed = tuple(
            item
            for i, entry in enumerate(_list(obj["removed"], f"{where}: removed"))
            for item in _removed(entry, f"{where}: removed[{i}]")
        )

    expected = Expected(
        categories=categories,
        pages=pages,
        nodes=nodes,
        removed=removed,
        notes=notes,
        partial=partial,
        min_score=float(min_score),
        order_issue=order_issue,
        equations=equations,
        formulas=formulas,
    )

    if expected.is_written and not expected.is_scanned and not nodes:
        raise FixtureError(f"{where}: nodes is empty; only scanned PDFs have no nodes")

    for node in expected.all_nodes():
        if not expected.covers_page(node.source_page):
            raise FixtureError(
                f"{where}: node {node.content!r} is on page {node.source_page}, "
                f"which is not listed in 'pages'"
            )
    for item in removed or ():
        if not expected.covers_page(item.page):
            raise FixtureError(
                f"{where}: removed item {item.content!r} is on page {item.page}, "
                f"which is not listed in 'pages'"
            )
    return expected


def _equation(value: object, where: str) -> ExpectedEquation:
    obj = _object(value, where, required={"page", "text"}, optional=set())
    text = obj["text"]
    if not isinstance(text, str) or not text.strip():
        raise FixtureError(f"{where}.text: expected the equation's text, got {_kind(text)}")
    return ExpectedEquation(page=_page(obj["page"], f"{where}.page"), text=text)


def _node(value: object, where: str) -> ExpectedNode:
    obj = _object(value, where, required={"type", "source_page"}, optional={"content", "children"})
    node_type = _choice(obj["type"], NODE_TYPES, f"{where}.type")
    content = obj.get("content", "")
    if not isinstance(content, str):
        raise FixtureError(f"{where}.content: expected a string, got {_kind(content)}")
    if node_type != "image" and not content.strip():
        raise FixtureError(f"{where}.content: required for a {node_type} node")
    children = tuple(
        _node(child, f"{where}.children[{i}]")
        for i, child in enumerate(_list(obj.get("children", []), f"{where}.children"))
    )
    return ExpectedNode(
        type=node_type,
        content=content,
        source_page=_page(obj["source_page"], f"{where}.source_page"),
        children=children,
    )


def _removed(value: object, where: str) -> list[RemovedItem]:
    """One entry, with either `page` or `pages`, as one RemovedItem per page."""
    obj = _object(value, where, required={"content", "reason"}, optional={"page", "pages"})
    content = obj["content"]
    if not isinstance(content, str) or not content.strip():
        raise FixtureError(f"{where}.content: expected non-empty text, got {_kind(content)}")
    reason = _choice(obj["reason"], REMOVED_REASONS, f"{where}.reason")
    if ("page" in obj) == ("pages" in obj):
        raise FixtureError(f"{where}: give either 'page' (one page) or 'pages' (a list)")
    if "page" in obj:
        pages: tuple[int, ...] = (_page(obj["page"], f"{where}.page"),)
    else:
        pages = _pages(obj["pages"], f"{where}.pages")
    return [RemovedItem(content=content, page=page, reason=reason) for page in pages]


def _categories(value: object, where: str) -> tuple[Category, ...]:
    items = _list(value, where)
    if not items:
        raise FixtureError(f"{where}: list at least one category")
    categories = tuple(_choice(item, CATEGORIES, where) for item in items)
    if len(set(categories)) != len(categories):
        raise FixtureError(f"{where}: a category is listed twice")
    return categories


def _pages(value: object, where: str) -> tuple[int, ...]:
    items = _list(value, where)
    if not items:
        raise FixtureError(f"{where}: list at least one page, or leave 'pages' out")
    pages = tuple(_page(item, where) for item in items)
    if list(pages) != sorted(set(pages)):
        raise FixtureError(f"{where}: list each page once, in increasing order")
    return pages


def _page(value: object, where: str) -> int:
    # bool is a subclass of int in Python; JSON true/false is not a page number.
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise FixtureError(f"{where}: expected a page number (1 or more), got {value!r}")
    return value


def _choice[T: str](value: object, choices: tuple[T, ...], where: str) -> T:
    for choice in choices:
        if value == choice:
            return choice
    raise FixtureError(f"{where}: {value!r} is not one of: {', '.join(choices)}")


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise FixtureError(f"{where}: expected a list [...], got {_kind(value)}")
    return value


def _object(
    value: object, where: str, *, required: set[str], optional: set[str]
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise FixtureError(f"{where}: expected an object {{...}}, got {_kind(value)}")
    missing = sorted(required - value.keys())
    if missing:
        raise FixtureError(f"{where}: missing {', '.join(repr(k) for k in missing)}")
    unknown = sorted(value.keys() - required - optional)
    if unknown:
        allowed = ", ".join(sorted(required | optional))
        raise FixtureError(
            f"{where}: unknown key {', '.join(repr(k) for k in unknown)} (allowed: {allowed})"
        )
    return value


def _kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, int | float):
        return "a number"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    return type(value).__name__


# --- Progress report -------------------------------------------------------------------


def summary(root: Path = FIXTURES_DIR) -> str:
    """A plain-text report of which fixtures exist and whether task 0.2 is done."""
    pdfs = pdf_paths(root)
    names = fixture_names(root)
    lines = ["Fixtures in " + str(root), ""]

    covered: set[Category] = set()
    written = 0
    problems: list[str] = []
    for name in names:
        has_pdf = name in pdfs
        try:
            expected = load_expected(root / "expected" / f"{name}.json")
        except FixtureError as exc:
            problems.append(str(exc))
            lines.append(f"  {name:<32} INVALID expected file (see problems below)")
            continue
        if has_pdf:
            covered.update(expected.categories)
            if expected.is_written and not expected.is_scanned:
                written += 1
        if not expected.is_written:
            tree = "not written yet"
        elif expected.partial:
            tree = "written, partial"
        else:
            tree = "written"
        pdf = "pdf ok" if has_pdf else "PDF MISSING"
        lines.append(f"  {name:<32} {pdf:<12} tree: {tree:<16} {', '.join(expected.categories)}")

    for name in sorted(set(pdfs) - set(names)):
        lines.append(f"  {name:<32} pdf ok       NO EXPECTED FILE: create expected/{name}.json")

    if not names and not pdfs:
        lines.append("  (none yet)")

    missing = [c for c in CATEGORIES if c not in covered]
    pdf_ok = 5 <= len(pdfs) <= 10
    written_ok = written >= 2
    lines += [
        "",
        f"Categories covered: {len(covered)} of {len(CATEGORIES)}"
        + (f"   missing: {', '.join(missing)}" if missing else ""),
        f"{'OK     ' if pdf_ok else 'NOT YET'}  PDFs: {len(pdfs)} (need 5 to 10)",
        f"{'OK     ' if written_ok else 'NOT YET'}  Hand-written trees: {written} "
        "(need 2, scanned excluded)",
    ]
    if problems:
        lines += ["", "Problems:"] + [f"  {p}" for p in problems]
    return "\n".join(lines)


if __name__ == "__main__":
    print(summary())
