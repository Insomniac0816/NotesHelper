"""Charts (task 9.21): their numbers, scales and slices, what is said when one cannot be drawn,
and how a table becomes one. No Qt."""

from __future__ import annotations

import json

import pytest

from notes_helper.core.chart import (
    COLOURS,
    MAX_COLUMNS,
    MAX_ROWS,
    Chart,
    ChartKind,
    description,
    from_table,
    number,
    number_text,
    read_chart,
    scale,
    share_text,
)
from notes_helper.core.chart_edit import ChartSession, changed_cell
from notes_helper.core.drawing import is_chart, read_drawing
from notes_helper.core.graph import Graph, GraphLine
from notes_helper.core.table import Table


def chart(*rows: tuple[object, ...], kind: str = "bar", slices: int = 1) -> Chart:
    table = Table(tuple(tuple(str(cell) for cell in row) for row in rows))
    return Chart(ChartKind(kind), table, slices)


SCORES = chart(("Class", "Before", "After"), ("9A", 58, 71), ("9B", 64, 69))


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1200", 1200),
        ("1,200", 1200),
        ("1,234,567.5", 1234567.5),
        (" 35% ", 35),
        ("-3.5", -3.5),
        ("−2", -2),  # noqa: RUF001 (as the app writes it)
        ("+4", 4),
        (".5", 0.5),
        ("0", 0),
    ],
)
def test_what_is_a_number(text: str, value: float) -> None:
    assert number(text) == value


@pytest.mark.parametrize("text", ["", "none", "12 mm", "1e5", "nan", "inf", "1,5", "£4", "1/2"])
def test_what_is_not(text: str) -> None:
    assert number(text) is None


def test_numbers_as_they_are_written() -> None:
    assert [number_text(v) for v in (0, 1200, -3.5, 0.1 + 0.2, 1e12)] == [
        "0",
        "1,200",
        "−3.5",  # noqa: RUF001
        "0.3",
        "1,000,000,000,000",
    ]


@pytest.mark.parametrize(
    ("low", "high", "places"),
    [
        (58, 78, (0, 20, 40, 60, 80)),
        (-6, 17, (-10, 0, 10, 20)),
        (-3, -1, (-3, -2, -1, 0)),
        (0, 0.3, (0, 0.1, 0.2, 0.3)),
        (0, 0, (0, 1)),
    ],
)
def test_a_scale_has_round_steps_and_always_0(
    low: float, high: float, places: tuple[float, ...]
) -> None:
    assert scale(low, high) == places


def test_an_empty_cell_is_a_gap_and_never_0() -> None:
    read = read_chart(chart(("Day", "A", "B"), (0, 1, 2), (3, "", 4), ("", "", "")))
    assert read.names == ("0", "3")  # an empty row is not there at all
    assert [s.values for s in read.series] == [(1, None), (2, 4)]
    assert not read.problem and not read.wrong


def test_a_column_keeps_its_colour_when_another_is_emptied() -> None:
    read = read_chart(chart(("", "A", "B"), ("x", "", 4)))
    assert [(s.name, s.colour) for s in read.series] == [("B", COLOURS[1])]


# What cannot be drawn


def test_a_cell_that_is_not_a_number() -> None:
    read = read_chart(chart(("Month", "Rain"), ("Jan", 52), ("Feb", "none")))
    assert read.problem == (
        "“none” in Feb is not a number. Type a number, or leave the cell empty."
    )
    assert read.wrong == {(2, 1)} and read.series[0].values == (52, None)
    several = read_chart(chart(("", "A", "B"), (4, "x", 1), ("", "y", "z")))
    assert several.problem.startswith("“x” in “4”, A is not a number, nor are 2 other cells.")
    assert "row 1, column 1" in read_chart(chart(("", "", "B"), ("", "x", 1))).problem
    assert "too large" in read_chart(chart(("", "A"), ("a", "9" * 20))).problem


def test_a_pie_with_a_value_below_0_or_only_0() -> None:
    rows = (("Item", "Change"), ("Sales", 40), ("Costs", -25))
    pie = read_chart(chart(*rows, kind="pie"))
    assert pie.problem == (
        "A pie cannot show a value below 0: Costs is −25."  # noqa: RUF001
        " Use Bar or Line, or change the number."
    )
    assert pie.wrong == {(2, 1)} and pie.slices() == ()
    assert not read_chart(chart(*rows)).problem  # as bars it can be drawn
    zero = read_chart(chart(("", "A"), ("a", 0), ("b", 0), kind="pie"))
    assert "Every number is 0" in zero.problem


def test_a_pie_goes_by_its_own_column_only() -> None:
    pie = chart(("", "A", "B"), ("x", "none", 1), ("y", -2, 3), kind="pie", slices=2)
    read = read_chart(pie)
    assert not read.problem and [(s.name, s.share) for s in read.slices()] == [
        ("x", 0.25),
        ("y", 0.75),
    ]


def test_an_empty_chart() -> None:
    assert read_chart(Chart()).empty and Chart().is_blank()
    assert description(Chart()) == "Empty bar chart"


# A pie with many rows


def _pie(*values: int) -> Chart:
    return chart(("", "n"), *((f"r{i}", v) for i, v in enumerate(values)), kind="pie")


def test_the_five_largest_have_a_colour_and_the_rest_are_other() -> None:
    slices = read_chart(_pie(1, 50, 2, 20, 9, 8, 3, 7)).slices()
    assert [s.name for s in slices] == ["r1", "r3", "r4", "r5", "r7", "Other (3)"]
    assert [s.colour for s in slices] == [*COLOURS, None]
    assert slices[-1].value == 6 and sum(s.share for s in slices) == pytest.approx(1)


