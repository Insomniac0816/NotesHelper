"""Charts of PowerPoint and Word files (task 9.22): the ones Office itself saved
(``tools/make_chart_samples.ps1``), and the cases that those do not hold."""

from __future__ import annotations

from pathlib import Path

import pytest

from notes_helper.core.chart import MAX_COLUMNS, MAX_ROWS, Chart, ChartKind
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.importer.build import DraftNode
from notes_helper.importer.office.chart import OfficeChart, read_office_chart
from notes_helper.importer.office.package import parse
from notes_helper.importer.pipeline import ImportDraft, read_file, save_draft
from notes_helper.ui.library.review_screen import node_label
from office_builder import NAMESPACES, Slide, graphic, make_docx, make_pptx, para, shape

DATA = Path(__file__).parent / "data"
SAMPLES = [DATA / "office-charts.pptx", DATA / "office-charts.docx"]
SLIDES = DATA / "office-slides.pptx"

DRAWN = {
    "Rate by pH": (
        ChartKind.BAR,
        (
            ("pH", "Amylase", "Pepsin"),
            ("2", "", "9.5"),
            ("5", "4.25", "3"),
            ("7", "12", "0"),
            ("9", "6.5", ""),
        ),
    ),
    "Cells per day": (
        ChartKind.LINE,
        (
            ("", "Cells"),
            ("1 Mar 2026", "1200"),
            ("2 Mar 2026", "2400"),
            ("3 Mar 2026", "5100"),
            ("4 Mar 2026", "-300"),
        ),
    ),
    "Blood": (
        ChartKind.PIE,
        (("", "Share"), ("Plasma", "55%"), ("Red cells", "44.5%"), ("White cells", "0.5%")),
    ),
    "Favourite subject": (
        ChartKind.BAR,
        (("", "Students"), ("Biology & chemistry", "14"), ("Maths", "11"), ("History", "7")),
    ),
}
FLAGGED = [
    "Stacked marks",
    "Height and weight",
    "Solid columns",
    "Ring",
    "Area under",
    "Rain and heat",
]


def _read(path: Path, tmp_path: Path) -> ImportDraft:
    return read_file(path, tmp_path / "library")


def _charts(draft: ImportDraft) -> list[DraftNode]:
    return [n for top in draft.review.nodes for n in top.walk() if n.graph is not None]


def _chart(node: DraftNode) -> Chart:
    assert node.graph is not None
    return Chart.from_json(node.graph)


# Files saved by PowerPoint and Word


@pytest.mark.parametrize("path", SAMPLES, ids=lambda path: path.suffix)
def test_real_charts_import_with_their_names_and_numbers(path: Path, tmp_path: Path) -> None:
    nodes = _charts(_read(path, tmp_path))
    assert all(node.type is NodeType.IMAGE and node.image_path is None for node in nodes)
    found = {node.content: (_chart(node).kind, _chart(node).table.rows) for node in nodes}
    assert found == DRAWN
    assert [node.content for node in nodes] == list(DRAWN)


@pytest.mark.parametrize("path", SAMPLES, ids=lambda path: path.suffix)
def test_real_charts_of_other_kinds_are_flagged_and_restored(path: Path, tmp_path: Path) -> None:
    review = _read(path, tmp_path).review
    assert [(r.reason, r.content) for r in review.removed] == [
        ("unsupported", f"Chart: {name}") for name in FLAGGED
    ]
    for removed in review.removed:
        node = review.restore(removed)
        assert node is not None
        assert (node.type, node.content, node.graph) == (NodeType.LINE, removed.content, None)
    assert review.left_out == ()


def test_a_chart_is_under_its_slide_title(tmp_path: Path) -> None:
    (chapter,) = _read(SAMPLES[0], tmp_path).review.nodes
    title = next(n for n in chapter.children if n.content == "Slide: Blood")
    assert [(n.content, n.source_page) for n in title.children] == [("Blood", 4)]
    assert node_label(title.children[0]) == "Chart: Blood"


def test_the_first_sample_deck_has_its_chart(tmp_path: Path) -> None:
    (node,) = _charts(_read(SLIDES, tmp_path))
    chart = _chart(node)
    assert (node.content, chart.kind) == ("Cells per day", ChartKind.LINE)
    assert chart.table.rows == (("", "Cells"), ("Mon", "1"), ("Tue", "2"))


