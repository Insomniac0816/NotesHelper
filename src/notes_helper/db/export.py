"""Writing a note to a Markdown file, with its pictures copied beside it (task 5.1).

``export_note()`` writes ``<folder>/<name>.md`` and copies the note's pictures into
``<folder>/images/``. Each picture's file name starts with the Markdown file's name
(``chapter-4-memory-p3-1.png``), so notes exported into the same folder share one
``images/`` folder without overwriting each other's pictures.

A graph (task 8.10) or a chart (task 9.21) has no picture file: it is drawn as a PNG for the
export, by a function the caller gives, as drawing needs Qt.

The Markdown text itself comes from ``notes_helper.core.markdown``; see there for how each
node type is written. Colour and size are dropped.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

from notes_helper.core.drawing import is_chart
from notes_helper.core.markdown import picture_key, to_markdown
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.db.repository import NotFoundError, Repository

IMAGES_FOLDER: Final = "images"
MARKDOWN_SUFFIX: Final = ".md"
UNTITLED: Final = "Untitled"
MAX_NAME_LENGTH: Final = 120
DrawGraph = Callable[[str], bytes]  # the source of a graph or chart to a PNG

_NOT_IN_FILE_NAMES: Final = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NOT_IN_LINKS: Final = re.compile(r"[^\w.-]+")
# Names Windows keeps for devices, with or without an extension.
_RESERVED: Final = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{n}" for n in range(1, 10)]
    + [f"LPT{n}" for n in range(1, 10)]
)


@dataclass(frozen=True)
class ExportResult:
    markdown: Path  # the file written
    images: tuple[Path, ...]  # the pictures copied, in the order they appear
    missing: tuple[str, ...]  # pictures whose file was not found (by stored image_path)
    links: Mapping[str, str]  # each picture's link in the file, by ``markdown.picture_key``


def file_stem(title: str) -> str:
    """A note title as a file name that works on Windows and macOS (without ``.md``)."""
    name = " ".join(_NOT_IN_FILE_NAMES.sub(" ", title).split())
    name = name[:MAX_NAME_LENGTH].rstrip(" .")
    if not name:
        return UNTITLED
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name


def markdown_path(folder: Path, name: str) -> Path:
    """Where ``export_note(..., name)`` writes: ``name`` made safe, plus ``.md``."""
    stem = name.removesuffix(MARKDOWN_SUFFIX) if name.lower().endswith(".md") else name
    return folder / (file_stem(stem) + MARKDOWN_SUFFIX)


def _link_stem(stem: str) -> str:
    """The Markdown file's name as a prefix for picture names: no spaces or brackets, so
    links work in every viewer."""
    return _NOT_IN_LINKS.sub("-", stem).strip("-.").lower() or "note"


def _pictures(forest: Sequence[TreeNode]) -> list[str]:
    """Each picture's stored path, once, in the order the note shows them."""
    seen: dict[str, None] = {}
    for top in forest:
        for item in top.walk():
            path = item.node.image_path
            if item.node.type is NodeType.IMAGE and path is not None:
                seen.setdefault(path)
    return list(seen)


def write_markdown(
    forest: Sequence[TreeNode],
    library_dir: Path,
    target: Path,
    draw_graph: DrawGraph | None = None,
) -> ExportResult:
    """Write ``forest`` to the Markdown file ``target``, copying its pictures from the
    library folder into ``images/`` beside it, its graphs and charts drawn there by ``draw_graph``.
    Replaces a file already there.

    A picture whose file is gone is written as "Picture missing" with its caption and
    listed in ``ExportResult.missing``. The Markdown file is written last, in one step,
    so a failure never leaves half a file.
    """
    folder = target.parent
    prefix = _link_stem(target.stem)
    links: dict[str, str] = {}
    copied: list[Path] = []
    missing: list[str] = []
    used: set[str] = set()
    for stored in _pictures(forest):
        source = library_dir / Path(stored)
        if not source.is_file():
            missing.append(stored)
            continue
        base = PurePosixPath(stored)
        name = f"{prefix}-{_link_stem(base.stem)}{base.suffix.lower()}"
        n = 2
        while name in used:
            name = f"{prefix}-{_link_stem(base.stem)}-{n}{base.suffix.lower()}"
            n += 1
        used.add(name)
        destination = folder / IMAGES_FOLDER / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        copied.append(destination)
        links[stored] = f"{IMAGES_FOLDER}/{name}"

    drawn = {"graph": 0, "chart": 0}
    for node in (item.node for top in forest for item in top.walk()):
        key = picture_key(node)
        if node.graph is None or key is None or draw_graph is None:
            continue
        what = "chart" if is_chart(node.graph) else "graph"
        name = ""
        while not name or name in used:
            drawn[what] += 1
            name = f"{prefix}-{what}-{drawn[what]}.png"
        used.add(name)
        destination = folder / IMAGES_FOLDER / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(draw_graph(node.graph))
        copied.append(destination)
        links[key] = f"{IMAGES_FOLDER}/{name}"

    text = to_markdown(forest, links)
    folder.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".export-", suffix=MARKDOWN_SUFFIX)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return ExportResult(target, tuple(copied), tuple(missing), links)


def export_note(
    repo: Repository,
    note_id: int,
    library_dir: Path,
    folder: Path,
    name: str | None = None,
    draw_graph: DrawGraph | None = None,
) -> ExportResult:
    """Write the note's saved nodes to ``folder`` as ``<name>.md`` (by default its title).
    See ``write_markdown()``."""
    note = repo.get_note(note_id)
    if note is None:
        raise NotFoundError(f"no note {note_id}")
    target = markdown_path(folder, note.title if name is None else name)
    return write_markdown(repo.load_tree(note_id), library_dir, target, draw_graph)
