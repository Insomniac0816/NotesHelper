"""Markdown export of a note's node tree (task 5.1). Must not import Qt.

Markdown is an export format only: it cannot hold colour, size or node ids, so nothing is
ever read back from it.

How each node type is written:

- ``chapter`` and ``heading``: a heading one level deeper than the nearest chapter or
  heading above it, so a top-level chapter is ``#``, a heading under it ``##`` and so on.
  Past ``######`` (Markdown's deepest level) the title is written as a bold line.
- ``block``: its title as a **bold line** (a heading level would make every card title
  show in the outline of a Markdown viewer, and push deeper headings past ``######``).
  Its lines follow as bullets.
- ``line``: a bullet; its children are nested bullets.
- ``image``: the picture (``![caption](images/...)``) with its caption in italics below.
- Anything under a bullet is a nested bullet, whatever its type: a block title or heading
  there is a bold bullet, a picture a bullet holding the picture.
- A node with no text (a blank line, an untitled block) is skipped; its children are
  written as if they were in its place.

A line break inside a node (Shift+Enter) stays inside that heading, bullet or bold line:
``<br>`` in a heading (Markdown headings are one line), a hard line break elsewhere.

All text is escaped so that it shows as typed: ``1. Intro`` stays text instead of
becoming a numbered list, ``#include <stdio.h>`` keeps its ``<stdio.h>``, ``2 * 3`` is not
emphasis.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Final

from notes_helper.core.model import NodeType, TreeNode

MAX_HEADING_LEVEL: Final = 6
INDENT: Final = "  "  # a nested bullet starts under the text of its parent bullet ("- ")
MISSING_PICTURE: Final = "Picture missing"

# Characters that mean something anywhere in a line: emphasis, code, links, raw HTML,
# strikethrough and maths ($ in viewers such as GitHub, Obsidian and Typora).
_INLINE: Final = re.compile(r"([\\`*_\[\]<~$])")
_ENTITY: Final = re.compile(r"&(?=#?\w+;)")  # "&amp;" would show as "&"
# At the start of a line: headings, quotes, bullets, setext underlines ("===", "---").
_LINE_START: Final = re.compile(r"^([#>+=-])")
_ORDERED: Final = re.compile(r"^(\d{1,9})([.)])")  # "1." or "1)" would start a list
_BREAKS: Final = re.compile("\r\n|[\r\n\v\f\u2028\u2029]")


def text_lines(content: str) -> list[str]:
    """A node's text as the lines the student typed (split at Shift+Enter), each without
    surrounding spaces, empty lines left out."""
    lines = (" ".join(part.split()) for part in _BREAKS.split(content))
    return [line for line in lines if line]


def escape(text: str, *, line_start: bool = True) -> str:
    """``text`` (one line) with every Markdown character escaped, so it shows as typed.
    ``line_start``: the text starts a line, where more characters are special."""
    text = _ENTITY.sub(r"\\&", _INLINE.sub(r"\\\1", text))
    if line_start:
        text = _ORDERED.sub(r"\1\\\2", _LINE_START.sub(r"\\\1", text))
    return text


def _heading_text(lines: Sequence[str]) -> str:
    text = "<br>".join(escape(line, line_start=False) for line in lines)
    if text.endswith("#"):  # "Item #" would lose its "#" as a closing sequence
        text = text[:-1] + "\\#"
    return text


def _wrapped(lines: Sequence[str], mark: str) -> list[str]:
    """Lines joined by hard line breaks, the whole run wrapped in ``mark`` (``**`` bold,
    ``*`` italics). The first line follows ``mark``, so only later ones start a line."""
    out = [escape(line, line_start=i > 0) for i, line in enumerate(lines)]
    out[0] = mark + out[0]
    out[-1] += mark
    return [line + "\\" for line in out[:-1]] + out[-1:]


def _plain(lines: Sequence[str]) -> list[str]:
    out = [escape(line) for line in lines]
    return [line + "\\" for line in out[:-1]] + out[-1:]


def _link_target(target: str) -> str:
    return f"<{target}>" if re.search(r"[\s()<>]", target) else target


class _Writer:
    def __init__(self, images: Mapping[str, str]) -> None:
        self._images = images
        self._out: list[str] = []
        self._in_list = False  # the last thing written was a bullet

    def text(self) -> str:
        return "\n".join(self._out).rstrip("\n") + "\n" if self._out else ""

    # Output

    def _paragraph(self, lines: Sequence[str]) -> None:
        """A paragraph or heading, after a blank line."""
        if self._out:
            self._out.append("")
        self._out.extend(lines)
        self._in_list = False

    def _bullet(self, depth: int, lines: Sequence[str]) -> None:
        """A bullet at nesting ``depth`` (0 = top), its later lines indented under it."""
        if self._out and not self._in_list:
            self._out.append("")
        self._out.append(INDENT * depth + "- " + lines[0])
        self._out.extend(INDENT * (depth + 1) + line for line in lines[1:])
        self._in_list = True

    def _picture(self, item: TreeNode) -> list[str]:
        node = item.node
        caption = text_lines(node.content)
        target = None if node.image_path is None else self._images.get(node.image_path)
        if target is None:
            if not caption:
                return [f"*{MISSING_PICTURE}*"]
            return _wrapped([f"{MISSING_PICTURE}: {caption[0]}", *caption[1:]], "*")
        alt = escape(" ".join(caption), line_start=False)
        link = f"![{alt}]({_link_target(target)})"
        if not caption:
            return [link]
        return [link + "\\", *_wrapped(caption, "*")]

    # Sections: outside any bullet

    def section(self, items: Sequence[TreeNode], level: int) -> None:
        """``items`` under a heading at ``level`` (0: the top of the note)."""
        for item in items:
            node = item.node
            lines = text_lines(node.content)
            if node.type is NodeType.IMAGE:
                self._paragraph(self._picture(item))
                self.bullets(item.children, 0)
            elif not lines:
                self.section(item.children, level)
            elif node.type in (NodeType.CHAPTER, NodeType.HEADING):
                if level + 1 <= MAX_HEADING_LEVEL:
                    self._paragraph(["#" * (level + 1) + " " + _heading_text(lines)])
                else:
                    self._paragraph(_wrapped(lines, "**"))
                self.section(item.children, level + 1)
            elif node.type is NodeType.BLOCK:
                self._paragraph(_wrapped(lines, "**"))
                self.bullets(item.children, 0)
            else:
                self._bullet(0, _plain(lines))
                self.bullets(item.children, 1)

    # Bullets

    def bullets(self, items: Sequence[TreeNode], depth: int) -> None:
        for item in items:
            node = item.node
            lines = text_lines(node.content)
            if node.type is NodeType.IMAGE:
                self._bullet(depth, self._picture(item))
            elif not lines:
                self.bullets(item.children, depth)
                continue
            elif node.type is NodeType.LINE:
                self._bullet(depth, _plain(lines))
            else:
                self._bullet(depth, _wrapped(lines, "**"))
            self.bullets(item.children, depth + 1)


def to_markdown(forest: Sequence[TreeNode], images: Mapping[str, str] | None = None) -> str:
    """A note's nodes (``Repository.load_tree()``) as Markdown. ``images`` gives the link
    target of each picture, by the node's ``image_path``; a picture not in it is written
    as "Picture missing" with its caption. Colour and size are dropped."""
    writer = _Writer(images or {})
    writer.section(forest, 0)
    return writer.text()