def test_a_sixth_slice_keeps_its_name() -> None:
    last = read_chart(_pie(9, 8, 7, 6, 5, 4)).slices()[-1]
    assert (last.name, last.colour) == ("r5", None)


def test_a_share_that_is_there_is_never_0() -> None:
    assert [share_text(s) for s in (0.001, 0.334, 1)] == ["<1%", "33%", "100%"]


# Changing it


def test_rows_and_columns_come_and_go_within_the_limits() -> None:
    made = SCORES
    for _ in range(10):
        made = made.insert_column(made.column_count)
    assert made.column_count == MAX_COLUMNS + 1 and not made.can_add_column()
    for _ in range(MAX_ROWS + 5):
        made = made.insert_row(1)
    assert made.row_count == MAX_ROWS + 1 and not made.can_add_row()
    small = SCORES.remove_row(1).remove_column(1)
    assert small.table.rows == (("Class", "After"), ("9B", "69"))
    assert small.remove_row(1) == small and small.remove_column(1) == small
    assert SCORES.remove_row(0) == SCORES and SCORES.remove_column(0) == SCORES  # the names


def test_a_pie_stays_on_its_column() -> None:
    pie = Chart(ChartKind.PIE, SCORES.table, 2)
    assert pie.insert_column(1).slices == 3 and pie.insert_column(3).slices == 2
    assert pie.remove_column(1).slices == 1 and pie.remove_column(2).slices == 1


def test_typing_in_one_cell_is_one_undo_step() -> None:
    clock = [0.0]
    session = ChartSession(SCORES, lambda: clock[0])
    for text in ("7", "70"):
        session.change(session.chart.with_cell(1, 1, text), "cell 1 1")
        clock[0] += 0.2
    session.change(session.chart.with_cell(2, 1, "5"), "cell 2 1")
    clock[0] += 9
    session.change(session.chart.with_cell(2, 1, "55"), "cell 2 1")  # after a pause
    assert not session.change(session.chart)
    assert session.undo() and session.chart.table.cell(2, 1) == "5"
    assert session.undo() and session.chart.table.cell(1, 1) == "70"
    before = session.chart
    assert session.undo() and session.chart == SCORES and not session.undo()
    assert changed_cell(before, session.chart) == (1, 1)
    assert session.redo() and session.chart == before
    assert changed_cell(before, before.insert_row(1)) is None


# From a table


def test_a_table_is_copied_with_its_header() -> None:
    made, left_out = from_table(Table((("Class", "Before\nweek"), ("9A", "58")), header=True))
    assert made.table.rows == (("Class", "Before week"), ("9A", "58")) and not left_out
    plain, _ = from_table(Table((("9A", "58"),), header=False))
    assert plain.table.rows == (("", ""), ("9A", "58"))


def test_a_table_of_one_column_gets_row_numbers() -> None:
    made, _ = from_table(Table((("n",), ("4",), ("7",))))
    assert made.table.rows == (("", "n"), ("1", "4"), ("2", "7"))


def test_what_does_not_fit_is_said() -> None:
    names = ("T", *"ABCDEFG")
    made, left_out = from_table(Table((names, ("1", *"1234567"))))
    assert made.table.rows[0] == ("T", *"ABCDE")
    assert left_out == "A chart holds 5 columns of numbers. F and G of the table were left out."
    texts, left_out = from_table(Table((("T", "Note", "A"), ("1", "good", "2"))))
    assert texts.table.rows == (("T", "A"), ("1", "2"))
    assert left_out == "Note of the table has no numbers, so it was left out."
    rows = (("T", "A"), *((str(i), "1") for i in range(MAX_ROWS + 2)))
    long, left_out = from_table(Table(rows))
    assert long.row_count == MAX_ROWS + 1 and "The last 2 rows" in left_out
    words, left_out = from_table(Table((("T", "A"), ("1", "good"))))  # nothing to draw at all
    assert not left_out and "“good”" in read_chart(words).problem


# Storing it, beside graphs


def test_it_comes_back_as_it_was() -> None:
    kept = Chart(ChartKind.PIE, SCORES.table, 2)
    assert Chart.from_json(kept.to_json()) == kept == read_drawing(kept.to_json())


@pytest.mark.parametrize(
    "source",
    [
        '{"chart": "cake", "rows": 4}',
        '{"chart": null}',
        '{"chart": "pie", "rows": [], "slices": 9}',
        '{"chart": "bar", "rows": [[1, 2, 3], "x", [4]], "slices": true}',
        '{"chart": ["bar"], "rows": [["a"]]}',
    ],
)
def test_a_damaged_one_still_opens(source: str) -> None:
    found = read_drawing(source)
    assert isinstance(found, Chart) and found.row_count >= 2 and found.column_count >= 2
    read_chart(found)
    json.loads(found.to_json())


def test_a_graph_is_never_a_chart() -> None:
    graph = Graph((GraphLine("chart"), GraphLine('"chart"')))
    assert not is_chart(graph.to_json()) and read_drawing(graph.to_json()) == graph
    assert not is_chart(None) and not is_chart('"chart"') and not is_chart('{"chart"')
    assert is_chart(Chart().to_json())


# In words


def test_what_a_screen_reader_hears() -> None:
    rate = chart(("pH", "Rate"), (4, 8), (5, 21))
    assert description(rate) == "Bar chart of Rate, by pH: 4, 8; 5, 21"
    assert description(SCORES) == (
        "Bar chart of Before and After, by Class: 9A, 58 and 71; 9B, 64 and 69"
    )
    gap = chart(("", ""), ("a", 1), ("b", ""), kind="line")
    assert description(gap) == "Line chart: a, 1; b, no value"
    long = chart(("", "n"), *((i, i) for i in range(20)))
    assert description(long).endswith("; and 8 more")
