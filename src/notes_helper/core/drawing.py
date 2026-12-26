"""What an image node with a ``graph`` draws: a graph (task 8.10) or a chart (task 9.21). Must
not import Qt.

Both are kept in the same place, as JSON. A chart has a ``chart`` key (its kind), which a graph
never has, so no row had to change for charts to come in. Anything that reads a node's
``graph`` without knowing which of the two it is goes through here.
"""

from __future__ import annotations

import json

from notes_helper.core import chart, graph_shade
from notes_helper.core.chart import KIND_KEY, Chart
from notes_helper.core.graph import Graph

Drawing = Graph | Chart


def is_chart(source: str | None) -> bool:
    """Whether a node's ``graph`` is a chart. A damaged source is a graph, an empty one."""
    if source is None or f'"{KIND_KEY}"' not in source:
        return False
    try:
        data = json.loads(source)
    except ValueError:
        return False
    return isinstance(data, dict) and KIND_KEY in data


def read_drawing(source: str) -> Drawing:
    return Chart.from_json(source) if is_chart(source) else Graph.from_json(source)


def description(drawing: Drawing) -> str:
    """The graph or chart in words, for a screen reader."""
    if isinstance(drawing, Chart):
        return chart.description(drawing)
    return graph_shade.description(drawing)
