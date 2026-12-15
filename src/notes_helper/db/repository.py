"""Reading and writing notebooks, notes and nodes.

This is storage only. Tree rules (moving a subtree, promoting children, undo) belong
in ``notes_helper.core``; the one rule enforced here as a safety net is that a node
can never become its own ancestor.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from enum import Enum, auto
from itertools import count
from typing import Any, Final

from notes_helper.core.model import (
    CENTRE,
    CoverImage,
    Node,
    NodeType,
    Note,
    Notebook,
    NotebookSummary,
    NoteDraft,
    Style,
    TreeNode,
    normalise_cover,
    normalise_focus,
)
from notes_helper.core.tree import Tree, TreeCycleError

_NOW: Final = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
_NOTEBOOK_COLUMNS: Final = "id, name, cover, created_at, updated_at, cover_x, cover_y"  # Notebook
_DEFAULT_STYLE: Final = Style()
_NODE_COLUMNS: Final = (
    "id, note_id, parent_id, position, type, content, style, source_page, image_path"
)


class _Unset(Enum):
    UNSET = auto()


UNSET: Final = _Unset.UNSET
"""Default for ``update_*`` arguments: leave this field as it is."""


class NotFoundError(LookupError):
    """No row with the given id."""


def _node(row: tuple[Any, ...]) -> Node:
    id_, note_id, parent_id, position, type_, content, style, source_page, image_path = row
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
    )


def _node_to_dict(node: Node) -> dict[str, object]:
    return {
        "id": node.id,
        "parent_id": node.parent_id,
        "position": node.position,
        "type": node.type.value,
        "content": node.content,
        "style": node.style.to_json(),
        "source_page": node.source_page,
        "image_path": node.image_path,
    }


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
    )


class Repository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        if conn.isolation_level is not None:
            raise ValueError("Repository needs a connection from notes_helper.db.connect()")
        self._conn = conn
        self._savepoints = count()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run the block as one transaction; roll it all back if it raises. Nests."""
        name = f"sp{next(self._savepoints)}"
        self._conn.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self._conn.execute(f"ROLLBACK TO {name}")
            self._conn.execute(f"RELEASE {name}")
            raise
        self._conn.execute(f"RELEASE {name}")

    # Notebooks

    def create_notebook(
        self,
        name: str,
        cover: str | None = None,
        cover_focus: tuple[float, float] = CENTRE,
    ) -> Notebook:
        """``cover``: None or "" for the default, "color:#rrggbb" or a gallery file name.
        ``cover_focus``: the part of the picture kept in view (see ``Notebook``)."""
        x, y = normalise_focus(cover_focus)
        cur = self._conn.execute(
            "INSERT INTO notebooks(name, cover, cover_x, cover_y) VALUES (?, ?, ?, ?)",
            (name, normalise_cover(cover), x, y),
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
    ) -> Notebook:
        if not isinstance(cover, _Unset):
            cover = normalise_cover(cover)
        x: float | _Unset = UNSET
        y: float | _Unset = UNSET
        if not isinstance(cover_focus, _Unset):
            x, y = normalise_focus(cover_focus)
        changes = {"name": name, "cover": cover, "cover_x": x, "cover_y": y}
        self._update("notebooks", notebook_id, changes, touch=True)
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
            " (SELECT COUNT(*) FROM notes WHERE notebook_id = b.id),"
            " (SELECT COUNT(*) FROM nodes JOIN notes ON notes.id = nodes.note_id"
            "  WHERE notes.notebook_id = b.id AND nodes.type = 'image'),"
            " MAX(b.updated_at,"
            "     COALESCE((SELECT MAX(updated_at) FROM notes WHERE notebook_id = b.id), ''))"
            " FROM notebooks AS b ORDER BY b.id"
        )
        return [
            NotebookSummary(Notebook(*row[:7]), notes=row[7], figures=row[8], last_changed=row[9])
            for row in rows
        ]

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
    ) -> Node:
        """Insert one node. Without ``position`` it goes after its last sibling.

        For an image, ``content`` is its caption and ``image_path`` its file; only
        the caption is searchable. Other types cannot have an ``image_path``.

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
                " source_page, image_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    note_id,
                    parent_id,
                    position,
                    NodeType(type).value,
                    content,
                    style.to_json(),
                    source_page,
                    image_path,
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
    ) -> Node:
        """Change the given fields of one node. Its children stay attached to it.

        Changing ``type`` away from image clears ``image_path`` unless the call sets
        it too; setting a path on a non-image node raises ``sqlite3.IntegrityError``.
        Raises ``TreeCycleError`` if ``parent_id`` is the node or one of its
        descendants.
        """
        with self.transaction():
            if not isinstance(parent_id, _Unset) and parent_id is not None:
                self._check_no_cycle(node_id, parent_id)
            if (
                not isinstance(type, _Unset)
                and type != NodeType.IMAGE
                and isinstance(image_path, _Unset)
            ):
                image_path = None
            fields: dict[str, object] = {
                "parent_id": parent_id,
                "position": position,
                "type": type if isinstance(type, _Unset) else NodeType(type).value,
                "content": content,
                "style": style if isinstance(style, _Unset) else style.to_json(),
                "source_page": source_page,
                "image_path": image_path,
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

    def save_tree(self, note_id: int, tree: Tree, *, title: str | None = None) -> dict[int, int]:
        """Store an edited tree as the note's nodes, in one transaction: nodes not in
        ``tree`` are deleted, changed ones updated, and new ones (negative ids, see
        ``EditSession.new_id``) inserted. Also sets the title if given, marks the note
        changed and drops its draft.

        Returns the real id of every new node, by its temporary id.
        """
        if tree.note_id not in (None, note_id):
            raise ValueError(f"the tree belongs to note {tree.note_id}, not {note_id}")
        with self.transaction():
            self._require_note(note_id)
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
                    " source_page, image_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        note_id,
                        real(node.parent_id),
                        node.position,
                        node.type.value,
                        node.content,
                        node.style.to_json(),
                        node.source_page,
                        node.image_path,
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
                    " style = ?, source_page = ?, image_path = ? WHERE id = ?",
                    (
                        after.parent_id,
                        after.position,
                        after.type.value,
                        after.content,
                        after.style.to_json(),
                        after.source_page,
                        after.image_path,
                        after.id,
                    ),
                )
            gone = [(node_id,) for node_id in stored if node_id not in tree]
            self._conn.executemany("DELETE FROM nodes WHERE id = ?", gone)
            if title is not None:
                self._conn.execute("UPDATE notes SET title = ? WHERE id = ?", (title, note_id))
            self._conn.execute(f"UPDATE notes SET updated_at = {_NOW} WHERE id = ?", (note_id,))
            self.delete_draft(note_id)
        return ids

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
        """The note's autosaved edit session, if one was left (never saved or cancelled)."""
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

    def image_paths(self) -> set[str]:
        """Every picture path a node or an autosaved draft refers to (task 5.10: the
        pictures not in this set are unused)."""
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
        return found

    def search(
        self, query: str, note_id: int | None = None, *, skip_notebook: int | None = None
    ) -> list[Node]:
        """Nodes whose content contains every word of ``query`` (as a word or word
        prefix, ignoring case and accents), best match first.

        A search across every note (no ``note_id``) should pass the Getting started
        notebook's id as ``skip_notebook``: the sandbox is not one of the student's
        notebooks (task 5.10)."""
        words = query.split()
        if not words:
            return []
        match = " ".join('"' + word.replace('"', '""') + '"*' for word in words)
        sql = (
            f"SELECT {', '.join('n.' + c for c in _NODE_COLUMNS.split(', '))}"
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


def _lastrowid(cur: sqlite3.Cursor) -> int:
    assert cur.lastrowid is not None
    return cur.lastrowid
