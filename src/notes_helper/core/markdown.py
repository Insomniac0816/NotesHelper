"""Markdown export of a note's node tree (task 5.1). Must not import Qt.

Markdown is an export format only: it cannot hold colour, size or node ids, so the app
never reads it back (the tests parse it, to check it shows as intended).

How each node type is written:

- ``chapter`` and ``heading``: a heading one level deeper than the nearest chapter or
  heading above it, so a top-level chapter is ``#``, a heading under it ``##`` and so on.
  Past ``######`` (Markdown's deepest level) the title is written as a bold line.
- ``block``: its title as a **bold line** (a heading level would make every card title
  show in the outline of a Markdown viewer, and push deeper headings past ``######``).
  Its lines follow as bullets.
- ``line``: a bullet; its children are nested bullets.
- ``image``: the picture (``![caption](images/...)``) with its caption in italics below.
  A graph (task 8.10) is one too, drawn for the export; without a caption its alt text
  says what it draws.
- ``table`` (task 6.9): a pipe table, ``|`` in a cell escaped and a line break in one
  written as ``<br>`` (a table row is one line). Markdown needs a header
  row, so a table without one gets an empty header. Under a bullet it is written after
  the list, not inside it: few viewers show a table nested in a list.
- ``equation`` (task 7.24): its LaTeX source between ``$$`` lines, as GitHub, Obsidian
  and Typora read display maths; a blank line in the source is left out (it would end
  the maths). Under a bullet, the bullet holds it. Its highlight is not written.
- A callout (task 8.13): a quote that starts with ``[!TIP]`` (or the other presets' names)
  and holds the node and everything under it. GitHub and Obsidian draw it as a box; GitHub
  does not know ``[!DEFINITION]`` and shows a plain quote. A callout right under a block or
  at the top level is written on its own, not in the list: GitHub draws no box inside one.
  Deeper down it stays under its bullet, so the nesting is kept.
- Anything under a bullet is a nested bullet, whatever its type: a block title or heading
  there is a bold bullet, a picture a bullet holding the picture.
- A node with no text (a blank line, an untitled block) is skipped; its children are
  written as if they were in its place.

A line break inside a node (Shift+Enter) stays inside that heading, bullet or bold line:
``<br>`` in a heading (Markdown headings are one line), a hard line break elsewhere.

All text is escaped so that it shows as typed: ``1. Intro`` stays text instead of
becoming a numbered list, ``#include <stdio.h>`` keeps its ``<stdio.h>``, ``2 * 3`` is not
emphasis.

A link (task 9.9) is written as plain text, the title it shows: Markdown has no row ids.

Inline formatting (task 6.4, ``core.marks``) is written as ``**bold**``, ``*italic*``,
`` `code` `` and ``$formula$``. Emphasis nests properly however the spans overlap (closed
and opened again where needed); spaces at the edge of a span go outside it, where
Markdown needs them. Code and formulas are written as typed, not escaped (a ``$`` in a
formula excepted). A formula with a backtick in it is written as plain text: two in one
paragraph would turn all between them into code, and LaTeX has no escape for it. Bold
inside a bold block title adds nothing and is left out.

A highlight (task 6.16), of any colour, is written as ``==text==`` (Obsidian, Typora and
others show it; plain CommonMark shows the marks as typed). Its colour is lost, like a
text colour. So a highlight cannot start in typed text, ``==`` there is escaped where it
touches text (``a==b``), not where spaces stand around it (``a == b``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Final

from notes_helper.core.callout import callout_of
from notes_helper.core.drawing import description, read_drawing
from notes_helper.core.equation import markdown_lines
from notes_helper.core.marks import (
    HIGHLIGHTS,
    Format,
    FormatSet,
    Marks,
    formats_per_char,
    without_links,
)
from notes_helper.core.model import Node, NodeType, TreeNode
from notes_helper.core.table import Table

MAX_HEADING_LEVEL: Final = 6
INDENT: Final = "  "  # a nested bullet starts under the text of its parent bullet ("- ")
MISSING_PICTURE: Final = "Picture missing"

# Characters that mean something anywhere in a line: emphasis, code, links, raw HTML,
# strikethrough and maths ($ in viewers such as GitHub, Obsidian and Typora).
_INLINE: Final = re.compile(r"([\\`*_\[\]<~$])")
# "==" touching text opens or closes a highlight; "a == b", spaced out, does not.
_DOUBLE_EQUALS: Final = re.compile(r"(?<!=)={2,}(?!=)")
_ENTITY: Final = re.compile(r"&(?=#?\w+;)")  # "&amp;" would show as "&"
# At the start of a line: headings, quotes, bullets, setext underlines ("===", "---").
_LINE_START: Final = re.compile(r"^([#>+=-])")
_ORDERED: Final = re.compile(r"^(\d{1,9})([.)])")  # "1." or "1)" would start a list
_BREAKS: Final = re.compile("\r\n|[\r\n\v\f\u2028\u2029]")


Line = list[tuple[str, FormatSet]]
"""One line of a node's text as runs of characters with the same formats."""

