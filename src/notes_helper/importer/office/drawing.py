"""What PowerPoint and Word files share: pictures, tables, charts and SmartArt (DrawingML).
Must not import Qt."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Final
from xml.etree.ElementTree import Element

from notes_helper.core.table import Table
from notes_helper.importer.items import Box, ExtractConfig, Image, RemovedReason
from notes_helper.importer.office.chart import read_office_chart
from notes_helper.importer.office.outline import Entry, text_item
from notes_helper.importer.office.package import Package, child

EMU_PER_POINT: Final = 12700
_CONFIG: Final = ExtractConfig()

# The formats the app shows, by how their files start.
_SIGNATURES: Final = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF8", ".gif"),
    (b"BM", ".bmp"),
)
# Alt text that says nothing: a file name, or what Office adds to the text it writes itself.
_FILE_NAME: Final = re.compile(
    r"^\S.*\.(?:png|jpe?g|gif|bmp|webp|tiff?|emf|wmf|svg|heic)$", re.IGNORECASE
)
_AUTOMATIC: Final = re.compile(
    r"\s*(?:Description automatically generated(?: with \w+ confidence)?"
    r"|AI-generated content may be incorrect)\.?\s*$",
    re.IGNORECASE,
)


def points(emu: str | None) -> float:
    try:
        return int(emu or 0) / EMU_PER_POINT
    except ValueError:
        return 0.0


def alt_text(properties: Element | None) -> str:
    """The description of a ``cNvPr`` or ``docPr``, on one line; "" if it says nothing."""
    text = " ".join((properties.get("descr") or "").split()) if properties is not None else ""
    previous = None
    while previous != text:
        previous = text
        text = _AUTOMATIC.sub("", text)
    return "" if _FILE_NAME.match(text) else text.rstrip(",")


def is_decorative(properties: Element | None) -> bool:
    """Marked as decorative in Office's alt text pane."""
    return properties is not None and any(
        e.tag == "adec:decorative" and e.get("val") in ("1", "true") for e in properties.iter()
    )


class Pictures:
    """Copies the package's pictures to ``folder`` as they are, each file once."""

    def __init__(self, package: Package, folder: Path) -> None:
        self._package = package
        self._folder = folder
        self._saved: dict[str, tuple[str, Path] | None] = {}  # by part: digest, file

    def entry(
        self, part: str | None, page: int, box: Box, alt: str, *, decorative: bool = False
    ) -> tuple[Entry, RemovedReason | None]:
        """The picture's entry and, if it is not content, why. One the app cannot show becomes
        a line that names it, so nothing disappears unsaid."""
        saved = self._save(part) if part is not None else None
        if saved is None:
            kind = Path(part).suffix.lstrip(".").upper() if part is not None else "linked"
            text = f"Picture ({kind})" + (f": {alt}" if alt else "")
            return Entry("text", text_item(page, text, box), first=True), "unsupported"
        digest, path = saved
        image = Image(
            page=page,
            box=box,
            z=0,
            pixel_size=(0, 0),
            digest=digest,
            path=path,
            caption=alt,
        )
        width, height = box[2] - box[0], box[3] - box[1]
        small = max(width, height) < _CONFIG.min_image_side_pt
        thin = min(width, height) < _CONFIG.min_image_thickness_pt
        known = width > 0 or height > 0
        reason: RemovedReason | None = None
        if decorative or (known and (small or thin)):
            reason = "decorative_image"
        return Entry("picture", image), reason

    def _save(self, part: str) -> tuple[str, Path] | None:
        if part not in self._saved:
            data = self._package.read(part)
            suffix = _suffix(data) if data is not None else None
            if data is None or suffix is None:
                self._saved[part] = None
            else:
                digest = hashlib.sha1(data).hexdigest()
                path = self._folder / f"{digest[:16]}{suffix}"
                if not path.exists():
                    self._folder.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                self._saved[part] = (digest, path)
        return self._saved[part]


