"""Check that exported Markdown renders as intended, with a real CommonMark parser.

``rendered_outline(text)`` parses Markdown with markdown-it (CommonMark, plus the GitHub
table and strikethrough rules) into a flat list of ``Block``s: what a viewer would show.
``expected_outline(forest)`` lists the blocks the export rules (``core.markdown``) promise
for a node tree. A test compares the two, so escaping mistakes (text turned into a list,
emphasis, a link or HTML) and lost line breaks show up as a difference.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.token import Token

from notes_helper.core.equation import MARKDOWN_FENCE, markdown_lines
from notes_helper.core.markdown import MAX_HEADING_LEVEL, MISSING_PICTURE, text_lines
from notes_helper.core.marks import Format, runs
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.table import Table


@dataclass(frozen=True)
class Block:
    kind: str  # "h1".."h6", "bold", "item", "item-bold", "image", "item-image", "missing",
    # "table", "equation", "item-equation" (task 7.24: its LaTeX source, read back raw), ...
    text: str  # lines joined by "\n"; for a picture, its caption
    depth: int = 0  # bullets only: 0 for a top-level bullet
    src: str = ""  # pictures only


def parser() -> MarkdownIt:
    return MarkdownIt("commonmark").enable(["table", "strikethrough"])


@dataclass
class _Inline:
    text: str
    bold: bool
    italic: bool
    src: str
    alt: str
    unexpected: list[str]


def _inline(token: Token) -> _Inline:
    children = [c for c in token.children or [] if not (c.type == "text" and not c.content)]
    parts: list[str] = []
    src = alt = ""
    unexpected: list[str] = []
    bold = (
        bool(children)
        and children[0].type == "strong_open"
        and children[-1].type == ("strong_close")
    )
    italic = False
    for child in children:
        if child.type == "text":
            parts.append(child.content)
        elif child.type == "hardbreak" or (child.type == "html_inline" and child.content == "<br>"):
            parts.append("\n")
        elif child.type == "image":
            src = unquote(str(child.attrs.get("src", "")))
            alt = "".join(c.content for c in child.children or [])
        elif child.type in ("strong_open", "strong_close"):
            pass
        elif child.type in ("em_open", "em_close"):
            italic = True
        else:
            unexpected.append(f"{child.type} {child.content!r}")
    text = "".join(parts)
    if src:  # the caption follows the picture after a line break
        text = text.removeprefix("\n")
    return _Inline(text, bold, italic, src, alt, unexpected)


def rendered_outline(markdown: str) -> list[Block]:
    """What a viewer shows for ``markdown``, block by block. Raises AssertionError for
    anything the export never writes on purpose (links, code, HTML other than <br>, quotes...)."""
    blocks: list[Block] = []
    depth = -1  # bullet list nesting; -1 outside lists
    tokens = parser().parse(markdown)
    i = 0
    while i < len(tokens):
        token = tokens[i]
        kind = token.type
        if kind == "bullet_list_open":
            depth += 1
        elif kind == "bullet_list_close":
            depth -= 1
        elif kind == "heading_open":
            inline = _inline(tokens[i + 1])
            assert not inline.unexpected, inline.unexpected
            blocks.append(Block(token.tag, inline.text))
            i += 2
        elif kind == "paragraph_open" and (source := _equation(tokens[i + 1])) is not None:
            prefix = "item-" if depth >= 0 else ""
            blocks.append(Block(prefix + "equation", source, max(depth, 0)))
            i += 2
        elif kind == "paragraph_open":
            inline = _inline(tokens[i + 1])
            assert not inline.unexpected, f"{inline.unexpected} in {tokens[i + 1].content!r}"
            prefix = "item-" if depth >= 0 else ""
            if inline.src:
                assert inline.alt == inline.text.replace("\n", " "), (inline.alt, inline.text)
                blocks.append(Block(prefix + "image", inline.text, max(depth, 0), inline.src))
            elif inline.italic and inline.text.startswith(MISSING_PICTURE):
                caption = inline.text.removeprefix(MISSING_PICTURE).removeprefix(": ")
                blocks.append(Block(prefix + "missing", caption, max(depth, 0)))
            elif depth >= 0:
                kind_ = "item-bold" if inline.bold else "item"
                blocks.append(Block(kind_, inline.text, depth))
            else:
                assert inline.bold, f"a paragraph that is not a bold title: {inline.text!r}"
                blocks.append(Block("bold", inline.text))
            i += 2
        elif kind == "table_open":
            end = next(k for k in range(i, len(tokens)) if tokens[k].type == "table_close")
            rows: list[list[str]] = []
            for part in tokens[i:end]:
                if part.type == "tr_open":
                    rows.append([])
                elif part.type == "inline":
                    rows[-1].append(_inline(part).text)
            blocks.append(Block("table", _cells(rows)))
            i = end
        elif kind in ("list_item_open", "list_item_close", "paragraph_close", "heading_close"):
            pass
        else:
            raise AssertionError(f"unexpected Markdown block {kind}: {token.content!r}")
        i += 1
    return blocks


def _cells(rows: Sequence[Sequence[str]]) -> str:
    """A table's cells in one text, to compare two. An empty header row is what the export
    writes for a table with no header."""
    shown = [[" ".join(cell.split()) for cell in row] for row in rows]
    return "\n".join(" | ".join(row) for row in shown if any(row))


def _equation(token: Token) -> str | None:
    """Task 7.24: the LaTeX source of a ``$$`` paragraph, as maths-aware viewers (GitHub,
    Obsidian, Typora) read it: raw, line by line; None for any other paragraph."""
    lines = token.content.split("\n")
    if len(lines) < 3 or lines[0] != MARKDOWN_FENCE or lines[-1] != MARKDOWN_FENCE:
        return None
    return "\n".join(lines[1:-1])


def _equation_source(item: TreeNode) -> str:
    """An equation's source as the export writes it (``markdown_lines``): no blank line,
    no trailing spaces."""
    return "\n".join(markdown_lines(item.node.content)[1:-1])


def _text(item: TreeNode) -> str:
    """The node's text as shown: a formula between dollar signs (CommonMark leaves them
    as they are; task 7.23 imports formulas from the PDF), unless it holds a backtick."""
    node = item.node
    shown = "".join(
        f"${part}$"
        if Format.MATH in formats and Format.CODE not in formats and "`" not in part
        else part
        for part, formats in runs(node.content, node.marks)
    )
    return "\n".join(text_lines(shown))


def _picture(item: TreeNode, images: dict[str, str], prefix: str, depth: int) -> Block:
    path = item.node.image_path
    target = images.get(path) if path is not None else None
    if target is None:
        return Block(prefix + "missing", _text(item), depth)
    return Block(prefix + "image", _text(item), depth, target)


def expected_outline(
    forest: Sequence[TreeNode], images: dict[str, str] | None = None
) -> list[Block]:
    """The blocks the export rules promise for ``forest``: see ``core.markdown``."""
    images = images or {}
    blocks: list[Block] = []

    def section(items: Sequence[TreeNode], level: int) -> None:
        for item in items:
            node, text = item.node, _text(item)
            if node.type is NodeType.TABLE:
                blocks.append(Block("table", _cells(Table.from_json(node.content).rows)))
            elif node.type is NodeType.EQUATION:
                if node.content.strip():
                    blocks.append(Block("equation", _equation_source(item)))
            elif node.type is NodeType.IMAGE:
                blocks.append(_picture(item, images, "", 0))
                bullets(item.children, 0)
            elif not text:
                section(item.children, level)
            elif node.type in (NodeType.CHAPTER, NodeType.HEADING):
                deeper = level + 1
                blocks.append(Block(f"h{deeper}" if deeper <= MAX_HEADING_LEVEL else "bold", text))
                section(item.children, deeper)
            elif node.type is NodeType.BLOCK:
                blocks.append(Block("bold", text))
                bullets(item.children, 0)
            else:
                blocks.append(Block("item", text, 0))
                bullets(item.children, 1)

    def bullets(items: Sequence[TreeNode], depth: int) -> None:
        for item in items:
            node, text = item.node, _text(item)
            if node.type is NodeType.TABLE:
                blocks.append(Block("table", _cells(Table.from_json(node.content).rows)))
                continue
            if node.type is NodeType.EQUATION:
                if node.content.strip():
                    blocks.append(Block("item-equation", _equation_source(item), depth))
                continue
            if node.type is NodeType.IMAGE:
                blocks.append(_picture(item, images, "item-", depth))
            elif not text:
                bullets(item.children, depth)
                continue
            else:
                kind = "item" if node.type is NodeType.LINE else "item-bold"
                blocks.append(Block(kind, text, depth))
            bullets(item.children, depth + 1)

    section(forest, 0)
    return blocks