# Every highlight colour is written the same: the first stands for them all.
_HIGHLIGHT: Final = HIGHLIGHTS[0]
_EMPHASIS: Final = ((Format.BOLD, "**"), (Format.ITALIC, "*"), (_HIGHLIGHT, "=="))


def _one_highlight(formats: FormatSet) -> FormatSet:
    """``formats`` with any highlight colour as ``_HIGHLIGHT``."""
    if formats.isdisjoint(HIGHLIGHTS):
        return formats
    return (formats - set(HIGHLIGHTS)) | {_HIGHLIGHT}


def text_lines(content: str) -> list[str]:
    """A node's text as the lines the student typed (split at Shift+Enter), each without
    surrounding spaces, empty lines left out."""
    lines = (" ".join(part.split()) for part in _BREAKS.split(content))
    return [line for line in lines if line]


def formatted_lines(content: str, marks: Marks = ()) -> list[Line]:
    """``text_lines`` with the formats of each run. A space left between two words keeps
    only the formats on both sides of it, so no span starts or ends with a space."""
    formats = formats_per_char(len(content), without_links(marks))
    lines: list[Line] = []
    start = 0
    for stop, after in [(m.start(), m.end()) for m in _BREAKS.finditer(content)] + [
        (len(content), len(content))
    ]:
        words: list[list[tuple[str, FormatSet]]] = [[]]
        for i in range(start, stop):
            if content[i].isspace():
                if words[-1]:
                    words.append([])
            else:
                words[-1].append((content[i], formats[i]))
        words = [word for word in words if word]
        chars: list[tuple[str, FormatSet]] = []
        for word in words:
            if chars:
                chars.append((" ", chars[-1][1] & word[0][1]))
            chars.extend(word)
        line: Line = []
        for char, fs in chars:
            if line and line[-1][1] == fs:
                line[-1] = (line[-1][0] + char, fs)
            else:
                line.append((char, fs))
        if line:
            lines.append(line)
        start = after
    return lines


def _code(text: str) -> str:
    """``text`` as a code span: a fence longer than any run of backticks in it."""
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def render(line: Line, *, line_start: bool = True, bold: bool = False) -> str:
    """One formatted line as Markdown. ``line_start``: it starts a Markdown line (more
    characters are special there). ``bold``: it is already inside ``**`` (a block
    title), so bold adds nothing."""
    marks = dict(_EMPHASIS)
    line = [(text, _one_highlight(formats)) for text, formats in line]
    out: list[str] = []
    open_: list[Format] = []  # emphasis open, innermost last
    for index, (text, formats) in enumerate(line):
        want = [f for f in marks if f in formats and not (bold and f is Format.BOLD)]
        while any(f not in want for f in open_):  # close up to the one that ends
            out.append(marks[open_.pop()])
        opening = [f for f in want if f not in open_]
        if text.startswith(" ") and opening:
            out.append(" ")  # an opening mark must touch the text it opens
            text = text[1:]
        # The one that goes on longer opens first (outside), so it need not reopen.
        for f in sorted(opening, key=lambda f: -_reach(line, index, f)):
            open_.append(f)
            out.append(marks[f])
        if Format.CODE in formats:
            out.append(_code(text))
        elif Format.MATH in formats and "`" not in text:
            out.append("$" + text.replace("$", "\\$") + "$")
        else:
            out.append(escape(text, line_start=line_start and not out))
    out.extend(marks[f] for f in reversed(open_))
    return "".join(out)


