"""Markdown export (task 5.1): how each node type is written, escaping, line breaks inside
a node, pictures, and writing the file with its images folder."""

from __future__ import annotations

from itertools import count
from pathlib import Path

import pytest

from markdown_check import Block, expected_outline, rendered_outline
from notes_helper.core.markdown import escape, text_lines, to_markdown
from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.table import Table
from notes_helper.db import NotFoundError, Repository, connect
from notes_helper.db.export import (
    IMAGES_FOLDER,
    export_note,
    file_stem,
    markdown_path,
    write_markdown,
)

_ids = count(1)


def n(
    type_: str,
    content: str = "",
    *children: TreeNode,
    image: str | None = None,
    style: Style | None = None,
) -> TreeNode:
    node = Node(
        id=next(_ids),
        note_id=1,
        parent_id=None,
        position=0,
        type=NodeType(type_),
        content=content,
        style=style or Style(),
        source_page=None,
        image_path=image,
    )
    return TreeNode(node, list(children))


def check_renders(forest: list[TreeNode], images: dict[str, str] | None = None) -> str:
    """Export ``forest`` and check a CommonMark parser reads back the intended blocks."""
    text = to_markdown(forest, images)
    assert rendered_outline(text) == expected_outline(forest, images), text
    return text


# --- Node types --------------------------------------------------------------------------


def test_a_note_reads_as_expected() -> None:
    forest = [
        n(
            "chapter",
            "Chapter 4 Memory",
            n("line", "CS1234: Computer Organization"),
            n(
                "heading",
                "1. Key Characteristics",
                n("block", "Location", n("line", "Internal"), n("line", "External")),
                n(
                    "block",
                    "Capacity",
                    n("line", "Bytes or words", n("line", "8, 16 or 32 bits")),
                ),
            ),
            n("image", "The memory hierarchy", image="notes/1/images/a.png"),
        )
    ]
    text = check_renders(forest, {"notes/1/images/a.png": "images/x-a.png"})
    assert text == (
        "# Chapter 4 Memory\n"
        "\n"
        "- CS1234: Computer Organization\n"
        "\n"
        "## 1. Key Characteristics\n"
        "\n"
        "**Location**\n"
        "\n"
        "- Internal\n"
        "- External\n"
        "\n"
        "**Capacity**\n"
        "\n"
        "- Bytes or words\n"
        "  - 8, 16 or 32 bits\n"
        "\n"
        "![The memory hierarchy](images/x-a.png)\\\n"
        "*The memory hierarchy*\n"
    )


def test_heading_levels_follow_depth() -> None:
    forest = [
        n("chapter", "A", n("heading", "B", n("heading", "C", n("heading", "D")))),
        n("heading", "Top-level heading"),
    ]
    text = check_renders(forest)
    assert text.splitlines()[::2] == ["# A", "## B", "### C", "#### D", "# Top-level heading"]


def test_headings_past_level_six_become_bold() -> None:
    deepest = n("heading", "H7", n("heading", "H8", n("line", "text")))
    tree = deepest
    for level in range(6, 0, -1):
        tree = n("heading", f"H{level}", tree)
    text = check_renders([tree])
    assert "###### H6" in text
    assert "**H7**" in text
    assert "**H8**\n\n- text" in text


def test_lines_nest_as_bullets_under_their_parent() -> None:
    forest = [n("block", "B", n("line", "one", n("line", "two", n("line", "three"))))]
    assert check_renders(forest) == "**B**\n\n- one\n  - two\n    - three\n"


def test_anything_under_a_bullet_is_a_nested_bullet() -> None:
    forest = [
        n(
            "line",
            "point",
            n("block", "a block", n("line", "its line")),
            n("heading", "a heading"),
            n("image", "pic", image="p.png"),
        )
    ]
    text = check_renders(forest, {"p.png": "images/p.png"})
    assert text == (
        "- point\n"
        "  - **a block**\n"
        "    - its line\n"
        "  - **a heading**\n"
        "  - ![pic](images/p.png)\\\n"
        "    *pic*\n"
    )


def test_nodes_without_text_are_skipped_and_their_children_kept() -> None:
    forest = [
        n("chapter", "  ", n("block", "", n("line", "kept"), n("line", "   ", n("line", "deep")))),
    ]
    assert check_renders(forest) == "- kept\n- deep\n"


def test_colour_and_size_are_dropped() -> None:
    plain = [n("block", "Title", n("line", "text"))]
    styled = [
        n("block", "Title", n("line", "text", style=Style("large", "red")), style=Style("small"))
    ]
    assert to_markdown(styled) == to_markdown(plain)


def test_an_empty_note_is_an_empty_file() -> None:
    assert to_markdown([]) == ""
    assert to_markdown([n("line", " ")]) == ""


def test_no_line_ends_in_spaces() -> None:
    """Two trailing spaces are a hidden line break in Markdown."""
    forest = [n("block", "Title  ", n("line", "a  \n  b  "))]
    assert all(line == line.rstrip() for line in check_renders(forest).splitlines())


