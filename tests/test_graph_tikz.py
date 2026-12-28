"""The graph sketcher's LaTeX (task 8.10): the pgfplots subset reads and writes the same
graphs, and says "not supported" for the rest."""

from __future__ import annotations

import math

import pytest

from notes_helper.core.graph import Graph, GraphLine, LineStyle, View, draw, read_graph
from notes_helper.core.graph_tikz import Code, from_tikz, to_tikz, with_view

AXIS = r"""\begin{tikzpicture}
\begin{axis}[xmin=-8, xmax=8, ymin=-6, ymax=6]
%s
\end{axis}
\end{tikzpicture}"""


def code(body: str) -> Code:
    return from_tikz(AXIS % body)


def texts(graph: Graph) -> list[str]:
    return [line.text for line in graph.lines]


def picture(graph: Graph) -> list[tuple[str, LineStyle, list[tuple[float, float]]]]:
    """What is drawn, as places along each curve."""
    found = []
    for one in draw(graph, read_graph(graph), graph.view, 400, 300):
        places = [(round(x, 1), round(y, 1)) for path in one.paths for x, y in path]
        found.append((one.colour, one.style, sorted({*places, *one.points})))
    return found


SAMPLES = [
    ("y = x^2 - 2",),
    ("y = a sin(x)", "a = 2"),
    ("y = e^(-x^2/2)", "y = ln(x)", "y = |x| - 1", "y = 1/x"),
    ("(1, 2), (3, -1)", "x = 3", "y = log_2(x)"),
    ("y = x {0 < x < 3}", "y = sin(2x)/x {x > 1}"),
    ("y = b x", "b = a/2", "a = 3"),
    ("y = tan(x)", "y = cos^2(x)", "y = arctan(x)", "y = floor(x)"),
]


@pytest.mark.parametrize("lines", SAMPLES)
def test_written_and_read_again_it_draws_the_same(lines: tuple[str, ...]) -> None:
    graph = Graph(tuple(GraphLine(text, "green") for text in lines))
    read = from_tikz(to_tikz(graph))
    assert not read.problems
    first, second = picture(graph), picture(read.graph)
    assert len(first) == len(second)
    for (colour, style, places), (colour2, style2, places2) in zip(first, second, strict=True):
        assert (colour, style) == (colour2, style2)
        assert len(set(places) & set(places2)) > 0.9 * len(places)
    assert read.graph.view == graph.view


@pytest.mark.parametrize("lines", SAMPLES)
def test_not_edited_it_goes_back_to_the_very_lines(lines: tuple[str, ...]) -> None:
    graph = Graph(tuple(GraphLine(text) for text in lines))
    assert from_tikz(to_tikz(graph), graph).graph == graph


def test_everything_about_a_graph_is_written() -> None:
    graph = Graph(
        (
            GraphLine("y = x", "white", LineStyle.DOTTED),
            GraphLine("y = 2x", "red", LineStyle.DASHED, hidden=True),
            GraphLine("a = 2", low=0, high=4),
        ),
        View(-1, 5, -2, 2),
        "time (s)",
        "height (m)",
        False,
    )
    read = from_tikz(to_tikz(graph), graph)
    assert read.graph == graph and not read.problems


def test_what_pgfplots_cannot_draw_is_kept_as_a_comment() -> None:
    graph = Graph((GraphLine("y = x"), GraphLine("x^2 + y^2 = 9", "yellow", LineStyle.DASHED)))
    text = to_tikz(graph)
    assert "% line: x^2 + y^2 = 9 (yellow, dashed)" in text
    read = from_tikz(text)
    assert not read.problems and read.graph.lines[1] == graph.lines[1]
    assert read.kept == (text.splitlines().index("% line: x^2 + y^2 = 9 (yellow, dashed)") + 1,)


def test_a_graph_with_errors_in_its_lines_still_goes_there_and_back() -> None:
    graph = Graph((GraphLine("y = a x"), GraphLine("y = sqrt(x"), GraphLine("x + y = a")))
    read = from_tikz(to_tikz(graph), graph)
    assert not read.problems and not read.kept and read.graph == graph


@pytest.mark.parametrize(
    "body",
    [
        "\\addplot {x^2};",
        "\\addplot[blue, thick] {x^2};",
        "\\addplot [domain=0:2, samples=100, color=red, dashed] {exp(-x)};",
        "\\addplot+[no marks] {sin(deg(x))};",
        "\\addplot[only marks] coordinates {(0,0) (1,2)};",
        "% only a comment",
        "",
    ],
)
def test_the_usual_ways_to_write_a_plot(body: str) -> None:
    assert not code(body).problems


