"""A Word file as an outline (task 8.5). Must not import Qt.

The "Title" style names the chapter, and heading styles are the titles, by their outline level.
A file with no heading styles at all has its short bold or larger lines taken as titles. The
numbers Word draws itself before headings and list items are written out. Headers, footers,
watermarks and the table of contents are flagged. A Word file has no fixed pages, so its nodes
get no page. Deleted text in tracked changes and comments are not content.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal
from xml.etree.ElementTree import Element

from notes_helper.core.scripts import Script, script_of
from notes_helper.importer.items import (
    Box,
    BuildConfig,
    CleanConfig,
    Image,
    Removed,
    RemovedReason,
)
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
from notes_helper.importer.office.numbers import WordNumbers
from notes_helper.importer.office.outline import NO_BOX, Entry, Outline, text_item
from notes_helper.importer.office.package import (
    OfficeError,
    Package,
    child,
    chosen,
    is_on,
    number,
    value,
)
from notes_helper.importer.office.text import Text, equation, with_label

PAGE: Final = 1  # what items say; the import saves no page for a Word file
CHECK_EVERY: Final = 100  # blocks read between two chances to stop
_DEFAULT_HALF_POINTS: Final = 20  # Word's own size when a file sets none
_TITLE_SIZE_STEP: Final = 0.5
_MAX_TITLE_SHARE: Final = 0.5  # more of the lines than this look like titles: none is one
_HEADING: Final = re.compile(r"^heading ([1-9])$")
_TOC_STYLE: Final = re.compile(r"^(?:toc (?:heading|[1-9])|table of figures)$")
# Word's own list styles for deeper levels: each is a list by itself, at its first level.
_LIST_STYLE: Final = re.compile(r"^list (?:bullet|number) ([2-5])$")
_PAGE_FIELD: Final = re.compile(r"\b(?:PAGE|NUMPAGES|SECTIONPAGES)\b")
_SENTENCE_END: Final = re.compile(r"[.,;:]$")
_CSS_SIZE: Final = re.compile(r"(?:^|;)\s*(width|height)\s*:\s*([\d.]+)(pt|in|px|cm)?")
_CSS_POINTS: Final = {"pt": 1.0, "in": 72.0, "px": 0.75, "cm": 28.35, "": 1.0}
_WRAPPERS: Final = frozenset(
    {
        "w:ins",
        "w:moveTo",
        "w:customXml",
        "w:smartTag",
        "w:hyperlink",
        "w:fldSimple",
        "w:dir",
        "w:bdo",
    }
)
_DRAWN: Final = frozenset({"w:drawing", "w:pict", "w:object"})

Check = Callable[[], None]


@dataclass(frozen=True)
class _Style:
    name: str
    based_on: str | None
    paragraph: Element | None
    run: Element | None


class _Styles:
    def __init__(self, root: Element | None) -> None:
        self._styles: dict[str, _Style] = {}
        self._default: str | None = None
        for element in root if root is not None else ():
            if element.tag != "w:style":
                continue
            name = element.get("w:styleId", "")
            self._styles[name] = _Style(
                name=(value(element, "w:name") or "").lower(),
                based_on=value(element, "w:basedOn"),
                paragraph=child(element, "w:pPr"),
                run=child(element, "w:rPr"),
            )
            is_default = element.get("w:default") in ("1", "true", "on")
            if is_default and element.get("w:type") == "paragraph":
                self._default = name
        size = value(root, "w:docDefaults", "w:rPrDefault", "w:rPr", "w:sz")
        self.half_points = number(size, _DEFAULT_HALF_POINTS)

    def chain(self, name: str | None) -> list[_Style]:
        """The style, then the ones it is based on. No name: the default paragraph style."""
        found: list[_Style] = []
        at = name if name in self._styles else self._default
        while at is not None and at in self._styles and self._styles[at] not in found:
            found.append(self._styles[at])
            at = self._styles[at].based_on
        return found

    def list_of(self, name: str) -> str | None:
        """The list a numbering style stands for."""
        found = self._styles.get(name)
        return value(found.paragraph, "w:numPr", "w:numId") if found is not None else None


@dataclass
class _Read:
    """What was found in a paragraph besides its text."""

    text: Text = field(default_factory=Text)
    hidden: Text = field(default_factory=Text)
    drawings: list[tuple[Entry, RemovedReason | None]] = field(default_factory=list)
    boxes: list[Element] = field(default_factory=list)  # text boxes' contents
    footnotes: list[tuple[str, Element]] = field(default_factory=list)  # mark, its note
    watermark: str = ""
    half_points: int = 0  # the size of its first letters
    bold: bool = True  # all of it


@dataclass(frozen=True)
class _Look:
    size: float
    bold: bool


def read_document(
    package: Package, main: str, root: Element, image_dir: Path, name: str, check: Check
) -> Outline:
    """Read the document ``root`` (part ``main``). ``check`` is called now and then, and may
    raise to stop."""
    return _Reader(package, main, image_dir, name, check).read(root)


class _Reader:
    def __init__(
        self, package: Package, main: str, image_dir: Path, name: str, check: Check
    ) -> None:
        self._package = package
        self._main = main
        self._part = main  # the part being read: links are looked up in it
        self._name = name
        self._check = check
        self._pictures = Pictures(package, image_dir)
        self._styles = _Styles(self._linked("styles"))
        self._numbers = WordNumbers(self._linked("numbering"), self._styles.list_of)
        self._notes = {
            kind: {e.get("w:id", ""): e for e in _or_none(self._linked(f"{kind}s"))}
            for kind in ("footnote", "endnote")
        }
        self._note_count = 0
        self._blocks = 0
        self._entries: list[Entry] = []
        self._removed: list[Removed] = []
        self._looks: dict[int, _Look] = {}  # by id() of the entry
        self._contents: list[Entry] = []  # the table of contents being read

    def read(self, root: Element) -> Outline:
        body = child(root, "w:body")
        if body is None:
            raise OfficeError("damaged")
        self._read_blocks(body)
        self._end_contents()
        if not any(entry.kind == "title" for entry in self._entries):
            self._guess_titles()
        outline = Outline(name=self._name, slides=0)
        outline.chapter = self._take_chapter()
        above = self._margins(body, "w:headerReference", "header")
        below = self._margins(body, "w:footerReference", "footer")
        outline.entries = [*above, *self._entries, *below]
        outline.removed = self._removed
        return outline

    def _linked(self, kind: str) -> Element | None:
        part = self._package.linked(self._main, kind)
        return self._package.xml(part) if part is not None else None

    # Blocks: paragraphs and tables

    def _read_blocks(self, container: Iterable[Element], *, contents: bool = False) -> None:
        for element in container:
            self._blocks += 1
            if self._blocks % CHECK_EVERY == 0:
                self._check()
            if element.tag == "w:p":
                self._read_paragraph(element, contents=contents)
            elif element.tag == "w:tbl":
                self._read_table(element)
            elif element.tag == "w:sdt":
                gallery = value(element, "w:sdtPr", "w:docPartObj", "w:docPartGallery")
                inside = child(element, "w:sdtContent")
                self._read_blocks(
                    inside if inside is not None else (),
                    contents=contents or gallery == "Table of Contents",
                )
            elif element.tag in _WRAPPERS:
                self._read_blocks(element, contents=contents)

    def _read_paragraph(self, element: Element, *, contents: bool = False) -> None:
        properties = child(element, "w:pPr")
        styles = self._styles.chain(value(properties, "w:pStyle"))
        found = self._inline(element, styles)
        text, marks = found.text.finish()
        listed, level = False, 0
        list_id, list_level = _list_of(properties, styles)
        if list_id is not None:
            label = self._numbers.label(list_id, list_level)
            if label is not None:
                deeper = [int(m[1]) - 1 for style in styles if (m := _LIST_STYLE.match(style.name))]
                listed, level = True, max([list_level, *deeper])
                text, marks = with_label(label, text, marks)
        if text:
            entry = Entry("text", text_item(PAGE, text), marks, level=level, listed=listed)
            if contents or any(_TOC_STYLE.match(style.name) for style in styles):
                self._contents.append(entry)
            else:
                self._end_contents()
                depth = _title_level(properties, styles)
                if depth is not None:
                    entry.kind, entry.level, entry.listed = "title", depth, False
                size = found.half_points or self._styles.half_points
                self._looks[id(entry)] = _Look(size / 2, found.bold)
            self._entries.append(entry)
        for mark, note in found.footnotes:
            words = _words(self._inline(p, []) for p in note.iter() if p.tag == "w:p")
            if words:
                self._add(Entry("text", text_item(PAGE, f"{mark} {words}"), note=True), None)
        hidden, _ = found.hidden.finish()
        if hidden:
            self._add(Entry("text", text_item(PAGE, hidden)), "hidden_text")
        for entry, reason in found.drawings:
            self._add(entry, reason)
        for box in found.boxes:
            self._read_blocks(box)

    def _add(self, entry: Entry, reason: RemovedReason | None) -> None:
        self._end_contents()
        self._entries.append(entry)
        if reason is not None:
            self._removed.append(Removed(entry.item, reason))

    def _read_table(self, element: Element) -> None:
        self._end_contents()
        rows: list[list[str]] = []
        drawings: list[tuple[Entry, RemovedReason | None]] = []
        for row in _unwrapped(element, "w:tr"):
            cells: list[str] = []
            for cell in _unwrapped(row, "w:tc"):
                properties = child(cell, "w:tcPr")
                joined = child(properties, "w:vMerge")
                found = [self._inline(p, []) for p in _unboxed(cell)]
                under = joined is not None and joined.get("w:val", "continue") == "continue"
                cells.append("" if under else _words(found))
                cells += [""] * (number(value(properties, "w:gridSpan"), 1) - 1)
                drawings += [drawing for one in found for drawing in one.drawings]
            rows.append(cells)
        look = child(element, "w:tblPr", "w:tblLook")
        header = False
        if look is not None:
            first = look.get("w:firstRow")
            bits = look.get("w:val", "0")
            header = first in ("1", "true") if first is not None else bool(int(bits, 16) & 0x20)
        self._entries += table_entries(rows, header, PAGE, NO_BOX)
        for entry, reason in drawings:
            self._add(entry, reason)

    # Inside a paragraph

    def _inline(self, element: Element, styles: list[_Style]) -> _Read:
        found = _Read()
        self._read_inline(element, styles, found)
        return found

    def _read_inline(self, element: Element, styles: list[_Style], found: _Read) -> None:
        for e in element:
            if e.tag == "w:r":
                self._read_run(e, styles, found)
            elif e.tag == "m:oMath":
                found.text.add_formula(equation(e))
            elif e.tag == "m:oMathPara":
                self._read_inline(e, styles, found)
            elif e.tag == "w:sdt":
                inside = child(e, "w:sdtContent")
                if inside is not None:
                    self._read_inline(inside, styles, found)
            elif e.tag in _WRAPPERS:
                self._read_inline(e, styles, found)

    def _read_run(self, run: Element, styles: list[_Style], found: _Read) -> None:
        properties = child(run, "w:rPr")
        raised = value(properties, "w:vertAlign")
        script = {"superscript": Script.SUPER, "subscript": Script.SUB}.get(raised or "")
        font = value(properties, "w:rFonts", name="w:ascii")
        text = found.hidden if is_on(properties, "w:vanish") else found.text
        for e in run:
            if e.tag == "w:t":
                words = e.text or ""
                if words.strip() and text is found.text:
                    size = self._run_size(properties, styles)
                    found.half_points = found.half_points or size
                    found.bold = found.bold and _run_bold(properties, styles)
                text.add(words, script, font)
            elif e.tag in ("w:tab", "w:br", "w:cr", "w:ptab"):
                text.add(" ")
            elif e.tag == "w:noBreakHyphen":
                text.add("-")
            elif e.tag == "w:sym":
                code = int(e.get("w:char", "20"), 16)
                code += 0xF000 if code < 0x100 else 0
                text.add(chr(code), script, e.get("w:font"))
            elif e.tag == "w:ruby":  # the text, without the small reading above it
                base = child(e, "w:rubyBase")
                if base is not None:
                    self._read_inline(base, styles, found)
            elif e.tag in ("w:footnoteReference", "w:endnoteReference"):
                self._read_reference(e, found)
            elif e.tag in _DRAWN:
                self._read_drawing(e, found)
            elif e.tag == "mc:AlternateContent":
                branch = chosen(e, _DRAWN)
                for drawing in branch if branch is not None else ():
                    if drawing.tag in _DRAWN:
                        self._read_drawing(drawing, found)

    def _run_size(self, properties: Element | None, styles: list[_Style]) -> int:
        looks = [properties, *(style.run for style in styles)]
        sizes = (value(look, "w:sz") for look in looks)
        return number(next((s for s in sizes if s is not None), None), self._styles.half_points)

    def _read_reference(self, reference: Element, found: _Read) -> None:
        kind = "footnote" if reference.tag == "w:footnoteReference" else "endnote"
        note = self._notes[kind].get(reference.get("w:id", ""))
        if note is None:
            return
        self._note_count += 1
        mark = "".join(script_of(c, Script.SUPER) or c for c in str(self._note_count))
        found.text.add(mark)
        found.footnotes.append((mark, note))

    # Pictures, charts, SmartArt and text boxes

    def _read_drawing(self, drawing: Element, found: _Read) -> None:
        about = next((e for e in drawing.iter() if e.tag == "wp:docPr"), None)
        extent = next((e for e in drawing.iter() if e.tag == "wp:extent"), None)
        box = NO_BOX
        if extent is not None:
            box = (0.0, 0.0, points(extent.get("cx")), points(extent.get("cy")))
        self._read_drawn(drawing, about, box, found)

    def _read_drawn(self, element: Element, about: Element | None, box: Box, found: _Read) -> None:
        for e in element:
            if e.tag == "w:txbxContent":
                found.boxes.append(e)
            elif e.tag == "pic:pic":
                own = child(e, "pic:nvPicPr", "pic:cNvPr")
                _, part = blip_part(self._package, self._part, e)
                alt = alt_text(about) or alt_text(own)
                decorative = is_decorative(about) or is_decorative(own)
                found.drawings.append(
                    self._pictures.entry(part, PAGE, box, alt, decorative=decorative)
                )
            elif e.tag == "v:imagedata":  # the old way, and what an embedded object looks like
                link = self._package.links(self._part).get(e.get("r:id", ""))
                part = link.target if link is not None and not link.external else None
                alt = " ".join((element.get("alt") or "").split())
                size = _css_box(element.get("style", ""))
                found.drawings.append(self._pictures.entry(part, PAGE, size, alt))
            elif e.tag == "v:textpath":
                found.watermark = " ".join((e.get("string") or "").split())
            elif e.tag == "c:chart":
                entry = chart_entry(
                    self._package, self._part, e.get("r:id", ""), PAGE, NO_BOX, alt_text(about)
                )
                found.drawings.append((entry, "unsupported"))
            elif e.tag == "dgm:relIds":
                lines = diagram_lines(self._package, self._part, e.get("r:dm", ""))
                for i, (level, text) in enumerate(lines):
                    item = text_item(PAGE, text)
                    entry = Entry("text", item, level=level, listed=True, first=i == 0)
                    found.drawings.append((entry, None))
            elif e.tag == "mc:AlternateContent":
                branch = chosen(e, frozenset({"wps:wsp", "wpg:wgp", "pic:pic"}))
                if branch is not None:
                    self._read_drawn(branch, about, box, found)
            else:
                self._read_drawn(e, about, box, found)

    # What is not content

    def _end_contents(self) -> None:
        """The table of contents being read is over: one item, with the title right above it."""
        found, self._contents = self._contents, []
        if not found:
            return
        at = next(i for i, entry in enumerate(self._entries) if entry is found[0])
        if at > 0 and _is_contents_title(self._entries[at - 1]):
            found.insert(0, self._entries[at - 1])
        items = [entry.item for entry in found]
        self._removed.append(Removed(items[0], "table_of_contents", tuple(items[1:])))

    def _margins(
        self, body: Element, reference: str, reason: Literal["header", "footer"]
    ) -> list[Entry]:
        """The headers or the footers of every section, each different line once, flagged."""
        links = self._package.links(self._main)
        parts: list[str] = []
        for e in body.iter():
            link = links.get(e.get("r:id", "")) if e.tag == reference else None
            if link is not None and link.target not in parts:
                parts.append(link.target)
        entries: list[Entry] = []
        seen: set[str] = set()

        def add(entry: Entry, why: RemovedReason) -> None:
            key = entry.item.digest if isinstance(entry.item, Image) else entry.text
            if key and key not in seen:
                seen.add(key)
                entries.append(entry)
                self._removed.append(Removed(entry.item, why))

        for part in parts:
            root = self._package.xml(part)
            self._part = part
            for p in _unboxed(root):
                found = self._inline(p, [])
                text, marks = found.text.finish()
                paged = bool(_PAGE_FIELD.search(_field_codes(p)))
                if text:
                    entry = Entry("text", text_item(PAGE, text), marks)
                    add(entry, "page_number" if paged else reason)
                if found.watermark:
                    add(Entry("text", text_item(PAGE, found.watermark)), "watermark")
                for entry, own in found.drawings:
                    add(entry, own or "repeated_image")
        self._part = self._main
        return entries

    # Titles

    def _guess_titles(self) -> None:
        """No heading style anywhere: short lines that are bold, or larger than most of the
        text, are the titles, the larger ones above the smaller."""
        config = BuildConfig()
        flagged = {id(i) for r in self._removed for i in r.items}
        lines = [e for e in self._entries if id(e) in self._looks and id(e.item) not in flagged]
        letters: Counter[float] = Counter()
        for entry in lines:
            letters[self._looks[id(entry)].size] += len(entry.text)
        if not letters:
            return
        usual = letters.most_common(1)[0][0]
        found = [
            entry
            for entry in lines
            if not entry.listed
            and len(entry.text.split()) <= config.title_max_words
            and not _SENTENCE_END.search(entry.text)
            and (
                self._looks[id(entry)].bold
                or self._looks[id(entry)].size > usual + _TITLE_SIZE_STEP
            )
            and self._looks[id(entry)].size >= usual
        ]
        if len(found) > _MAX_TITLE_SHARE * len(lines):
            return
        sizes = sorted({self._looks[id(entry)].size for entry in found}, reverse=True)
        for entry in found:
            entry.kind = "title"
            entry.level = sizes.index(self._looks[id(entry)].size) + 1

    def _take_chapter(self) -> Entry | None:
        """The title that names the note: the first in the "Title" style, else the first title
        if no other is on its level or above. It is taken out of the entries."""
        titles = [entry for entry in self._entries if entry.kind == "title"]
        if not titles:
            return None
        chapter = next((entry for entry in titles if entry.level == 0), None)
        if chapter is None:
            first = titles[0]
            if any(entry.level <= first.level for entry in titles[1:]):
                return None
            chapter = first
        self._entries = [entry for entry in self._entries if entry is not chapter]
        for entry in titles:
            entry.level = max(entry.level, 1)  # a second "Title" is an ordinary title
        return chapter


# --- Helpers ---------------------------------------------------------------------------


def _or_none(element: Element | None) -> Iterable[Element]:
    """Its children, or none if it is not there."""
    return element if element is not None else ()


def _title_level(properties: Element | None, styles: list[_Style]) -> int | None:
    """0 for the "Title" style, 1 to 9 for a heading, None for other text."""
    own = value(properties, "w:outlineLvl")
    if own is not None:
        return number(own) + 1 if number(own, 9) < 9 else None
    for style in styles:
        if style.name == "title":
            return 0
        if match := _HEADING.match(style.name):
            return int(match[1])
        level = value(style.paragraph, "w:outlineLvl")
        if level is not None:
            return number(level) + 1 if number(level, 9) < 9 else None
    return None


def _list_of(properties: Element | None, styles: list[_Style]) -> tuple[str | None, int]:
    """The list a paragraph is in, by itself or through its style, and its level there."""
    list_id: str | None = None
    level: str | None = None
    for look in [properties, *(style.paragraph for style in styles)]:
        list_id = list_id or value(look, "w:numPr", "w:numId")
        level = level or value(look, "w:numPr", "w:ilvl")
        if list_id is not None and level is not None:
            break
    return list_id, number(level)


def _run_bold(properties: Element | None, styles: list[_Style]) -> bool:
    for look in [properties, *(style.run for style in styles)]:
        if child(look, "w:b") is not None:
            return is_on(look, "w:b")
    return False


def _words(paragraphs: Iterable[_Read]) -> str:
    """Several paragraphs' text on one line."""
    return " ".join(text for p in paragraphs if (text := p.text.finish()[0]))