def _reach(line: Line, index: int, fmt: Format) -> int:
    """How many runs from ``index`` on have ``fmt``, one after another."""
    count = 0
    while index + count < len(line) and fmt in line[index + count][1]:
        count += 1
    return count


def _escape_equals(match: re.Match[str]) -> str:
    """A run of "=" escaped if it touches text or the edge of ``text`` (a run of text may
    meet another there), so it cannot open or close a highlight."""
    whole, start, end = match.string, match.start(), match.end()
    spaced = start > 0 and whole[start - 1].isspace() and end < len(whole) and whole[end].isspace()
    return match.group() if spaced else "\\=" * (end - start)


def escape(text: str, *, line_start: bool = True) -> str:
    """``text`` (one line) with every Markdown character escaped, so it shows as typed.
    ``line_start``: the text starts a line, where more characters are special."""
    text = _ENTITY.sub(r"\\&", _INLINE.sub(r"\\\1", text))
    text = _DOUBLE_EQUALS.sub(_escape_equals, text)
    if line_start:
        text = _ORDERED.sub(r"\1\\\2", _LINE_START.sub(r"\\\1", text))
    return text


def _heading_text(lines: Sequence[Line]) -> str:
    text = "<br>".join(render(line, line_start=False) for line in lines)
    if text.endswith("#"):  # "Item #" would lose its "#" as a closing sequence
        text = text[:-1] + "\\#"
    return text


def _wrapped(lines: Sequence[str], mark: str) -> list[str]:
    """Plain lines joined by hard line breaks, the whole run wrapped in ``mark`` (``*``
    italics, for a caption). The first line follows ``mark``, so only later ones start a
    line."""
    out = [escape(line, line_start=i > 0) for i, line in enumerate(lines)]
    out[0] = mark + out[0]
    out[-1] += mark
    return [line + "\\" for line in out[:-1]] + out[-1:]


def _bold(lines: Sequence[Line]) -> list[str]:
    """Formatted lines joined by hard line breaks, all of it bold: a block title."""
    out = [render(line, line_start=i > 0, bold=True) for i, line in enumerate(lines)]
    out[0] = "**" + out[0]
    out[-1] += "**"
    return [line + "\\" for line in out[:-1]] + out[-1:]


def _plain(lines: Sequence[Line]) -> list[str]:
    out = [render(line) for line in lines]
    return [line + "\\" for line in out[:-1]] + out[-1:]


def pipe_table(table: Table) -> list[str]:
    """The table as a Markdown pipe table, one string per line."""
    if table.header:
        head, body = table.rows[0], table.rows[1:]
    else:
        head, body = ("",) * table.column_count, table.rows

    def cell(text: str) -> str:
        lines = (escape(part, line_start=False) for part in text.split("\n"))
        return "<br>".join(lines).replace("|", "\\|")

    def line(cells: Sequence[str]) -> str:
        return "| " + " | ".join(cell(c) for c in cells) + " |"

    return [line(head), "|" + "|".join(" --- " for _ in head) + "|", *(line(r) for r in body)]


def picture_key(node: Node) -> str | None:
    """What ``to_markdown``'s ``images`` holds a picture's link under: its stored path, or
    for a graph or chart, which has no file of its own, its node."""
    return f"graph:{node.id}" if node.graph is not None else node.image_path


def _link_target(target: str) -> str:
    return f"<{target}>" if re.search(r"[\s()<>]", target) else target