def _suffix(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return next((suffix for start, suffix in _SIGNATURES if data.startswith(start)), None)


def blip_part(package: Package, part: str, holder: Element | None) -> tuple[bool, str | None]:
    """Whether ``holder`` has an ``a:blip``, and the picture's part if it is in the file."""
    blip = (
        next((e for e in holder.iter() if e.tag == "a:blip"), None) if holder is not None else None
    )
    if blip is None:
        return False, None
    link = package.links(part).get(blip.get("r:embed", ""))
    return True, link.target if link is not None and not link.external else None


def table_entries(
    rows: Sequence[Sequence[str]], header: bool, page: int, box: Box
) -> Iterator[Entry]:
    """The table, or the text of a table of one cell: a box drawn round some text."""
    width = max((len(row) for row in rows), default=0)
    if not any(cell for row in rows for cell in row):
        return
    if len(rows) == 1 and width == 1:
        yield Entry("text", text_item(page, rows[0][0], box), first=True)
        return
    table = Table(
        tuple(
            tuple(" ".join(cell.splitlines()) for cell in row) + ("",) * (width - len(row))
            for row in rows
        ),
        header=header and len(rows) > 1,
    )
    text = " ".join(table.cell_text().split())
    yield Entry("table", text_item(page, text, box), table=table.to_json())


def chart_entry(
    package: Package, part: str, relation: str, page: int, box: Box, alt: str
) -> tuple[Entry, RemovedReason | None]:
    """The chart or, for one the app cannot draw as it is, a line that names it, and why."""
    link = package.links(part).get(relation)
    root = package.xml(link.target) if link is not None and not link.external else None
    found = read_office_chart(root)
    name = found.name or alt
    item = text_item(page, f"Chart: {name}" if name else "Chart", box)
    if found.chart is None:
        return Entry("text", item, first=True), "unsupported"
    return Entry("chart", item, graph=found.chart.to_json(), caption=found.caption or alt), None


def diagram_entries(
    package: Package, part: str, relation: str, pictures: Pictures, page: int, box: Box, alt: str
) -> Iterator[tuple[Entry, RemovedReason | None]]:
    """A SmartArt diagram as list items, in its own order, each with its picture under it. One
    with nothing in it is a line that names it, left out: the app cannot draw the shape."""
    link = package.links(part).get(relation)
    data = link.target if link is not None and not link.external else None
    root = package.xml(data) if data is not None else None
    texts: dict[str, str] = {}
    shown: dict[str, list[str | None]] = {}  # the pictures of each point, by their parts
    top: list[str] = []
    for point in _children(root, "dgm:ptLst"):
        name, kind = point.get("modelId", ""), point.get("type", "node")
        if kind == "doc":
            top.append(name)
        elif kind in ("node", "asst"):
            body = child(point, "dgm:t")
            paragraphs = [e for e in body if e.tag == "a:p"] if body is not None else []
            words = ("".join(e.text or "" for e in p.iter() if e.tag == "a:t") for p in paragraphs)
            texts[name] = " ".join(" ".join(words).split())
        elif kind == "pres" and data is not None:  # how a point is drawn
            has_picture, picture = blip_part(package, data, child(point, "dgm:spPr"))
            about = child(point, "dgm:prSet")
            if has_picture and about is not None:
                shown.setdefault(about.get("presAssocID", ""), []).append(picture)
    below: dict[str, list[tuple[int, str]]] = {}
    for join in _children(root, "dgm:cxnLst"):
        if join.get("type", "parOf") == "parOf":
            order = int(join.get("srcOrd") or 0)
            below.setdefault(join.get("srcId", ""), []).append((order, join.get("destId", "")))
    found: list[tuple[int, str | None, str | None]] = []  # level, then a text or a picture
    seen: set[str] = set()

    def walk(name: str, level: int) -> None:
        for _, at in sorted(below.get(name, ())):
            if at not in seen and at in texts:
                add(at, level)
                walk(at, level + 1 if texts[at] else level)

    def add(name: str, level: int) -> None:
        seen.add(name)
        if texts[name]:
            found.append((level, texts[name], None))
        for picture in shown.pop(name, ()):
            found.append((level + 1 if texts[name] else level, None, picture))

    for name in top:
        walk(name, 0)
    for name in texts:
        if name not in seen:
            add(name, 0)
    found += [(0, None, picture) for others in shown.values() for picture in others]
    if not found:
        text = f"Diagram: {alt}" if alt else "Diagram"
        yield Entry("text", text_item(page, text, box), first=True), "unsupported"
    height = (box[3] - box[1]) / max(len(found), 1)
    for i, (level, line, picture) in enumerate(found):
        y = box[1] + i * height
        reason: RemovedReason | None = None
        if line is not None:
            entry = Entry("text", text_item(page, line, (box[0], y, box[2], y + height)))
        else:  # how large it is drawn is not said here
            entry, reason = pictures.entry(picture, page, (box[0], y, box[0], y), "")
        yield replace(entry, level=level, listed=True, first=i == 0), reason


def _children(root: Element | None, name: str) -> Iterable[Element]:
    found = child(root, name)
    return found if found is not None else ()