@pytest.mark.parametrize("path", SAMPLES, ids=lambda path: path.suffix)
def test_a_saved_note_still_has_its_charts(path: Path, tmp_path: Path) -> None:
    draft = _read(path, tmp_path)
    db_path = tmp_path / "library" / "library.db"
    conn = connect(db_path)
    try:
        note = save_draft(draft, Repository(conn), "Biology", tmp_path / "library").note
    finally:
        conn.close()
    conn = connect(db_path)
    try:
        nodes = [i.node for top in Repository(conn).load_tree(note.id) for i in top.walk()]
    finally:
        conn.close()
    charts = {n.content: Chart.from_json(n.graph) for n in nodes if n.graph is not None}
    assert {name: (c.kind, c.table.rows) for name, c in charts.items()} == DRAWN


# Cases made by hand


def _cache(tag: str, cells: list[str | None], code: str) -> str:
    points = "".join(
        f'<c:pt idx="{i}"><c:v>{cell}</c:v></c:pt>'
        for i, cell in enumerate(cells)
        if cell is not None
    )
    shown = f"<c:formatCode>{code}</c:formatCode>" if code else ""
    return f'<c:{tag}>{shown}<c:ptCount val="{len(cells)}"/>{points}</c:{tag}>'


def series(
    name: str,
    values: list[str | None],
    names: list[str | None] | None = None,
    *,
    code: str = "General",
    names_code: str = "",
    cat: str = "",
) -> str:
    if names is not None:
        kind = "num" if names_code else "str"
        cat = f"<c:{kind}Ref>{_cache(f'{kind}Cache', names, names_code)}</c:{kind}Ref>"
    return (
        f"<c:ser><c:tx><c:strRef>{_cache('strCache', [name], '')}</c:strRef></c:tx>"
        f"{f'<c:cat>{cat}</c:cat>' if cat else ''}"
        f"<c:val><c:numRef>{_cache('numCache', values, code)}</c:numRef></c:val></c:ser>"
    )


def chart_xml(
    *columns: str,
    kind: str = "barChart",
    grouping: str = "clustered",
    axis: str = "catAx",
    scale: str = "",
    more: str = "",
    title: str = "",
    before: str = "",
) -> str:
    grouped = f'<c:grouping val="{grouping}"/>' if grouping else ""
    return (
        f"<c:chartSpace {NAMESPACES}>{before}<c:chart>{title}<c:plotArea>"
        f"<c:{kind}>{grouped}{''.join(columns)}</c:{kind}>{more}<c:{axis}/>"
        f"<c:valAx>{scale}</c:valAx></c:plotArea></c:chart></c:chartSpace>"
    )


def read(xml: str) -> OfficeChart:
    return read_office_chart(parse(xml.encode()))


def rows(xml: str) -> tuple[tuple[str, ...], ...]:
    chart = read(xml).chart
    assert chart is not None
    return chart.table.rows


ONE = series("n", ["1", "2"], ["a", "b"])


@pytest.mark.parametrize(
    "xml",
    [
        chart_xml(ONE, grouping="stacked"),
        chart_xml(ONE, grouping="percentStacked"),
        chart_xml(ONE, kind="lineChart", grouping="stacked"),
        chart_xml(ONE, kind="radarChart"),
        chart_xml(ONE, more=f"<c:barChart>{ONE}</c:barChart>"),
        chart_xml(ONE, more="<c:valAx/>"),
        chart_xml(ONE, scale='<c:scaling><c:logBase val="10"/></c:scaling>'),
        chart_xml(ONE, scale='<c:scaling><c:orientation val="maxMin"/></c:scaling>'),
        chart_xml(),
        chart_xml("<c:ser><c:val><c:numRef><c:f>A1</c:f></c:numRef></c:val></c:ser>"),
        chart_xml(series("n", [None, None], ["a", "b"])),
        chart_xml(series("n", ["1", "#DIV/0!"])),
        chart_xml(series("n", ["1", "6.02E+23"])),
        chart_xml(series("n", ["1.6E-19", "3.2E-19"])),
        chart_xml(series("n", ["3", "-1"], ["a", "b"]), kind="pieChart", grouping=""),
        chart_xml(*[ONE] * (MAX_COLUMNS + 1)),
        chart_xml(series("n", ["1"] * (MAX_ROWS + 1))),
    ],
    ids=[
        "stacked", "100% stacked", "stacked lines", "another kind", "two kinds", "two scales",
        "log scale", "upside down", "no series", "numbers not kept", "all empty", "an error",
        "too large", "too small", "pie below 0", "too many columns", "too many rows",
    ],
)  # fmt: skip
def test_what_the_app_would_draw_wrongly_is_not_a_chart(xml: str) -> None:
    assert read(xml).chart is None


