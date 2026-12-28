"""A PowerPoint file as an outline (task 8.5). Must not import Qt.

The title of the first slide is the chapter. Each other slide's title is a block, under the
title of the last "Section Header" slide if there was one. What is on a slide is read in the
order of its places, as in a PDF import, not in the order it was drawn. Footers, dates and slide
numbers are known by their placeholders. What else repeats (a footer typed into a text box, a
logo) and "Outline" or "Agenda" slides are found by ``clean.py``, the same as in a PDF.
Hidden slides are read like the others. Animations, connectors and shapes with no text are not
content.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final
from xml.etree.ElementTree import Element

from notes_helper.core.scripts import Script
from notes_helper.importer.clean import clean
from notes_helper.importer.items import (
    Box,
    BuildConfig,
    ExtractConfig,
    ExtractResult,
    Page,
    Removed,
    RemovedReason,
)
from notes_helper.importer.layout import reading_order
from notes_helper.importer.office.drawing import (
    Pictures,
    alt_text,
    blip_part,
    chart_entry,
    diagram_lines,
    is_decorative,
    points,
    table_entries,
)
from notes_helper.importer.office.numbers import SlideNumbers
from notes_helper.importer.office.outline import Entry, Outline, text_item
from notes_helper.importer.office.package import (
    OfficeError,
    Package,
    child,
    chosen,
    number,
    value,
)
from notes_helper.importer.office.text import Text, equation, with_label

SECTION_LEVEL: Final = 1
SLIDE_LEVEL: Final = 2
_DEFAULT_SIZE: Final = 18.0  # of a text box; the size of a title only has to be larger
_TITLE_SIZE: Final = 40.0
_TITLES: Final = frozenset({"title", "ctrTitle"})
_PICTURES: Final = ("picture", "chart")  # kinds of entry
_FLAGGED: Final[dict[str, RemovedReason]] = {
    "ftr": "footer",
    "dt": "footer",
    "hdr": "header",
    "sldNum": "page_number",
}
_SHAPES: Final = frozenset({"p:sp", "p:pic", "p:graphicFrame", "p:grpSp"})
_BULLETS: Final = frozenset({"a:buNone", "a:buChar", "a:buAutoNum", "a:buBlip"})
_SENTENCE_END: Final = re.compile(r"[.,;:]$")
# A text box's empty edges, left out when boxes are compared.
_INSET_X: Final = 7.2
_INSET_Y: Final = 3.6

Progress = Callable[[int, int], None]


@dataclass(frozen=True)
class _Shape:
    element: Element
    box: Box
    angle: int  # clockwise degrees

    @property
    def properties(self) -> Element | None:
        """Its ``cNvPr``: name, alt text, hidden or not."""
        holder = self._holder()
        return child(holder, "p:cNvPr")

    @property
    def placeholder(self) -> Element | None:
        return child(self._holder(), "p:nvPr", "p:ph")

    @property
    def kind(self) -> str:
        """The placeholder's type, or "" for a shape of the slide's own."""
        found = self.placeholder
        return "" if found is None else found.get("type", "obj")

    def _holder(self) -> Element | None:
        return next((e for e in self.element if e.tag.startswith("p:nv")), None)


Place = Callable[[Box], Box]


@dataclass(frozen=True)
class _Paragraph:
    entry: Entry
    size: float


@dataclass
class _Slide:
    page: int
    title: Entry | None
    body: list[Entry]
    flagged: list[Removed]
    section: bool  # a "Section Header" slide


class _Sheet:
    """A layout or a master: where its placeholders are, and what it draws itself."""

    def __init__(self, package: Package, part: str) -> None:
        self.part = part
        root = package.xml(part)
        self.root = root
        self.shapes = list(_shapes(child(root, "p:cSld", "p:spTree")))

    def match(self, placeholder: Element) -> _Shape | None:
        """The placeholder that one on the slide takes its place and look from."""
        idx, kind = placeholder.get("idx"), placeholder.get("type", "obj")
        same = [s for s in self.shapes if s.placeholder is not None]
        for shape in same:
            found = shape.placeholder
            if idx is not None and found is not None and found.get("idx") == idx:
                return shape
        return next((s for s in same if _family(s.kind) == _family(kind)), None)


def _family(kind: str) -> str:
    if kind in _TITLES:
        return "title"
    return "body" if kind in ("body", "subTitle", "obj") else kind


def read_slides(
    package: Package,
    main: str,
    root: Element,
    image_dir: Path,
    name: str,
    progress: Progress,
) -> Outline:
    """Read the presentation ``root`` (part ``main``). ``progress`` is told after each slide,
    and may raise to stop."""
    return _Reader(package, main, root, image_dir, name).read(progress)


class _Reader:
    def __init__(
        self, package: Package, main: str, root: Element, image_dir: Path, name: str
    ) -> None:
        self._package = package
        self._pictures = Pictures(package, image_dir)
        self._name = name
        size = child(root, "p:sldSz")
        self._width = points(size.get("cx")) if size is not None else 960.0
        self._height = points(size.get("cy")) if size is not None else 540.0
        links = package.links(main)
        self._parts = [
            links[e.get("r:id", "")].target
            for e in _under(root, "p:sldIdLst")
            if e.get("r:id", "") in links
        ]
        self._sheets: dict[str, _Sheet] = {}
        self._drawn: set[str] = set()  # sheets whose own art is flagged already

    def read(self, progress: Progress) -> Outline:
        if not self._parts:
            raise OfficeError("damaged")
        slides = []
        for page, part in enumerate(self._parts, start=1):
            slides.append(self._slide(part, page))
            progress(page, len(self._parts))
        outline = Outline(name=self._name, slides=len(slides), merge_repeats=True)
        outline.chapter = _take_chapter(slides[0])
        for slide in slides:
            if slide.title is not None:
                outline.entries.append(slide.title)
            outline.entries += slide.body
            outline.removed += slide.flagged
        outline.removed += self._repeats(outline, slides)
        return outline

    # One slide

    def _slide(self, part: str, page: int) -> _Slide:
        package = self._package
        root = package.xml(part)
        if root is None:
            raise OfficeError("damaged")
        layout = self._sheet(package.linked(part, "slideLayout"))
        master = self._sheet(package.linked(layout.part, "slideMaster") if layout else None)
        sheets = [sheet for sheet in (layout, master) if sheet is not None]
        slide = _Slide(page, None, [], [], _is_section(layout))

        titles: list[Entry] = []
        pieces: list[tuple[Box, list[_Paragraph]]] = []
        for shape in _shapes(child(root, "p:cSld", "p:spTree")):
            shape = self._placed(shape, sheets)
            hidden = shape.properties is not None and shape.properties.get("hidden") in (
                "1",
                "true",
            )
            if shape.kind in _TITLES and not hidden:
                title = self._title(shape, page)
                if title is not None:
                    titles.append(title)
                continue
            content = list(self._content(slide, part, shape, page, sheets))
            flagged = {id(r.item) for r in slide.flagged}
            for entry in (p.entry for p in content if id(p.entry.item) not in flagged):
                reason = _FLAGGED.get(shape.kind)
                if hidden:
                    reason = "hidden_image" if entry.kind in _PICTURES else "hidden_text"
                if reason is not None:
                    slide.flagged.append(Removed(entry.item, reason))
            if content:
                pieces.append((shape.box, content))
        boxes = [_inside(box) for box, _ in pieces]
        flagged = {id(r.item) for r in slide.flagged}
        ordered = [
            p for i in reading_order(boxes, ExtractConfig().column_gap_pt) for p in pieces[i][1]
        ]
        slide.title = titles[0] if titles else _guessed_title(ordered, flagged)
        slide.body = [p.entry for p in ordered if p.entry is not slide.title]
        for more in reversed(titles[1:]):
            more.kind, more.first = "text", True
            slide.body.insert(0, more)
        if slide.title is not None:
            slide.title.level = SECTION_LEVEL if slide.section else SLIDE_LEVEL
        self._background(slide, part, root, page)
        self._sheet_art(slide, root, sheets, page)
        self._notes(slide, part, page)
        return slide

    def _content(
        self, slide: _Slide, part: str, shape: _Shape, page: int, sheets: list[_Sheet]
    ) -> Iterator[_Paragraph]:
        """What the shape holds, in order. What of it is not content is flagged."""
        element, box = shape.element, shape.box

        def flagged(entry: Entry, reason: RemovedReason | None) -> _Paragraph:
            if reason is not None:
                slide.flagged.append(Removed(entry.item, reason))
            return _Paragraph(entry, _DEFAULT_SIZE)

        if element.tag == "p:graphicFrame":
            data = child(element, "a:graphic", "a:graphicData")
            alt = alt_text(shape.properties)
            for found in data if data is not None else ():
                if found.tag == "a:tbl":
                    header = value(found, "a:tblPr", name="firstRow") in ("1", "true")
                    for entry in table_entries(_rows(found), header, page, box):
                        yield _Paragraph(entry, _DEFAULT_SIZE)
                elif found.tag == "dgm:relIds":
                    lines = diagram_lines(self._package, part, found.get("r:dm", ""))
                    for i, (level, text) in enumerate(lines):
                        item = text_item(page, text, _slice(box, i, len(lines)), _DEFAULT_SIZE)
                        entry = Entry("text", item, level=level, listed=True, first=i == 0)
                        yield _Paragraph(entry, _DEFAULT_SIZE)
                elif found.tag == "c:chart":
                    link = found.get("r:id", "")
                    yield flagged(*chart_entry(self._package, part, link, page, box, alt))
                else:  # an embedded object shows as a picture; a new kind of chart does not
                    picture = next((e for e in found.iter() if e.tag == "p:pic"), None)
                    if picture is not None:
                        _, target = blip_part(self._package, part, picture)
                        yield flagged(*self._pictures.entry(target, page, box, alt))
                    else:
                        yield flagged(*chart_entry(self._package, part, "", page, box, alt))
            return
        fill = element if element.tag == "p:pic" else child(element, "p:spPr", "a:blipFill")
        has_picture, target = blip_part(self._package, part, fill)
        if has_picture:
            about = shape.properties
            yield flagged(
                *self._pictures.entry(
                    target, page, box, alt_text(about), decorative=is_decorative(about)
                )
            )
        yield from _paragraphs(element, page, box, self._styles(shape, sheets), shape)

    def _title(self, shape: _Shape, page: int) -> Entry | None:
        """All of a title placeholder's lines as one title."""
        text = Text()
        for paragraph in _under(shape.element, "p:txBody"):
            if paragraph.tag == "a:p":
                _runs(paragraph, text)
                text.add(" ")
        content, marks = text.finish()
        if not content:
            return None
        # A title is never a header, wherever it is: a box that reaches out of the margin.
        left, top, right, bottom = shape.box
        box = (left, min(top, 0.3 * self._height), right, max(bottom, 0.2 * self._height))
        return Entry("title", text_item(page, content, box, _TITLE_SIZE), marks)

    def _placed(self, shape: _Shape, sheets: list[_Sheet]) -> _Shape:
        """With its place, which a placeholder may leave to its layout or master."""
        if shape.box != (0.0, 0.0, 0.0, 0.0) or shape.placeholder is None:
            return shape
        for sheet in sheets:
            found = sheet.match(shape.placeholder)
            if found is not None and found.box != (0.0, 0.0, 0.0, 0.0):
                return replace(shape, box=found.box)
        return shape

    @staticmethod
    def _styles(shape: _Shape, sheets: list[_Sheet]) -> list[Element]:
        """The list styles that say how its paragraphs' bullets look, nearest first."""
        found = [child(shape.element, "p:txBody", "a:lstStyle")]
        if shape.placeholder is not None:
            for sheet in sheets[:1]:
                match = sheet.match(shape.placeholder)
                if match is not None:
                    found.append(child(match.element, "p:txBody", "a:lstStyle"))
        return [style for style in found if style is not None]

    def _sheet(self, part: str | None) -> _Sheet | None:
        if part is None:
            return None
        if part not in self._sheets:
            self._sheets[part] = _Sheet(self._package, part)
        return self._sheets[part]

    # What is not on the slide itself

    def _background(self, slide: _Slide, part: str, root: Element, page: int) -> None:
        """A picture as the slide's own background: content only if there is nothing else."""
        fill = child(root, "p:cSld", "p:bg", "p:bgPr", "a:blipFill")
        has_picture, target = blip_part(self._package, part, fill)
        if not has_picture:
            return
        behind = slide.title is not None or bool(slide.body)
        box = (0.0, 0.0, self._width, self._height)
        entry, reason = self._pictures.entry(target, page, box, "", decorative=behind)
        slide.body.append(entry)
        if reason is not None:
            slide.flagged.append(Removed(entry.item, reason))

    def _sheet_art(self, slide: _Slide, root: Element, sheets: list[_Sheet], page: int) -> None:
        """Text and pictures the slide's layout and master draw on every slide: flagged once,
        with the first slide that shows them."""
        if root.get("showMasterSp") in ("0", "false"):
            return
        for sheet in sheets:
            if sheet.part in self._drawn:
                continue
            self._drawn.add(sheet.part)
            art = _Slide(page, None, [], [], False)
            for shape in sheet.shapes:
                if shape.placeholder is not None:
                    continue
                for piece in self._content(art, sheet.part, shape, page, []):
                    item = piece.entry.item
                    slide.body.append(piece.entry)
                    reason: RemovedReason = "repeated_image"
                    if piece.entry.kind not in _PICTURES:
                        middle = (shape.box[1] + shape.box[3]) / 2
                        reason = "header" if middle < self._height / 2 else "footer"
                    own = next((r.reason for r in art.flagged if r.item is item), reason)
                    slide.flagged.append(Removed(item, own))

    def _notes(self, slide: _Slide, part: str, page: int) -> None:
        notes = self._package.linked(part, "notesSlide")
        root = self._package.xml(notes) if notes is not None else None
        found: list[Entry] = []
        for shape in _shapes(child(root, "p:cSld", "p:spTree")):
            if shape.kind == "body":
                box = (0.0, 0.0, 0.0, 0.0)
                found += [p.entry for p in _paragraphs(shape.element, page, box, [], shape)]
        if found:
            slide.body += found
            items = [entry.item for entry in found]
            slide.flagged.append(Removed(items[0], "speaker_notes", tuple(items[1:])))

    # The whole file

    def _repeats(self, outline: Outline, slides: list[_Slide]) -> list[Removed]:
        """What ``clean.py`` finds on the slides as pages: footers typed into text boxes,
        repeated logos, credit lines, and outline or agenda slides."""
        flagged = {id(i) for r in outline.removed for i in r.items}
        pages = []
        for slide in slides:
            entries = [*([slide.title] if slide.title is not None else []), *slide.body]
            # A chart has no words of its own there: two without a title are not a repeat.
            items = tuple(
                e.item for e in entries if e.kind != "chart" and id(e.item) not in flagged
            )
            pages.append(Page(slide.page, self._width, self._height, 0, items, scanned=False))
        return list(clean(ExtractResult(tuple(pages), ())).removed)