def _unwrapped(element: Iterable[Element], name: str) -> Iterator[Element]:
    """A table's rows or a row's cells, also those inside content controls or insertions."""
    for e in element:
        if e.tag == name:
            yield e
        elif e.tag == "w:sdt":
            yield from _unwrapped(_or_none(child(e, "w:sdtContent")), name)
        elif e.tag in _WRAPPERS:
            yield from _unwrapped(e, name)


def _unboxed(root: Element | None) -> Iterator[Element]:
    """Every paragraph of a header, a footer or a cell, those in tables and text boxes too; of two
    versions of one text box, only the newer."""
    for e in _or_none(root):
        if e.tag == "mc:Fallback":
            continue
        if e.tag == "w:p":
            yield e
        yield from _unboxed(e)


def _field_codes(paragraph: Element) -> str:
    codes = [e.text or "" for e in paragraph.iter() if e.tag == "w:instrText"]
    codes += [e.get("w:instr", "") for e in paragraph.iter() if e.tag == "w:fldSimple"]
    return " ".join(codes)


def _is_contents_title(entry: Entry) -> bool:
    words = " ".join(re.findall(r"\w+", entry.text.casefold()))
    return entry.kind in ("title", "text") and words in CleanConfig().toc_titles


def _css_box(style: str) -> Box:
    sizes = {m[1]: float(m[2]) * _CSS_POINTS[m[3] or ""] for m in _CSS_SIZE.finditer(style)}
    return (0.0, 0.0, sizes.get("width", 0.0), sizes.get("height", 0.0))