def test_as_many_columns_and_rows_as_a_chart_holds() -> None:
    column = series("n", ["1"] * MAX_ROWS)
    assert len(rows(chart_xml(*[column] * MAX_COLUMNS))) == MAX_ROWS + 1


def test_numbers_are_written_out_and_gaps_stay_gaps() -> None:
    values = ["1.2E-2", "0.30000000000000004", None, "#N/A", "-0", "1500000"]
    column = [row[1] for row in rows(chart_xml(series("n", list(values))))]
    assert column == ["n", "0.012", "0.3", "", "", "0", "1500000"]


def test_rows_without_names_are_counted() -> None:
    assert [row[0] for row in rows(chart_xml(series("n", ["5", "6"])))] == ["", "1", "2"]


def test_percentages_are_as_shown() -> None:
    share = series("n", ["0.35", "1"], ["a", "b"], code="0%")
    assert [row[1] for row in rows(chart_xml(share))] == ["n", "35%", "100%"]
    # The scale has a format of its own, so it does not follow the cells.
    own = '<c:numFmt formatCode="{}" sourceLinked="0"/>'
    plain = chart_xml(share, scale=own.format("0.00"))
    assert [row[1] for row in rows(plain)] == ["n", "0.35", "1"]
    shown = chart_xml(ONE, scale=own.format("0%"))
    assert [row[1] for row in rows(shown)] == ["n", "100%", "200%"]
    # Beside a plain column all are on one scale: none can be 100 times higher.
    mixed = rows(chart_xml(share, series("m", ["12", "3"])))
    assert mixed[1:] == (("a", "0.35", "12"), ("b", "1", "3"))


@pytest.mark.parametrize(
    ("code", "text"),
    [
        ("d mmm yyyy", "3 Mar 2026"),
        ("m/d/yyyy", "3/3/2026"),
        ("[$-409]dd\\-mmmm\\-yy;@", "03-March-26"),
        ("yyyy", "2026"),
        ("ddd h:mm AM/PM", "Tue 6:05 PM"),
        ("hh:mm:ss", "18:05:00"),
        ('"week of" d/m', "week of 3/3"),
        ("0.0", "46084.753472222"),
    ],
)
def test_dates_are_as_shown(code: str, text: str) -> None:
    xml = chart_xml(series("n", ["1"], ["46084.753472222"], names_code=code.replace('"', "&quot;")))
    assert rows(xml)[1][0] == text


def test_dates_of_an_old_mac_file() -> None:
    column = series("n", ["1"], ["44622"], names_code="d mmm yyyy")
    assert rows(chart_xml(column, before='<c:date1904 val="1"/>'))[1][0] == "3 Mar 2026"


def test_a_line_over_dates_must_have_even_steps() -> None:
    def line(*days: str, kind: str = "lineChart") -> str:
        column = series("n", ["1", "2", "3"], list(days), names_code="mmm yyyy")
        grouping = "standard" if kind == "lineChart" else "clustered"
        return chart_xml(column, kind=kind, grouping=grouping, axis="dateAx")

    # February is short, and the axis puts the months in order.
    assert rows(line("46082", "46023", "46054"))[1:] == (
        ("Jan 2026", "2"),
        ("Feb 2026", "3"),
        ("Mar 2026", "1"),
    )
    assert read(line("46023", "46054", "46400")).chart is None
    assert read(line("46023", "46023", "46054")).chart is None
    assert read(line("46023", "46054", "46400", kind="barChart")).chart is not None