def _take_chapter(slide: _Slide) -> Entry | None:
    """The first slide's title, or a line there such as "Chapter 4: Memory" (then the title is
    the first line under it). It is taken off the slide."""
    flagged = {id(i) for r in slide.flagged for i in r.items}
    config = BuildConfig()
    patterns = [re.compile(p, re.IGNORECASE) for p in config.chapter_patterns]

    def named(entry: Entry | None) -> bool:
        return (
            entry is not None
            and entry.kind in ("title", "text")
            and id(entry.item) not in flagged
            and len(entry.text.split()) <= config.title_max_words
            and any(p.match(entry.text) for p in patterns)
        )

    if slide.title is not None and not named(slide.title):
        line = next((e for e in slide.body if named(e)), None)
        if line is not None:
            title, slide.title = slide.title, None
            title.kind, title.first = "text", True
            slide.body.remove(line)
            slide.body.insert(0, title)
            return line
    chapter, slide.title = slide.title, None
    return chapter


def _guessed_title(paragraphs: list[_Paragraph], flagged: set[int]) -> Entry | None:
    """The title of a slide with no title placeholder: a short line, alone in being the
    largest on the slide."""
    texts = [p for p in paragraphs if p.entry.kind == "text" and id(p.entry.item) not in flagged]
    if not texts:
        return None
    largest = max(p.size for p in texts)
    top = [p for p in texts if p.size == largest]
    entry = top[0].entry
    only = len(paragraphs) == 1  # a slide that is only its title
    if len(top) > 1 or (largest <= _DEFAULT_SIZE and not only):
        return None
    if len(entry.text.split()) > BuildConfig().title_max_words or _SENTENCE_END.search(entry.text):
        return None
    entry.kind, entry.listed, entry.first = "title", False, False
    return entry


