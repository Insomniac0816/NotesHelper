"""The charts of PowerPoint and Word files as charts of the app (task 9.22). Must not import Qt.

Office keeps the names and numbers a chart shows in the chart's own part, beside the workbook
they came from, so the workbook is never opened. ``read_office_chart`` makes a ``core.chart``
of them, or nothing if the app would draw something that says other than the original: another
kind, bars on top of each other, two kinds or two scales in one, a scale that is not even, or
more columns and rows than a chart of the app holds. Such a chart is never cut short: the reader
flags it, and it is restored as a line with its name.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Context, Decimal, InvalidOperation
from itertools import pairwise
from typing import Final
from xml.etree.ElementTree import Element

from notes_helper.core.chart import MAX_COLUMNS, MAX_ROWS, Chart, ChartKind, read_chart
from notes_helper.core.table import Table
from notes_helper.importer.office.package import child, value

# The kinds the app draws, each with the only grouping it can have (None: it has no such thing).
_KINDS: Final = {
    "c:barChart": (ChartKind.BAR, "clustered"),
    "c:lineChart": (ChartKind.LINE, "standard"),
    "c:pieChart": (ChartKind.PIE, None),
}
_NO_VALUE: Final = "#N/A"  # Office leaves such a point out
_DIGITS: Final = Context(prec=15)  # what Excel keeps: 0.1 + 0.2 is 0.3
_SMALLEST: Final = Decimal("1e-9")  # nearer to 0 than this, the app's scale would say 0
# Months and years differ in length by less than this; a line over other dates is not even.
_EVEN_STEPS: Final = 1.2

# A number format without what only decorates it: [Red], [$-409], "text", \x, _x and *x.
_DECORATION: Final = re.compile(r'\[[^\]]*\]|"[^"]*"|\\.|_.|\*.')
_DATE_PART: Final = re.compile(
    r'\[[^\]]*\]|"([^"]*)"|\\(.)|_.|\*.|(AM/PM|A/P)|(y+|m+|d+|h+|s+)|(.)', re.IGNORECASE
)


@dataclass(frozen=True)
class OfficeChart:
    name: str  # its title, or "" if it shows none
    chart: Chart | None  # None: the app cannot draw it
    unit: str = ""  # what the scale of the numbers is called

    @property
    def caption(self) -> str:
        if not self.unit or self.unit.casefold() in self.name.casefold():
            return self.name
        return f"{self.name} ({self.unit})" if self.name else self.unit


def read_office_chart(root: Element | None) -> OfficeChart:
    """The chart of a ``c:chartSpace``, None for a part that is not there."""
    plot = child(root, "c:chart", "c:plotArea")
    scales = [e for e in plot if e.tag == "c:valAx"] if plot is not None else []
    unit = _title_text(child(scales[0], "c:title")) if len(scales) == 1 else ""
    return OfficeChart(_name(root, plot), _chart(root, plot, scales), unit)


def _name(root: Element | None, plot: Element | None) -> str:
    title = child(root, "c:chart", "c:title")
    if title is None:
        return ""
    if child(title, "c:tx") is None and plot is not None:  # an automatic title: the only column's
        columns = [e for e in plot.iter() if e.tag == "c:ser"]
        return _column_name(columns[0]) if len(columns) == 1 else ""
    return _title_text(title)


def _title_text(title: Element | None) -> str:
    """The words of a title: typed, or taken from a cell."""
    if title is None:
        return ""
    lines = ["".join(e.text or "" for e in p.iter() if e.tag == "a:t") for p in title.iter("a:p")]
    cells = [e.text or "" for e in title.iter("c:v")]
    return " ".join(" ".join(lines + cells).split())


def _column_name(series: Element) -> str:
    name = child(series, "c:tx")
    cells = name.iter("c:v") if name is not None else ()
    return " ".join(" ".join(e.text or "" for e in cells).split())


def _chart(root: Element | None, plot: Element | None, scales: list[Element]) -> Chart | None:
    drawn = [e for e in plot if e.tag.endswith("Chart")] if plot is not None else []
    if plot is None or len(drawn) != 1 or drawn[0].tag not in _KINDS or len(scales) > 1:
        return None
    kind, grouping = _KINDS[drawn[0].tag]
    if grouping and value(drawn[0], "c:grouping", name="val") not in (grouping, None):
        return None
    scale = scales[0] if scales else None
    if (
        child(scale, "c:scaling", "c:logBase") is not None
        or value(scale, "c:scaling", "c:orientation", name="val") == "maxMin"
    ):
        return None
    columns = [e for e in drawn[0] if e.tag == "c:ser"]
    if kind is ChartKind.PIE:
        columns = columns[:1]  # Office shows no other
    if not 0 < len(columns) <= MAX_COLUMNS:
        return None

    found = [_Points.of(child(series, "c:val")) for series in columns]
    numbers = [points for points in found if points is not None]
    if len(numbers) < len(found):
        return None
    names = _Points.of(child(columns[0], "c:cat"))
    last = max(max(points.texts, default=-1) for points in numbers)
    if not 0 <= last < MAX_ROWS:
        return None
    cells: list[list[str]] = [[] for _ in range(last + 1)]
    # One scale for all: a column as percentages beside a plain one would be 100 times too high.
    percent = all(_is_percent(_shown_format(scale) or points.format) for points in numbers)
    for points in numbers:
        for row, line in enumerate(cells):
            text = _number_text(points.texts.get(row, ""), percent)
            if text is None:
                return None
            line.append(text)

    axis = next((e for e in plot if e.tag in ("c:catAx", "c:dateAx")), None)
    dated = axis is not None and axis.tag == "c:dateAx"
    rows = list(range(last + 1))
    if dated and names is not None:
        days = {row: _float(names.texts.get(row, "")) for row in rows}
        if None in days.values():
            return None
        rows.sort(key=lambda row: days[row] or 0.0)  # as such an axis has them
        if kind is ChartKind.LINE and not _is_even([days[row] or 0.0 for row in rows]):
            return None
    start = _first_day(root)
    first = _title_text(child(axis, "c:title"))
    top = (first, *(_column_name(series) for series in columns))
    table = [(_row_name(names, row, axis, start), *cells[row]) for row in rows]
    chart = Chart(kind, Table((top, *table)))
    read = read_chart(chart)
    return None if read.problem or read.empty else chart


def _is_even(days: list[float]) -> bool:
    """The dates are as far from each other as the app draws them."""
    steps = [after - before for before, after in pairwise(days)]
    return not steps or (min(steps) > 0 and max(steps) / min(steps) <= _EVEN_STEPS)


# What a chart keeps of its cells


@dataclass(frozen=True)
class _Points:
    """The cells of a column, by their place: one that is not there was empty."""

    texts: dict[int, str]
    format: str = ""  # how numbers are shown; "" for text

    @classmethod
    def of(cls, holder: Element | None) -> _Points | None:
        """What a ``c:val`` or ``c:cat`` holds; None if the file does not keep it."""
        for found in holder.iter() if holder is not None else ():
            if found.tag in ("c:numCache", "c:numLit"):
                code = child(found, "c:formatCode")
                return cls(dict(_cells(found)), (code.text or "") if code is not None else "")
            if found.tag in ("c:strCache", "c:strLit"):
                return cls(dict(_cells(found)))
            if found.tag == "c:multiLvlStrCache":
                return cls(_levels([dict(_cells(e)) for e in found if e.tag == "c:lvl"]))
        return None


def _cells(holder: Element) -> Iterator[tuple[int, str]]:
    for point in holder:
        place = point.get("idx", "") if point.tag == "c:pt" else ""
        text = child(point, "c:v")
        if place.isdecimal() and text is not None and (text.text or "").strip():
            yield int(place), " ".join((text.text or "").split())


def _levels(levels: list[dict[int, str]]) -> dict[int, str]:
    """Names in groups ("2025" over "Q1" and "Q2") as one each. The inner level comes first, and
    the name of a group is only at its first row."""
    names = dict(levels[0]) if levels else {}
    for level in levels[1:]:
        for row in names:
            group = max((start for start in level if start <= row), default=None)
            if group is not None:
                names[row] = f"{level[group]} {names[row]}"
    return names


def _float(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _number_text(text: str, percent: bool) -> str | None:
    """A number as the student would type it: never "1.2E-2", and 0.35 as 35% if the original
    shows it so. "" for an empty cell, None for what the app cannot show."""
    if text in ("", _NO_VALUE):
        return ""
    try:
        number = _DIGITS.create_decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or 0 < abs(number) < _SMALLEST or number.adjusted() > 15:
        return None
    plain = f"{number.scaleb(2) if percent else number:f}"
    if "." in plain:
        plain = plain.rstrip("0").rstrip(".")
    plain = "0" if plain == "-0" else plain
    return f"{plain}%" if percent else plain


def _is_percent(code: str) -> bool:
    return "%" in _DECORATION.sub("", code)


def _shown_format(axis: Element | None) -> str:
    """The number format of an axis, if it does not follow the cells'."""
    if value(axis, "c:numFmt", name="sourceLinked") not in ("0", "false"):
        return ""
    return value(axis, "c:numFmt", name="formatCode") or ""