# --- Line breaks inside a node (Shift+Enter) --------------------------------------------


def test_text_lines_split_at_line_breaks() -> None:
    assert text_lines(" a \n\n b\r\nc\u2028d  e ") == ["a", "b", "c", "d e"]


def test_a_line_break_stays_inside_its_heading() -> None:
    text = check_renders([n("chapter", "Memory\nand caches")])
    assert text == "# Memory<br>and caches\n"


def test_a_line_break_stays_inside_its_bullet() -> None:
    text = check_renders([n("line", "first\nsecond", n("line", "child\nmore"))])
    assert text == "- first\\\n  second\n  - child\\\n    more\n"


def test_a_line_break_stays_inside_a_block_title() -> None:
    text = check_renders([n("block", "Two\nlines", n("line", "x"))])
    assert text == "**Two\\\nlines**\n\n- x\n"


def test_a_line_break_stays_inside_a_caption() -> None:
    check_renders([n("image", "one\ntwo", image="p.png")], {"p.png": "images/p.png"})


# --- Escaping -----------------------------------------------------------------------------

TRICKY = [
    "1. Introduction",
    "2) Second",
    "# not a heading",
    "#hashtag",
    "- not a bullet",
    "+ plus",
    "* star",
    "> not a quote",
    "===",
    "---",
    "***",
    "*not emphasis*",
    "_not emphasis_",
    "snake_case_name",
    "2 * 3 * 4",
    "a ** b",
    "`not code`",
    "    four spaces",
    "[not a link](http://x)",
    "![not a picture](x.png)",
    "<b>not html</b>",
    "#include <iostream>",
    "a < b > c",
    "AT&T &amp; &#169;",
    "~~not struck~~",
    "$5 and $10",
    "C:\\path\\",
    "ends with a backslash \\",
    "Item #",
    "C# and F#",
    "| a | b |",
    "```",
    "<http://example.com>",
    "\\*already escaped\\*",
]


@pytest.mark.parametrize("text", TRICKY)
def test_text_shows_as_typed_everywhere(text: str) -> None:
    for forest in (
        [n("chapter", text)],
        [n("chapter", "x", n("heading", f"{text}\n{text}"))],
        [n("block", text, n("line", text))],
        [n("block", f"{text}\n{text}", n("line", f"{text}\n{text}"))],
        [n("line", "p", n("line", text, n("block", text)))],
        [n("image", f"{text}\n{text}", image="p.png")],
        [n("line", "p", n("image", text, image="p.png"))],
    ):
        check_renders(forest, {"p.png": "images/p.png"})


def test_escaping_is_quiet_for_ordinary_text() -> None:
    assert escape("Internal memory (RAM) is 8 bits: fast, cheap.") == (
        "Internal memory (RAM) is 8 bits: fast, cheap."
    )
    assert escape("1. Intro") == "1\\. Intro"
    assert escape("1. Intro", line_start=False) == "1. Intro"


# --- Pictures -------------------------------------------------------------------------


def test_a_picture_without_caption_is_just_the_picture() -> None:
    text = check_renders([n("image", "", image="p.png")], {"p.png": "images/p.png"})
    assert text == "![](images/p.png)\n"


def test_a_missing_picture_keeps_its_caption() -> None:
    text = check_renders([n("image", "Diagram", image="gone.png"), n("image", image="gone.png")])
    assert text == "*Picture missing: Diagram*\n\n*Picture missing*\n"


def test_a_link_with_spaces_is_wrapped() -> None:
    text = check_renders([n("image", "x", image="p.png")], {"p.png": "images/my pic.png"})
    assert "(<images/my pic.png>)" in text


# --- Writing the file ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "stem"),
    [
        ("Chapter 4 Memory", "Chapter 4 Memory"),
        ('Chapter 2: C++ / "Basics"?', "Chapter 2 C++ Basics"),
        ("  trailing dots... ", "trailing dots"),
        ("", "Untitled"),
        ("???", "Untitled"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("tab\tand\nnewline", "tab and newline"),
        ("x" * 300, "x" * 120),
    ],
)
def test_file_stem_is_safe_on_windows_and_macos(title: str, stem: str) -> None:
    assert file_stem(title) == stem


def test_markdown_path_adds_md_once(tmp_path: Path) -> None:
    assert markdown_path(tmp_path, "Memory") == tmp_path / "Memory.md"
    assert markdown_path(tmp_path, "Memory.md") == tmp_path / "Memory.md"
    assert markdown_path(tmp_path, "a/b") == tmp_path / "a b.md"


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _picture(library: Path, stored: str, data: bytes) -> str:
    path = library / stored
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return stored


def _note(repo: Repository, library: Path, title: str = "Chapter 4: Memory") -> int:
    notebook = repo.create_notebook("Computer Organization")
    note = repo.create_note(notebook.id, title)
    top = repo.add_node(note.id, NodeType.CHAPTER, "Memory", style=Style("large", "red"))
    repo.add_node(note.id, NodeType.LINE, "Cache", parent_id=top.id)
    for name, caption in (("a.png", "First"), ("b.JPG", "Second")):
        stored = _picture(library, f"notes/{note.id}/images/{name}", name.encode())
        repo.add_node(note.id, NodeType.IMAGE, caption, parent_id=top.id, image_path=stored)
    repo.add_node(
        note.id, NodeType.IMAGE, "Gone", parent_id=top.id, image_path=f"notes/{note.id}/x.png"
    )
    return note.id


