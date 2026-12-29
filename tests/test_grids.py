"""Finding tables by their lines (importer/grids.py), and the signs of the Symbol and Wingdings
fonts (importer/symbol_fonts.py)."""

from __future__ import annotations

from notes_helper.importer.grids import Cell, Rule, find_grids, is_table
from notes_helper.importer.symbol_fonts import pdf_symbol


def lines(ats: list[float], start: float, end: float) -> list[Rule]:
    return [Rule(at, start, end) for at in ats]


def test_crossing_lines_make_a_grid_of_cells() -> None:
    (grid,) = find_grids(lines([100, 120, 140], 50, 350), lines([50, 150, 350], 100, 140))
    assert (grid.xs, grid.ys) == ((50, 150, 350), (100, 120, 140))
    assert [(c.row, c.column) for c in grid.cells] == [(0, 0), (0, 1), (1, 0), (1, 1)]
    assert grid.cell_at(200, 130) == 3
    assert grid.cell_at(400, 130) is None


def test_a_missing_line_makes_a_merged_cell() -> None:
    down = [*lines([50, 350], 100, 140), Rule(150, 120, 140), Rule(250, 100, 140)]
    (grid,) = find_grids(lines([100, 120, 140], 50, 350), down)
    assert grid.cells[0] == Cell(row=0, column=0, rows=1, columns=2)
    assert len(grid.cells) == 5


def test_lines_drawn_cell_by_cell_are_joined() -> None:
    across = [Rule(y, x, x + 100) for y in (100, 120, 140) for x in (50, 150)]
    down = [Rule(x, y, y + 20) for x in (50, 150, 250) for y in (100, 120)]
    (grid,) = find_grids(across, down)
    assert len(grid.cells) == 4


def test_two_tables_are_two_grids_from_the_top_down() -> None:
    across = [*lines([300, 320, 340], 50, 250), *lines([100, 120, 140], 50, 250)]
    down = [*lines([50, 150, 250], 300, 340), *lines([50, 150, 250], 100, 140)]
    assert [grid.box[1] for grid in find_grids(across, down)] == [100, 300]


def test_axes_a_box_and_a_drawing_are_no_grid() -> None:
    axes = [Rule(200, 0, 400)], [Rule(200, 0, 400)]
    box = lines([100, 200], 50, 350), lines([50, 350], 100, 200)
    title_bar = lines([100, 120, 200], 50, 350), lines([50, 350], 100, 200)
    crossed = lines([100, 150, 200], 0, 400), lines([100, 200, 300], 50, 250)
    for across, down in (axes, box, title_bar, crossed):
        assert find_grids(across, down) == []


def test_a_grid_with_little_text_is_no_table() -> None:
    (grid,) = find_grids(lines([0, 20, 40, 60], 0, 300), lines([0, 100, 200, 300], 0, 60))
    assert is_table(grid, ["a", "b", "c", "1", "2", "3", "", "", ""])
    assert not is_table(grid, ["a", "", "", "", "b", "", "", "", ""])
    assert not is_table(grid, ["a", "b", "c", "", "", "", "", "", ""])  # one row
    (small,) = find_grids(lines([0, 20, 40], 0, 200), lines([0, 100, 200], 0, 40))
    assert is_table(small, ["a", "b", "1", "2"])
    assert not is_table(small, ["a", "b", "1", ""])


def test_symbol_font_codes_become_unicode_signs() -> None:
    assert pdf_symbol(0xF0E0, "Wingdings-Regular") == "\u2192"
    assert pdf_symbol(0xF0AE, "SymbolMT") == "\u2192"
    assert pdf_symbol(0xF061, "Symbol") == "\u03b1"
    # The same code is another sign in each font, and nothing is guessed for the rest.
    assert (pdf_symbol(0xF0DF, "Wingdings"), pdf_symbol(0xF0DF, "Symbol")) == ("\u2190", "\u21d3")
    assert pdf_symbol(0xF0E0, "Calibri") == "\uf0e0"
    assert pdf_symbol(0xF0A7, "Wingdings") == "\uf0a7"  # a bullet: the tree builder drops it