def _is_section(layout: _Sheet | None) -> bool:
    return layout is not None and layout.root is not None and layout.root.get("type") == "secHead"


# --- Shapes ----------------------------------------------------------------------------


def _under(root: Element | None, name: str) -> Iterable[Element]:
    found = child(root, name)
    return found if found is not None else ()


def _shapes(tree: Element | None, place: Place | None = None) -> Iterator[_Shape]:
    """Every shape of the tree, those in groups too, with their places on the slide."""
    for element in tree if tree is not None else ():
        if element.tag == "mc:AlternateContent":
            yield from _shapes(chosen(element, _SHAPES), place)
            continue
        if element.tag not in _SHAPES:
            continue
        if element.tag == "p:grpSp":
            yield from _shapes(element, _group_place(element, place))
            continue
        found = child(element, "p:xfrm") if element.tag == "p:graphicFrame" else None
        frame = found if found is not None else child(element, "p:spPr", "a:xfrm")
        box = _frame_box(frame, "a:off", "a:ext")
        turn = round(number(frame.get("rot") if frame is not None else None) / 60000)
        yield _Shape(element, place(box) if place is not None and any(box) else box, turn)


def _frame_box(frame: Element | None, corner: str, size: str) -> Box:
    at, extent = child(frame, corner), child(frame, size)
    if at is None or extent is None:
        return (0.0, 0.0, 0.0, 0.0)
    x, y = points(at.get("x")), points(at.get("y"))
    return (x, y, x + points(extent.get("cx")), y + points(extent.get("cy")))


