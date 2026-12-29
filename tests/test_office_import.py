"""PowerPoint and Word import (task 8.5): the samples against their expected trees, and the
cases Office files hold that those do not."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from fixture_loader import FIXTURES_DIR
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.importer import pipeline
from notes_helper.importer.build import DraftNode
from notes_helper.importer.items import Removed
from notes_helper.importer.office.numbers import chinese, formatted, letters, slide_number_label
from notes_helper.importer.office.package import parse
from notes_helper.importer.office.text import equation, symbol
from notes_helper.importer.pipeline import (
    ImportCancelledError,
    ImportDraft,
    PdfImportError,
    read_file,
)
from office_builder import (
    NAMESPACES,
    STYLES,
    Slide,
    graphic,
    in_list,
    make_docx,
    make_pptx,
    para,
    png,
    run,
    shape,
    slide_picture,
    word_picture,
    wpara,
)

DATA = Path(__file__).parent / "data"
OFFICE_FIXTURES = sorted(
    path for path in FIXTURES_DIR.glob("*") if path.suffix.lower() in (".pptx", ".docx")
)

Tree = tuple[str, str, tuple[Any, ...]]


def _read(path: Path, tmp_path: Path) -> ImportDraft:
    return read_file(path, tmp_path / "library")


def _tree(nodes: tuple[DraftNode, ...] | list[DraftNode]) -> list[Any]:
    """Each node as its text, or (text, children) if it has any; tables as "[table]"."""
    out: list[Any] = []
    for node in nodes:
        text = "[table]" if node.type is NodeType.TABLE else node.content
        text = f"[{text}]" if node.type is NodeType.IMAGE else text
        out.append((text, _tree(node.children)) if node.children else text)
    return out


def _under_chapter(draft: ImportDraft) -> list[Any]:
    (chapter,) = draft.review.nodes
    return _tree(chapter.children)


def _reasons(draft: ImportDraft) -> list[tuple[str, str]]:
    return [(r.reason, r.content) for r in draft.review.removed]


def _walk(draft: ImportDraft) -> Iterator[DraftNode]:
    for top in draft.review.nodes:
        yield from top.walk()


# The samples and the student's own files


def _expected_node(data: dict[str, Any], paged: bool) -> Any:
    content = data["content"]
    if data["type"] == "table":
        content = Table(tuple(tuple(row) for row in content), header=True)
    page = data["source_page"] if paged else None
    children = [_expected_node(c, paged) for c in data.get("children", [])]
    return data["type"], content, page, children


def _actual_node(node: DraftNode, paged: bool) -> Any:
    content: object = node.content
    if node.type is NodeType.TABLE:
        content = Table.from_json(node.content)
    page = node.source_page if paged else None
    return node.type.value, content, page, [_actual_node(c, paged) for c in node.children]


def _expected_removed(data: list[dict[str, Any]]) -> list[tuple[str, int, str]]:
    return sorted(
        (item["content"], page, item["reason"])
        for item in data
        for page in item.get("pages", [item.get("page", 1)])
    )


def _check(path: Path, expected_path: Path, tmp_path: Path) -> None:
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    draft = _read(path, tmp_path)
    paged = path.suffix.lower() == ".pptx"
    assert [_actual_node(n, paged) for n in draft.review.nodes] == [
        _expected_node(n, paged) for n in expected["nodes"]
    ]
    removed = sorted((r.content, r.page, r.reason) for r in draft.review.removed)
    assert removed == _expected_removed(expected["removed"])


@pytest.mark.parametrize("name", ["office-slides.pptx", "office-handout.docx"])
def test_the_samples_import_as_expected(name: str, tmp_path: Path) -> None:
    _check(DATA / name, (DATA / name).with_suffix(".json"), tmp_path)


@pytest.mark.parametrize("path", OFFICE_FIXTURES, ids=lambda path: path.name)
def test_own_lectures_import(path: Path, tmp_path: Path) -> None:
    """Files put in ``fixtures/`` (never in git): they import, with something in the note, and
    match ``fixtures/expected/office/<file name>.json`` if it was written."""
    expected = FIXTURES_DIR / "expected" / "office" / f"{path.name}.json"
    if expected.is_file():
        _check(path, expected, tmp_path)
        return
    draft = _read(path, tmp_path)
    assert sum(1 for _ in _walk(draft)) > 1


# PowerPoint


def test_slides_are_read_by_place_not_by_drawing_order(tmp_path: Path) -> None:
    deck = make_pptx(
        tmp_path / "a.pptx",
        [
            Slide([shape(para("Memory"), kind="ctrTitle", box=(100, 200, 700, 80))]),
            Slide(
                [
                    shape(para("right"), box=(500, 150, 300, 40)),
                    shape(para("below"), box=(50, 300, 750, 40)),
                    shape(para("left"), box=(50, 152, 300, 40)),
                    shape(para("Two columns"), kind="title", box=(50, 30, 800, 80)),
                ]
            ),
        ],
    )
    draft = _read(deck, tmp_path)
    assert draft.title == "Memory" and draft.pages == 2
    assert _under_chapter(draft) == [("Two columns", ["left", "right", "below"])]


def test_groups_hidden_shapes_and_shape_pictures(tmp_path: Path) -> None:
    fill = '<a:blipFill><a:blip r:embed="pic"/></a:blipFill>'
    group = (
        '<p:grpSp><p:grpSpPr><a:xfrm><a:off x="6350000" y="1270000"/><a:ext cx="2540000" '
        'cy="2540000"/><a:chOff x="0" y="0"/><a:chExt cx="1270000" cy="1270000"/></a:xfrm>'
        f"</p:grpSpPr>{shape(para('grouped'), box=(0, 0, 90, 30))}</p:grpSp>"
    )
    deck = make_pptx(
        tmp_path / "a.pptx",
        [
            Slide(
                [
                    shape(para("Title"), kind="title", box=(50, 30, 800, 80)),
                    group,
                    shape(para("plain"), box=(50, 100, 200, 40)),
                    shape(para("secret"), box=(50, 200, 200, 40), hidden=True),
                    shape(fill=fill, box=(50, 300, 200, 200)),
                ],
                {"pic": ("image", "ppt/media/a.png")},
            )
        ],
        {"ppt/media/a.png": png()},
    )
    draft = _read(deck, tmp_path)
    assert _under_chapter(draft) == ["plain", "[]", "grouped"]
    assert _reasons(draft) == [("hidden_text", "secret")]


def test_pictures_the_app_cannot_draw_are_named_and_restorable(tmp_path: Path) -> None:
    deck = make_pptx(
        tmp_path / "a.pptx",
        [
            Slide(
                [
                    shape(para("Title"), kind="title", box=(50, 30, 800, 80)),
                    slide_picture("emf", (50, 150, 200, 200), "A circuit"),
                    slide_picture("icon", (400, 150, 20, 20), "bullet"),
                    slide_picture("png", (500, 150, 200, 200), "C:\\Users\\me\\photo.png"),
                ],
                {
                    "emf": ("image", "ppt/media/a.emf"),
                    "png": ("image", "ppt/media/b.png"),
                    "icon": ("image", "ppt/media/b.png"),
                },
            )
        ],
        {"ppt/media/a.emf": b"\x01\x00\x00\x00emf", "ppt/media/b.png": png()},
    )
    draft = _read(deck, tmp_path)
    assert _under_chapter(draft) == ["[]"]  # an alt text that is only a path says nothing
    review = draft.review
    circuit, icon = review.left_out
    assert (circuit.reason, circuit.content) == ("unsupported", "Picture (EMF): A circuit")
    assert icon.reason == "decorative_image"
    node = review.restore(circuit)
    assert node is not None and node.content == "Picture (EMF): A circuit"
    assert _under_chapter(draft) == ["Picture (EMF): A circuit", "[]"]
    review.remove_again(circuit)
    assert _under_chapter(draft) == ["[]"] and review.left_out == (circuit, icon)


def test_layout_art_and_typed_footers_are_left_out_once_or_per_slide(tmp_path: Path) -> None:
    def slide(n: int) -> Slide:
        return Slide(
            [
                shape(para(f"Topic {n}"), kind="title", box=(50, 30, 800, 80)),
                shape(para(f"Point {n}"), kind="body", box=(50, 150, 800, 200)),
                shape(para("© Dr Example 2026"), box=(50, 505, 300, 25)),
            ],
            layout=shape(para("University")) if n == 1 else "",
        )

    draft = _read(make_pptx(tmp_path / "a.pptx", [slide(n) for n in range(1, 5)]), tmp_path)
    assert _under_chapter(draft)[0] == "Point 1"
    assert _reasons(draft).count(("watermark", "© Dr Example 2026")) == 4
    assert [text for reason, text in _reasons(draft) if reason == "header"] == ["University"]


def test_lists_that_start_again_and_a_line_before_a_list(tmp_path: Path) -> None:
    auto = '<a:buAutoNum type="alphaLcParenR"/>'
    dot = '<a:buChar char="•"/>'
    deck = make_pptx(
        tmp_path / "a.pptx",
        [
            Slide(
                [
                    shape(para("T"), kind="title", box=(50, 30, 800, 80)),
                    shape(
                        para("Kinds:"),
                        para("one", properties=dot),
                        para("two", properties=auto),
                        para("three", properties=auto),
                        para("After"),
                        para("four", properties=auto),
                        box=(50, 150, 800, 300),
                    ),
                ]
            )
        ],
    )
    assert _under_chapter(_read(deck, tmp_path)) == [
        ("Kinds:", ["one", "a) two", "b) three"]),
        "After",
        "a) four",
    ]


def test_smartart_equations_and_alternate_content(tmp_path: Path) -> None:
    points = "".join(
        f'<dgm:pt modelId="{n}" type="{kind}"><dgm:t><a:p><a:r><a:t>{text}</a:t></a:r></a:p>'
        "</dgm:t></dgm:pt>"
        for n, kind, text in ((0, "doc", ""), (1, "node", "Plan"), (2, "node", "Do"),
                              (3, "node", "Think"), (4, "pres", "drawn"))
    )  # fmt: skip
    joins = "".join(
        f'<dgm:cxn modelId="{10 + i}" srcId="{a}" destId="{b}" srcOrd="{order}"/>'
        for i, (a, b, order) in enumerate(((0, 2, 1), (0, 1, 0), (1, 3, 0)))
    )
    data = (
        f"<dgm:dataModel {NAMESPACES}><dgm:ptLst>{points}</dgm:ptLst>"
        f"<dgm:cxnLst>{joins}</dgm:cxnLst></dgm:dataModel>"
    )
    squared = (
        "<m:oMath><m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup>"
        "</m:sSup></m:oMath>"
    )
    formula = shape(para("Area ", raw=f"<a14:m>{squared}</a14:m>"), box=(50, 400, 300, 40))
    fallback = slide_picture("missing", (50, 400, 300, 40), "a picture of it")
    deck = make_pptx(
        tmp_path / "a.pptx",
        [
            Slide(
                [
                    shape(para("T"), kind="title", box=(50, 30, 800, 80)),
                    graphic("diagram", '<dgm:relIds r:dm="d"/>', (50, 150, 800, 200)),
                    '<mc:AlternateContent><mc:Choice Requires="a14">'
                    f"{formula}</mc:Choice><mc:Fallback>{fallback}</mc:Fallback></mc:AlternateContent>",
                ],
                {"d": ("diagramData", "ppt/diagrams/data.xml")},
            )
        ],
        {"ppt/diagrams/data.xml": data},
    )
    draft = _read(deck, tmp_path)
    assert _under_chapter(draft) == [("Plan", ["Think"]), "Do", "Area x²"]
    area = next(node for node in _walk(draft) if node.content == "Area x²")
    assert [(m.start, m.end, m.format.value) for m in area.marks] == [(5, 7, "math")]
    assert draft.review.removed == ()


def test_a_named_chapter_line_wins_over_the_course_title(tmp_path: Path) -> None:
    first = Slide(
        [
            shape(para("Computer Architecture"), kind="ctrTitle", box=(50, 100, 800, 80)),
            shape(para("Chapter 4: Memory"), kind="subTitle", box=(50, 250, 800, 80)),
        ]
    )
    draft = _read(make_pptx(tmp_path / "a.pptx", [first]), tmp_path)
    assert draft.title == "Chapter 4: Memory"
    assert _under_chapter(draft) == ["Computer Architecture"]


# Word


NUMBERING = (
    f"<w:numbering {NAMESPACES}>"
    '<w:abstractNum w:abstractNumId="0">'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
    '<w:lvlText w:val="%1."/></w:lvl>'
    '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/>'
    '<w:lvlText w:val="%1.%2)"/></w:lvl></w:abstractNum>'
    '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/>'
    '<w:lvlText w:val="&#xF0B7;"/></w:lvl></w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
    '<w:num w:numId="3"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0">'
    '<w:startOverride w:val="1"/></w:lvlOverride></w:num></w:numbering>'
)


def test_word_headings_lists_and_their_numbers(tmp_path: Path) -> None:
    body = [
        wpara(run("Cells"), style="Titel"),
        wpara(run("Parts"), style="H1", properties=in_list(1)),
        wpara(run("Wall"), style="Mine", properties=in_list(1, 1)),
        wpara(run("Text")),
        wpara(run("dot"), properties=in_list(2)),
        wpara(run("Core"), style="Mine", properties=in_list(1, 1)),
        wpara(run("Uses"), style="H1", properties=in_list(1)),
        wpara(run("first"), properties=in_list(3)),
        wpara(run("not in a list"), properties=in_list(0)),
        wpara(run("second"), properties=in_list(3)),
    ]
    paper = make_docx(
        tmp_path / "a.docx",
        body,
        parts={"word/numbering.xml": NUMBERING},
        links={"n": ("numbering", "word/numbering.xml")},
    )
    draft = _read(paper, tmp_path)
    assert draft.title == "Cells" and draft.pages == 0
    assert _under_chapter(draft) == [
        ("1. Parts", [("1.a) Wall", ["Text", "dot"]), "1.b) Core"]),
        ("2. Uses", ["1. first", "not in a list", "2. second"]),
    ]
    (chapter,) = draft.review.nodes
    assert [n.type for n in chapter.children] == [NodeType.HEADING, NodeType.HEADING]
    assert chapter.children[0].children[0].type is NodeType.BLOCK


def test_word_footnotes_text_boxes_and_tracked_changes(tmp_path: Path) -> None:
    box = (
        '<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:anchor><a:graphic>'
        "<a:graphicData><wps:wsp><wps:txbx><w:txbxContent>"
        f"{wpara(run('In a box'))}</w:txbxContent></wps:txbx></wps:wsp></a:graphicData></a:graphic>"
        "</wp:anchor></w:drawing></mc:Choice><mc:Fallback><w:pict><v:textbox><w:txbxContent>"
        f"{wpara(run('In a box'))}</w:txbxContent></v:textbox></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r>"
    )
    body = [
        wpara(
            run("Kept"),
            "<w:del><w:r><w:delText> deleted</w:delText></w:r></w:del>",
            f"<w:ins>{run(' added')}</w:ins>",
            '<w:r><w:footnoteReference w:id="2"/></w:r>',
            run("hidden words", "<w:vanish/>"),
            box,
        ),
        wpara('<w:r><w:sym w:font="Wingdings" w:char="F0E0"/></w:r>', run(" next")),
    ]
    notes = (
        f'<w:footnotes {NAMESPACES}><w:footnote w:id="2">{wpara(run("See page 4."))}'
        "</w:footnote></w:footnotes>"
    )
    paper = make_docx(
        tmp_path / "Week 2.docx",
        body,
        parts={"word/footnotes.xml": notes},
        links={"f": ("footnotes", "word/footnotes.xml")},
    )
    draft = _read(paper, tmp_path)
    assert draft.title == "Week 2"  # no title in it: the file's name
    assert _under_chapter(draft) == [
        ("Kept added¹", ["¹ See page 4."]),
        "In a box",
        "→ next",
    ]
    assert _reasons(draft) == [("hidden_text", "hidden words")]


def test_word_tables_with_merged_cells_and_boxes_round_text(tmp_path: Path) -> None:
    def cell(text: str, properties: str = "") -> str:
        return f"<w:tc><w:tcPr>{properties}</w:tcPr>{wpara(run(text))}</w:tc>"

    merged = (
        f"<w:tbl><w:tr>{cell('Both', '<w:gridSpan w:val="2"/>')}</w:tr>"
        f"<w:tr>{cell('a', '<w:vMerge w:val="restart"/>')}{cell('b')}</w:tr>"
        f"<w:tr>{cell('x', '<w:vMerge/>')}{cell('c')}</w:tr></w:tbl>"
    )
    alone = f"<w:tbl><w:tr>{cell('Remember this')}</w:tr></w:tbl>"
    draft = _read(make_docx(tmp_path / "a.docx", [merged, alone]), tmp_path)
    table, line = draft.review.nodes[0].children
    assert Table.from_json(table.content).rows == (("Both", ""), ("a", "b"), ("", "c"))
    assert not Table.from_json(table.content).header
    assert (line.type, line.content) == (NodeType.LINE, "Remember this")


def test_word_headers_watermarks_and_pictures(tmp_path: Path) -> None:
    mark = '<w:r><w:pict><v:shape><v:textpath string="DRAFT"/></v:shape></w:pict></w:r>'
    header = f"<w:hdr {NAMESPACES}>{wpara(run('BIO101'), mark, word_picture('logo'))}</w:hdr>"
    body = [
        wpara(run("Only line"), word_picture("photo", "A cell")),
        '<w:sectPr><w:headerReference w:type="default" r:id="h"/>'
        '<w:headerReference w:type="first" r:id="h"/></w:sectPr>',
    ]
    paper = make_docx(
        tmp_path / "a.docx",
        body,
        parts={
            "word/header1.xml": header,
            "word/media/a.png": png(),
            "word/media/b.png": png((1, 2, 3)),
        },
        links={"h": ("header", "word/header1.xml"), "photo": ("image", "word/media/a.png")},
        part_links={"word/header1.xml": {"logo": ("image", "word/media/b.png")}},
    )
    draft = _read(paper, tmp_path)
    assert _under_chapter(draft) == ["Only line", "[A cell]"]
    assert [r.reason for r in draft.review.removed] == ["header", "watermark", "repeated_image"]
    draft.review.restore(draft.review.removed[0])
    assert _under_chapter(draft) == ["BIO101", "Only line", "[A cell]"]


def test_titles_are_guessed_only_without_heading_styles(tmp_path: Path) -> None:
    big, bold = '<w:b/><w:sz w:val="40"/>', "<w:b/>"
    lines = [
        wpara(run("Photosynthesis", big)),
        wpara(run("Light", bold)),
        wpara(run("It happens in the thylakoids, and it needs light all the time.")),
        wpara(run("Dark", bold)),
        wpara(run("It happens in the stroma, and it does not need light directly.")),
        wpara(run("It makes sugar.")),
    ]
    draft = _read(make_docx(tmp_path / "a.docx", lines), tmp_path)
    assert draft.title == "Photosynthesis"
    assert [n.type for n in draft.review.nodes[0].children] == [NodeType.BLOCK, NodeType.BLOCK]
    styled = [wpara(run("Real"), style="H1"), *lines]
    draft = _read(make_docx(tmp_path / "b.docx", styled), tmp_path)
    assert draft.title == "Real" and _under_chapter(draft)[:2] == ["Photosynthesis", "Light"]


def test_strict_open_xml_reads_the_same(tmp_path: Path) -> None:
    body = [wpara(run("One"), style="Titel"), wpara(run("Two"))]
    for strict in (False, True):
        draft = _read(make_docx(tmp_path / f"{strict}.docx", body, strict=strict), tmp_path)
        assert draft.title == "One" and _under_chapter(draft) == ["Two"]


# Numbers, symbols and equations


def test_number_formats() -> None:
    assert [letters(n) for n in (1, 26, 27, 28)] == ["a", "z", "aa", "bb"]
    assert [formatted(n, "upperRoman") for n in (4, 9, 14, 40)] == ["IV", "IX", "XIV", "XL"]
    assert [chinese(n) for n in (3, 10, 12, 21, 30)] == ["三", "十", "十二", "二十一", "三十"]
    assert formatted(0, "lowerLetter") == "0" and formatted(5, "unknown") == "5"
    labels = [slide_number_label(2, kind) for kind in ("arabicParenBoth", "romanLcPeriod", "odd")]
    assert labels == ["(2)", "ii.", "2."]


def test_symbol_font_characters() -> None:
    assert symbol("\uf061", "Symbol") == "α"  # noqa: RUF001
    assert symbol("\uf0ae", None) == "→"
    assert symbol("\uf0e0", "Wingdings") == "→" and symbol("a", "Symbol") == "a"


@pytest.mark.parametrize(
    ("xml", "text"),
    [
        ("<m:f><m:num>{x}{y}</m:num><m:den>{n}</m:den></m:f>", "xy/2"),
        ("<m:f><m:num>{sum}</m:num><m:den>{n}</m:den></m:f>", "(x+y)/2"),
        ("<m:sSub><m:e>{x}</m:e><m:sub>{y}</m:sub></m:sSub>", "x_y"),
        ("<m:rad><m:deg/><m:e>{sum}</m:e></m:rad>", "√(x+y)"),
        (
            '<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub>{x}</m:sub><m:sup>{n}</m:sup>'
            "<m:e>{y}</m:e></m:nary>",
            "∑_x² y",
        ),
        (
            '<m:d><m:dPr><m:begChr m:val="["/><m:endChr m:val="]"/></m:dPr><m:e>{x}</m:e></m:d>',
            "[x]",
        ),
        (
            "<m:m><m:mr><m:e>{x}</m:e><m:e>{y}</m:e></m:mr><m:mr><m:e>{n}</m:e></m:mr></m:m>",
            "[x, y; 2]",
        ),
        ("<m:new><m:newPr/><m:e>{x}</m:e></m:new>", "x"),
    ],
)  # fmt: skip
def test_equations_on_one_line(xml: str, text: str) -> None:
    parts = {
        name: f"<m:r><m:t>{t}</m:t></m:r>"
        for name, t in {"x": "x", "y": "y", "n": "2", "sum": "x+y"}.items()
    }
    root = parse(f"<m:oMath {NAMESPACES}>{xml.format(**parts)}</m:oMath>".encode())
    assert equation(root) == text


# Files that cannot be read


@pytest.mark.parametrize(
    ("name", "says"),
    [
        ("old.ppt", "older PowerPoint file (.ppt). Save it as .pptx"),
        ("old.DOC", "older Word file (.doc). Save it as .docx"),
        ("marks.xlsx", "Only PDF, PowerPoint (.pptx) and Word (.docx)"),
    ],
)
def test_other_files_say_what_to_do(name: str, says: str, tmp_path: Path) -> None:
    (tmp_path / name).write_bytes(b"anything")
    with pytest.raises(PdfImportError) as error:
        _read(tmp_path / name, tmp_path)
    assert says in str(error.value)


def _broken(tmp_path: Path) -> Iterator[tuple[Path, str]]:
    ole = bytes.fromhex("d0cf11e0a1b11ae1") + bytes(600)
    damaged = pipeline.OFFICE_DAMAGED_MESSAGE
    for name, data, message in (
        (
            "locked.docx",
            ole + "EncryptedPackage".encode("utf-16-le"),
            pipeline.OFFICE_PASSWORD_MESSAGE,
        ),
        ("renamed.pptx", ole, damaged.format(program="PowerPoint")),
        ("text.docx", b"just text", damaged.format(program="Word")),
        ("empty.pptx", b"", damaged.format(program="PowerPoint")),
    ):
        (tmp_path / name).write_bytes(data)
        yield tmp_path / name, message
    entity = '<!DOCTYPE x [<!ENTITY a "aaaa">]>' + STYLES
    yield make_docx(tmp_path / "bomb.docx", [], styles=entity), damaged.format(program="Word")
    yield make_docx(tmp_path / "blank.docx", [wpara()]), pipeline.OFFICE_EMPTY_MESSAGE


def test_locked_damaged_and_empty_files_have_their_own_messages(tmp_path: Path) -> None:
    for path, message in _broken(tmp_path):
        with pytest.raises(PdfImportError) as error:
            _read(path, tmp_path)
        assert str(error.value) == message, path.name
    assert not (tmp_path / "library" / pipeline.STAGING_DIR).exists()  # nothing left behind


def test_a_cancelled_import_leaves_nothing_behind(tmp_path: Path) -> None:
    seen: list[tuple[str, int, int]] = []
    with pytest.raises(ImportCancelledError):
        read_file(
            DATA / "office-slides.pptx",
            tmp_path / "library",
            progress=lambda stage, done, total: seen.append((stage, done, total)),
            is_cancelled=lambda: any(stage == "slides" and done == 3 for stage, done, _ in seen),
        )
    assert ("slides", 3, 9) in seen and ("slides", 9, 9) not in seen
    assert not list((tmp_path / "library").rglob("*.*"))


def test_restoring_an_agenda_brings_back_all_of_it(tmp_path: Path) -> None:
    draft = _read(DATA / "office-slides.pptx", tmp_path)
    agenda: Removed = next(r for r in draft.review.removed if r.reason == "table_of_contents")
    node = draft.review.restore(agenda)
    assert node is not None and _tree(node.children) == ["Cell parts", "Division", "Sizes of cells"]
    draft.review.remove_again(agenda)
    assert draft.review.node_for(agenda.item) is None


def _diagram(tmp_path: Path, texts: Sequence[str], picture_of: int | None = None) -> ImportDraft:
    """A slide with a SmartArt diagram: the first text, and the others under it."""
    blip = '<dgm:spPr><a:blipFill><a:blip r:embed="p"/></a:blipFill></dgm:spPr>'
    marks = [f'<dgm:pt modelId="{i}"><dgm:t><a:p><a:r><a:t>{t}</a:t></a:r></a:p></dgm:t></dgm:pt>'
             for i, t in enumerate(texts, start=1)]  # fmt: skip
    if picture_of is not None:
        marks.append(
            f'<dgm:pt modelId="99" type="pres"><dgm:prSet presAssocID="{picture_of}"/>'
            f"{blip}</dgm:pt>"
        )
    joins = "".join(
        f'<dgm:cxn modelId="{100 + i}" srcId="{min(i, 1)}" destId="{i + 1}" srcOrd="{i}"/>'
        for i in range(len(texts))
    )
    data = (
        f'<dgm:dataModel {NAMESPACES}><dgm:ptLst><dgm:pt modelId="0" type="doc"/>{"".join(marks)}'
        f"</dgm:ptLst><dgm:cxnLst>{joins}</dgm:cxnLst></dgm:dataModel>"
    )
    links = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="p" Target="../media/face.png" Type="http://schemas.openxmlformats.org'
        '/officeDocument/2006/relationships/image"/></Relationships>'
    )
    slide = Slide(
        [
            shape(para("T"), kind="title", box=(50, 30, 800, 80)),
            graphic("diagram", '<dgm:relIds r:dm="d"/>', (50, 150, 800, 200)),
        ],
        {"d": ("diagramData", "ppt/diagrams/data.xml")},
    )
    extra: dict[str, str | bytes] = {
        "ppt/diagrams/data.xml": data,
        "ppt/diagrams/_rels/data.xml.rels": links,
        "ppt/media/face.png": png(),
    }
    return _read(make_pptx(tmp_path / "a.pptx", [slide], extra), tmp_path)


def test_a_picture_in_smartart_goes_under_its_text(tmp_path: Path) -> None:
    draft = _diagram(tmp_path, ["Boss", "Worker", "Helper"], picture_of=2)
    assert _under_chapter(draft) == [("Boss", [("Worker", ["[]"]), "Helper"])]
    (picture,) = [node for node in _walk(draft) if node.type is NodeType.IMAGE]
    assert picture.image_path is not None
    assert draft.review.removed == ()


def test_smartart_with_no_text_is_left_out_by_name(tmp_path: Path) -> None:
    draft = _diagram(tmp_path, ["", "", ""])
    (left,) = draft.review.left_out
    assert (left.reason, left.content) == ("unsupported", "Diagram")
