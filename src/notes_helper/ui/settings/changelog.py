"""What's new, shown under Settings > About (task 6.15): one entry per version, newest
first, worded for students. Each version's wrap-up task adds its entry, with the fixes made
outside a task (listed in that task's file) under "Fixes".

Only the current version is listed: each one's notes move to its GitHub release when the
next version's entry replaces it (1.4's are on the v1.4.0 release).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class Release:
    version: str
    features: tuple[str, ...]
    fixes: tuple[str, ...] = ()


CHANGELOG: Final[tuple[Release, ...]] = (
    Release(
        "1.4.1",
        (
            "A bin on the Notebooks screen. Notebooks, notes and concept maps you delete stay "
            "there for 30 days, and Restore brings them back with everything in them. Settings > "
            "Storage changes how long.",
            "Graph sketcher: inequalities such as y < 2x + 1 are filled in, and the part that "
            "several of them share stands out. Its corners can be marked.",
            "Graph sketcher: binomial, Poisson, t and chi-squared distributions beside the normal "
            "one, and the probability of a part of them.",
            "Graph sketcher: quadratic and exponential curves of best fit.",
            "Graph sketcher: degrees as well as radians, and multiples of π along an axis.",
            "Graph sketcher: the complex plane, with numbers as arrows, loci, regions and roots.",
            "Geometry diagrams: Construct makes midpoints, bisectors, perpendiculars, parallels, "
            "tangents and the points where lines meet. They stay right when you move a point.",
            "Geometry diagrams: lengths and angles can be measured, if you ask for it.",
            "Geometry diagrams: a right-click or Backspace takes back the last click of a shape "
            "you are drawing.",
        ),
        (
            "The app no longer freezes for a moment just after it starts. With a big notemate "
            "pack that took up to a second.",
            "The arrow keys work in the menu of a graph's line. Before, only Tab did.",
        ),
    ),
)


def release_text(release: Release) -> str:
    """A release as plain text: a line per feature, then the fixes."""
    lines = [f"• {feature}" for feature in release.features]
    if release.fixes:
        lines += ["", "Fixes", *(f"• {fix}" for fix in release.fixes)]
    return "\n".join(lines)
