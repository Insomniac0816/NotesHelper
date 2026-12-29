"""Links between notes (task 9.9). Must not import Qt.

A link is a mark (``core.marks.Link``) that holds the id of the row it leads to: a chapter, a
heading or a block, of any note. The text under it is that row's title as it is now, so the row
stays plain text to everything else (search, study mode, export). When the title changes:

- in the same note, the links to it change in the same undo step (``follow_titles``);
- in other notes, ``Repository.save_tree`` changes them as the note is saved;
- in what is kept aside (a draft, a version, an undo history), as it is read again
  (``refreshed``).

A row that is gone leaves its links with the last title they had: they are shown as broken, and
are links again once undo or an older version brings the row back. A title that was emptied
leaves its links as they are too, for a link needs a text.

Two rows may link to each other. A change is passed on once through each row, so it ends.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core import marks as fmt
from notes_helper.core.marks import Link, Mark, Marks, link_marks
from notes_helper.core.model import Node, NodeType
from notes_helper.core.tree import Tree, set_texts

LINKABLE: Final = frozenset({NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK})
"""What a link can be made to. A row that is changed into a line later keeps its links."""

LINK_LABEL: Final = "Link"  # the undo step
OPENERS: Final = ("[[", "\u3010\u3010")  # the second as Microsoft Pinyin types it
NOWHERE: Final = 0  # the target of a link that can never lead anywhere: no row has this id
MAX_TITLE: Final = 100
CHOICES: Final = 6  # rows listed for each group: this note, this notebook, other notebooks
FIRST_LOOK: Final = 12  # with nothing typed: the rows shared out among the notebook's notes
SNIPPET_BEFORE: Final = 40  # characters kept before the link in the list of backlinks


@dataclass(frozen=True)
class LinkTarget:
    """A row a link leads to, or can be made to."""

    node_id: int
    title: str
    note_id: int
    note: str  # its title
    notebook_id: int
    notebook: str


@dataclass(frozen=True)
class Backlink:
    """A row with a link to another one, as the list under that one shows it."""

    node_id: int
    note_id: int
    note: str
    notebook_id: int
    notebook: str
    before: str
    title: str  # the link's own text
    after: str


def title_of(node: Node) -> str:
    """A row's text as links to it show it: one line, not too long. Empty: links keep the
    title they have."""
    if node.type in (NodeType.TABLE, NodeType.EQUATION):
        return ""  # its content is no text to read
    return short_title(node.content)


def short_title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= MAX_TITLE else line[: MAX_TITLE - 1].rstrip() + "\u2026"


def targets_of(marks: Iterable[Mark]) -> set[int]:
    return {m.format.target for m in marks if isinstance(m.format, Link)}


def outside_targets(nodes: Collection[Node]) -> set[int]:
    """The rows links in ``nodes`` lead to that are not among ``nodes``."""
    found = {target for node in nodes if node.marks for target in targets_of(node.marks)}
    return found - {node.id for node in nodes} if found else found


def repointed(marks: Marks, ids: Mapping[int, int]) -> Marks:
    """``marks`` with links to a row that has a new id (old id: new id) leading there."""
    if not any(isinstance(m.format, Link) and m.format.target in ids for m in marks):
        return marks
    return tuple(
        replace(m, format=Link(ids.get(m.format.target, m.format.target)))
        if isinstance(m.format, Link)
        else m
        for m in marks
    )


def retitled(content: str, marks: Marks, titles: Mapping[int, str]) -> tuple[str, Marks]:
    """A row's text and marks with its links showing ``titles`` (by target). The rest of the
    text, and every format, stays."""
    for start, end, target in reversed(link_marks(marks)):
        title = titles.get(target, "")
        if not title or content[start:end] == title:
            continue
        shift = len(title) - (end - start)

        def moved(at: int, *, is_end: bool, s: int = start, e: int = end, by: int = shift) -> int:
            if at <= s:
                return at
            if at >= e:
                return at + by
            return e + by if is_end else s  # a format on a part of the title: on all of it

        marks = tuple(
            Mark(moved(m.start, is_end=False), moved(m.end, is_end=True), m.format) for m in marks
        )
        content = content[:start] + title + content[end:]
    return content, fmt.normalise(marks, len(content))


def refreshed(node: Node, found: Mapping[int, LinkTarget]) -> Node:
    """``node`` with its links as the rows ``found`` are now: under their new id, if they came
    back with one, and with their title."""
    if targets_of(node.marks).isdisjoint(found):
        return node
    marks = repointed(node.marks, {old: target.node_id for old, target in found.items()})
    titles = {target.node_id: target.title for target in found.values()}
    content, marks = retitled(node.content, marks, titles)
    return replace(node, content=content, marks=marks)


def holders(nodes: Iterable[Node]) -> dict[int, list[int]]:
    """The rows with a link, by the row it leads to, in the order of ``nodes``."""
    found: dict[int, list[int]] = {}
    for node in nodes:
        if node.marks:
            for target in dict.fromkeys(target for _, _, target in link_marks(node.marks)):
                found.setdefault(target, []).append(node.id)
    return found


def follow_titles(before: Tree, after: Tree) -> Tree:
    """``after``, an edit of ``before``, with its links to the rows whose text changed showing
    their new title. The rows edited are left as the edit made them."""
    linked = holders(after.walk())
    if not linked:
        return after
    edited: set[int] = set()
    todo: list[int] = []
    for node in after.walk():
        old = before.get(node.id)
        if old is not None and old is not node and old.content != node.content:
            edited.add(node.id)
        if node.id in linked and (old is None or old.content != node.content):
            todo.append(node.id)
        if old is None and node.marks:  # pasted: a title may have changed since it was copied
            todo += [t for t in targets_of(node.marks) if t in after]
    texts: dict[int, tuple[str, Marks]] = {}
    done: set[int] = set()
    while todo:
        target = todo.pop()
        if target in done:
            continue
        done.add(target)
        node = after[target]
        if target in texts:
            node = replace(node, content=texts[target][0])
        titles = {target: title_of(node)}
        for holder in linked.get(target, ()):
            if holder in edited or holder == target:
                continue
            content, marks = texts.get(holder, (after[holder].content, after[holder].marks))
            new = retitled(content, marks, titles)
            if new[0] != content:
                texts[holder] = new
                todo.append(holder)
    return set_texts(after, texts)


def sound_links(nodes: Sequence[Node], tree: Tree, *, same_note: bool) -> tuple[Node, ...]:
    """Pasted ``nodes`` without the links that cannot be right. A row that was not saved yet
    when it was copied had an id for that edit alone (negative): such a link holds only in the
    same note, while a row of that id and title is there."""
    pasted = {node.id: node for node in nodes}

    def sound(node: Node, start: int, end: int, target: int) -> bool:
        if target >= 0:
            return True
        row = pasted.get(target) or (tree[target] if same_note and target in tree else None)
        return row is not None and title_of(row) == node.content[start:end]

    def checked(node: Node) -> Node:
        bad = {
            Mark(start, end, Link(target))
            for start, end, target in link_marks(node.marks)
            if not sound(node, start, end, target)
        }
        return replace(node, marks=tuple(m for m in node.marks if m not in bad)) if bad else node

    return tuple(checked(node) for node in nodes)


# Making a link


def typed_opener(text: str, at: int) -> int | None:
    """Where the brackets start if ``[[`` was just typed, ``at`` being the place after it."""
    return at - 2 if at >= 2 and text[at - 2 : at] in OPENERS else None


def with_link(
    text: str, marks: Marks, start: int, end: int, target: int, title: str
) -> tuple[str, Marks]:
    """``[start, end)`` of a row (the brackets and what was typed after them) turned into a
    link to ``target``."""
    if not title:
        return text, marks
    moved = title + text[end:]
    shift = len(title) - (end - start)
    kept = [
        Mark(
            m.start if m.start <= start else max(m.start + shift, start + len(title)),
            m.end if m.end <= start else m.end + shift if m.end >= end else start,
            m.format,
        )
        for m in marks
    ]
    kept = [m for m in kept if m.end > m.start]
    new = text[:start] + moved
    return new, fmt.normalise((*kept, Mark(start, start + len(title), Link(target))), len(new))


def fits(query: str, title: str, note: str) -> bool:
    """Whether a row is one the student may mean: each word typed is in its title, or in the
    title of its note."""
    where = f"{title} {note}".casefold()
    return all(word in where for word in query.casefold().split())


def _better(query: str, title: str) -> int:
    """0 for a title that starts with what was typed, 1 for one that has it, 2 for the rest."""
    query, title = " ".join(query.casefold().split()), title.casefold()
    return 0 if title.startswith(query) else 1 if query in title else 2


@dataclass(frozen=True)
class Choices:
    """The rows of one group of the list, and how many more there are that fit."""

    targets: tuple[LinkTarget, ...] = ()
    more: int = 0


def best(found: Iterable[LinkTarget], query: str, total: int | None = None) -> Choices:
    """The best of ``found``, those of the same worth as they came. ``total``: how many fit, if
    ``found`` is not all of them."""
    ordered = sorted(found, key=lambda target: _better(query, target.title))
    shown = tuple(ordered[:CHOICES])
    return Choices(shown, (len(ordered) if total is None else total) - len(shown))


def from_each_note(found: Sequence[LinkTarget]) -> Choices:
    """With nothing typed: the first rows of every note, note by note, so that one long note
    does not hide the others. Fewer of each the more notes there are, but at least one."""
    notes: dict[int, list[LinkTarget]] = {}
    for target in found:
        notes.setdefault(target.note_id, []).append(target)
    share = max(1, min(CHOICES, FIRST_LOOK // max(len(notes), 1)))
    shown = tuple(target for rows in notes.values() for target in rows[:share])
    return Choices(shown, len(found) - len(shown))


def choices_in(tree: Tree, query: str, place: LinkTarget, skip: int | None = None) -> Choices:
    """The rows of the open note to link to. ``place``: its note and notebook (the rest is
    not used); ``skip``: the row the link goes in."""
    return best(
        (
            replace(place, node_id=node.id, title=title)
            for node in tree.walk()
            if node.type in LINKABLE
            and node.id != skip
            and (title := title_of(node))
            and fits(query, title, place.note)
        ),
        query,
    )


# Backlinks


def snippet(content: str, marks: Marks, target: int) -> tuple[str, str, str]:
    """A row's text around its first link to ``target``: before, the link's text, after. Cut at
    the front if it is long, so the link is seen."""
    for start, end, to in link_marks(marks):
        if to == target:
            before = content[:start].replace("\n", " ").lstrip()
            if len(before) > SNIPPET_BEFORE:
                before = "\u2026" + before[-SNIPPET_BEFORE:].lstrip()
            return before, content[start:end], content[end:].replace("\n", " ").rstrip()
    return "", "", ""


def backlinks_in(nodes: Sequence[Node], place: LinkTarget) -> dict[int, tuple[Backlink, ...]]:
    """The links inside the open note, by the row they lead to, in reading order. ``place``:
    see ``choices_in``."""
    linked = holders(nodes)
    if not linked:
        return {}
    by_id = {node.id: node for node in nodes}
    return {
        target: tuple(
            Backlink(
                holder,
                place.note_id,
                place.note,
                place.notebook_id,
                place.notebook,
                *snippet(by_id[holder].content, by_id[holder].marks, target),
            )
            for holder in rows
        )
        for target, rows in linked.items()
        if target in by_id
    }


def place_name(notebook: str, note: str) -> str:
    """Where a row of another notebook is."""
    return f"{notebook} \u203a {note}"


def count_text(count: int) -> str:
    return "1 link" if count == 1 else f"{count:,} links"


BROKEN_TEXT: Final = "This heading was deleted. Undo or an older version brings it back"