def _group_place(group: Element, outer: Place | None) -> Place:
    """Places in the group's own units, on the slide."""
    frame = child(group, "p:grpSpPr", "a:xfrm")
    on_slide = _frame_box(frame, "a:off", "a:ext")
    inside = _frame_box(frame, "a:chOff", "a:chExt")
    width, height = inside[2] - inside[0], inside[3] - inside[1]
    scale_x = (on_slide[2] - on_slide[0]) / width if width else 1.0
    scale_y = (on_slide[3] - on_slide[1]) / height if height else 1.0

    def place(box: Box) -> Box:
        moved = (
            on_slide[0] + (box[0] - inside[0]) * scale_x,
            on_slide[1] + (box[1] - inside[1]) * scale_y,
            on_slide[0] + (box[2] - inside[0]) * scale_x,
            on_slide[1] + (box[3] - inside[1]) * scale_y,
        )
        return outer(moved) if outer is not None else moved

    return place


def _inside(box: Box) -> Box:
    """The box without its empty edges, so boxes that only touch there do not overlap."""
    x = min(_INSET_X, (box[2] - box[0]) / 3)
    y = min(_INSET_Y, (box[3] - box[1]) / 3)
    return (box[0] + x, box[1] + y, box[2] - x, box[3] - y)


def _slice(box: Box, index: int, count: int) -> Box:
    """The place of one of ``count`` paragraphs in a box, taken as equally tall."""
    height = (box[3] - box[1]) / max(count, 1)
    return (box[0], box[1] + index * height, box[2], box[1] + (index + 1) * height)


