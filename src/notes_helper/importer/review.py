"""Restore removed items while the student reviews an import. Must not import Qt.

A restored item is put back on its page and the whole tree is built again, so it lands
exactly where it would have been had it never been removed: its paragraph, its title, its
parent all follow the usual rules of ``build.py``. Where it goes on its page:

- An item the cleaner removed (a header, a page number, a table of contents) goes back to
  its place in the page's reading order as the extractor found it.
- An item the extractor removed itself (hidden text, a covered or decorative picture) was
  never in that order. It goes after the kept item it follows in the reading order of the
  page with it added; the order of the other items is not changed.
- A badge or card panel the builder flagged is still on its page; restoring it only tells
  the builder to keep it.

Restoring can be undone ("Remove again"). Nothing here touches files or the database.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace

from notes_helper.importer.build import BuildResult, DraftNode, build_tree
from notes_helper.importer.extract import in_reading_order
from notes_helper.importer.items import (
    BuildConfig,
    ExtractConfig,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
)


class Review:
    """The tree of an import under review, and the items left out of it.

    ``extracted`` is what ``extract()`` returned and ``cleaned`` what ``clean()`` made of
    it. Removed items are told apart by the identity of their ``item``, which stays the
    same however often the tree is built again.
    """

    def __init__(
        self,
        extracted: ExtractResult,
        cleaned: ExtractResult,
        *,
        build_config: BuildConfig | None = None,
        extract_config: ExtractConfig | None = None,
    ) -> None:
        self._extracted = extracted
        self._cleaned = cleaned
        self._build_config = build_config
        self._extract_config = extract_config or ExtractConfig()
        self._built = build_tree(cleaned, build_config)
        # Every item ever left out, restored or not, by page. Grows if restoring one item
        # makes the builder flag another (a line restored onto a plain panel).
        self._removed: list[Removed] = list(self._built.removed)
        self._restored: set[int] = set()  # id() of the restored items
        self._left_out: set[int] = {id(r.item) for r in self._built.removed}

    @property
    def pages(self) -> tuple[Page, ...]:
        """The pages as extracted, with every item drawn on them."""
        return self._extracted.pages

    @property
    def built(self) -> BuildResult:
        """The tree as it stands, and what is left out of it now."""
        return self._built

    @property
    def nodes(self) -> tuple[DraftNode, ...]:
        return self._built.nodes

    @property
    def removed(self) -> tuple[Removed, ...]:
        """Every item the import left out, restored ones too, by page."""
        return tuple(self._removed)

    @property
    def left_out(self) -> tuple[Removed, ...]:
        """The items still left out: not saved with the note."""
        return tuple(r for r in self._removed if id(r.item) in self._left_out)

    def is_restored(self, removed: Removed) -> bool:
        """True if the item is in the tree now."""
        return id(removed.item) not in self._left_out

    def can_remove_again(self, removed: Removed) -> bool:
        """True if the student restored the item, so restoring it can be undone. (An item
        that came back only because of another restore cannot be removed on its own.)"""
        return id(removed.item) in self._restored

    def restore(self, removed: Removed) -> DraftNode | None:
        """Put ``removed`` back in the tree; return the node now holding it, if any."""
        if id(removed.item) not in self._restored:
            self._restored.add(id(removed.item))
            self._rebuild()
        return self.node_for(removed.item)

    def restore_all(self, items: Iterable[Removed]) -> None:
        """Restore every one of ``items`` at once (one rebuild): the import's cleanup
        toggles that are off keep those items, still listed so they can be removed again."""
        new = {id(r.item) for r in items} - self._restored
        if new:
            self._restored |= new
            self._rebuild()

    def remove_again(self, removed: Removed) -> None:
        """Undo ``restore(removed)``."""
        if id(removed.item) in self._restored:
            self._restored.discard(id(removed.item))
            self._rebuild()

    def remove_all_again(self, items: Iterable[Removed]) -> None:
        """Undo the restore of every one of ``items`` at once (one rebuild). Those that were
        not restored themselves stay as they are (see ``can_remove_again``)."""
        gone = {id(r.item) for r in items} & self._restored
        if gone:
            self._restored -= gone
            self._rebuild()

    def node_for(self, item: Item) -> DraftNode | None:
        """The node made from ``item`` (compared by identity), or None."""
        for top in self._built.nodes:
            for node in top.walk():
                if any(source is item for source in node.sources):
                    return node
        return None

    def _rebuild(self) -> None:
        chosen = [r for r in self._removed if id(r.item) in self._restored]
        pages = restore_pages(self._extracted, self._cleaned, chosen, self._extract_config)
        still_out = tuple(r for r in self._cleaned.removed if id(r.item) not in self._restored)
        keep = [item for r in chosen for item in r.items if isinstance(item, Image)]
        self._built = build_tree(
            ExtractResult(pages=pages, removed=still_out), self._build_config, keep=keep
        )
        known = {id(r.item) for r in self._removed}
        new = [r for r in self._built.removed if id(r.item) not in known]
        if new:
            self._removed = sorted([*self._removed, *new], key=lambda r: r.page)
        self._left_out = {id(r.item) for r in self._built.removed}


def restore_pages(
    extracted: ExtractResult,
    cleaned: ExtractResult,
    restored: Iterable[Removed],
    config: ExtractConfig | None = None,
) -> tuple[Page, ...]:
    """The cleaned pages with the items of ``restored`` put back where they belong (see the
    module docstring). Pages with nothing restored are returned unchanged."""
    config = config or ExtractConfig()
    back: dict[int, list[Item]] = {}
    for removed in restored:
        back.setdefault(removed.page, []).extend(removed.items)
    originals = {page.number: page for page in extracted.pages}
    pages: list[Page] = []
    for page in cleaned.pages:
        items = back.get(page.number)
        if not items:
            pages.append(page)
            continue
        on_page = [i for i in items if not any(i is k for k in page.items)]  # a kept badge
        original = originals[page.number].items if page.number in originals else ()
        pages.append(replace(page, items=_place(page.items, on_page, original, config)))
    return tuple(pages)


def _place(
    kept: Sequence[Item],
    restored: Sequence[Item],
    original: Sequence[Item],
    config: ExtractConfig,
) -> tuple[Item, ...]:
    index = {id(item): i for i, item in enumerate(original)}
    # The cleaner only takes items away, so the kept items are in the original order too.
    seq = sorted(
        [*kept, *(i for i in restored if id(i) in index)],
        key=lambda item: index.get(id(item), -1),
    )
    for item in (i for i in restored if id(i) not in index):
        flow = [*seq, item]
        order = in_reading_order(
            [i for i in flow if isinstance(i, Line)],
            [i for i in flow if isinstance(i, Image)],
            config,
        )
        at = next(k for k, i in enumerate(order) if i is item)
        before = order[at - 1] if at > 0 else None
        seq.insert(0 if before is None else _position(seq, before) + 1, item)
    return tuple(seq)


def _position(seq: Sequence[Item], item: Item) -> int:
    return next(k for k, i in enumerate(seq) if i is item)
