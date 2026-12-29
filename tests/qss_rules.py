"""Which widgets a rule of the style sheet reaches, for tests that measure corners (task 9.16).

Only what our sheet uses: a class, ``#name``, ``[property="value"]``, a descendant and
``>``. States (``:hover``) are read as if they were on; parts (``::item``) are not widgets."""

from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtWidgets import QWidget

_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_NOTE = re.compile(r"/\*.*?\*/", re.DOTALL)
_PART = re.compile(r"^(\w*)((?:#\w+|\[\w+=\"[^\"]*\"\])*)((?::[\w!-]+)*)$")
_RADIUS = re.compile(r"border(?:-(?:top|bottom)-(?:left|right))?-radius:\s*([\d.]+)")


@dataclass(frozen=True)
class Rule:
    selector: str
    body: str

    @property
    def radius(self) -> float:
        """The largest corner it sets, 0 for none."""
        return max((float(r) for r in _RADIUS.findall(self.body)), default=0.0)


def rules(sheet: str) -> list[Rule]:
    """One for each selector, in the sheet's order."""
    return [
        Rule(" ".join(selector.split()), body)
        for selectors, body in _RULE.findall(_NOTE.sub("", sheet))
        for selector in selectors.split(",")
    ]


def _is(widget: QWidget, part: str) -> bool:
    found = _PART.match(part)
    assert found is not None, part
    kind, tests, _states = found.groups()
    if kind and not widget.inherits(kind):
        return False
    for name in re.findall(r"#(\w+)", tests):
        if widget.objectName() != name:
            return False
    for key, value in re.findall(r"\[(\w+)=\"([^\"]*)\"\]", tests):
        held = widget.property(key)
        if (str(held).lower() if isinstance(held, bool) else str(held)) != value:
            return False
    return True


def reaches(selector: str, widget: QWidget) -> bool:
    if "::" in selector:
        return False
    *before, last = selector.split()
    if not _is(widget, last):
        return False
    here = widget.parentWidget()
    while before:
        part = before.pop()
        if part == ">":
            part = before.pop()
            if here is None or not _is(here, part):
                return False
        else:
            while here is not None and not _is(here, part):
                here = here.parentWidget()
            if here is None:
                return False
        here = here.parentWidget()
    return True


def _weight(selector: str) -> tuple[int, int, int]:
    names = selector.count("#")
    states = len(re.findall(r"\[|:", selector))
    return names, states, len(re.findall(r"(?:^|[ >])\w", selector))


def corner(widget: QWidget, sheet: list[Rule]) -> tuple[float, str]:
    """The corner ``widget`` gets, and the rule it comes from: the most exact one, or the
    last of those as exact. States are left out: what a widget has at rest."""
    best: tuple[tuple[int, int, int], Rule] | None = None
    for rule in sheet:
        if "radius" not in rule.body or ":" in rule.selector:
            continue
        if reaches(rule.selector, widget):
            weight = _weight(rule.selector)
            if best is None or weight >= best[0]:
                best = weight, rule
    return (best[1].radius, best[1].selector) if best else (0.0, "")
