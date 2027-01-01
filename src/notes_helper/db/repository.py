"""Reading and writing notebooks, notes and nodes.

This is storage only. Tree rules (moving a subtree, promoting children, undo) belong
in ``notes_helper.core``; the one rule enforced here as a safety net is that a node
can never become its own ancestor.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from enum import Enum, auto
from itertools import count
from typing import Any, Final

from notes_helper.core.bin import BinItem, BinKind
from notes_helper.core.board import (
    Board,
    BoardDraft,
    BoardInfo,
    PlacedRow,
    board_from,
    card_name,
)
from notes_helper.core.flashcards import CardRow, Grade, Memory, Phase
from notes_helper.core.links import (
    CHOICES,
    LINKABLE,
    Backlink,
    Choices,
    LinkTarget,
    best,
    from_each_note,
    outside_targets,
    refreshed,
    repointed,
    retitled,
    short_title,
    snippet,
    title_of,
)
from notes_helper.core.marks import Marks, from_json, to_json
from notes_helper.core.model import (
    CENTRE,
    CoverImage,
    GraphPlane,
    Node,
    NodeType,
    Note,
    Notebook,
    NotebookSummary,
    NoteDraft,
    SavedGraph,
    Style,
    Tag,
    TreeNode,
    normalise_card_colour,
    normalise_cover,
    normalise_focus,
    normalise_font,
    normalise_initials,
)
from notes_helper.core.note_search import (
    PER_NOTE,
    RESULT_LIMIT,
    FoundNote,
    FoundNotes,
    FoundRow,
    says_more,
    very_short,
)
from notes_helper.core.table import node_text
from notes_helper.core.tags import TAG_COLOUR_NAMES, find_tag, tag_name
from notes_helper.core.tree import Tree, TreeCycleError
from notes_helper.core.versions import (
    BEFORE_EDIT_NAME,
    NoteVersion,
    Retention,
    format_time,
    parse_time,
    versions_to_keep,
)

_NOW: Final = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
_NOTEBOOK_COLUMNS: Final = (  # Notebook
    "id, name, cover, created_at, updated_at, cover_x, cover_y, card_colour, pinned_at, initials,"
    " font"
)
_DEFAULT_STYLE: Final = Style()
# What storing a note can raise: the database (a full disk, a locked or damaged file) or a
# tree that does not fit the note stored. The edit is then kept (task 8.29).
SAVE_ERRORS: Final = (sqlite3.Error, OSError, ValueError, LookupError)
_VERSION_COLUMNS: Final = (
    "id, note_id, created_at, name, json_extract(data, '$.title'),"
    " restored_from_at, restored_from_name"  # NoteVersion
)
# The same with no title, which is inside ``data``: reading that takes a while for a long note
# with many versions, so what does not show titles asks for these (task 9.17).
_VERSION_DATES: Final = _VERSION_COLUMNS.replace("json_extract(data, '$.title')", "''")
_NODE_COLUMNS: Final = (
    "id, note_id, parent_id, position, type, content, style, source_page, image_path, marks, graph"
)


# For a query on ``notes``: leaves out the ones that hold a board (task 8.11).
_NOT_A_BOARD: Final = "notes.id NOT IN (SELECT note_id FROM boards)"
# For a query on ``notes``: leaves out what is in the bin, by itself or with its notebook (task
# 10.2). Every query that shows something to the student needs it.
_IN_USE: Final = (
    "(notes.deleted_at IS NULL AND notes.notebook_id NOT IN"
    " (SELECT id FROM notebooks WHERE deleted_at IS NOT NULL))"
)
# For a query on something with a ``note_id``: only what belongs to a board.
_STEPS_BETWEEN_CHECKS: Final = 20_000  # of SQLite: about a millisecond
_ON_A_BOARD: Final = "note_id IN (SELECT note_id FROM boards)"
# For a query on ``nodes``: the rows that are flashcards (written as in the index of migration
# 17, or SQLite does not use it).
_IS_CARD: Final = "json_extract(style, '$.card') = 1"
_MEMORY_COLUMNS: Final = (  # Memory
    "phase, step, stability, difficulty, due, last_review, first_review, lapses"
)
# Every row that is, or was, the card of a row: it has a new id each time it comes back.
_SAME_CARD: Final = (
    "SELECT same.node_id FROM card_rows AS same JOIN card_rows AS this"
    " ON this.card_id = same.card_id WHERE this.node_id = ?"
)
CARD_TEXT_LENGTH: Final = 400  # of a card in the Card box's list, which its search reads too
_SAVED_GRAPH_COLUMNS: Final = "id, name, graph, created_at, updated_at"  # SavedGraph


_BOARD_QUERY: Final = (  # BoardInfo
    "SELECT notes.id, notes.notebook_id, notes.title,"
    " (SELECT COUNT(*) FROM nodes WHERE nodes.note_id = notes.id), notes.updated_at"
    " FROM boards JOIN notes ON notes.id = boards.note_id"
)


class _Unset(Enum):
    UNSET = auto()


UNSET: Final = _Unset.UNSET
"""Default for ``update_*`` arguments: leave this field as it is."""


class NotFoundError(LookupError):
    """No row with the given id."""


class DuplicateTagError(ValueError):
    """Another tag already has this name, ignoring case (task 8.15)."""


def _node(row: tuple[Any, ...]) -> Node:
    id_, note_id, parent_id, position, type_, content, style, source_page, *rest = row
    image_path, marks, graph = rest
    return Node(
        id=id_,
        note_id=note_id,
        parent_id=parent_id,
        position=position,
        type=NodeType(type_),
        content=content,
        style=Style.from_json(style),
        source_page=source_page,
        image_path=image_path,
        marks=from_json(marks),
        graph=graph,
    )


def _memory(row: tuple[Any, ...]) -> Memory:
    phase, step, stability, difficulty, due, last, first, lapses = row
    return Memory(
        phase=Phase(phase),
        step=step,
        stability=stability,
        difficulty=difficulty,
        due=parse_time(due),
        last_review=parse_time(last),
        first_review=parse_time(first),
        lapses=lapses,
    )


def _memory_values(memory: Memory) -> tuple[object, ...]:
    return (
        int(memory.phase),
        memory.step,
        memory.stability,
        memory.difficulty,
        format_time(memory.due),
        format_time(memory.last_review),
        format_time(memory.first_review),
        memory.lapses,
    )


def _placed(node_id: int, row: tuple[Any, ...], *, deleted: bool) -> PlacedRow:
    note_id, title, type_, content, image_path, graph, source_page = row
    return PlacedRow(
        node_id,
        note_id,
        title,
        NodeType(type_),
        content,
        image_path,
        graph,
        source_page,
        deleted,
    )


def _node_to_dict(node: Node) -> dict[str, object]:
    data: dict[str, object] = {
        "id": node.id,
        "parent_id": node.parent_id,
        "position": node.position,
        "type": node.type.value,
        "content": node.content,
        "style": node.style.to_json(),
        "source_page": node.source_page,
        "image_path": node.image_path,
        "marks": to_json(node.marks),
    }
    if node.graph is not None:  # not in the others: versions before 8.10 have no such key
        data["graph"] = node.graph
    return data


def _node_from_dict(note_id: int, data: dict[str, Any]) -> Node:
    return Node(
        id=int(data["id"]),
        note_id=note_id,
        parent_id=None if data["parent_id"] is None else int(data["parent_id"]),
        position=int(data["position"]),
        type=NodeType(data["type"]),
        content=str(data["content"]),
        style=Style.from_json(str(data["style"])),
        source_page=None if data["source_page"] is None else int(data["source_page"]),
        image_path=None if data["image_path"] is None else str(data["image_path"]),
        marks=from_json(data.get("marks")),  # none in drafts and versions before 6.4
        graph=None if data.get("graph") is None else str(data["graph"]),
    )


class Repository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        if conn.isolation_level is not None:
            raise ValueError("Repository needs a connection from notes_helper.db.connect()")
        self._conn = conn
        self._savepoints = count()
        # What version pruning keeps (task 6.15): the app sets it from Settings.
        self.retention = Retention()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run the block as one transaction; roll it all back if it raises, or if it cannot
        be written at the end (a full disk). Nests."""
        name = f"sp{next(self._savepoints)}"
        self._conn.execute(f"SAVEPOINT {name}")
        try:
            yield
            self._conn.execute(f"RELEASE {name}")
        except BaseException:
            if self._conn.in_transaction:  # SQLite may have rolled it all back already
                self._conn.execute(f"ROLLBACK TO {name}")
                self._conn.execute(f"RELEASE {name}")
            raise

    # The clean-up at the start (db.cleanup)

    def hold_view(self) -> None:
        """Until ``release_view``, read the library as it is now, whatever other connections
        write. Only for a connection of its own, which must not write meanwhile."""
        self._conn.execute("BEGIN")
        self._conn.execute("SELECT COUNT(*) FROM notes").fetchone()  # the first read fixes it

    def release_view(self) -> None:
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        """Run the block as one transaction that no other connection can write during, not
        even between its first read and its first write."""
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._conn.execute("COMMIT")
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise

    def stop_when(self, stopped: Callable[[], bool]) -> None:
        """End a statement that is running once ``stopped()``, with an ``OperationalError``."""
        self._conn.set_progress_handler(stopped, _STEPS_BETWEEN_CHECKS)

    def close(self) -> None:
        self._conn.close()

    # Notebooks

    def create_notebook(
        self,
        name: str,
        cover: str | None = None,
        cover_focus: tuple[float, float] = CENTRE,
        card_colour: str | None = None,
        initials: str | None = None,
        font: str | None = None,
    ) -> Notebook:
        """``cover``: None or "" for the default, "color:#rrggbb" or a gallery file name.
        ``cover_focus``: the part of the picture kept in view (see ``Notebook``).
        ``card_colour``: the card's own colour, ``#rrggbb`` (task 7.9).
        ``initials``: the student's own, None to take them from the name (task 9.6).
        ``font``: the font of its notes, None for the Settings fonts (task 9.8)."""
        x, y = normalise_focus(cover_focus)
        cur = self._conn.execute(
            "INSERT INTO notebooks(name, cover, cover_x, cover_y, card_colour, initials, font)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                normalise_cover(cover),
                x,
                y,
                normalise_card_colour(card_colour),
                normalise_initials(initials),
                normalise_font(font),
            ),
        )
        return self._require_notebook(_lastrowid(cur))

    def get_notebook(self, notebook_id: int) -> Notebook | None:
        """The notebook; None if it is gone, or in the bin."""
        row = self._conn.execute(
            f"SELECT {_NOTEBOOK_COLUMNS} FROM notebooks WHERE id = ? AND deleted_at IS NULL",
            (notebook_id,),
        ).fetchone()
        return None if row is None else Notebook(*row)

    def list_notebooks(self) -> list[Notebook]:
        rows = self._conn.execute(
            f"SELECT {_NOTEBOOK_COLUMNS} FROM notebooks WHERE deleted_at IS NULL ORDER BY id"
        )
        return [Notebook(*row) for row in rows]

    def update_notebook(
        self,
        notebook_id: int,
        *,
        name: str | _Unset = UNSET,
        cover: str | _Unset | None = UNSET,
        cover_focus: tuple[float, float] | _Unset = UNSET,
        card_colour: str | _Unset | None = UNSET,
        initials: str | _Unset | None = UNSET,
        font: str | _Unset | None = UNSET,
    ) -> Notebook:
        if not isinstance(cover, _Unset):
            cover = normalise_cover(cover)
        if not isinstance(card_colour, _Unset):
            card_colour = normalise_card_colour(card_colour)
        if not isinstance(initials, _Unset):
            initials = normalise_initials(initials)
        if not isinstance(font, _Unset):
            font = normalise_font(font)
        x: float | _Unset = UNSET
        y: float | _Unset = UNSET
        if not isinstance(cover_focus, _Unset):
            x, y = normalise_focus(cover_focus)
        changes = {
            "name": name,
            "cover": cover,
            "cover_x": x,
            "cover_y": y,
            "card_colour": card_colour,
            "initials": initials,
            "font": font,
        }
        self._update("notebooks", notebook_id, changes, touch=True)
        return self._require_notebook(notebook_id)

    def set_pinned(self, notebook_id: int, pinned: bool) -> Notebook:
        """Bookmark the notebook, or remove its bookmark (task 8.14). Leaves ``updated_at``
        alone, so it does not move in the Last changed sort."""
        self._require_notebook(notebook_id)
        value = _NOW if pinned else "NULL"
        self._conn.execute(f"UPDATE notebooks SET pinned_at = {value} WHERE id = ?", (notebook_id,))
        return self._require_notebook(notebook_id)

    def delete_notebook(self, notebook_id: int) -> None:
        """Delete the notebook for good, with all its notes and their nodes. Their files are not
        touched: see ``notes_helper.db.files.delete_notebook()``."""
        self._delete("notebooks", notebook_id)

    def notebook_summaries(self) -> list[NotebookSummary]:
        """Every notebook with its number of notes and figures (image nodes), ordered by
        id. ``last_changed`` is the latest ``updated_at`` of the notebook and its notes. A
        board (task 8.11) is not a note there, but a change to it counts."""
        rows = self._conn.execute(
            "SELECT b.id, b.name, b.cover, b.created_at, b.updated_at, b.cover_x, b.cover_y,"
            " b.card_colour, b.pinned_at, b.initials, b.font,"
            f" (SELECT COUNT(*) FROM notes WHERE notebook_id = b.id AND deleted_at IS NULL"
            f"  AND {_NOT_A_BOARD}),"
            " (SELECT COUNT(*) FROM nodes JOIN notes ON notes.id = nodes.note_id"
            "  WHERE notes.notebook_id = b.id AND notes.deleted_at IS NULL"
            f"  AND nodes.type = 'image' AND {_NOT_A_BOARD}),"
            " MAX(b.updated_at,"
            "     COALESCE((SELECT MAX(updated_at) FROM notes WHERE notebook_id = b.id"
            "               AND deleted_at IS NULL), ''))"
            " FROM notebooks AS b WHERE b.deleted_at IS NULL ORDER BY b.id"
        )
        tags = self._tags_by_notebook()
        return [
            NotebookSummary(
                Notebook(*row[:11]),
                notes=row[11],
                figures=row[12],
                last_changed=row[13],
                tags=tuple(tags.get(row[0], ())),
            )
            for row in rows
        ]

    # Tags (task 8.15). None of these change a notebook's ``updated_at``.

    def list_tags(self) -> list[Tag]:
        """Every tag, by name ignoring case."""
        rows = self._conn.execute("SELECT id, name, colour FROM tags")
        return sorted((Tag(*row) for row in rows), key=lambda t: (t.name.casefold(), t.id))

    def create_tag(self, name: str, colour: str) -> Tag:
        """A new tag. Raises ``DuplicateTagError`` if the name is taken ignoring case, and
        ``ValueError`` for a blank name or an unknown colour."""
        clean = self._check_tag_name(name, None)
        cur = self._conn.execute(
            "INSERT INTO tags(name, colour) VALUES (?, ?)", (clean, _check_colour(colour))
        )
        return self._require_tag(_lastrowid(cur))

    def rename_tag(self, tag_id: int, name: str) -> Tag:
        clean = self._check_tag_name(name, tag_id)
        self._require_tag(tag_id)
        self._conn.execute("UPDATE tags SET name = ? WHERE id = ?", (clean, tag_id))
        return self._require_tag(tag_id)

    def recolour_tag(self, tag_id: int, colour: str) -> Tag:
        self._require_tag(tag_id)
        self._conn.execute(
            "UPDATE tags SET colour = ? WHERE id = ?", (_check_colour(colour), tag_id)
        )
        return self._require_tag(tag_id)

    def delete_tag(self, tag_id: int) -> None:
        """Delete the tag and take it off every notebook. No notebook is deleted."""
        self._delete("tags", tag_id)

    def tag_notebook_count(self, tag_id: int) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM notebook_tags JOIN notebooks ON notebooks.id = notebook_id"
            " WHERE tag_id = ? AND deleted_at IS NULL",
            (tag_id,),
        ).fetchone()
        return int(row[0])

    def notebook_tags(self, notebook_id: int) -> list[Tag]:
        """The notebook's tags, by name ignoring case."""
        return self._tags_by_notebook(notebook_id).get(notebook_id, [])

    def set_notebook_tag(self, notebook_id: int, tag_id: int, on: bool) -> None:
        """Put the tag on the notebook, or take it off."""
        self._require_notebook(notebook_id)
        self._require_tag(tag_id)
        if on:
            self._conn.execute(
                "INSERT OR IGNORE INTO notebook_tags(notebook_id, tag_id) VALUES (?, ?)",
                (notebook_id, tag_id),
            )
        else:
            self._conn.execute(
                "DELETE FROM notebook_tags WHERE notebook_id = ? AND tag_id = ?",
                (notebook_id, tag_id),
            )

    def _tags_by_notebook(self, notebook_id: int | None = None) -> dict[int, list[Tag]]:
        sql = (
            "SELECT nt.notebook_id, t.id, t.name, t.colour FROM notebook_tags AS nt"
            " JOIN tags AS t ON t.id = nt.tag_id"
        )
        params: tuple[int, ...] = ()
        if notebook_id is not None:
            sql += " WHERE nt.notebook_id = ?"
            params = (notebook_id,)
        found: dict[int, list[Tag]] = defaultdict(list)
        for row in self._conn.execute(sql, params):
            found[row[0]].append(Tag(*row[1:]))
        for tags in found.values():
            tags.sort(key=lambda t: (t.name.casefold(), t.id))
        return dict(found)

    def _check_tag_name(self, name: str, tag_id: int | None) -> str:
        clean = tag_name(name)
        if not clean:
            raise ValueError("a tag needs a name")
        other = find_tag(self.list_tags(), clean)
        if other is not None and other.id != tag_id:
            raise DuplicateTagError(f"there is already a tag called {other.name!r}")
        return clean

    def _require_tag(self, tag_id: int) -> Tag:
        row = self._conn.execute(
            "SELECT id, name, colour FROM tags WHERE id = ?", (tag_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no tag {tag_id}")
        return Tag(*row)

    # Cover gallery

    def add_cover_image(self, file_name: str, content_hash: str) -> CoverImage:
        self._conn.execute(
            "INSERT INTO cover_images(file_name, content_hash) VALUES (?, ?)",
            (file_name, content_hash),
        )
        image = self.get_cover_image(file_name)
        assert image is not None
        return image

    def get_cover_image(self, file_name: str) -> CoverImage | None:
        row = self._conn.execute(
            "SELECT file_name, content_hash, added_at FROM cover_images WHERE file_name = ?",
            (file_name,),
        ).fetchone()
        return None if row is None else CoverImage(*row)

    def find_cover_image(self, content_hash: str) -> CoverImage | None:
        """The gallery photo uploaded from a file with this content, if any."""
        row = self._conn.execute(
            "SELECT file_name, content_hash, added_at FROM cover_images WHERE content_hash = ?",
            (content_hash,),
        ).fetchone()
        return None if row is None else CoverImage(*row)

    def list_cover_images(self) -> list[CoverImage]:
        """Every gallery photo, newest first."""
        rows = self._conn.execute(
            "SELECT file_name, content_hash, added_at FROM cover_images"
            " ORDER BY added_at DESC, id DESC"
        )
        return [CoverImage(*row) for row in rows]

    def delete_cover_image(self, file_name: str) -> None:
        """Take a photo out of the gallery. Notebooks that used it go back to no cover
        (a trigger does it). The file itself is not touched."""
        cur = self._conn.execute("DELETE FROM cover_images WHERE file_name = ?", (file_name,))
        if cur.rowcount == 0:
            raise NotFoundError(f"no cover image {file_name!r}")

    # Notes

    def create_note(self, notebook_id: int, title: str, source_file: str | None = None) -> Note:
        """A new note, after the notebook's other notes."""
        cur = self._conn.execute(
            "INSERT INTO notes(notebook_id, title, source_file, position) VALUES (?, ?, ?,"
            " (SELECT COALESCE(MAX(position) + 1, 0) FROM notes WHERE notebook_id = ?))",
            (notebook_id, title, source_file, notebook_id),
        )
        return self._require_note(_lastrowid(cur))

    def get_note(self, note_id: int) -> Note | None:
        """The note; None if it is gone, or in the bin."""
        row = self._conn.execute(
            "SELECT id, notebook_id, title, source_file, created_at, updated_at"
            f" FROM notes WHERE id = ? AND {_IN_USE}",
            (note_id,),
        ).fetchone()
        return None if row is None else Note(*row)

    def list_notes(self, notebook_id: int) -> list[Note]:
        """The notebook's notes in their order, without its boards (``list_boards``)."""
        rows = self._conn.execute(
            "SELECT id, notebook_id, title, source_file, created_at, updated_at"
            f" FROM notes WHERE notebook_id = ? AND {_IN_USE} AND {_NOT_A_BOARD}"
            " ORDER BY position, id",
            (notebook_id,),
        )
        return [Note(*row) for row in rows]

    def note_ids(self, notebook_id: int | None = None) -> set[int]:
        """The id of every note in the library, or in a notebook: the boards' too, and of those
        in the bin."""
        rows = self._conn.execute(
            "SELECT id FROM notes WHERE ? IS NULL OR notebook_id = ?", (notebook_id, notebook_id)
        )
        return {row[0] for row in rows}

    def move_note(self, note_id: int, index: int) -> list[Note]:
        """Put a note at ``index`` (from 0, clamped) among its notebook's notes, and return
        them in their new order. The notebook counts as changed; the notes do not."""
        note = self._require_note(note_id)
        with self.transaction():
            order = [n.id for n in self.list_notes(note.notebook_id) if n.id != note_id]
            order.insert(min(max(index, 0), len(order)), note_id)
            self._conn.executemany(
                "UPDATE notes SET position = ? WHERE id = ?",
                [(position, nid) for position, nid in enumerate(order)],
            )
            self._conn.execute(
                f"UPDATE notebooks SET updated_at = {_NOW} WHERE id = ?", (note.notebook_id,)
            )
        return self.list_notes(note.notebook_id)

    def update_note(
        self,
        note_id: int,
        *,
        notebook_id: int | _Unset = UNSET,
        title: str | _Unset = UNSET,
        source_file: str | _Unset | None = UNSET,
    ) -> Note:
        """Change the given fields. A note moved to another notebook goes after its notes."""
        fields: dict[str, object] = {
            "notebook_id": notebook_id,
            "title": title,
            "source_file": source_file,
        }
        with self.transaction():
            if not isinstance(notebook_id, _Unset):
                current = self._require_note(note_id)
                if current.notebook_id != notebook_id:
                    row = self._conn.execute(
                        "SELECT COALESCE(MAX(position) + 1, 0) FROM notes WHERE notebook_id = ?",
                        (notebook_id,),
                    ).fetchone()
                    fields["position"] = int(row[0])
            self._update("notes", note_id, fields, touch=True)
        return self._require_note(note_id)

    def delete_note(self, note_id: int) -> None:
        """Delete the note and all its nodes for good."""
        self._delete("notes", note_id)

    # The bin (task 10.2). Nothing but the time of deletion is written, so what comes back is as
    # it was, and ``updated_at`` stays too.

    def bin_note(self, note_id: int, now: datetime | None = None) -> None:
        """Put a note or a board in the bin."""
        self._require_note(note_id)
        self._set_deleted("notes", note_id, now or datetime.now(UTC))

    def bin_notebook(self, notebook_id: int, now: datetime | None = None) -> None:
        """Put a notebook in the bin, with what it holds."""
        self._require_notebook(notebook_id)
        self._set_deleted("notebooks", notebook_id, now or datetime.now(UTC))

    def restore_notebook(self, notebook_id: int) -> Notebook:
        """Take a notebook out of the bin, with the notes it had. One deleted before it stays."""
        self._set_deleted("notebooks", notebook_id, None)
        return self._require_notebook(notebook_id)

    def restore_note(self, note_id: int) -> Note:
        """Take a note or a board out of the bin, and its notebook too if that is there. A note
        goes back between the notes it was between, as far as they are still there."""
        row = self._conn.execute(
            "SELECT notebook_id, position FROM notes WHERE id = ?", (note_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no note {note_id}")
        notebook_id, place = row
        with self.transaction():
            self._set_deleted("notebooks", notebook_id, None)
            if not self.is_board(note_id):
                # The notes may have been numbered anew without it: then another has its number.
                others = self._conn.execute(
                    "SELECT id, position FROM notes WHERE notebook_id = ? AND deleted_at IS NULL"
                    f" AND {_NOT_A_BOARD} ORDER BY position, id",
                    (notebook_id,),
                ).fetchall()
                order = [other for other, _ in others]
                order.insert(sum(position < place for _, position in others), note_id)
                self._conn.executemany(
                    "UPDATE notes SET position = ? WHERE id = ?",
                    [(position, nid) for position, nid in enumerate(order)],
                )
            self._set_deleted("notes", note_id, None)
        return self._require_note(note_id)

    def list_bin(self) -> list[BinItem]:
        """What is in the bin, the last deleted first. The notes that went with their notebook
        are not listed: they are counted in it."""
        inside: defaultdict[int, Counter[str]] = defaultdict(Counter)
        for notebook_id, kind, count_ in self._conn.execute(
            "SELECT notebook_id, CASE WHEN deleted_at IS NOT NULL THEN 'earlier'"
            f" WHEN {_NOT_A_BOARD} THEN 'notes' ELSE 'boards' END AS kind, COUNT(*)"
            " FROM notes WHERE notebook_id IN"
            " (SELECT id FROM notebooks WHERE deleted_at IS NOT NULL) GROUP BY notebook_id, kind"
        ):
            inside[notebook_id][kind] = count_
        found = [
            BinItem(
                BinKind.NOTEBOOK,
                notebook_id,
                name,
                parse_time(deleted_at),
                notes=inside[notebook_id]["notes"],
                boards=inside[notebook_id]["boards"],
                earlier=inside[notebook_id]["earlier"],
            )
            for notebook_id, name, deleted_at in self._conn.execute(
                "SELECT id, name, deleted_at FROM notebooks WHERE deleted_at IS NOT NULL"
            )
        ]
        found += [
            BinItem(
                BinKind.NOTE if is_note else BinKind.BOARD,
                note_id,
                title,
                parse_time(deleted_at),
                notebook=notebook,
                notebook_gone=bool(gone),
                source_file=source_file,
                notes=inside[notebook_id]["notes"],
                boards=inside[notebook_id]["boards"],
            )
            for note_id, title, deleted_at, source_file, is_note, notebook_id, notebook, gone in (
                self._conn.execute(
                    f"SELECT notes.id, title, notes.deleted_at, source_file, {_NOT_A_BOARD},"
                    " notebook_id, name, notebooks.deleted_at IS NOT NULL"
                    " FROM notes JOIN notebooks ON notebooks.id = notebook_id"
                    " WHERE notes.deleted_at IS NOT NULL"
                ).fetchall()
            )
        ]
        # A notebook went after the notes that were in the bin before it, also in one second.
        return sorted(
            found,
            key=lambda item: (item.deleted_at, item.kind is BinKind.NOTEBOOK, item.id),
            reverse=True,
        )

    def _set_deleted(self, table: str, row_id: int, when: datetime | None) -> None:
        cur = self._conn.execute(
            f"UPDATE {table} SET deleted_at = ? WHERE id = ?",
            (None if when is None else format_time(when), row_id),
        )
        if cur.rowcount == 0:
            raise NotFoundError(f"no row {row_id} in {table}")

    # Nodes

    def add_node(
        self,
        note_id: int,
        type: NodeType,
        content: str = "",
        *,
        parent_id: int | None = None,
        position: int | None = None,
        style: Style = _DEFAULT_STYLE,
        source_page: int | None = None,
        image_path: str | None = None,
        marks: Marks = (),
        graph: str | None = None,
    ) -> Node:
        """Insert one node. Without ``position`` it goes after its last sibling.

        For an image, ``content`` is its caption and ``image_path`` its file, or
        ``graph`` the source of a graph; only the caption is searchable. Other types
        cannot have either.

        An explicit ``position`` is stored as given: shifting siblings is a tree
        operation, not storage.
        """
        with self.transaction():
            if position is None:
                row = self._conn.execute(
                    "SELECT COALESCE(MAX(position) + 1, 0) FROM nodes"
                    " WHERE note_id = ? AND parent_id IS ?",
                    (note_id, parent_id),
                ).fetchone()
                position = int(row[0])
            cur = self._conn.execute(
                "INSERT INTO nodes(note_id, parent_id, position, type, content, style,"
                " source_page, image_path, marks, graph) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    note_id,
                    parent_id,
                    position,
                    NodeType(type).value,
                    content,
                    style.to_json(),
                    source_page,
                    image_path,
                    to_json(marks),
                    graph,
                ),
            )
            return self._require_node(_lastrowid(cur))

    def get_node(self, node_id: int) -> Node | None:
        row = self._conn.execute(
            f"SELECT {_NODE_COLUMNS} FROM nodes WHERE id = ?", (node_id,)
        ).fetchone()
        return None if row is None else _node(row)

    def update_node(
        self,
        node_id: int,
        *,
        parent_id: int | _Unset | None = UNSET,
        position: int | _Unset = UNSET,
        type: NodeType | _Unset = UNSET,
        content: str | _Unset = UNSET,
        style: Style | _Unset = UNSET,
        source_page: int | _Unset | None = UNSET,
        image_path: str | _Unset | None = UNSET,
        marks: Marks | _Unset = UNSET,
        graph: str | _Unset | None = UNSET,
    ) -> Node:
        """Change the given fields of one node. Its children stay attached to it.

        Changing ``type`` away from image clears ``image_path`` and ``graph`` unless the
        call sets them too; setting either on a non-image node raises
        ``sqlite3.IntegrityError``.
        Raises ``TreeCycleError`` if ``parent_id`` is the node or one of its
        descendants.
        """
        with self.transaction():
            if not isinstance(parent_id, _Unset) and parent_id is not None:
                self._check_no_cycle(node_id, parent_id)
            if not isinstance(type, _Unset) and type != NodeType.IMAGE:
                image_path = None if isinstance(image_path, _Unset) else image_path
                graph = None if isinstance(graph, _Unset) else graph
            fields: dict[str, object] = {
                "parent_id": parent_id,
                "position": position,
                "type": type if isinstance(type, _Unset) else NodeType(type).value,
                "content": content,
                "style": style if isinstance(style, _Unset) else style.to_json(),
                "source_page": source_page,
                "image_path": image_path,
                "marks": marks if isinstance(marks, _Unset) else to_json(marks),
                "graph": graph,
            }
            self._update("nodes", node_id, fields, touch=False)
            return self._require_node(node_id)

    def delete_node(self, node_id: int) -> None:
        """Delete the node and its whole subtree."""
        self._delete("nodes", node_id)

    def load_tree(self, note_id: int) -> list[TreeNode]:
        """All of a note's nodes as a forest: top-level nodes, each with its children,
        siblings ordered by position. Reads the note in one query."""
        children: defaultdict[int | None, list[TreeNode]] = defaultdict(list)
        rows = self._conn.execute(
            f"SELECT {_NODE_COLUMNS} FROM nodes WHERE note_id = ? ORDER BY position, id",
            (note_id,),
        )
        items = [TreeNode(_node(row)) for row in rows]
        for item in items:
            children[item.node.parent_id].append(item)
        for item in items:
            item.children = children.get(item.node.id, [])
        return children.get(None, [])

    def save_tree(
        self,
        note_id: int,
        tree: Tree,
        *,
        title: str | None = None,
        now: datetime | None = None,
        restored_from: NoteVersion | None = None,
        keep_original: bool = False,
        came_back: Mapping[int, int] | None = None,
        board: Board | None = None,
        version: bool = True,
    ) -> dict[int, int]:
        """Store an edited tree as the note's nodes, in one transaction: nodes not in
        ``tree`` are deleted, changed ones updated, and new ones (negative ids, see
        ``EditSession.new_id``) inserted. Also sets the title if given, marks the note
        changed, drops its draft and records the result as a new version (task 6.1);
        ``restored_from`` is the version a restore copied back, for that version's label.
        ``keep_original``: a note with no version yet first gets one of how it is stored
        now, named so it is never pruned (task 8.29).
        ``came_back``: the temporary id of each node that was stored before, deleted, and is
        back (an undo past a save, a restore), by the id it had. A board it was placed on
        then finds it again (task 8.11), and so does its flashcard (task 8.8).
        ``board``: the note is a board and ``tree`` its cards (``save_board``).
        ``version`` False records none, for a change too small for one of its own (a flashcard
        made while reading, task 8.8): the next version has it, and a restore keeps the note
        as it is first.

        Links in other notes to a row that has another title now, or came back, are changed to
        match (task 9.9), with no version or draft of theirs touched.

        Returns the real id of every new node, by its temporary id.
        """
        if tree.note_id not in (None, note_id):
            raise ValueError(f"the tree belongs to note {tree.note_id}, not {note_id}")
        with self.transaction():
            note = self._require_note(note_id)
            if keep_original and not self._version_dates(note_id):
                self.add_version(note_id, now=parse_time(note.updated_at), name=BEFORE_EDIT_NAME)
            stored = {
                item.node.id: item.node for root in self.load_tree(note_id) for item in root.walk()
            }
            ids: dict[int, int] = {}

            def real(node_id: int | None) -> int | None:
                return None if node_id is None else ids.get(node_id, node_id)

            # Parents come before their children in reading order, so every new
            # parent has its real id before a child needs it.
            for node in tree.walk():
                if node.id in stored:
                    continue
                if node.id > 0:
                    raise ValueError(f"node {node.id} is not one of note {note_id}'s nodes")
                cur = self._conn.execute(
                    "INSERT INTO nodes(note_id, parent_id, position, type, content, style,"
                    " source_page, image_path, marks, graph)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        note_id,
                        real(node.parent_id),
                        node.position,
                        node.type.value,
                        node.content,
                        node.style.to_json(),
                        node.source_page,
                        node.image_path,
                        to_json(node.marks),
                        node.graph,
                    ),
                )
                ids[node.id] = _lastrowid(cur)
            for node in tree.walk():  # a link may lead to a row stored after its own
                if node.id in ids and (marks := repointed(node.marks, ids)) != node.marks:
                    self._conn.execute(
                        "UPDATE nodes SET marks = ? WHERE id = ?", (to_json(marks), ids[node.id])
                    )
            # Kept nodes move to their new parents before anything is deleted, so a
            # deleted parent's cascade never takes a node that moved out from under it.
            for node in tree.walk():
                before = stored.get(node.id)
                if before is None:
                    continue
                after = replace(
                    node, parent_id=real(node.parent_id), marks=repointed(node.marks, ids)
                )
                if after == before:
                    continue
                self._conn.execute(
                    "UPDATE nodes SET parent_id = ?, position = ?, type = ?, content = ?,"
                    " style = ?, source_page = ?, image_path = ?, marks = ?, graph = ?"
                    " WHERE id = ?",
                    (
                        after.parent_id,
                        after.position,
                        after.type.value,
                        after.content,
                        after.style.to_json(),
                        after.source_page,
                        after.image_path,
                        to_json(after.marks),
                        after.graph,
                        after.id,
                    ),
                )
            gone = [(node_id,) for node_id in stored if node_id not in tree]
            self._conn.executemany("DELETE FROM nodes WHERE id = ?", gone)
            back = {
                o: ids[temporary] for o, temporary in (came_back or {}).items() if temporary in ids
            }
            for old_id, new_id in back.items():
                self._row_came_back(old_id, new_id)
                self._card_came_back(old_id, new_id)
                self._link_came_back(note_id, old_id, new_id)
            self._follow_links(note_id, tree, stored, ids)
            if board is not None:
                self._write_layout(board.renumbered(ids))
            if title is not None:
                self._conn.execute("UPDATE notes SET title = ? WHERE id = ?", (title, note_id))
            self._conn.execute(f"UPDATE notes SET updated_at = {_NOW} WHERE id = ?", (note_id,))
            self.delete_draft(note_id)
            if version:
                self.add_version(note_id, now=now, restored_from=restored_from)
        return ids

    # Versions (task 6.1)

    def add_version(
        self,
        note_id: int,
        *,
        now: datetime | None = None,
        name: str | None = None,
        restored_from: NoteVersion | None = None,
    ) -> NoteVersion:
        """Record the note as stored now (title and every node) as a new version, then
        prune its history (`core.versions`), which never takes one with a ``name``.
        ``restored_from``: the version a restore copied back; its time and name are kept
        with the new version for its label."""
        moment = now or datetime.now(UTC)
        source = restored_from
        with self.transaction():
            cur = self._conn.execute(
                "INSERT INTO note_versions(note_id, created_at, name, data,"
                " restored_from_at, restored_from_name) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    note_id,
                    format_time(moment),
                    name,
                    self._version_data(note_id),
                    source.created_at if source is not None else None,
                    source.name if source is not None else None,
                ),
            )
            version_id = _lastrowid(cur)
            self.prune_versions(note_id, moment)
        version = self.get_version(version_id)
        assert version is not None
        return version

    def list_versions(self, note_id: int) -> list[NoteVersion]:
        """The note's versions, newest first."""
        return self._versions(note_id, _VERSION_COLUMNS)

    def _version_dates(self, note_id: int) -> list[NoteVersion]:
        """``list_versions`` with no titles, many times faster."""
        return self._versions(note_id, _VERSION_DATES)

    def _versions(self, note_id: int, columns: str) -> list[NoteVersion]:
        rows = self._conn.execute(
            f"SELECT {columns} FROM note_versions WHERE note_id = ?"
            " ORDER BY created_at DESC, id DESC",
            (note_id,),
        )
        return [NoteVersion(*row) for row in rows]

    def get_version(self, version_id: int) -> NoteVersion | None:
        row = self._conn.execute(
            f"SELECT {_VERSION_COLUMNS} FROM note_versions WHERE id = ?", (version_id,)
        ).fetchone()
        return None if row is None else NoteVersion(*row)

    def version_tree(self, version_id: int) -> Tree:
        """A version's nodes as a tree, with the ids they had when it was taken. Links to other
        notes are as those are now (task 9.9)."""
        version = self._require_version(version_id)
        (data,) = self._conn.execute(
            "SELECT data FROM note_versions WHERE id = ?", (version_id,)
        ).fetchone()
        nodes = [_node_from_dict(version.note_id, item) for item in json.loads(data)["nodes"]]
        return Tree(self.refresh_links(nodes))

    def rename_version(self, version_id: int, name: str | None) -> NoteVersion:
        """Name a version, or clear its name (None or blank). Named versions are kept."""
        name = (name or "").strip() or None
        self._update("note_versions", version_id, {"name": name}, touch=False)
        return self._require_version(version_id)

    def restore_version(
        self, version_id: int, *, now: datetime | None = None
    ) -> tuple[NoteVersion, dict[int, int]]:
        """Copy a version back as the note's title and nodes, and record that as a new
        version, so the restore can itself be undone by restoring. Nodes the note still
        has keep their ids; the others come back with new ones.

        Returns the new version and the new id of every node that got one, by its id in
        the version."""
        version = self._require_version(version_id)
        with self.transaction():
            # Read first: adding a version below prunes, which may take this very one.
            old = self.version_tree(version_id)
            board = self.version_board(version_id)
            # A note last saved before version history (or changed some other way) is
            # kept as a version first, so the restore loses nothing.
            row = self._conn.execute(
                "SELECT data FROM note_versions WHERE note_id = ?"
                " ORDER BY created_at DESC, id DESC LIMIT 1",
                (version.note_id,),
            ).fetchone()
            if row is None or json.loads(row[0]) != json.loads(self._version_data(version.note_id)):
                self.add_version(version.note_id, now=now)
            stored = {
                item.node.id for root in self.load_tree(version.note_id) for item in root.walk()
            }
            temporary = {
                node.id: -n for n, node in enumerate(old.walk(), start=1) if node.id not in stored
            }

            def mapped(node_id: int | None) -> int | None:
                return None if node_id is None else temporary.get(node_id, node_id)

            tree = Tree(
                replace(
                    node,
                    id=temporary.get(node.id, node.id),
                    parent_id=mapped(node.parent_id),
                    marks=repointed(node.marks, temporary),
                )
                for node in old.walk()
            )
            ids = self.save_tree(
                version.note_id,
                tree,
                title=version.title,
                now=now,
                restored_from=version,
                came_back=temporary,
                board=None if board is None else board.renumbered(temporary),
            )
            latest = self._require_version(self._version_dates(version.note_id)[0].id)
        new_ids = {old_id: ids[temp] for old_id, temp in temporary.items()}
        return latest, new_ids

    def prune_versions(self, note_id: int, now: datetime | None = None) -> int:
        """Delete the note's versions that pruning does not keep; returns how many."""
        versions = self._version_dates(note_id)
        keep = versions_to_keep(versions, now or datetime.now(UTC), self.retention)
        gone = [(v.id,) for v in versions if v.id not in keep]
        self._conn.executemany("DELETE FROM note_versions WHERE id = ?", gone)
        return len(gone)

    def prune_all_versions(self, now: datetime | None = None) -> int:
        """Prune every note's versions at once, as when the retention setting changes
        (cleanup v2 item 1: a lower limit takes effect now, not at each note's next
        Save); returns how many versions went."""
        moment = now or datetime.now(UTC)
        with self.transaction():
            ids = [
                row[0] for row in self._conn.execute("SELECT DISTINCT note_id FROM note_versions")
            ]
            return sum(self.prune_versions(note_id, moment) for note_id in ids)

    def history_size(self) -> tuple[int, int]:
        """How many versions the library keeps, and the bytes of their data."""
        # Newer versions of SQLite know the size of a text without reading it.
        known = sqlite3.sqlite_version_info >= (3, 43)
        length = "OCTET_LENGTH(data)" if known else "LENGTH(CAST(data AS BLOB))"
        count_, size = self._conn.execute(
            f"SELECT COUNT(*), COALESCE(SUM({length}), 0) FROM note_versions"
        ).fetchone()
        return int(count_), int(size)

    def _version_data(self, note_id: int) -> str:
        """The note as stored now, as a version's ``data``: its title and every node."""
        note = self._require_note(note_id)
        nodes = [item.node for root in self.load_tree(note_id) for item in root.walk()]
        data: dict[str, object] = {"title": note.title, "nodes": [_node_to_dict(n) for n in nodes]}
        if self.is_board(note_id):  # not in a note's: versions before 8.11 have no such key
            data["board"] = self.load_board(note_id).layout()
        return json.dumps(data)

    def _require_version(self, version_id: int) -> NoteVersion:
        version = self.get_version(version_id)
        if version is None:
            raise NotFoundError(f"no version {version_id}")
        return version

    # Drafts

    def save_draft(self, note_id: int, title: str, tree: Tree) -> None:
        """Keep the note's edit session as it is now (autosave), replacing any draft."""
        if tree.note_id not in (None, note_id):
            raise ValueError(f"the tree belongs to note {tree.note_id}, not {note_id}")
        nodes = json.dumps([_node_to_dict(node) for node in tree.walk()])
        self._conn.execute(
            "INSERT INTO note_drafts(note_id, title, nodes) VALUES (?, ?, ?)"
            " ON CONFLICT(note_id) DO UPDATE SET title = excluded.title,"
            f" nodes = excluded.nodes, saved_at = {_NOW}",
            (note_id, title, nodes),
        )

    def load_draft(self, note_id: int) -> NoteDraft | None:
        """The note's autosaved edit session, if one was left (a crash, or a failed save)."""
        row = self._conn.execute(
            "SELECT title, nodes, saved_at FROM note_drafts WHERE note_id = ?", (note_id,)
        ).fetchone()
        if row is None:
            return None
        title, nodes, saved_at = row
        read = [_node_from_dict(note_id, item) for item in json.loads(nodes)]
        return NoteDraft(note_id, title, self.refresh_links(read), saved_at)

    def delete_draft(self, note_id: int) -> None:
        """Forget the note's draft, if it has one."""
        self._conn.execute("DELETE FROM note_drafts WHERE note_id = ?", (note_id,))

    # Boards (task 8.11): each is a note, its cards that note's nodes

    def create_board(self, notebook_id: int, title: str) -> BoardInfo:
        """A new board with nothing on it."""
        with self.transaction():
            note = self.create_note(notebook_id, title)
            self._conn.execute("INSERT INTO boards(note_id) VALUES (?)", (note.id,))
        return self._require_board(note.id)

    def is_board(self, note_id: int) -> bool:
        row = self._conn.execute("SELECT 1 FROM boards WHERE note_id = ?", (note_id,)).fetchone()
        return row is not None

    def list_boards(self, notebook_id: int | None = None) -> list[BoardInfo]:
        """The boards of a notebook, or of them all, the last changed first."""
        where = f" WHERE {_IN_USE}"
        params: tuple[object, ...] = ()
        if notebook_id is not None:
            where, params = f"{where} AND notes.notebook_id = ?", (notebook_id,)
        rows = self._conn.execute(
            f"{_BOARD_QUERY}{where} ORDER BY notes.updated_at DESC, notes.id DESC", params
        )
        return [BoardInfo(*row) for row in rows]

    def get_board(self, note_id: int) -> BoardInfo | None:
        """The board; None if it is gone, or in the bin."""
        row = self._conn.execute(
            f"{_BOARD_QUERY} WHERE notes.id = ? AND {_IN_USE}", (note_id,)
        ).fetchone()
        return None if row is None else BoardInfo(*row)

    def load_board(self, note_id: int) -> Board:
        """The board as stored."""
        info = self._require_board(note_id)
        cards = self._conn.execute(
            "SELECT node_id, x, y, source_id FROM board_cards"
            " WHERE node_id IN (SELECT id FROM nodes WHERE note_id = ?)",
            (note_id,),
        ).fetchall()
        lines = self._conn.execute(
            "SELECT from_id, to_id, label, arrow FROM board_lines"
            " WHERE from_id IN (SELECT id FROM nodes WHERE note_id = ?) ORDER BY id",
            (note_id,),
        ).fetchall()
        nodes = [item.node for item in self.load_tree(note_id)]
        return board_from(info.title, nodes, {"cards": cards, "lines": lines})

    def save_board(
        self,
        note_id: int,
        board: Board,
        *,
        now: datetime | None = None,
    ) -> dict[int, int]:
        """Store the board in one transaction, as ``save_tree`` does a note: its draft goes
        and a version is added. Returns the id of every new card, by its temporary id."""
        with self.transaction():
            self._require_board(note_id)
            self._remember_rows(board.sources())
            return self.save_tree(
                note_id,
                Tree(board.nodes(note_id)),
                title=board.title,
                now=now,
                board=board,
            )

    def save_board_draft(self, note_id: int, board: Board) -> None:
        """Keep the board as it is now, for a crash or a failed save (``load_board_draft``)."""
        with self.transaction():
            self.save_draft(note_id, board.title, Tree(board.nodes(note_id)))
            self._conn.execute(
                "UPDATE note_drafts SET board = ? WHERE note_id = ?",
                (json.dumps(board.layout()), note_id),
            )

    def load_board_draft(self, note_id: int) -> BoardDraft | None:
        draft = self.load_draft(note_id)
        if draft is None:
            return None
        (layout,) = self._conn.execute(
            "SELECT board FROM note_drafts WHERE note_id = ?", (note_id,)
        ).fetchone()
        if layout is None:
            return None
        return BoardDraft(board_from(draft.title, draft.nodes, json.loads(layout)), draft.saved_at)

    def version_board(self, version_id: int) -> Board | None:
        """A version's board, with the ids it had when it was taken; None for a note's."""
        version = self._require_version(version_id)
        (data,) = self._conn.execute(
            "SELECT data FROM note_versions WHERE id = ?", (version_id,)
        ).fetchone()
        layout = json.loads(data).get("board")
        if layout is None:
            return None
        return board_from(version.title, self.version_tree(version_id).nodes(), layout)

    def placed_rows(self, sources: Collection[int]) -> dict[int, PlacedRow]:
        """What placed cards show, by the id each remembers: the row as it is now, also when
        it came back under another id, or as it last was, marked deleted. A row in the bin
        is marked so too, until it is restored."""
        found: dict[int, PlacedRow] = {}
        for source in sources:
            row = self._placed_row(source)
            if row is not None:
                found[source] = row
        return found

    def _placed_row(self, source: int) -> PlacedRow | None:
        node_id, seen = source, set[int]()
        while True:
            seen.add(node_id)
            live = self._conn.execute(
                "SELECT note_id, title, type, content, image_path, graph, source_page,"
                f" {_IN_USE} FROM nodes JOIN notes ON notes.id = nodes.note_id WHERE nodes.id = ?",
                (node_id,),
            ).fetchone()
            if live is not None:
                return _placed(node_id, live[:7], deleted=not live[7])
            kept = self._conn.execute(
                "SELECT note_id, note_title, type, content, image_path, graph, source_page,"
                " came_back_as FROM placed_rows WHERE id = ?",
                (node_id,),
            ).fetchone()
            if kept is None:
                return None
            if kept[7] is None or kept[7] in seen:
                return _placed(node_id, kept[:7], deleted=True)
            node_id = kept[7]

    def _remember_rows(self, sources: Collection[int]) -> None:
        """Rows placed on a board: from now on their last text is kept if they go."""
        self._conn.executemany(
            "INSERT OR IGNORE INTO placed_rows(id, note_id, note_title, type, content,"
            " source_page, image_path, graph)"
            " SELECT nodes.id, note_id, title, type, content, source_page, image_path, graph"
            " FROM nodes JOIN notes ON notes.id = nodes.note_id WHERE nodes.id = ?",
            [(source,) for source in sources],
        )

    def _row_came_back(self, old_id: int, new_id: int) -> None:
        """A deleted row is stored again as ``new_id``: the boards it is on follow it."""
        row = self._conn.execute(
            "SELECT 1 FROM placed_rows WHERE id = ? AND note_id ="
            " (SELECT note_id FROM nodes WHERE id = ?)",
            (old_id, new_id),
        ).fetchone()
        if row is not None and self.get_node(old_id) is None:
            self._conn.execute(
                "UPDATE placed_rows SET came_back_as = ? WHERE id = ?", (new_id, old_id)
            )
            self._remember_rows([new_id])

    def copy_lost_row(
        self, source: int, picture: Callable[[str | None], str | None] = lambda path: path
    ) -> int | None:
        """A copy of a deleted row's last text, for a card in a copied notebook; its id is
        no node's (negative). ``picture`` gives its picture's path there. None if nothing is
        known of the row."""
        row = self._placed_row(source)
        if row is None:
            return None
        (lowest,) = self._conn.execute("SELECT MIN(0, MIN(id)) FROM placed_rows").fetchone()
        new_id = int(lowest or 0) - 1
        self._conn.execute(
            "INSERT INTO placed_rows(id, note_id, note_title, type, content, source_page,"
            " image_path, graph) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id,
                row.note_id,
                row.note_title,
                row.type.value,
                row.content,
                row.source_page,
                picture(row.image_path),
                row.graph,
            ),
        )
        return new_id

    def board_pictures(self) -> dict[str, int]:
        """Every picture path a board needs, with the board's note: its own cards' and the
        last ones of the rows placed on it, now, in its versions and in its draft (task 9.1).
        A path several boards need comes with one of them."""
        found: dict[str, int] = {}
        for path, note_id in self._conn.execute(
            "SELECT image_path, note_id FROM nodes"
            f" WHERE image_path IS NOT NULL AND {_ON_A_BOARD}"
            " UNION SELECT json_extract(item.value, '$.image_path'), note_id"
            " FROM note_versions, json_each(note_versions.data, '$.nodes') AS item"
            f" WHERE {_ON_A_BOARD} AND json_extract(item.value, '$.image_path') IS NOT NULL"
            " UNION SELECT json_extract(item.value, '$.image_path'), note_id"
            " FROM note_drafts, json_each(note_drafts.nodes) AS item"
            f" WHERE {_ON_A_BOARD} AND json_extract(item.value, '$.image_path') IS NOT NULL"
        ):
            found.setdefault(path, note_id)
        known = {
            row_id: (path, came_back)
            for row_id, path, came_back in self._conn.execute(
                "SELECT id, image_path, came_back_as FROM placed_rows"
            )
        }
        for source, note_id in self._conn.execute(
            "SELECT source_id, note_id FROM board_cards JOIN nodes ON nodes.id = node_id"
            " WHERE source_id IS NOT NULL"
            " UNION SELECT json_extract(card.value, '$[3]'), note_id"
            " FROM note_versions, json_each(note_versions.data, '$.board.cards') AS card"
            f" WHERE {_ON_A_BOARD}"
            " UNION SELECT json_extract(card.value, '$[3]'), note_id"
            " FROM note_drafts, json_each(note_drafts.board, '$.cards') AS card"
        ):
            seen: set[int] = set()
            while source in known and source not in seen:
                seen.add(source)
                path, source = known[source]
                if path is not None:
                    found.setdefault(path, note_id)
        return found

    def move_board_pictures(self, moved: Mapping[str, str]) -> None:
        """Pictures boards need are at another path now (old: new): the boards' own cards,
        the rows placed on them that are gone, and the boards' versions and drafts follow."""
        if not moved:
            return

        def renamed(nodes: list[dict[str, Any]]) -> bool:
            hit = [item for item in nodes if item.get("image_path") in moved]
            for item in hit:
                item["image_path"] = moved[item["image_path"]]
            return bool(hit)

        with self.transaction():
            for old, new in moved.items():
                self._conn.execute(
                    f"UPDATE nodes SET image_path = ? WHERE image_path = ? AND {_ON_A_BOARD}",
                    (new, old),
                )
                self._conn.execute(
                    "UPDATE placed_rows SET image_path = ? WHERE image_path = ?", (new, old)
                )
            for version_id, text in self._conn.execute(
                f"SELECT id, data FROM note_versions WHERE {_ON_A_BOARD}"
            ).fetchall():
                data = json.loads(text)
                if renamed(data["nodes"]):
                    self._conn.execute(
                        "UPDATE note_versions SET data = ? WHERE id = ?",
                        (json.dumps(data), version_id),
                    )
            for note_id, text in self._conn.execute(
                f"SELECT note_id, nodes FROM note_drafts WHERE {_ON_A_BOARD}"
            ).fetchall():
                nodes = json.loads(text)
                if renamed(nodes):
                    self._conn.execute(
                        "UPDATE note_drafts SET nodes = ? WHERE note_id = ?",
                        (json.dumps(nodes), note_id),
                    )

    def unplaced_rows(self) -> set[int]:
        """The rows whose last text no board, version of one or draft needs any more. Only
        for the clean-up at the start: an undo step may still need one."""
        needed = {
            row[0]
            for row in self._conn.execute(
                "SELECT source_id FROM board_cards WHERE source_id IS NOT NULL"
                " UNION SELECT json_extract(card.value, '$[3]')"
                " FROM note_versions, json_each(note_versions.data, '$.board.cards') AS card"
                f" WHERE {_ON_A_BOARD}"  # a long history of notes is not read
                " UNION SELECT json_extract(card.value, '$[3]')"
                " FROM note_drafts, json_each(note_drafts.board, '$.cards') AS card"
            )
        }
        known = dict(self._conn.execute("SELECT id, came_back_as FROM placed_rows"))
        keep: set[int] = set()
        for source in needed:
            while source in known and source not in keep:
                keep.add(source)
                source = known[source]
        return known.keys() - keep

    def forget_rows(self, row_ids: Collection[int]) -> None:
        """Drop the last texts of these rows (``unplaced_rows``)."""
        self._conn.executemany(
            "DELETE FROM placed_rows WHERE id = ?", [(row_id,) for row_id in row_ids]
        )

    def _write_layout(self, board: Board) -> None:
        """Where the board's cards are and what they point at, and its lines."""
        ids = [(card.id,) for card in board.cards]
        self._conn.executemany("DELETE FROM board_cards WHERE node_id = ?", ids)  # lines too
        self._conn.executemany(
            "INSERT INTO board_cards(node_id, x, y, source_id) VALUES (?, ?, ?, ?)",
            [(card.id, card.x, card.y, card.source) for card in board.cards],
        )
        self._conn.executemany(
            "INSERT INTO board_lines(from_id, to_id, label, arrow) VALUES (?, ?, ?, ?)",
            [(line.start, line.end, line.label, line.arrow.value) for line in board.lines],
        )

    def _require_board(self, note_id: int) -> BoardInfo:
        info = self.get_board(note_id)
        if info is None:
            raise NotFoundError(f"no board {note_id}")
        return info

    # Flashcards (task 8.8)

    def list_cards(
        self,
        notebook_id: int | None = None,
        *,
        without: Collection[int] = (),
        paused: bool = False,
    ) -> list[CardRow]:
        """The cards of a notebook, or of every notebook but ``without``: rows that are cards
        and have something under them. By notebook, then note, then place in the note.
        ``paused``: with the paused ones, which nothing but the Card box shows."""
        where = "" if notebook_id is None else " AND notes.notebook_id = ?"
        if not paused:
            where += " AND paused_cards.node_id IS NULL"
        memory = ", ".join(f"cards.{name}" for name in _MEMORY_COLUMNS.split(", "))
        rows = self._conn.execute(
            f"SELECT nodes.id, nodes.note_id, notes.notebook_id, paused_cards.node_id, {memory}"
            " FROM nodes JOIN notes ON notes.id = nodes.note_id"
            " LEFT JOIN card_rows ON card_rows.node_id = nodes.id"
            " LEFT JOIN cards ON cards.id = card_rows.card_id"
            " LEFT JOIN paused_cards ON paused_cards.node_id = nodes.id"
            f" WHERE {_IS_CARD} AND {_IN_USE} AND {_NOT_A_BOARD}{where}"
            " AND EXISTS (SELECT 1 FROM nodes AS under WHERE under.parent_id = nodes.id)"
            " ORDER BY notes.notebook_id, notes.position, notes.id",
            () if notebook_id is None else (notebook_id,),
        ).fetchall()
        by_note: dict[int, dict[int, CardRow]] = {}
        for node_id, note_id, book_id, is_paused, *learnt in rows:
            if book_id not in without:
                known = None if learnt[0] is None else _memory(tuple(learnt))
                card = CardRow(node_id, note_id, book_id, known, is_paused is not None)
                by_note.setdefault(note_id, {})[node_id] = card
        return [
            cards[node_id]
            for note_id, cards in by_note.items()
            for node_id in self._reading_order(note_id)
            if node_id in cards
        ]

    def card_texts(self) -> dict[int, tuple[str, str]]:
        """What the Card box lists for each card, by node id: its row in one line, and its
        note's title."""
        rows = self._conn.execute(
            "SELECT nodes.id, nodes.type, nodes.content, notes.title"
            " FROM nodes JOIN notes ON notes.id = nodes.note_id"
            f" WHERE {_IS_CARD} AND {_IN_USE} AND {_NOT_A_BOARD}"
        )
        return {
            node_id: (card_name(NodeType(kind), content, CARD_TEXT_LENGTH), title)
            for node_id, kind, content, title in rows
        }

    def _reading_order(self, note_id: int) -> list[int]:
        """The note's node ids from top to bottom."""
        under: defaultdict[int | None, list[int]] = defaultdict(list)
        for node_id, parent_id in self._conn.execute(
            "SELECT id, parent_id FROM nodes WHERE note_id = ? ORDER BY position DESC, id DESC",
            (note_id,),
        ):
            under[parent_id].append(node_id)
        order: list[int] = []
        waiting = list(under[None])  # the next one is last
        while waiting:
            node_id = waiting.pop()
            order.append(node_id)
            waiting += under.get(node_id, [])
        return order

    def card_memory(self, node_id: int) -> Memory | None:
        """What the row's card has learnt; None if it was never reviewed. Also known for a row
        that is deleted, or no card at the moment."""
        row = self._conn.execute(
            f"SELECT {_MEMORY_COLUMNS} FROM cards"
            " WHERE id = (SELECT card_id FROM card_rows WHERE node_id = ?)",
            (node_id,),
        ).fetchone()
        return None if row is None else _memory(row)

    def record_review(self, node_id: int, grade: Grade, memory: Memory) -> None:
        """Store a grade and the card as it is after it, in one transaction."""
        with self.transaction():
            self._require_node(node_id)
            card_id = self._card_id(node_id)
            values = _memory_values(memory)
            if card_id is None:
                cur = self._conn.execute(
                    f"INSERT INTO cards({_MEMORY_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", values
                )
                card_id = _lastrowid(cur)
                self._conn.execute(
                    "INSERT INTO card_rows(node_id, card_id) VALUES (?, ?)", (node_id, card_id)
                )
            else:
                self._write_memory(card_id, memory)
            self._conn.execute(
                "INSERT INTO card_reviews(card_id, reviewed_at, grade) VALUES (?, ?, ?)",
                (card_id, format_time(memory.last_review), int(grade)),
            )

    def undo_review(self, node_id: int, before: Memory | None) -> None:
        """Take the card's last grade back: it is ``before`` again (None: new)."""
        with self.transaction():
            card_id = self._card_id(node_id)
            if card_id is None:
                raise NotFoundError(f"node {node_id} has no review to take back")
            if before is None:
                self._conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))
                return
            self._write_memory(card_id, before)
            self._conn.execute(
                "DELETE FROM card_reviews WHERE id ="
                " (SELECT MAX(id) FROM card_reviews WHERE card_id = ?)",
                (card_id,),
            )

    def move_due(self, dates: Mapping[int, datetime]) -> None:
        """Give cards, by node id, another due date (task 8.9), all or none of them. What
        they have learnt and their review log stay as they are."""
        with self.transaction():
            for node_id, due in dates.items():
                card_id = self._card_id(node_id)
                if card_id is None:
                    raise NotFoundError(f"node {node_id} has no date to change")
                self._conn.execute(
                    "UPDATE cards SET due = ? WHERE id = ?", (format_time(due), card_id)
                )

    def pause_cards(self, node_ids: Collection[int], paused: bool) -> None:
        """Pause cards, or let them go on. Their dates stay as they are."""
        with self.transaction():
            for node_id in node_ids:
                if paused:
                    self._require_node(node_id)
                    self._conn.execute(
                        "INSERT OR IGNORE INTO paused_cards(node_id) VALUES (?)", (node_id,)
                    )
                else:
                    self._conn.execute(
                        f"DELETE FROM paused_cards WHERE node_id = ? OR node_id IN ({_SAME_CARD})",
                        (node_id, node_id),
                    )

    def forget_cards(self, node_ids: Collection[int]) -> list[tuple[int, int]]:
        """Make cards new again: their rows no longer lead to what they learnt. Returns what
        ``remember_cards`` needs to take it back; the grades themselves are kept."""
        links: list[tuple[int, int]] = []
        with self.transaction():
            for node_id in node_ids:
                found = self._conn.execute(
                    "SELECT node_id, card_id FROM card_rows WHERE card_id ="
                    " (SELECT card_id FROM card_rows WHERE node_id = ?)",
                    (node_id,),
                ).fetchall()
                links += [(int(row), int(card)) for row, card in found]
                self._conn.executemany(
                    "DELETE FROM card_rows WHERE node_id = ?", [(row,) for row, _ in found]
                )
        return links

    def remember_cards(self, links: Iterable[tuple[int, int]]) -> None:
        """Take ``forget_cards`` back: the cards are as they were."""
        with self.transaction():
            self._conn.executemany(
                "INSERT OR REPLACE INTO card_rows(node_id, card_id) VALUES (?, ?)", links
            )

    def card_grades(self, node_id: int) -> list[tuple[datetime, Grade]]:
        """Every grade the row's card got, the first one first."""
        rows = self._conn.execute(
            "SELECT reviewed_at, grade FROM card_reviews WHERE card_id ="
            " (SELECT card_id FROM card_rows WHERE node_id = ?) ORDER BY id",
            (node_id,),
        )
        return [(parse_time(stamp), Grade(grade)) for stamp, grade in rows]

    def _card_id(self, node_id: int) -> int | None:
        row = self._conn.execute(
            "SELECT card_id FROM card_rows WHERE node_id = ?", (node_id,)
        ).fetchone()
        return None if row is None else int(row[0])

    def _write_memory(self, card_id: int, memory: Memory) -> None:
        fields = ", ".join(f"{name} = ?" for name in _MEMORY_COLUMNS.split(", "))
        self._conn.execute(
            f"UPDATE cards SET {fields} WHERE id = ?", (*_memory_values(memory), card_id)
        )

    def _card_came_back(self, old_id: int, new_id: int) -> None:
        """A deleted row is stored again as ``new_id``: it is the same card, with its dates.
        Not if another row there now is that card already."""
        self._conn.execute(
            "INSERT OR IGNORE INTO card_rows(node_id, card_id)"
            " SELECT ?, card_id FROM card_rows AS was WHERE was.node_id = ? AND NOT EXISTS"
            " (SELECT 1 FROM card_rows AS other JOIN nodes ON nodes.id = other.node_id"
            " WHERE other.card_id = was.card_id)",
            (new_id, old_id),
        )
        self._conn.execute(  # still paused, if it was
            "INSERT OR IGNORE INTO paused_cards(node_id) SELECT ? WHERE EXISTS"
            f" (SELECT 1 FROM paused_cards WHERE node_id = ? OR node_id IN ({_SAME_CARD}))"
            " AND NOT EXISTS (SELECT 1 FROM nodes WHERE id <> ?"
            f" AND (id = ? OR id IN ({_SAME_CARD})))",
            (new_id, old_id, old_id, new_id, old_id, old_id),
        )

    # Links between notes (task 9.9)

    def link_targets(self, ids: Iterable[int]) -> dict[int, LinkTarget]:
        """The rows ``ids`` that are there, by the id asked for; one that came back under
        another id is found by its old one too. None for a row that is gone, or in the bin."""
        found: dict[int, LinkTarget] = {}
        for asked in ids:
            node_id, seen = asked, {asked}
            while (target := self._link_target(node_id)) is None:
                row = self._conn.execute(
                    "SELECT came_back_as FROM lost_rows WHERE id = ?", (node_id,)
                ).fetchone()
                if row is None or row[0] is None or row[0] in seen:
                    break
                node_id = row[0]
                seen.add(node_id)
            if target is not None:
                found[asked] = target
        return found

    def _link_target(self, node_id: int) -> LinkTarget | None:
        node = self.get_node(node_id)
        if node is None:
            return None
        row = self._conn.execute(
            "SELECT notes.title, notebooks.id, notebooks.name FROM notes"
            f" JOIN notebooks ON notebooks.id = notes.notebook_id WHERE notes.id = ? AND {_IN_USE}",
            (node.note_id,),
        ).fetchone()
        if row is None:
            return None  # in the bin
        note, notebook_id, notebook = row
        return LinkTarget(node_id, title_of(node), node.note_id, note, notebook_id, notebook)

    def lost_in(self, ids: Iterable[int]) -> dict[int, int]:
        """The notes the deleted rows ``ids`` were in, as far as it is known. For a row in the
        bin, the note it is in."""
        found = {}
        for node_id in ids:
            row = self._conn.execute(
                "SELECT note_id FROM lost_rows WHERE id = ?"
                f" UNION ALL SELECT notes.id FROM nodes JOIN notes ON notes.id = nodes.note_id"
                f" WHERE nodes.id = ? AND NOT {_IN_USE}",
                (node_id, node_id),
            ).fetchone()
            if row is not None:
                found[node_id] = row[0]
        return found

    def refresh_links(self, nodes: Sequence[Node]) -> tuple[Node, ...]:
        """All of a note's ``nodes`` as they were kept aside (a version, a draft), with their
        links to rows of other notes as those are now."""
        found = self.link_targets(outside_targets(nodes))
        return tuple(refreshed(node, found) for node in nodes) if found else tuple(nodes)

    def backlinks(self, note_id: int) -> dict[int, tuple[Backlink, ...]]:
        """The links to rows of the note, by the row they lead to: its own first, then those of
        its notebook, then the others, each note's in reading order."""
        rows = self._conn.execute(
            f"SELECT node_links.target_id, notes.title, notebooks.id, notebooks.name,"
            f" {_columns_of('n')} FROM nodes AS target"
            " JOIN node_links ON node_links.target_id = target.id"
            " JOIN nodes AS n ON n.id = node_links.node_id"
            " JOIN notes ON notes.id = n.note_id"
            " JOIN notebooks ON notebooks.id = notes.notebook_id"
            " JOIN notes AS here ON here.id = target.note_id"
            f" WHERE target.note_id = ? AND {_IN_USE}"
            " AND n.note_id NOT IN (SELECT note_id FROM boards)"
            " ORDER BY notes.id != here.id, notebooks.id != here.notebook_id,"
            " notebooks.name COLLATE NOCASE, notebooks.id, notes.position, notes.id",
            (note_id,),
        ).fetchall()
        order: dict[int, dict[int, int]] = {}
        found: dict[int, list[Backlink]] = {}
        for target, note, notebook_id, notebook, *columns in rows:
            node = _node(tuple(columns))
            if node.note_id not in order:
                order[node.note_id] = {
                    i: at for at, i in enumerate(self._reading_order(node.note_id))
                }
            text = snippet(node.content, node.marks, target)
            found.setdefault(target, []).append(
                Backlink(node.id, node.note_id, note, notebook_id, notebook, *text)
            )
        notes = list(order)
        return {
            target: tuple(
                sorted(
                    links,
                    key=lambda link: (
                        notes.index(link.note_id),
                        order[link.note_id].get(link.node_id, 0),
                    ),
                )
            )
            for target, links in found.items()
        }

    def link_choices(
        self, query: str, note_id: int, *, here: bool, skip_notebook: int | None = None
    ) -> Choices:
        """The rows of other notes to link to from note ``note_id``: of its own notebook
        (``here``) or of the others, the best first (``core.links.best``). With nothing typed,
        some of each note."""
        words = query.split()
        kinds = ", ".join(f"'{kind.value}'" for kind in sorted(LINKABLE))
        where, params = "", [note_id, note_id]
        extra: list[object] = []
        for word in words:
            where += " AND (n.content || ' ' || notes.title) LIKE ? ESCAPE '\\'"
            escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            extra.append(f"%{escaped}%")
        if skip_notebook is not None:
            where += " AND notebooks.id != ?"
            extra.append(skip_notebook)
        first = " ".join(words).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = self._conn.execute(
            "SELECT n.id, n.content, notes.id, notes.title, notebooks.id, notebooks.name,"
            " count(*) OVER () FROM nodes AS n JOIN notes ON notes.id = n.note_id"
            " JOIN notebooks ON notebooks.id = notes.notebook_id"
            f" WHERE n.type IN ({kinds}) AND trim(n.content) <> '' AND n.note_id != ? AND {_IN_USE}"
            f" AND notebooks.id {'=' if here else '!='}"
            " (SELECT notebook_id FROM notes WHERE id = ?)"
            f" AND n.note_id NOT IN (SELECT note_id FROM boards){where}"
            " ORDER BY n.content NOT LIKE ? ESCAPE '\\', n.content NOT LIKE ? ESCAPE '\\',"
            " notebooks.name COLLATE NOCASE, notebooks.id, notes.position, notes.id,"
            " n.type = 'block', n.id LIMIT ?",
            (*params, *extra, f"{first}%", f"%{first}%", CHOICES if words else -1),
        ).fetchall()
        found = [LinkTarget(row[0], short_title(row[1]), *row[2:6]) for row in rows]
        return best(found, query, rows[0][6] if rows else 0) if words else from_each_note(found)

    def _link_came_back(self, note_id: int, old_id: int, new_id: int) -> None:
        """A deleted row is stored again as ``new_id``: the links stored lead there. What is
        kept aside with the old id finds it by ``lost_rows``."""
        self._conn.execute(
            "INSERT OR REPLACE INTO lost_rows(id, note_id, came_back_as) VALUES (?, ?, ?)",
            (old_id, note_id, new_id),
        )
        for holder in self._link_holders(old_id):
            self._set_text(holder, holder.content, repointed(holder.marks, {old_id: new_id}))

    def _follow_links(
        self, note_id: int, tree: Tree, stored: Mapping[int, Node], ids: Mapping[int, int]
    ) -> None:
        """The links in other notes to rows of ``tree``, just stored over ``stored``, show the
        rows' titles as they are now, and so do links to the rows changed by that."""
        todo = [
            ids.get(node.id, node.id)
            for node in tree.walk()
            if (before := stored.get(node.id)) is None or before.content != node.content
        ]
        done: set[int] = set()
        while todo:
            target = todo.pop()
            if target in done:
                continue
            done.add(target)
            for holder in self._link_holders(target):
                if holder.note_id == note_id:
                    continue  # the edit saw to its own links
                node = self._require_node(target)
                content, marks = retitled(holder.content, holder.marks, {target: title_of(node)})
                if content != holder.content:
                    self._set_text(holder, content, marks)
                    todo.append(holder.id)

    def _link_holders(self, target: int) -> list[Node]:
        rows = self._conn.execute(
            f"SELECT {_columns_of('n')} FROM node_links"
            " JOIN nodes AS n ON n.id = node_links.node_id"
            " WHERE target_id = ?",
            (target,),
        ).fetchall()
        return [_node(row) for row in rows]

    def _set_text(self, node: Node, content: str, marks: Marks) -> None:
        self._conn.execute(
            "UPDATE nodes SET content = ?, marks = ? WHERE id = ?",
            (content, to_json(marks), node.id),
        )

    # The graph sketcher (task 8.10): saved graphs, for the whole app, and the Workshop's plane

    def add_saved_graph(self, name: str, graph: str) -> SavedGraph:
        cur = self._conn.execute(
            "INSERT INTO saved_graphs(name, graph) VALUES (?, ?)", (name, graph)
        )
        return self._require_saved_graph(_lastrowid(cur))

    def restore_saved_graph(self, saved: SavedGraph) -> SavedGraph:
        """Put a deleted one back as it was, its times and (if free) its id included."""
        with self.transaction():
            free = self.get_saved_graph(saved.id) is None
            cur = self._conn.execute(
                "INSERT INTO saved_graphs(id, name, graph, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    saved.id if free else None,
                    saved.name,
                    saved.graph,
                    saved.created_at,
                    saved.updated_at,
                ),
            )
            return self._require_saved_graph(_lastrowid(cur))

    def get_saved_graph(self, graph_id: int) -> SavedGraph | None:
        row = self._conn.execute(
            f"SELECT {_SAVED_GRAPH_COLUMNS} FROM saved_graphs WHERE id = ?", (graph_id,)
        ).fetchone()
        return None if row is None else SavedGraph(*row)

    def list_saved_graphs(self) -> list[SavedGraph]:
        """The last changed first."""
        rows = self._conn.execute(
            f"SELECT {_SAVED_GRAPH_COLUMNS} FROM saved_graphs ORDER BY updated_at DESC, id DESC"
        )
        return [SavedGraph(*row) for row in rows]

    def update_saved_graph(self, graph_id: int, graph: str) -> SavedGraph:
        self._require_saved_graph(graph_id)
        self._conn.execute(
            f"UPDATE saved_graphs SET graph = ?, updated_at = {_NOW} WHERE id = ?",
            (graph, graph_id),
        )
        return self._require_saved_graph(graph_id)

    def rename_saved_graph(self, graph_id: int, name: str) -> SavedGraph:
        """A new name; its place in the list, by when the graph changed, stays."""
        self._require_saved_graph(graph_id)
        self._conn.execute("UPDATE saved_graphs SET name = ? WHERE id = ?", (name, graph_id))
        return self._require_saved_graph(graph_id)

    def delete_saved_graph(self, graph_id: int) -> None:
        self._delete("saved_graphs", graph_id)

    def _require_saved_graph(self, graph_id: int) -> SavedGraph:
        saved = self.get_saved_graph(graph_id)
        if saved is None:
            raise NotFoundError(f"no saved graph {graph_id}")
        return saved

    def graph_plane(self) -> GraphPlane | None:
        """The Workshop's plane as it was left, or None before it was ever used."""
        row = self._conn.execute(
            "SELECT graph, saved_id, latex FROM graph_plane WHERE id = 1"
        ).fetchone()
        return None if row is None else GraphPlane(*row)

    def set_graph_plane(self, plane: GraphPlane) -> None:
        self._conn.execute(
            "INSERT INTO graph_plane(id, graph, saved_id, latex) VALUES (1, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET graph = excluded.graph,"
            " saved_id = excluded.saved_id, latex = excluded.latex",
            (plane.graph, plane.saved_id, plane.latex),
        )

    def image_paths(self, *, versions: bool = True, without: Collection[int] = ()) -> set[str]:
        """Every picture path a node, an autosaved draft, a version or a deleted row still on
        a board refers to (task 5.10: the pictures not in this set are unused; task 6.1 keeps
        old versions' pictures so a restore can bring them back). ``versions`` False leaves the
        versions out, which are slow to read; ``without``: deleted rows to leave out."""
        found = {
            row[0]
            for row in self._conn.execute(
                "SELECT DISTINCT image_path FROM nodes WHERE image_path IS NOT NULL"
            )
        }
        found.update(
            path
            for row_id, path in self._conn.execute(
                "SELECT id, image_path FROM placed_rows WHERE image_path IS NOT NULL"
            )
            if row_id not in without
        )
        for (nodes,) in self._conn.execute("SELECT nodes FROM note_drafts"):
            found.update(
                str(item["image_path"]) for item in json.loads(nodes) if item.get("image_path")
            )
        if not versions:
            return found
        found.update(
            row[0]
            for row in self._conn.execute(
                "SELECT DISTINCT json_extract(item.value, '$.image_path')"
                " FROM note_versions, json_each(note_versions.data, '$.nodes') AS item"
                " WHERE json_extract(item.value, '$.image_path') IS NOT NULL"
            )
        )
        return found

    def search(
        self, query: str, note_id: int | None = None, *, skip_notebook: int | None = None
    ) -> list[Node]:
        """Nodes whose content contains every word of ``query`` (as a word or word
        prefix, ignoring case and accents), best match first.

        A search across every note (no ``note_id``) should pass the Getting started
        notebook's id as ``skip_notebook``: the sandbox is not one of the student's
        notebooks (task 5.10)."""
        match = _match_text(query)
        if not match:
            return []
        sql = (
            f"SELECT {_columns_of('n')}"
            " FROM nodes_fts JOIN nodes AS n ON n.id = nodes_fts.rowid"
            f" JOIN notes ON notes.id = n.note_id WHERE nodes_fts MATCH ? AND {_IN_USE}"
        )
        params: tuple[object, ...] = (match,)
        if note_id is not None:
            sql += " AND n.note_id = ?"
            params += (note_id,)
        if skip_notebook is not None:
            sql += " AND notes.notebook_id != ?"
            params += (skip_notebook,)
        sql += " ORDER BY nodes_fts.rank, n.id"
        return [_node(row) for row in self._conn.execute(sql, params)]

    def search_notes(
        self,
        query: str,
        *,
        skip_notebook: int | None = None,
        tag_ids: Collection[int] = (),
        limit: int = RESULT_LIMIT,
        per_note: int = PER_NOTE,
    ) -> FoundNotes:
        """Every note with a row that ``search`` finds (task 8.23), each with its notebook
        and its best rows: at most ``per_note`` for one note and ``limit`` in all, with
        the totals. With ``tag_ids``, only in notebooks that have any of those tags. Pass
        the Getting started notebook as ``skip_notebook``."""
        match = _match_text(query)
        if not match:
            return FoundNotes()
        where = f"nodes_fts MATCH ? AND {_IN_USE}"
        params: list[object] = [match]
        if skip_notebook is not None:
            where += " AND notes.notebook_id != ?"
            params.append(skip_notebook)
        if tag_ids:
            marks = ", ".join("?" * len(tag_ids))
            where += (
                " AND notes.notebook_id IN"
                f" (SELECT notebook_id FROM notebook_tags WHERE tag_id IN ({marks}))"
            )
            params += tag_ids
        # One row past ``per_note`` for each note: the one "n more in this note" opens.
        # Each such row comes with at least one listed, so twice the limit is enough.
        rows = self._conn.execute(
            "WITH hits AS MATERIALIZED ("
            " SELECT n.id AS id, n.note_id AS note_id, nodes_fts.rank AS score"
            " FROM nodes_fts JOIN nodes AS n ON n.id = nodes_fts.rowid"
            f" JOIN notes ON notes.id = n.note_id WHERE {where}"
            "), placed AS ("
            " SELECT id, note_id,"
            " row_number() OVER (PARTITION BY note_id ORDER BY score, id) AS place,"
            " count(*) OVER (PARTITION BY note_id) AS in_note,"
            " min(score) OVER (PARTITION BY note_id) AS best"
            " FROM hits)"
            " SELECT notes.id, notes.title, notebooks.id, notebooks.name, placed.in_note,"
            " (SELECT count(*) FROM hits), (SELECT count(DISTINCT note_id) FROM hits),"
            " notes.id IN (SELECT note_id FROM boards),"
            f" {_columns_of('n')}"
            " FROM placed JOIN nodes AS n ON n.id = placed.id"
            " JOIN notes ON notes.id = placed.note_id"
            " JOIN notebooks ON notebooks.id = notes.notebook_id"
            " WHERE placed.place <= ?"
            " ORDER BY placed.best, placed.note_id, placed.place LIMIT ?",
            (*params, per_note + 1, 2 * limit),
        ).fetchall()
        found: list[FoundNote] = []
        shown = 0
        for note_id, title, notebook_id, notebook, in_note, _, _, board, *columns in rows:
            node = _node(tuple(columns))
            text = node_text(node)
            heading = self._heading_above(node, text) if very_short(text) else ""
            row = FoundRow(node.id, node.type, text, node.source_page, heading)
            last = found[-1] if found and found[-1].note_id == note_id else None
            if shown < limit and (last is None or len(last.rows) < per_note):
                shown += 1
                if last is None:
                    note = FoundNote(note_id, title, notebook_id, notebook, (row,), in_note)
                    found.append(replace(note, board=bool(board)))
                else:
                    found[-1] = replace(last, rows=(*last.rows, row))
            elif last is not None and last.next_row is None:
                found[-1] = replace(last, next_row=row)
        total, note_total = rows[0][5:7] if rows else (0, 0)
        return FoundNotes(tuple(found), total, note_total)

    # Helpers

    def _heading_above(self, node: Node, text: str) -> str:
        """The nearest chapter or heading ``node`` is under whose text is not ``text``
        again, on one line; empty if there is none."""
        parent = node.parent_id
        while parent is not None:
            parent, kind, content = self._conn.execute(
                "SELECT parent_id, type, content FROM nodes WHERE id = ?", (parent,)
            ).fetchone()
            if kind in (NodeType.CHAPTER, NodeType.HEADING) and says_more(content, text):
                return " ".join(content.split())
        return ""

    def _check_no_cycle(self, node_id: int, new_parent_id: int) -> None:
        ancestor: int | None = new_parent_id
        while ancestor is not None:
            if ancestor == node_id:
                raise TreeCycleError(
                    f"node {node_id} cannot move under itself or its descendant {new_parent_id}"
                )
            row = self._conn.execute(
                "SELECT parent_id FROM nodes WHERE id = ?", (ancestor,)
            ).fetchone()
            if row is None:
                raise NotFoundError(f"node {ancestor} does not exist")
            ancestor = row[0]

    def _update(
        self, table: str, row_id: int, fields: Mapping[str, object], *, touch: bool
    ) -> None:
        changes = {k: v for k, v in fields.items() if not isinstance(v, _Unset)}
        assignments = [f"{column} = ?" for column in changes]
        if touch:
            assignments.append(f"updated_at = {_NOW}")
        if not changes:
            self._require_exists(table, row_id)
            return
        cur = self._conn.execute(
            f"UPDATE {table} SET {', '.join(assignments)} WHERE id = ?",
            (*changes.values(), row_id),
        )
        if cur.rowcount == 0:
            raise NotFoundError(f"no row {row_id} in {table}")

    def _delete(self, table: str, row_id: int) -> None:
        cur = self._conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        if cur.rowcount == 0:
            raise NotFoundError(f"no row {row_id} in {table}")

    def _require_exists(self, table: str, row_id: int) -> None:
        if self._conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)).fetchone() is None:
            raise NotFoundError(f"no row {row_id} in {table}")

    def _require_notebook(self, notebook_id: int) -> Notebook:
        notebook = self.get_notebook(notebook_id)
        if notebook is None:
            raise NotFoundError(f"no notebook {notebook_id}")
        return notebook

    def _require_note(self, note_id: int) -> Note:
        note = self.get_note(note_id)
        if note is None:
            raise NotFoundError(f"no note {note_id}")
        return note

    def _require_node(self, node_id: int) -> Node:
        node = self.get_node(node_id)
        if node is None:
            raise NotFoundError(f"no node {node_id}")
        return node


def _columns_of(table: str) -> str:
    """The node columns, each named with ``table``, for a query that joins others."""
    return ", ".join(f"{table}.{column}" for column in _NODE_COLUMNS.split(", "))


def _match_text(query: str) -> str:
    """The full-text query for rows with every word of ``query``, as a word or the start
    of one. Empty if ``query`` is blank."""
    return " ".join('"' + word.replace('"', '""') + '"*' for word in query.split())


def _check_colour(colour: str) -> str:
    if colour not in TAG_COLOUR_NAMES:
        raise ValueError(f"unknown tag colour {colour!r}")
    return colour


def _lastrowid(cur: sqlite3.Cursor) -> int:
    assert cur.lastrowid is not None
    return cur.lastrowid