# --- Text ------------------------------------------------------------------------------


def _paragraphs(
    element: Element, page: int, box: Box, styles: list[Element], shape: _Shape
) -> Iterator[_Paragraph]:
    """The text of a shape, a line for each paragraph that has any."""
    body = child(element, "p:txBody")
    read = []
    for paragraph in body if body is not None else ():
        if paragraph.tag == "a:p":
            text = Text()
            size = _runs(paragraph, text)
            content, marks = text.finish()
            if content:
                read.append((paragraph, content, marks, size))
    numbers = SlideNumbers()
    in_list = shape.kind in ("body", "obj")  # its master gives every level a bullet
    for i, (paragraph, content, marks, size) in enumerate(read):
        level = number(value(paragraph, "a:pPr", name="lvl"))
        bullet = _bullet(child(paragraph, "a:pPr"), level, styles)
        label = numbers.label(
            level, bullet if bullet is not None and bullet.tag == "a:buAutoNum" else None
        )
        content, marks = with_label(label, content, marks)
        plain = bullet.tag == "a:buNone" if bullet is not None else not in_list
        item = text_item(page, content, _slice(box, i, len(read)), size, -shape.angle % 360)
        yield _Paragraph(
            Entry("text", item, marks, level=level, listed=level > 0 or not plain, first=i == 0),
            size,
        )


