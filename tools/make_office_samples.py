"""Make the PowerPoint and Word samples in ``tests/data/`` (task 8.5).

python-pptx and python-docx are not dependencies of the project: they only write these files,
starting from templates that Office saved, so run this without the project's environment:

    uv run --no-project --with python-pptx --with python-docx python tools/make_office_samples.py

The lecture is made up. ``office-slides.json`` and ``office-handout.json`` beside the files are
what the import should make of them, written by hand: check them after changing this script.
"""

# mypy: ignore-errors
from __future__ import annotations

import copy
import struct
import tempfile
import zlib
from pathlib import Path

import docx
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches as WordInches
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

DATA = Path(__file__).resolve().parents[1] / "tests" / "data"
MATH = "http://schemas.openxmlformats.org/officeDocument/2006/math"
HALF = (
    f'<m:oMath xmlns:m="{MATH}"><m:r><m:t>t=</m:t></m:r><m:f><m:num><m:r><m:t>a+b</m:t></m:r>'
    "</m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>"
)


def picture(path: Path, colour: tuple[int, int, int], width: int, height: int) -> str:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\0" + bytes(colour) * width for _ in range(height))
    size = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", size)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
    return str(path)


def slides(folder: Path) -> None:
    deck = Presentation()
    layouts = deck.slide_layouts

    def slide(layout: int, title: str | None):
        new = deck.slides.add_slide(layouts[layout])
        if title is not None:
            new.shapes.title.text = title
        for shape in layouts[layout].placeholders:  # as Insert > Header & Footer > Apply to All
            kind = shape.element.ph.get("type")
            if kind in ("ftr", "sldNum"):
                footer = copy.deepcopy(shape.element)
                new.shapes._spTree.append(footer)
                text = new.shapes[-1].text_frame
                text.text = "BIO101 Cells" if kind == "ftr" else str(len(deck.slides))
        return new

    def bullets(new, *lines: tuple[int, str]) -> list:
        frame = new.placeholders[1].text_frame
        made = []
        for i, (level, text) in enumerate(lines):
            line = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            line.text, line.level = text, level
            made.append(line)
        return made

    first = slide(0, "Chapter 3: Cells")
    first.placeholders[1].text = "An invented lecture"
    bullets(slide(1, "Outline"), (0, "Cell parts"), (0, "Division"), (0, "Sizes of cells"))
    slide(2, "Inside the cell").placeholders[1].text = "What is in there"
    parts = slide(1, "Cell parts")
    lines = bullets(
        parts, (0, "Nucleus"), (1, "Holds the DNA"), (0, "Membrane"), (1, "Lets H2O through")
    )
    run = lines[3].runs[0]
    run.text = "Lets H"
    for text, baseline in (("2", "-25000"), ("O through", None)):
        extra = lines[3].add_run()
        extra.text = text
        if baseline:
            extra._r.get_or_add_rPr().set("baseline", baseline)
    parts.notes_slide.notes_text_frame.text = "Pass the model round"
    bullets(slide(1, "Cell parts (cont.)"), (0, "Ribosomes"))
    steps = bullets(slide(1, "Division"), (0, "The DNA is copied"), (0, "The cell splits"))
    for line in steps:
        number = line._p.get_or_add_pPr().makeelement(
            "{http://schemas.openxmlformats.org/drawingml/2006/main}buAutoNum",
            {"type": "arabicPeriod"},
        )
        line._p.get_or_add_pPr().append(number)
    sizes = slide(5, "Sizes of cells")
    table = sizes.shapes.add_table(3, 2, Inches(1), Inches(2), Inches(6), Inches(2)).table
    for r, row in enumerate((("Cell", "Size"), ("Bacterium", "2 µm"), ("Egg", "0.1 mm"))):
        for c, text in enumerate(row):
            table.cell(r, c).text = text
    free = slide(6, None)
    for text, left, top, size in (
        ("Under the microscope", 0.6, 0.5, 32),
        ("Right: what you see", 5.4, 2.0, None),
        ("Left: what you do", 0.6, 2.1, None),
    ):
        box = free.shapes.add_textbox(Inches(left), Inches(top), Inches(4), Inches(0.6))
        box.text_frame.text = text
        if size:
            box.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
    photo = free.shapes.add_picture(
        picture(folder / "cell.png", (90, 160, 110), 120, 80), Inches(1), Inches(4), Inches(3)
    )
    photo._element.nvPicPr.cNvPr.set("descr", "An onion cell, stained")
    growth = slide(5, "Growth")
    data = CategoryChartData()
    data.categories = ["Mon", "Tue"]
    data.add_series("Cells", (1, 2))
    growth.shapes.add_chart(
        XL_CHART_TYPE.LINE, Inches(1), Inches(2), Inches(6), Inches(4), data
    ).chart.has_title = True
    growth.shapes[-1].chart.chart_title.text_frame.text = "Cells per day"
    deck.save(DATA / "office-slides.pptx")


def handout(folder: Path) -> None:
    paper = docx.Document()
    section = paper.sections[0]
    section.header.paragraphs[0].text = "BIO101 handout"
    foot = section.footer.paragraphs[0]
    foot.add_run("Page ")
    for kind, text in (("begin", None), (None, " PAGE "), ("separate", None), ("end", None)):
        run = foot.add_run()
        if kind is None:
            code = run._r.makeelement(qn("w:instrText"), {})
            code.text = text
        else:
            code = run._r.makeelement(qn("w:fldChar"), {qn("w:fldCharType"): kind})
        run._r.append(code)
        if kind == "separate":
            foot.add_run("1")
    paper.add_heading("Cell division", 0)
    style = paper.styles.add_style("toc 1", WD_STYLE_TYPE.PARAGRAPH)
    paper.add_paragraph("Contents")
    for text in ("Mitosis\t1", "Meiosis\t2"):
        paper.add_paragraph(text, style=style)
    paper.add_heading("Mitosis", 1)
    paper.add_paragraph("One cell becomes two:")
    paper.add_paragraph("The DNA is copied", style="List Number")
    paper.add_paragraph("The cell splits", style="List Number")
    paper.add_heading("Why it matters", 2)
    paper.add_paragraph("Growth", style="List Bullet")
    paper.add_paragraph("Of roots, above all", style="List Bullet 2")
    paper.add_paragraph("Repair", style="List Bullet")
    average = paper.add_paragraph("The average time is ")
    average._p.append(parse_xml(HALF))
    average.add_run(" hours.")
    paper.add_heading("Meiosis", 1)
    water = paper.add_paragraph("It needs H")
    water.add_run("2").font.subscript = True
    water.add_run("O.")
    table = paper.add_table(2, 2)
    for r, row in enumerate((("Kind", "Cells made"), ("Meiosis", "4"))):
        for c, text in enumerate(row):
            table.cell(r, c).text = text
    shape = paper.add_picture(
        picture(folder / "split.png", (150, 110, 170), 120, 80), width=WordInches(3)
    )
    shape._inline.docPr.set("descr", "A cell splitting in two")
    paper.save(DATA / "office-handout.docx")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary:
        slides(Path(temporary))
        handout(Path(temporary))