class _Writer:
    def __init__(self, images: Mapping[str, str], *, in_callout: bool = False) -> None:
        self._images = images
        self._in_callout = in_callout  # a callout inside it is not one of its own
        self._out: list[str] = []
        self._in_list = False  # the last thing written was a bullet

    def text(self) -> str:
        return "\n".join(self._out).rstrip("\n") + "\n" if self._out else ""

    # Output

    def _paragraph(self, lines: Sequence[str]) -> None:
        """A paragraph or heading, after a blank line."""
        if self._out and self._out[-1]:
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

    def _table(self, item: TreeNode, depth: int) -> None:
        """A table among bullets at nesting ``depth``, indented as part of the bullet it is
        under: at the left edge it would end the list, and a bullet after it that is indented
        would show as code."""
        rows = pipe_table(Table.from_json(item.node.content))
        if depth and self._in_list:
            self._out += ["", *(INDENT * depth + row for row in rows), ""]
        else:
            self._paragraph(rows)

    def _picture(self, item: TreeNode) -> list[str]:
        node = item.node
        caption = text_lines(node.content)
        key = picture_key(node)
        target = None if key is None else self._images.get(key)
        if target is None:
            if not caption:
                return [f"*{MISSING_PICTURE}*"]
            return _wrapped([f"{MISSING_PICTURE}: {caption[0]}", *caption[1:]], "*")
        said = " ".join(caption)
        if not said and node.graph is not None:
            said = description(read_drawing(node.graph))
        alt = escape(said, line_start=False)
        link = f"![{alt}]({_link_target(target)})"
        if not caption:
            return [link]
        return [link + "\\", *_wrapped(caption, "*")]

    def _callout(self, item: TreeNode, depth: int | None) -> bool:
        """Write ``item`` as a callout if it is one. ``depth``: its bullet's nesting, or
        None outside any list."""
        preset = None if self._in_callout else callout_of(item.node)
        if preset is None:
            return False
        inside = _Writer(self._images, in_callout=True)
        lines = formatted_lines(item.node.content, item.node.marks)
        if lines:
            block = item.node.type is NodeType.BLOCK
            inside._paragraph(_bold(lines) if block else _plain(lines))
        inside.bullets(item.children, 0)
        body = inside.text().splitlines()
        if not body:
            return True  # nothing in it to show, as for any empty node
        quote = [f"> {line}".rstrip() for line in (f"[!{preset.name}]", *body)]
        if depth and self._in_list:  # under a bullet
            self._out.extend(INDENT * depth + line for line in quote)
        else:
            self._paragraph(quote)
        return True

    # Sections: outside any bullet

    def section(self, items: Sequence[TreeNode], level: int) -> None:
        """``items`` under a heading at ``level`` (0: the top of the note)."""
        for item in items:
            if self._callout(item, None):
                continue
            node = item.node
            lines = formatted_lines(node.content, node.marks)
            if node.type is NodeType.TABLE:
                self._paragraph(pipe_table(Table.from_json(node.content)))
            elif node.type is NodeType.EQUATION:
                if node.content.strip():
                    self._paragraph(markdown_lines(node.content))
            elif node.type is NodeType.IMAGE:
                self._paragraph(self._picture(item))
                self.bullets(item.children, 0)
            elif not lines:
                self.section(item.children, level)
            elif node.type in (NodeType.CHAPTER, NodeType.HEADING):
                if level + 1 <= MAX_HEADING_LEVEL:
                    self._paragraph(["#" * (level + 1) + " " + _heading_text(lines)])
                else:
                    self._paragraph(_bold(lines))
                self.section(item.children, level + 1)
            elif node.type is NodeType.BLOCK:
                self._paragraph(_bold(lines))
                self.bullets(item.children, 0)
            else:
                self._bullet(0, _plain(lines))
                self.bullets(item.children, 1)

    # Bullets

    def bullets(self, items: Sequence[TreeNode], depth: int) -> None:
        for item in items:
            if self._callout(item, depth):
                continue
            node = item.node
            lines = formatted_lines(node.content, node.marks)
            if node.type is NodeType.TABLE:
                self._table(item, depth)
                continue
            if node.type is NodeType.EQUATION:
                if node.content.strip():
                    self._bullet(depth, markdown_lines(node.content))
                continue
            if node.type is NodeType.IMAGE:
                self._bullet(depth, self._picture(item))
            elif not lines:
                self.bullets(item.children, depth)
                continue
            elif node.type is NodeType.LINE:
                self._bullet(depth, _plain(lines))
            else:
                self._bullet(depth, _bold(lines))
            self.bullets(item.children, depth + 1)


def to_markdown(forest: Sequence[TreeNode], images: Mapping[str, str] | None = None) -> str:
    """A note's nodes (``Repository.load_tree()``) as Markdown. ``images`` gives the link
    target of each picture, by the node's ``image_path``; a picture not in it is written
    as "Picture missing" with its caption. Colour and size are dropped."""
    writer = _Writer(images or {})
    writer.section(forest, 0)
    return writer.text()
