"""Reading and writing notebooks, notes and nodes.

This is storage only. Tree rules (moving a subtree, promoting children, undo) belong
in ``notes_helper.core``; the one rule enforced here as a safety net is that a node
can never become its own ancestor.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from enum import Enum, auto
from itertools import count
from typing import Any, Final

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
)
from notes_helper.core.note_search import (
    PER_NOTE,
    RESULT_LIMIT,
    FoundNote,
    FoundNotes,
    FoundRow,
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
    "id, name, cover, created_at, updated_at, cover_x, cover_y, card_colour, pinned_at"
)
_DEFAULT_STYLE: Final = Style()
# What storing a note can raise: the database (a full disk, a locked or damaged file) or a
# tree that does not fit the note stored. The edit is then kept (task 8.29).
SAVE_ERRORS: Final = (sqlite3.Error, OSError, ValueError, LookupError)
_VERSION_COLUMNS: Final = (
    "id, note_id, created_at, name, json_extract(data, '$.title'),"
    " restored_from_at, restored_from_name"  # NoteVersion
)
_NODE_COLUMNS: Final = (
    "id, note_id, parent_id, position, type, content, style, source_page, image_path, marks, graph"
)


_SAVED_GRAPH_COLUMNS: Final = "id, name, graph, created_at, updated_at"  # SavedGraph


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

    # Notebooks

    def create_notebook(
        self,
        name: str,
        cover: str | None = None,
        cover_focus: tuple[float, float] = CENTRE,
        card_colour: str | None = None,
    ) -> Notebook:
        """``cover``: None or "" for the default, "color:#rrggbb" or a gallery file name.
        ``cover_focus``: the part of the picture kept in view (see ``Notebook``).
        ``card_colour``: the card's own colour, ``#rrggbb`` (task 7.9)."""
        x, y = normalise_focus(cover_focus)
        cur = self._conn.execute(
            "INSERT INTO notebooks(name, cover, cover_x, cover_y, card_colour)"
            " VALUES (?, ?, ?, ?, ?)",
            (name, normalise_cover(cover), x, y, normalise_card_colour(card_colour)),
        )
        return self._require_notebook(_lastrowid(cur))

    def get_notebook(self, notebook_id: int) -> Notebook | None:
        row = self._conn.execute(
            f"SELECT {_NOTEBOOK_COLUMNS} FROM notebooks WHERE id = ?",
            (notebook_id,),
        ).fetchone()
        return None if row is None else Notebook(*row)

    def list_notebooks(self) -> list[Notebook]:
        rows = self._conn.execute(f"SELECT {_NOTEBOOK_COLUMNS} FROM notebooks ORDER BY id")
        return [Notebook(*row) for row in rows]

    def update_notebook(
        self,
        notebook_id: int,
        *,
        name: str | _Unset = UNSET,
        cover: str | _Unset | None = UNSET,
        cover_focus: tuple[float, float] | _Unset = UNSET,
        card_colour: str | _Unset | None = UNSET,
    ) -> Notebook:
        if not isinstance(cover, _Unset):
            cover = normalise_cover(cover)
        if not isinstance(card_colour, _Unset):
            card_colour = normalise_card_colour(card_colour)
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
        """Delete the notebook with all its notes and their nodes. Their files are not
        touched: see ``notes_helper.db.files.delete_notebook()``."""
        self._delete("notebooks", notebook_id)

    def notebook_summaries(self) -> list[NotebookSummary]:
        """Every notebook with its number of notes and figures (image nodes), ordered by
        id. ``last_changed`` is the latest ``updated_at`` of the notebook and its notes."""
        rows = self._conn.execute(
            "SELECT b.id, b.name, b.cover, b.created_at, b.updated_at, b.cover_x, b.cover_y,"
            " b.card_colour, b.pinned_at,"
            " (SELECT COUNT(*) FROM notes WHERE notebook_id = b.id),"
            " (SELECT COUNT(*) FROM nodes JOIN notes ON notes.id = nodes.note_id"
            "  WHERE notes.notebook_id = b.id AND nodes.type = 'image'),"
            " MAX(b.updated_at,"
            "     COALESCE((SELECT MAX(updated_at) FROM notes WHERE notebook_id = b.id), ''))"
            " FROM notebooks AS b ORDER BY b.id"
        )
        tags = self._tags_by_notebook()
        return [
            NotebookSummary(
                Notebook(*row[:9]),
                notes=row[9],
                figures=row[10],
                last_changed=row[11],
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
            "SELECT COUNT(*) FROM notebook_tags WHERE tag_id = ?", (tag_id,)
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

    def create_note(self, notebook_id: int, title: str, source_pdf: str | None = None) -> Note:
        """A new note, after the notebook's other notes."""
        cur = self._conn.execute(
            "INSERT INTO notes(notebook_id, title, source_pdf, position) VALUES (?, ?, ?,"
            " (SELECT COALESCE(MAX(position) + 1, 0) FROM notes WHERE notebook_id = ?))",
            (notebook_id, title, source_pdf, notebook_id),
        )
        return self._require_note(_lastrowid(cur))

    def get_note(self, note_id: int) -> Note | None:
        row = self._conn.execute(
            "SELECT id, notebook_id, title, source_pdf, created_at, updated_at"
            " FROM notes WHERE id = ?",
            (note_id,),
        ).fetchone()
        return None if row is None else Note(*row)

    def list_notes(self, notebook_id: int) -> list[Note]:
        rows = self._conn.execute(
            "SELECT id, notebook_id, title, source_pdf, created_at, updated_at"
            " FROM notes WHERE notebook_id = ? ORDER BY position, id",
            (notebook_id,),
        )
        return [Note(*row) for row in rows]

    def note_ids(self) -> set[int]:
        """The id of every note in the library."""
        return {row[0] for row in self._conn.execute("SELECT id FROM notes")}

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
        source_pdf: str | _Unset | None = UNSET,
    ) -> Note:
        """Change the given fields. A note moved to another notebook goes after its notes."""
        fields: dict[str, object] = {
            "notebook_id": notebook_id,
            "title": title,
            "source_pdf": source_pdf,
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
        """Delete the note and all its nodes."""
        self._delete("notes", note_id)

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
    ) -> dict[int, int]:
        """Store an edited tree as the note's nodes, in one transaction: nodes not in
        ``tree`` are deleted, changed ones updated, and new ones (negative ids, see
        ``EditSession.new_id``) inserted. Also sets the title if given, marks the note
        changed, drops its draft and records the result as a new version (task 6.1);
        ``restored_from`` is the version a restore copied back, for that version's label.
        ``keep_original``: a note with no version yet first gets one of how it is stored
        now, named so it is never pruned (task 8.29).

        Returns the real id of every new node, by its temporary id.
        """
        if tree.note_id not in (None, note_id):
            raise ValueError(f"the tree belongs to note {tree.note_id}, not {note_id}")
        with self.transaction():
            note = self._require_note(note_id)
            if keep_original and not self.list_versions(note_id):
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
            # Kept nodes move to their new parents before anything is deleted, so a
            # deleted parent's cascade never takes a node that moved out from under it.
            for node in tree.walk():
                before = stored.get(node.id)
                if before is None:
                    continue
                after = replace(node, parent_id=real(node.parent_id))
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
            if title is not None:
                self._conn.execute("UPDATE notes SET title = ? WHERE id = ?", (title, note_id))
            self._conn.execute(f"UPDATE notes SET updated_at = {_NOW} WHERE id = ?", (note_id,))
            self.delete_draft(note_id)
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
        rows = self._conn.execute(
            f"SELECT {_VERSION_COLUMNS} FROM note_versions WHERE note_id = ?"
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
        """A version's nodes as a tree, with the ids they had when it was taken."""
        version = self._require_version(version_id)
        (data,) = self._conn.execute(
            "SELECT data FROM note_versions WHERE id = ?", (version_id,)
        ).fetchone()
        items = json.loads(data)["nodes"]
        return Tree(_node_from_dict(version.note_id, item) for item in items)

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
            old = self.version_tree(version_id)
            temporary = {
                node.id: -n for n, node in enumerate(old.walk(), start=1) if node.id not in stored
            }

            def mapped(node_id: int | None) -> int | None:
                return None if node_id is None else temporary.get(node_id, node_id)

            tree = Tree(
                replace(node, id=temporary.get(node.id, node.id), parent_id=mapped(node.parent_id))
                for node in old.walk()
            )
            ids = self.save_tree(
                version.note_id, tree, title=version.title, now=now, restored_from=version
            )
            latest = self.list_versions(version.note_id)[0]
        new_ids = {old_id: ids[temp] for old_id, temp in temporary.items()}
        return latest, new_ids

    def prune_versions(self, note_id: int, now: datetime | None = None) -> int:
        """Delete the note's versions that pruning does not keep; returns how many."""
        versions = self.list_versions(note_id)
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
        count_, size = self._conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(LENGTH(CAST(data AS BLOB))), 0) FROM note_versions"
        ).fetchone()
        return int(count_), int(size)

    def _version_data(self, note_id: int) -> str:
        """The note as stored now, as a version's ``data``: its title and every node."""
        note = self._require_note(note_id)
        nodes = [item.node for root in self.load_tree(note_id) for item in root.walk()]
        return json.dumps({"title": note.title, "nodes": [_node_to_dict(n) for n in nodes]})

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
        items = json.loads(nodes)
        return NoteDraft(
            note_id, title, tuple(_node_from_dict(note_id, item) for item in items), saved_at
        )

    def delete_draft(self, note_id: int) -> None:
        """Forget the note's draft, if it has one."""
        self._conn.execute("DELETE FROM note_drafts WHERE note_id = ?", (note_id,))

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

    def image_paths(self) -> set[str]:
        """Every picture path a node, an autosaved draft or a version refers to (task
        5.10: the pictures not in this set are unused; task 6.1 keeps old versions'
        pictures so a restore can bring them back)."""
        found = {
            row[0]
            for row in self._conn.execute(
                "SELECT DISTINCT image_path FROM nodes WHERE image_path IS NOT NULL"
            )
        }
        for (nodes,) in self._conn.execute("SELECT nodes FROM note_drafts"):
            found.update(
                str(item["image_path"]) for item in json.loads(nodes) if item.get("image_path")
            )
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
            " WHERE nodes_fts MATCH ?"
        )
        params: tuple[object, ...] = (match,)
        if note_id is not None:
            sql += " AND n.note_id = ?"
            params += (note_id,)
        if skip_notebook is not None:
            sql += " AND n.note_id NOT IN (SELECT id FROM notes WHERE notebook_id = ?)"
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
        where = "nodes_fts MATCH ?"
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
        for note_id, title, notebook_id, notebook, in_note, _, _, *columns in rows:
            node = _node(tuple(columns))
            row = FoundRow(node.id, node.type, node_text(node), node.source_page)
            last = found[-1] if found and found[-1].note_id == note_id else None
            if shown < limit and (last is None or len(last.rows) < per_note):
                shown += 1
                if last is None:
                    found.append(FoundNote(note_id, title, notebook_id, notebook, (row,), in_note))
                else:
                    found[-1] = replace(last, rows=(*last.rows, row))
            elif last is not None and last.next_row is None:
                found[-1] = replace(last, next_row=row)
        total, note_total = rows[0][5:7] if rows else (0, 0)
        return FoundNotes(tuple(found), total, note_total)

    # Helpers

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