def test_export_writes_the_file_and_copies_pictures(repo: Repository, tmp_path: Path) -> None:
    library, out = tmp_path / "library", tmp_path / "out"
    note_id = _note(repo, library)
    result = export_note(repo, note_id, library, out)

    assert result.markdown == out / "Chapter 4 Memory.md"
    assert [p.name for p in result.images] == ["chapter-4-memory-a.png", "chapter-4-memory-b.jpg"]
    assert [p.read_bytes() for p in result.images] == [b"a.png", b"b.JPG"]
    assert result.missing == (f"notes/{note_id}/x.png",)
    text = result.markdown.read_text(encoding="utf-8")
    assert text.startswith("# Memory\n\n- Cache\n")
    assert "![First](images/chapter-4-memory-a.png)" in text
    assert "*Picture missing: Gone*" in text
    blocks = rendered_outline(text)
    for block in blocks:
        if block.src:
            assert (out / block.src).is_file()
    assert Block("image", "Second", 0, f"{IMAGES_FOLDER}/chapter-4-memory-b.jpg") in blocks
    assert sorted(p.name for p in out.iterdir()) == ["Chapter 4 Memory.md", "images"]


def test_export_under_another_name(repo: Repository, tmp_path: Path) -> None:
    note_id = _note(repo, tmp_path)
    result = export_note(repo, note_id, tmp_path, tmp_path / "out", "My notes.md")
    assert result.markdown.name == "My notes.md"
    assert result.images[0].name == "my-notes-a.png"


def test_export_replaces_an_old_file(repo: Repository, tmp_path: Path) -> None:
    note_id = _note(repo, tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "Chapter 4 Memory.md").write_text("old", encoding="utf-8")
    result = export_note(repo, note_id, tmp_path, out)
    assert result.markdown.read_text(encoding="utf-8").startswith("# Memory")


def test_notes_exported_to_one_folder_keep_their_own_pictures(
    repo: Repository, tmp_path: Path
) -> None:
    first = _note(repo, tmp_path, "Memory")
    second = _note(repo, tmp_path, "Cache")
    (tmp_path / f"notes/{second}/images/a.png").write_bytes(b"other")
    out = tmp_path / "out"
    one = export_note(repo, first, tmp_path, out)
    two = export_note(repo, second, tmp_path, out)
    assert one.images[0].read_bytes() == b"a.png"
    assert two.images[0].read_bytes() == b"other"


def test_the_same_picture_used_twice_is_copied_once(tmp_path: Path) -> None:
    stored = _picture(tmp_path, "notes/1/images/a.png", b"a")
    forest = [n("image", "one", image=stored), n("image", "two", image=stored)]
    result = write_markdown(forest, tmp_path, tmp_path / "out" / "x.md")
    assert [p.name for p in result.images] == ["x-a.png"]
    assert result.markdown.read_text(encoding="utf-8").count("images/x-a.png") == 2


def test_pictures_with_the_same_name_do_not_overwrite_each_other(tmp_path: Path) -> None:
    one = _picture(tmp_path, "notes/1/images/a.png", b"1")
    two = _picture(tmp_path, "notes/1/pasted/a.png", b"2")
    forest = [n("image", "one", image=one), n("image", "two", image=two)]
    result = write_markdown(forest, tmp_path, tmp_path / "out" / "x.md")
    assert [p.name for p in result.images] == ["x-a.png", "x-a-2.png"]
    assert [p.read_bytes() for p in result.images] == [b"1", b"2"]


def test_a_failed_write_leaves_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "out"

    def fail(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("notes_helper.db.export.os.replace", fail)
    with pytest.raises(OSError, match="disk full"):
        write_markdown([n("line", "x")], tmp_path, out / "x.md")
    assert list(out.iterdir()) == []


def test_exporting_an_unknown_note_fails(repo: Repository, tmp_path: Path) -> None:
    with pytest.raises(NotFoundError):
        export_note(repo, 99, tmp_path, tmp_path)


def test_a_table_under_a_bullet_stays_in_the_list() -> None:
    cells = Table((("Name", "Count"), ("Apple", "3")), header=True)
    shown = Block("table", "Name | Count\nApple | 3")
    table = n("table", cells.to_json())
    kinds = n("block", "Kinds", n("block", "Fruit", table, n("line", "After it")), n("line", "End"))
    forest = [n("chapter", "Food", n("heading", "Lists", n("block", "All", kinds)))]
    text = to_markdown(forest)
    assert "  | Name | Count |" in text  # indented with its bullet
    assert rendered_outline(text) == expected_outline(forest)
    assert shown in rendered_outline(text)
    assert Block("item", "After it", 2) in rendered_outline(text)  # a bullet, not code