def _row_name(names: _Points | None, row: int, axis: Element | None, start: datetime) -> str:
    if names is None:
        return str(row + 1)  # as Office counts rows without names
    text = names.texts.get(row, "")
    number = _float(text) if names.format else None
    if number is None:
        return text
    code = _shown_format(axis) or names.format
    if _is_date(code):
        return _date_text(number, code, start) or text
    return _number_text(text, _is_percent(code)) or text


# Dates


def _first_day(root: Element | None) -> datetime:
    """The day Excel counts from. Old Macs began in 1904, and the file says so."""
    mac = child(root, "c:date1904")
    old = mac is not None and mac.get("val", "1") in ("1", "true")
    return datetime(1904, 1, 1) if old else datetime(1899, 12, 30)


def _is_date(code: str) -> bool:
    plain = _DECORATION.sub("", code.split(";")[0])
    return "general" not in plain.lower() and re.search(r"[ymdhs]", plain, re.I) is not None


def _date_text(number: float, code: str, start: datetime) -> str:
    """A date the way its cell shows it: "1 Mar 2026" for ``d mmm yyyy``."""
    try:
        moment = start + timedelta(seconds=round(number * 86400))
    except OverflowError:
        return ""
    code = code.split(";")[0]
    parts = list(_DATE_PART.finditer(code))
    half_days = any(m[3] for m in parts)
    out: list[str] = []
    clock = ""  # the last part of the date or the time: after hours, m is minutes
    for i, part in enumerate(parts):
        if part[3]:
            out.append(f"{moment:%p}")
        elif part[4]:
            letters = part[4].lower()
            following = next((m[4].lower() for m in parts[i + 1 :] if m[4]), "")
            if letters[0] == "m" and (clock == "h" or following.startswith("s")):
                letters = "n" * len(letters)
            clock = letters[0]
            out.append(_date_part(moment, letters, half_days))
        else:
            out.append(part[1] or part[2] or part[5] or "")
    return " ".join("".join(out).split())


def _date_part(moment: datetime, letters: str, half_days: bool) -> str:
    kind, size = letters[0], len(letters)
    if kind == "y":
        return f"{moment.year:04}" if size > 2 else f"{moment.year % 100:02}"
    if kind in "md" and size > 2:
        name = f"{moment:%B}" if kind == "m" else f"{moment:%A}"
        return name if size == 4 else name[0] if size == 5 else name[:3]
    hour = (moment.hour % 12 or 12) if half_days else moment.hour
    numbers = {"m": moment.month, "d": moment.day, "h": hour, "n": moment.minute}
    number = numbers.get(kind, moment.second)
    return f"{number:02}" if size > 1 else str(number)
