"""Reading order by XY-cut (importer/layout.py)."""

from notes_helper.importer.items import Box
from notes_helper.importer.layout import reading_order


def _line(x0: float, top: float, x1: float, height: float = 12) -> Box:
    return (x0, top, x1, top + height)


def test_empty_and_single() -> None:
    assert reading_order([], 6) == []
    assert reading_order([_line(0, 0, 10)], 6) == [0]


def test_single_column_reads_top_to_bottom() -> None:
    boxes = [_line(50, 40, 300), _line(50, 10, 300), _line(70, 25, 280)]
    assert reading_order(boxes, 6) == [1, 2, 0]


def test_two_columns_with_aligned_lines_read_down_each_column() -> None:
    left = [_line(50, 100 + 20 * i, 280) for i in range(3)]
    right = [_line(320, 100 + 20 * i, 550) for i in range(3)]
    # Interleave them, as a content stream might.
    boxes = [left[0], right[0], left[1], right[1], left[2], right[2]]
    assert reading_order(boxes, 6) == [0, 2, 4, 1, 3, 5]


def test_title_above_two_columns() -> None:
    boxes = [
        _line(320, 100, 550),  # right column
        _line(50, 100, 280),  # left column
        _line(50, 40, 550, height=24),  # title across both
        _line(50, 120, 280),
        _line(320, 120, 550),
    ]
    assert reading_order(boxes, 6, section_gap=30) == [2, 1, 3, 0, 4]


def test_row_below_columns_is_cut_off_before_columns() -> None:
    boxes = [
        _line(50, 100, 280),
        _line(320, 100, 550),
        _line(50, 200, 100),  # a row of labels across the page, after a section gap
        _line(350, 200, 400),
        _line(50, 120, 280),
    ]
    assert reading_order(boxes, 6, section_gap=18) == [0, 4, 1, 2, 3]


def test_without_section_gap_the_channel_wins() -> None:
    boxes = [_line(50, 100, 280), _line(320, 100, 550), _line(50, 200, 100), _line(350, 200, 400)]
    assert reading_order(boxes, 6) == [0, 2, 1, 3]


def test_narrow_gap_is_not_a_column() -> None:
    boxes = [_line(50, 100, 280), _line(284, 100, 550), _line(50, 120, 280), _line(284, 120, 550)]
    assert reading_order(boxes, 6) == [0, 1, 2, 3]


def test_overlapping_boxes_fall_back_to_top_then_left() -> None:
    boxes = [(100.0, 10.0, 200.0, 50.0), (50.0, 20.0, 150.0, 60.0), (10.0, 10.0, 120.0, 30.0)]
    assert reading_order(boxes, 6) == [2, 0, 1]


def test_background_goes_before_the_first_box_on_it() -> None:
    boxes = [_line(50, 10, 300), _line(60, 110, 200), _line(60, 130, 200)]
    backgrounds = [(40.0, 100.0, 250.0, 200.0)]
    # Without the background as a blocker, the lines stay one column.
    assert reading_order(boxes, 6, backgrounds=backgrounds) == [0, 3, 1, 2]


def test_empty_background_goes_where_its_top_is() -> None:
    boxes = [_line(50, 10, 300), _line(50, 300, 300)]
    backgrounds = [(40.0, 100.0, 250.0, 200.0)]
    assert reading_order(boxes, 6, backgrounds=backgrounds) == [0, 2, 1]