def test_names_in_groups() -> None:
    def level(cells: dict[int, str]) -> str:
        points = "".join(f'<c:pt idx="{i}"><c:v>{t}</c:v></c:pt>' for i, t in cells.items())
        return f"<c:lvl>{points}</c:lvl>"

    inner, outer = level({0: "Q1", 1: "Q2", 2: "Q1"}), level({0: "2025", 2: "2026"})
    cache = f"<c:multiLvlStrRef><c:multiLvlStrCache>{inner}{outer}</c:multiLvlStrCache>"
    xml = chart_xml(series("n", ["1", "2", "3"], cat=f"{cache}</c:multiLvlStrRef>"))
    assert [row[0] for row in rows(xml)[1:]] == ["2025 Q1", "2025 Q2", "2026 Q1"]


def _typed(text: str) -> str:
    return (
        f"<c:title><c:tx><c:rich><a:p><a:r><a:t>{text}</a:t></a:r></a:p></c:rich></c:tx></c:title>"
    )


def test_titles_and_what_the_axes_are_called() -> None:
    assert read(chart_xml(ONE)).caption == ""
    assert read(chart_xml(ONE, title="<c:title/>")).caption == "n"  # automatic
    cell = "<c:title><c:tx><c:strRef><c:strCache><c:pt idx='0'><c:v>From a cell</c:v></c:pt>"
    cell += "</c:strCache></c:strRef></c:tx></c:title>"
    assert read(chart_xml(ONE, title=cell)).caption == "From a cell"
    named = read(chart_xml(ONE, title=_typed("Growth"), scale=_typed("Mass (g)")))
    assert (named.name, named.caption) == ("Growth", "Growth (Mass (g))")
    assert read(chart_xml(ONE, title=_typed("Mass"), scale=_typed("mass"))).caption == "Mass"
    axis = f"<c:catAx>{_typed('Week')}</c:catAx>"
    assert rows(chart_xml(ONE).replace("<c:catAx/>", axis))[0] == ("Week", "n")


def test_charts_without_a_title_on_every_slide_are_not_a_repeat(tmp_path: Path) -> None:
    box = (50.0, 10.0, 800.0, 40.0)  # where a header would be
    slides = [
        Slide(
            [
                shape(para(f"Topic {n}"), kind="title", box=(50, 100, 800, 80)),
                graphic("chart", '<c:chart r:id="c"/>', box),
            ],
            {"c": ("chart", f"ppt/charts/chart{n}.xml")},
        )
        for n in range(1, 7)
    ]
    parts = {
        f"ppt/charts/chart{n}.xml": chart_xml(series("n", [str(n)], ["a"])) for n in range(1, 7)
    }
    draft = _read(make_pptx(tmp_path / "a.pptx", slides, parts), tmp_path)
    assert draft.review.removed == ()
    assert [_chart(node).table.cell(1, 1) for node in _charts(draft)] == list("123456")


def test_a_chart_on_a_hidden_shape_comes_back_as_a_chart(tmp_path: Path) -> None:
    frame = graphic("chart", '<c:chart r:id="c"/>', (50, 150, 400, 300))
    hidden = frame.replace('name="g"', 'name="g" hidden="1"')
    slide = Slide([shape(para("T"), kind="title", box=(50, 30, 800, 80)), hidden],
                  {"c": ("chart", "ppt/charts/chart1.xml")})  # fmt: skip
    deck = make_pptx(tmp_path / "a.pptx", [slide], {"ppt/charts/chart1.xml": chart_xml(ONE)})
    draft = _read(deck, tmp_path)
    (removed,) = draft.review.removed
    assert (removed.reason, removed.content, _charts(draft)) == ("hidden_image", "Chart", [])
    node = draft.review.restore(removed)
    assert node is not None and node.type is NodeType.IMAGE and node.graph is not None


def test_a_chart_in_a_strict_word_file(tmp_path: Path) -> None:
    drawing = (
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" name="c" descr="By hand"/><a:graphic>'
        '<a:graphicData><c:chart r:id="c"/></a:graphicData></a:graphic></wp:inline></w:drawing>'
        "</w:r></w:p>"
    )
    paper = make_docx(
        tmp_path / "a.docx",
        [drawing],
        parts={"word/charts/chart1.xml": chart_xml(ONE)},
        links={"c": ("chart", "word/charts/chart1.xml")},
        strict=True,
    )
    (node,) = _charts(_read(paper, tmp_path))
    assert node.content == "By hand"  # no title: what the alt text says
