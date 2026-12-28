"""What an image node with a ``graph`` draws: a graph (task 8.10), a chart (task 9.21) or a
geometry diagram (task 9.25). Must not import Qt.

All are kept in the same place, as JSON. A chart has a ``chart`` key (its kind) and a diagram a
``geometry`` key, which a graph never has, so no row had to change for them to come in. Anything
that reads a node's ``graph`` without knowing which of them it is goes through here.
"""

from __future__ import annotations

import json
from enum import StrEnum

from notes_helper.core import chart, geometry, graph_shade
from notes_helper.core.chart import KIND_KEY, Chart
from notes_helper.core.geometry import Diagram
from notes_helper.core.graph import Graph

Drawing = Graph | Chart | Diagram


class DrawingKind(StrEnum):
    """The value is what it is called in undo and in an exported file's name."""

    GRAPH = "graph"
    CHART = "chart"
    DIAGRAM = "diagram"


def kind_of(source: str | None) -> DrawingKind:
    """What a node's ``graph`` is. A damaged source is a graph, an empty one."""
    keys = {KIND_KEY: DrawingKind.CHART, geometry.KEY: DrawingKind.DIAGRAM}
    if source is None or not any(f'"{key}"' in source for key in keys):
        return DrawingKind.GRAPH
    try:
        data = json.loads(source)
    except ValueError:
        return DrawingKind.GRAPH
    found = [kind for key, kind in keys.items() if isinstance(data, dict) and key in data]
    return found[0] if found else DrawingKind.GRAPH


def is_chart(source: str | None) -> bool:
    return kind_of(source) is DrawingKind.CHART


def read_drawing(source: str) -> Drawing:
    kind = kind_of(source)
    if kind is DrawingKind.CHART:
        return Chart.from_json(source)
    return Diagram.from_json(source) if kind is DrawingKind.DIAGRAM else Graph.from_json(source)


def description(drawing: Drawing) -> str:
    """The graph, chart or diagram in words, for a screen reader."""
    if isinstance(drawing, Chart):
        return chart.description(drawing)
    if isinstance(drawing, Diagram):
        return geometry.description(drawing)
    return graph_shade.description(drawing)