def _bullet(properties: Element | None, level: int, styles: list[Element]) -> Element | None:
    looks = [properties, *(child(style, f"a:lvl{level + 1}pPr") for style in styles)]
    for look in looks:
        found = next((e for e in look if e.tag in _BULLETS), None) if look is not None else None
        if found is not None:
            return found
    return None


def _runs(paragraph: Element, text: Text) -> float:
    """Add the paragraph's text to ``text``; return its largest size."""
    size = 0.0
    for run in paragraph:
        if run.tag in ("a:r", "a:fld"):
            properties = child(run, "a:rPr")
            baseline = number(properties.get("baseline") if properties is not None else None)
            script = (Script.SUPER if baseline > 0 else Script.SUB) if baseline else None
            font = value(properties, "a:sym", name="typeface") or value(
                properties, "a:latin", name="typeface"
            )
            found = child(run, "a:t")
            text.add((found.text or "") if found is not None else "", script, font)
            own = number(properties.get("sz") if properties is not None else None) / 100
            size = max(size, own or _DEFAULT_SIZE)
        elif run.tag == "a:br":
            text.add(" ")
        elif run.tag in ("a14:m", "mc:AlternateContent"):
            part = run if run.tag == "a14:m" else chosen(run, frozenset({"a14:m"}))
            for formula in part.iter() if part is not None else ():
                if formula.tag == "m:oMath":
                    text.add_formula(equation(formula))
    return size or _DEFAULT_SIZE


def _rows(table: Element) -> list[list[str]]:
    """A table's cells; one hidden behind a merged cell is empty."""
    rows = []
    for row in table:
        if row.tag != "a:tr":
            continue
        cells = []
        for cell in row:
            if cell.tag != "a:tc":
                continue
            merged = any(cell.get(name) in ("1", "true") for name in ("hMerge", "vMerge"))
            text = Text()
            for paragraph in _under(cell, "a:txBody"):
                if paragraph.tag == "a:p" and not merged:
                    _runs(paragraph, text)
                    text.add(" ")
            cells.append(text.finish()[0])
        rows.append(cells)
    return rows
