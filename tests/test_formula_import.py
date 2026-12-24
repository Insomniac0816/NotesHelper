"""Text a PDF sets in a maths font imports with the Formula mark (task 7.23): from extract,
through a stripped bullet and joined lines, to the saved node; restored items keep theirs."""

# ruff: noqa: RUF001

from __future__ import annotations

from pathlib import Path
from typing import Final

from notes_helper.core.marks import Format, Mark
from notes_helper.db import Repository, connect
from notes_helper.importer.build import DraftNode, build_tree
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import Line
from notes_helper.importer.pipeline import import_file
from pdf_builder import PageSpec, build_pdf

STIX: Final = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "notes_helper"
    / "ui"
    / "assets"
    / "fonts"
    / "STIXTwoMath-Regular.otf"
)
M: Final = Format.MATH


def _formulas(node: DraftNode) -> list[str]:
    return [node.content[m.start : m.end] for m in node.marks if m.format is M]


def _page() -> PageSpec:
    page = PageSpec()
    page.text("Limits", 50, 40, 24)
    page.text("The area is", 50, 100, 12)
    page.text("x+y=2", 122, 100, 12, font_file=STIX)
    page.text("square units.", 160, 100, 12)
    page.text("• Then", 50, 140, 12)
    page.text("a·b", 90, 140, 12, font_file=STIX)
    page.text("holds.", 112, 140, 12)
    return page


def test_maths_font_text_is_marked_on_its_line(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "maths.pdf", [_page()])
    lines = [i for p in extract(pdf, None).pages for i in p.items if isinstance(i, Line)]
    area = next(line for line in lines if line.text.startswith("The area"))
    assert [area.text[a:b] for a, b in area.maths] == ["x+y=2"]
    title = next(line for line in lines if line.text == "Limits")
    assert title.maths == ()


def test_a_bullet_stripped_keeps_the_marks_in_place(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "maths.pdf", [_page()])
    nodes = [n for top in build_tree(clean(extract(pdf, None))).nodes for n in top.walk()]
    then = next(n for n in nodes if n.content.startswith("Then"))
    assert _formulas(then) == ["a·b"]
    area = next(n for n in nodes if n.content.startswith("The area"))
    assert _formulas(area) == ["x+y=2"]


def test_joined_lines_shift_their_marks(tmp_path: Path) -> None:
    page = PageSpec()
    page.text("Limits", 50, 40, 24)
    page.text("A sentence that runs on for long enough to wrap and it ends with", 50, 100, 12)
    page.text("x−1", 50, 115, 12, font_file=STIX)
    page.text("as its last word.", 75, 115, 12)
    pdf = build_pdf(tmp_path / "wrap.pdf", [page])
    nodes = [n for top in build_tree(clean(extract(pdf, None))).nodes for n in top.walk()]
    joined = next(n for n in nodes if n.content.startswith("A sentence"))
    assert "ends with x−1 as its" in joined.content
    assert _formulas(joined) == ["x−1"]


def test_the_saved_node_has_the_formula_mark(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "maths.pdf", [_page()])
    repo = Repository(connect())
    outcome = import_file(pdf, repo, "Maths", tmp_path / "library")
    saved = [item.node for top in repo.load_tree(outcome.note.id) for item in top.walk()]
    area = next(n for n in saved if n.content.startswith("The area"))
    start = area.content.index("x+y=2")
    assert Mark(start, start + 5, M) in area.marks
    assert area.id in [n.id for n in repo.search("x+y=2")]  # marks are beside the text