def test_degrees_as_pgfplots_has_them() -> None:
    """Without ``trig format plots=rad``, pgfplots reads sin in degrees."""
    (plain,) = draw(
        code("\\addplot {sin(x)};").graph,
        read_graph(code("\\addplot {sin(x)};").graph),
        View(),
        400,
        300,
    )
    assert max(y for path in plain.paths for _, y in path) == pytest.approx(
        math.sin(math.radians(8)), abs=0.01
    )


@pytest.mark.parametrize(
    ("body", "line", "said"),
    [
        ("\\addplot3 {x*y};", 3, "3D"),
        ("\\addplot {x};\n\\draw (0,0) circle (1);", 4, "is not supported"),
        ("\\addplot table {data.csv};", 3, "is not supported"),
        ("\\addplot {foo(x)};", 3, "uses foo, which has no value"),
        ("\\addplot {a*x};", 3, "Add declare function={a=1;}"),
        ("\\addplot coordinates {(0,0) (1,2)};", 3, "Add only marks"),
        ("\\addplot {x^2;", 3, ""),
        ("\\input{secret}", 3, "is not supported"),
        ("\\write18{dir}", 3, "is not supported"),
        ("\\addplot[ybar] coordinates {(1,2)};", 3, "is not supported"),
        ("hello", 3, "is not supported"),
    ],
)
def test_the_rest_is_not_supported_and_says_where(body: str, line: int, said: str) -> None:
    read = code(body)
    assert read.problems and read.problems[0].line == line
    text = read.problems[0].text()
    assert text.startswith(f"Line {line} ") and said in text


def test_what_can_be_read_is_still_drawn_beside_a_problem() -> None:
    read = code("\\addplot {x};\n\\addplot3 {x*y};\n\\addplot {2*x};")
    assert len(read.problems) == 1 and len(read.graph.lines) == 2


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\\begin{axis}",
        "\\begin{tikzpicture}\\begin{axis}[",
        "{" * 500,
        "}" * 500,
        "\\" * 500,
        "%",
        "\\begin{axis}[xmin=a]\\end{axis}",
        "\\begin{axis}[xmin=3, xmax=1]\\end{axis}",
        "\\begin{axis}[xmin=1e999]\\end{axis}",
        "\\begin{axis}[declare function={a=;}]\\end{axis}",
        "\\begin{axis}[declare function={a=a;}]\\end{axis}",
        "x" * 100_000,
    ],
)
def test_broken_code_is_a_message_never_a_crash(source: str) -> None:
    read = from_tikz(source)
    assert read.graph.view.usable()
    draw(read.graph, read_graph(read.graph), read.graph.view, 300, 200)
    for problem in read.problems:
        assert problem.line >= 1 and problem.text()


def test_moving_the_plane_changes_only_the_limits_in_the_code() -> None:
    text = "% mine\n" + AXIS % "\\addplot {x}; % keep this"
    moved = with_view(text, View(), View(-4, 4, -3, 3))
    assert moved != text and "% mine" in moved and "% keep this" in moved
    assert from_tikz(moved).graph.view == View(-4, 4, -3, 3)


# "Dimension too large" (task 9.27): TeX has no length over 16384pt, and pgfplots works out
# where each place goes, also those outside the view. Checked in a real LaTeX by hand.

HELD = "  restrict x to domain*=-168:168, restrict y to domain*=-126:126,"


def test_what_runs_off_is_held_near_the_view() -> None:
    graph = Graph((GraphLine("y = 1/x"), GraphLine("y = e^x"), GraphLine("(300, 4000)")))
    text = to_tikz(graph)
    assert HELD in text.splitlines()
    read = from_tikz(text, graph)
    assert not read.problems and read.graph == graph


def test_the_largest_zoom_holds_places_where_tex_still_can() -> None:
    text = to_tikz(Graph((GraphLine("y = x^3"),), View(-9e5, 9e5, -9e5, 9e5)))
    assert "restrict y to domain*=-9000000:9000000," in text


@pytest.mark.parametrize("lines", SAMPLES)
def test_code_from_before_reads_as_the_same_graph(lines: tuple[str, ...]) -> None:
    graph = Graph(tuple(GraphLine(text, "green") for text in lines))
    text = to_tikz(graph)
    old = text.replace(HELD + "\n", "")
    assert old != text
    assert from_tikz(old).graph == from_tikz(text).graph
    assert not from_tikz(old).problems and from_tikz(old, graph).graph == graph


def test_moving_the_plane_moves_where_places_are_held() -> None:
    old, new = View(), View(-4, 4, -3, 3)
    graph = Graph((GraphLine("y = 1/x"),), old)
    assert with_view(to_tikz(graph), old, new) == to_tikz(Graph(graph.lines, new))
    typed = to_tikz(graph).replace("-126:126", "-50:50")  # the student's own: kept
    assert "restrict y to domain*=-50:50," in with_view(typed, old, new)
    without = to_tikz(graph).replace(HELD + "\n", "")
    assert "restrict" not in with_view(without, old, new)
