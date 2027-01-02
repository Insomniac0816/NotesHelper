"""Version 1.4.1 wrap-up (task 10.6): its one new setting, and the guide and changelog for
1.4.1. What the guide says to type is read by the graph sketcher here, so it cannot be wrong."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from notes_helper.core.bin import BIN_DAY_CHOICES
from notes_helper.core.graph import Graph, GraphLine, read_graph
from notes_helper.core.graph_angles import in_unit
from notes_helper.core.graph_chance import PRESETS, all_bars
from notes_helper.core.guide import GuideNode, guide_notes
from notes_helper.core.settings_defs import ALL_SETTINGS, LOCAL_PREFIXES
from notes_helper.ui.diagram.settings import MAKE_FREE
from notes_helper.ui.graph.lines import DISTRIBUTION_TEXT
from notes_helper.ui.graph.menus import (
    COMPLEX_TEXT,
    CORNERS_TEXT,
    FIT_EXPONENTIAL,
    FIT_QUADRATIC,
    UNITS,
)
from notes_helper.ui.settings import store
from notes_helper.ui.settings.changelog import CHANGELOG, release_text

TOKENS = Path(__file__).parents[1] / "docs" / "design" / "tokens.json"


def _guide(title: str = "") -> str:
    def texts(nodes: tuple[GuideNode, ...]) -> list[str]:
        return [t for node in nodes for t in (node.content, *texts(node.children))]

    notes = [n for n in guide_notes(str, str) if not title or n.title == title]
    assert notes, title
    return "\n".join(text for note in notes for text in (note.title, *texts(note.nodes)))


# The setting


def test_how_long_the_bin_keeps_things_is_stored_reset_and_in_the_backup() -> None:
    assert store.BIN_KEEP in ALL_SETTINGS  # so Reset to defaults knows it
    assert not store.BIN_KEEP.key.startswith(LOCAL_PREFIXES)  # a restore brings it back
    assert f'"{store.BIN_KEEP.key}"' in json.dumps(json.loads(TOKENS.read_text("utf-8")))


# The guide


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Write a blank note", ("goes to the bin",)),  # 10.2
        ("Organise your notebooks", ("+ New notebook", "Restore", "Settings > Storage")),
        ("Concept maps", ("goes to the bin",)),
        ("Graph sketcher", ("y < 2x + 1", "under the lines", CORNERS_TEXT)),  # 10.3
        ("Graph sketcher", (DISTRIBUTION_TEXT, FIT_QUADRATIC, FIT_EXPONENTIAL)),  # 10.4
        ("Charts and diagrams", ("Construct", "midpoint", MAKE_FREE, "turn on Measure")),  # 10.5
        ("Graph sketcher", ("Axes and grid", UNITS[1], "multiples of π")),  # 10.8
        ("Graph sketcher", (COMPLEX_TEXT, "Re and Im", "modulus and argument")),  # 10.9
    ],
)
def test_the_guide_describes_every_v141_feature(title: str, words: tuple[str, ...]) -> None:
    text = _guide(title)
    for word in words:
        assert word in text, word


def test_the_guide_says_nothing_that_is_no_longer_true() -> None:
    text = _guide()
    for old in ("never measures", "Angles are in radians, so", "Add normal curve"):
        assert old not in text, old


def test_the_guide_has_the_days_the_bin_keeps_things() -> None:
    text = _guide("Organise your notebooks")
    assert f"After {store.BIN_KEEP.default} days" in text
    for days in BIN_DAY_CHOICES:
        assert (f"{days} days" if days else "Never") in text


def test_the_guide_names_every_distribution() -> None:
    text = _guide("Graph sketcher").lower()
    for preset in PRESETS:
        assert f" {preset.title.lower()}" in text, preset.title


@pytest.mark.parametrize(
    ("typed", "plane"),
    [
        ("y < 2x + 1", False),
        ("z = 3 + 4i", True),
        ("|z - 2| = 3", True),
        ("arg(z - 1) = pi/4", True),
        ("|z| < 2", True),
        ("z^3 = 8", True),
    ],
)
def test_what_the_guide_says_to_type_can_be_read(typed: str, plane: bool) -> None:
    assert typed in _guide("Graph sketcher")
    read = read_graph(Graph((GraphLine(typed),)).in_complex(plane))
    assert not read.lines[0].error, read.lines[0].error


def test_what_the_guide_says_about_angles_and_bars_is_right() -> None:
    text = _guide("Graph sketcher")
    assert "sin(pi/6) becomes sin(30)" in text
    changed = in_unit(Graph((GraphLine("y = sin(pi/6)"),)), True)
    assert changed.degrees and changed.lines[0].text == "y = sin(30)"

    assert "x < 4 leaves out the bar at 4" in text
    for part, last in (("x < 4", 3), ("x <= 4", 4)):
        graph = Graph((GraphLine(f"y = binomial(10, 0.5) {{{part}}}"),))
        read = read_graph(graph)
        bars = all_bars(graph.lines[0], read.lines[0], read.values)
        assert [bar.at for bar in bars if bar.chosen] == list(range(last + 1)), part


# The changelog


def test_the_changelog_is_for_1_4_1_and_names_every_feature() -> None:
    assert [release.version for release in CHANGELOG] == ["1.4.1"]
    release = CHANGELOG[0]
    features = " ".join(release.features)
    for words in (
        "bin", "30 days", "inequalities", "binomial", "chi-squared", "quadratic", "exponential",
        "degrees", "multiples of π", "complex plane", "Construct", "tangents", "measured",
    ):  # fmt: skip
        assert words in features, words
    assert "Split" not in release_text(release)  # task 10.1 is not for students


def test_the_changelog_lists_only_the_faults_that_1_4_0_had() -> None:
    fixes = CHANGELOG[0].fixes
    assert len(fixes) == 2
    assert "freezes" in fixes[0] and "arrow keys" in fixes[1]
    assert "\nFixes\n" in release_text(CHANGELOG[0])
