"""Numbered schema migrations and the runner that applies them.

Migration N is ``MIGRATIONS[N - 1]``. Never edit or reorder a migration that has
shipped: add a new one at the end instead.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import Final

_NOW: Final = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

_M0001_INITIAL: Final = f"""
CREATE TABLE notebooks (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    cover       TEXT,
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE notes (
    id           INTEGER PRIMARY KEY,
    notebook_id  INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    title        TEXT NOT NULL,
    source_pdf   TEXT,
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW})
);
CREATE INDEX notes_notebook ON notes(notebook_id);

CREATE TABLE nodes (
    id           INTEGER PRIMARY KEY,
    note_id      INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    parent_id    INTEGER REFERENCES nodes(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    type         TEXT NOT NULL
                 CHECK (type IN ('chapter', 'heading', 'block', 'line', 'image')),
    content      TEXT NOT NULL DEFAULT '',
    style        TEXT NOT NULL DEFAULT '{{}}' CHECK (json_valid(style)),
    source_page  INTEGER CHECK (source_page IS NULL OR source_page >= 1)
);
CREATE INDEX nodes_note_parent ON nodes(note_id, parent_id, position);
CREATE INDEX nodes_parent ON nodes(parent_id);

-- A node's parent must belong to the same note.
CREATE TRIGGER nodes_parent_same_note_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

CREATE TRIGGER nodes_parent_same_note_update BEFORE UPDATE OF parent_id, note_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

-- Full-text index over node content, kept in sync by triggers.
CREATE VIRTUAL TABLE nodes_fts USING fts5(
    content,
    content = 'nodes',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, new.content);
END;

CREATE TRIGGER nodes_fts_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, old.content);
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF content ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, old.content);
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, new.content);
END;
"""

# Image nodes keep their file path here, so content holds only the caption and the
# full-text index never sees folder or file names.
_M0002_IMAGE_PATH: Final = """
ALTER TABLE nodes ADD COLUMN image_path TEXT
    CHECK (image_path IS NULL OR type = 'image');
"""

# The cover gallery, shared by all notebooks. Each photo is a file in ``covers/`` (the
# app's own scaled-down copy); ``notebooks.cover`` holds the file name of the one it uses.
# Removing a photo puts every notebook that used it back to no cover.
_M0003_COVER_IMAGES: Final = f"""
CREATE TABLE cover_images (
    id            INTEGER PRIMARY KEY,
    file_name     TEXT NOT NULL UNIQUE,
    content_hash  TEXT NOT NULL UNIQUE,
    added_at      TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TRIGGER cover_images_delete AFTER DELETE ON cover_images BEGIN
    UPDATE notebooks SET cover = NULL WHERE cover = old.file_name;
END;
"""

# Which part of a cover picture shows when it is cropped to fill the card: a focus point,
# 0..1 across and down the picture, kept as near the middle of the crop as the edges allow.
_M0004_COVER_FOCUS: Final = """
ALTER TABLE notebooks ADD COLUMN cover_x REAL NOT NULL DEFAULT 0.5
    CHECK (cover_x BETWEEN 0 AND 1);
ALTER TABLE notebooks ADD COLUMN cover_y REAL NOT NULL DEFAULT 0.5
    CHECK (cover_y BETWEEN 0 AND 1);
"""

# The order of notes in their notebook, which the student sets in the reader's sidebar.
# Existing notes keep the order they had: the order they were made in.
_M0005_NOTE_POSITION: Final = """
ALTER TABLE notes ADD COLUMN position INTEGER NOT NULL DEFAULT 0;
UPDATE notes SET position = (
    SELECT COUNT(*) FROM notes AS earlier
    WHERE earlier.notebook_id = notes.notebook_id AND earlier.id < notes.id
);
"""

# The autosaved draft of a note in edit mode (task 4.1): its title and every node, as
# JSON, written as the student works and removed on Save or Cancel. A draft still here
# when the note opens is an edit that never ended (the app crashed or was closed), and
# the reader resumes it. Drafts are never searched: the nodes table stays the truth.
_M0006_NOTE_DRAFTS: Final = f"""
CREATE TABLE note_drafts (
    note_id   INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
    title     TEXT NOT NULL,
    nodes     TEXT NOT NULL CHECK (json_valid(nodes)),
    saved_at  TEXT NOT NULL DEFAULT ({_NOW})
);
"""

# Version history (task 6.1): a full copy of a note, its title and every node as JSON,
# taken at import, at each Save and at each restore. Never searched or exported; the
# nodes table stays the truth. ``name`` is set by the student; named versions are never
# pruned.
_M0007_NOTE_VERSIONS: Final = f"""
CREATE TABLE note_versions (
    id          INTEGER PRIMARY KEY,
    note_id     INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    name        TEXT,
    data        TEXT NOT NULL CHECK (json_valid(data))
);
CREATE INDEX note_versions_note ON note_versions(note_id, created_at);
"""

# Which version a restore copied back (task 6.1): its time and, if it had one, its name
# then, so the history can say "Restored from ...". Not a name: restores are pruned as usual.
_M0008_VERSION_RESTORED_FROM: Final = """
ALTER TABLE note_versions ADD COLUMN restored_from_at TEXT;
ALTER TABLE note_versions ADD COLUMN restored_from_name TEXT;
"""

# Inline formatting (task 6.4): bold, italic, code and formula spans of a node's text, as
# a JSON list of [start, end, format] (``core.marks``). ``content`` stays plain text, so
# the full-text index never sees formatting and existing notes need no conversion: their
# nodes start with no marks.
_M0009_NODE_MARKS: Final = """
ALTER TABLE nodes ADD COLUMN marks TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(marks));
"""

# Tables (task 6.9): a new node type, whose ``content`` is JSON cells (``core.table``).
# SQLite cannot change a CHECK in place, so ``nodes`` is rebuilt with the new type list
# and every row copied, ids kept. The new table's parent reference names itself until the
# rename: with foreign keys on, dropping the old table must not cascade into the copy.
# The full-text index keeps its rows (same ids) but its triggers now index a table's cell
# text, one cell per line, never its JSON; other nodes are indexed as before. So the index
# no longer mirrors ``nodes.content`` word for word: never run FTS5's 'rebuild' (it would
# index the JSON) or its 'integrity-check' with rank 1 (it reports the difference).
# ``PRAGMA integrity_check``, which a restore runs, is not affected.
_TABLE_TEXT: Final = (
    "(SELECT COALESCE(group_concat(value, char(10)), '')"
    " FROM json_tree({row}.content, '$.rows') WHERE type = 'text')"
)
_INDEXED_NEW: Final = (
    f"CASE WHEN new.type = 'table' THEN {_TABLE_TEXT.format(row='new')} ELSE new.content END"
)
_INDEXED_OLD: Final = (
    f"CASE WHEN old.type = 'table' THEN {_TABLE_TEXT.format(row='old')} ELSE old.content END"
)
_M0010_TABLES: Final = f"""
-- First the old triggers: dropping the old table deletes its rows, and with foreign keys
-- on, the delete cascading to child rows would fire the index trigger for each of them.
DROP TRIGGER nodes_parent_same_note_insert;
DROP TRIGGER nodes_parent_same_note_update;
DROP TRIGGER nodes_fts_insert;
DROP TRIGGER nodes_fts_delete;
DROP TRIGGER nodes_fts_update;

CREATE TABLE nodes_new (
    id           INTEGER PRIMARY KEY,
    note_id      INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    parent_id    INTEGER REFERENCES nodes_new(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    type         TEXT NOT NULL
                 CHECK (type IN ('chapter', 'heading', 'block', 'line', 'image', 'table')),
    content      TEXT NOT NULL DEFAULT '' CHECK (type != 'table' OR json_valid(content)),
    style        TEXT NOT NULL DEFAULT '{{}}' CHECK (json_valid(style)),
    source_page  INTEGER CHECK (source_page IS NULL OR source_page >= 1),
    image_path   TEXT CHECK (image_path IS NULL OR type = 'image'),
    marks        TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(marks))
);
INSERT INTO nodes_new(id, note_id, parent_id, position, type, content, style, source_page,
                      image_path, marks)
    SELECT id, note_id, parent_id, position, type, content, style, source_page, image_path,
           marks
    FROM nodes;
DROP TABLE nodes;
ALTER TABLE nodes_new RENAME TO nodes;

CREATE INDEX nodes_note_parent ON nodes(note_id, parent_id, position);
CREATE INDEX nodes_parent ON nodes(parent_id);

CREATE TRIGGER nodes_parent_same_note_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

CREATE TRIGGER nodes_parent_same_note_update BEFORE UPDATE OF parent_id, note_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

-- A table never has children.
CREATE TRIGGER nodes_table_childless_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT type FROM nodes WHERE id = new.parent_id) = 'table'
BEGIN
    SELECT RAISE(ABORT, 'a table cannot have children');
END;

CREATE TRIGGER nodes_table_childless_update BEFORE UPDATE OF parent_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT type FROM nodes WHERE id = new.parent_id) = 'table'
BEGIN
    SELECT RAISE(ABORT, 'a table cannot have children');
END;

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, {_INDEXED_NEW});
END;

CREATE TRIGGER nodes_fts_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, {_INDEXED_OLD});
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF content, type ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, {_INDEXED_OLD});
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, {_INDEXED_NEW});
END;
"""

# Task 7.9: a notebook card's own colour (#rrggbb), drawn as a tint over the style; NULL for
# the style's own. Notebook data, so a duplicate copies it and a backup keeps it.
_M0011_CARD_COLOUR: Final = """
ALTER TABLE notebooks ADD COLUMN card_colour TEXT
    CHECK (card_colour IS NULL OR (length(card_colour) = 7 AND card_colour GLOB '#*'));
"""

# Typed equations (task 7.24): a new node type, whose ``content`` is LaTeX source, indexed
# as it is (so search finds ``frac``). Rebuilt as migration 10 did, for the same reasons:
# the old triggers go first, the copy's parent reference names itself until the rename,
# and ids are kept, so the full-text index keeps its rows. An equation, like a table,
# never has children.
_M0012_EQUATIONS: Final = f"""
DROP TRIGGER nodes_parent_same_note_insert;
DROP TRIGGER nodes_parent_same_note_update;
DROP TRIGGER nodes_table_childless_insert;
DROP TRIGGER nodes_table_childless_update;
DROP TRIGGER nodes_fts_insert;
DROP TRIGGER nodes_fts_delete;
DROP TRIGGER nodes_fts_update;

CREATE TABLE nodes_new (
    id           INTEGER PRIMARY KEY,
    note_id      INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    parent_id    INTEGER REFERENCES nodes_new(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    type         TEXT NOT NULL
                 CHECK (type IN ('chapter', 'heading', 'block', 'line', 'image', 'table',
                                 'equation')),
    content      TEXT NOT NULL DEFAULT '' CHECK (type != 'table' OR json_valid(content)),
    style        TEXT NOT NULL DEFAULT '{{}}' CHECK (json_valid(style)),
    source_page  INTEGER CHECK (source_page IS NULL OR source_page >= 1),
    image_path   TEXT CHECK (image_path IS NULL OR type = 'image'),
    marks        TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(marks))
);
INSERT INTO nodes_new(id, note_id, parent_id, position, type, content, style, source_page,
                      image_path, marks)
    SELECT id, note_id, parent_id, position, type, content, style, source_page, image_path,
           marks
    FROM nodes;
DROP TABLE nodes;
ALTER TABLE nodes_new RENAME TO nodes;

CREATE INDEX nodes_note_parent ON nodes(note_id, parent_id, position);
CREATE INDEX nodes_parent ON nodes(parent_id);

CREATE TRIGGER nodes_parent_same_note_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

CREATE TRIGGER nodes_parent_same_note_update BEFORE UPDATE OF parent_id, note_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

-- A table or an equation never has children (the names stay from migration 10).
CREATE TRIGGER nodes_table_childless_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT type FROM nodes WHERE id = new.parent_id) IN ('table', 'equation')
BEGIN
    SELECT RAISE(ABORT, 'a table or an equation cannot have children');
END;

CREATE TRIGGER nodes_table_childless_update BEFORE UPDATE OF parent_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT type FROM nodes WHERE id = new.parent_id) IN ('table', 'equation')
BEGIN
    SELECT RAISE(ABORT, 'a table or an equation cannot have children');
END;

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, {_INDEXED_NEW});
END;

CREATE TRIGGER nodes_fts_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, {_INDEXED_OLD});
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF content, type ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, {_INDEXED_OLD});
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, {_INDEXED_NEW});
END;
"""

# Bookmarked notebooks (task 8.14): when the student bookmarked it, NULL if not. Bookmarked
# notebooks come first on the Notebooks screen. Setting it does not touch ``updated_at``.
_M0013_NOTEBOOK_PINNED: Final = """
ALTER TABLE notebooks ADD COLUMN pinned_at TEXT;
"""

# Notebook tags (task 8.15): a tag has a name, unique ignoring case, and a colour name
# (``notes_helper.core.tags``). Deleting a tag or a notebook drops its links only.
_M0014_TAGS: Final = """
CREATE TABLE tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(name)) > 0),
    colour TEXT NOT NULL
);
CREATE TABLE notebook_tags (
    notebook_id INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (notebook_id, tag_id)
) WITHOUT ROWID;
CREATE INDEX notebook_tags_tag ON notebook_tags(tag_id);
"""

# The graph sketcher (task 8.10). A graph in a note is an image node without a picture file:
# ``graph`` holds its source (``core.graph``, JSON), never indexed for search. Saved graphs
# belong to the whole app, not to a notebook; a note keeps its own copy. ``graph_plane`` is
# the Workshop's plane as it was left (at most one row): its source, the saved graph it was
# opened from, and the LaTeX being typed if it has something wrong in it.
_M0015_GRAPHS: Final = f"""
ALTER TABLE nodes ADD COLUMN graph TEXT
    CHECK (graph IS NULL OR (type = 'image' AND json_valid(graph)));
CREATE TABLE saved_graphs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    graph TEXT NOT NULL CHECK (json_valid(graph)),
    created_at TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at TEXT NOT NULL DEFAULT ({_NOW})
);
CREATE TABLE graph_plane (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    graph TEXT NOT NULL CHECK (json_valid(graph)),
    saved_id INTEGER REFERENCES saved_graphs(id) ON DELETE SET NULL,
    latex TEXT
);
"""

# Concept maps (task 8.11). A board is a note of its own, listed in ``boards`` and hidden from
# the notebook's notes; each of its cards is a node of that note. ``board_cards`` adds the
# card's place and, for a row placed from another note, ``source_id``: that row's id when it
# was placed. ``board_lines`` holds at most one line between two cards.
#
# ``placed_rows`` remembers every row that was ever placed, by that id. A row that is deleted
# leaves its last text here (the triggers), which its cards then show; when an undo or an older
# version brings it back, under a new id, ``came_back_as`` leads there. So nothing that holds
# an old id (a card, a version, a draft, an undo step) has to be changed. This needs an id
# never to go to another row, so ``nodes`` gets AUTOINCREMENT, which SQLite can only add by
# building the table again (the rest of it is as migrations 12 and 15 left it).
_M0016_BOARDS: Final = f"""
DROP TRIGGER nodes_parent_same_note_insert;
DROP TRIGGER nodes_parent_same_note_update;
DROP TRIGGER nodes_table_childless_insert;
DROP TRIGGER nodes_table_childless_update;
DROP TRIGGER nodes_fts_insert;
DROP TRIGGER nodes_fts_delete;
DROP TRIGGER nodes_fts_update;

CREATE TABLE nodes_new (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id      INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    parent_id    INTEGER REFERENCES nodes_new(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    type         TEXT NOT NULL
                 CHECK (type IN ('chapter', 'heading', 'block', 'line', 'image', 'table',
                                 'equation')),
    content      TEXT NOT NULL DEFAULT '' CHECK (type != 'table' OR json_valid(content)),
    style        TEXT NOT NULL DEFAULT '{{}}' CHECK (json_valid(style)),
    source_page  INTEGER CHECK (source_page IS NULL OR source_page >= 1),
    image_path   TEXT CHECK (image_path IS NULL OR type = 'image'),
    marks        TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(marks)),
    graph        TEXT CHECK (graph IS NULL OR (type = 'image' AND json_valid(graph)))
);
INSERT INTO nodes_new(id, note_id, parent_id, position, type, content, style, source_page,
                      image_path, marks, graph)
    SELECT id, note_id, parent_id, position, type, content, style, source_page, image_path,
           marks, graph
    FROM nodes;
DROP TABLE nodes;
ALTER TABLE nodes_new RENAME TO nodes;

CREATE INDEX nodes_note_parent ON nodes(note_id, parent_id, position);
CREATE INDEX nodes_parent ON nodes(parent_id);

CREATE TRIGGER nodes_parent_same_note_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

CREATE TRIGGER nodes_parent_same_note_update BEFORE UPDATE OF parent_id, note_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

CREATE TRIGGER nodes_table_childless_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT type FROM nodes WHERE id = new.parent_id) IN ('table', 'equation')
BEGIN
    SELECT RAISE(ABORT, 'a table or an equation cannot have children');
END;

CREATE TRIGGER nodes_table_childless_update BEFORE UPDATE OF parent_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT type FROM nodes WHERE id = new.parent_id) IN ('table', 'equation')
BEGIN
    SELECT RAISE(ABORT, 'a table or an equation cannot have children');
END;

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, {_INDEXED_NEW});
END;

CREATE TRIGGER nodes_fts_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, {_INDEXED_OLD});
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF content, type ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, {_INDEXED_OLD});
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, {_INDEXED_NEW});
END;

CREATE TABLE boards (
    note_id INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE
);
CREATE TABLE board_cards (
    node_id   INTEGER PRIMARY KEY REFERENCES nodes(id) ON DELETE CASCADE,
    x         REAL NOT NULL,
    y         REAL NOT NULL,
    source_id INTEGER
);
CREATE TABLE board_lines (
    id      INTEGER PRIMARY KEY,
    from_id INTEGER NOT NULL REFERENCES board_cards(node_id) ON DELETE CASCADE,
    to_id   INTEGER NOT NULL REFERENCES board_cards(node_id) ON DELETE CASCADE,
    label   TEXT NOT NULL DEFAULT '',
    arrow   TEXT NOT NULL DEFAULT 'none' CHECK (arrow IN ('none', 'to', 'from', 'both')),
    CHECK (from_id != to_id),
    UNIQUE (from_id, to_id)
);
CREATE INDEX board_lines_to ON board_lines(to_id);

CREATE TABLE placed_rows (
    id           INTEGER PRIMARY KEY,
    note_id      INTEGER NOT NULL,
    note_title   TEXT NOT NULL,
    type         TEXT NOT NULL,
    content      TEXT NOT NULL,
    source_page  INTEGER,
    image_path   TEXT,
    graph        TEXT,
    came_back_as INTEGER
);
CREATE INDEX placed_rows_note ON placed_rows(note_id);

CREATE TRIGGER placed_rows_keep_text BEFORE DELETE ON nodes
WHEN EXISTS (SELECT 1 FROM placed_rows WHERE id = old.id)
BEGIN
    UPDATE placed_rows SET
        type = old.type, content = old.content, source_page = old.source_page,
        image_path = old.image_path, graph = old.graph,
        note_title = COALESCE((SELECT title FROM notes WHERE id = old.note_id), note_title)
    WHERE id = old.id;
END;

-- With the whole note, its title is gone before its nodes are.
CREATE TRIGGER placed_rows_keep_title BEFORE DELETE ON notes BEGIN
    UPDATE placed_rows SET note_title = old.title WHERE note_id = old.id;
END;

ALTER TABLE note_drafts ADD COLUMN board TEXT CHECK (board IS NULL OR json_valid(board));
"""

# Flashcards (task 8.8). Whether a row is a card is in its style (``Style.card``), so it follows
# undo, versions and copies; the index finds those rows. ``cards`` holds what a card has learnt,
# from its first review on, and ``card_reviews`` every grade it got. ``card_rows`` says which
# card a row is. It has no foreign key to ``nodes`` on purpose: a deleted row's card is kept,
# and when an undo or an older version brings the row back under a new id, that id is added,
# so both lead to the same card (node ids are never reused, see migration 16).
_M0017_FLASHCARDS: Final = """
CREATE INDEX nodes_cards ON nodes(note_id) WHERE json_extract(style, '$.card') = 1;
CREATE TABLE cards (
    id           INTEGER PRIMARY KEY,
    phase        INTEGER NOT NULL CHECK (phase IN (1, 2, 3)),
    step         INTEGER,
    stability    REAL NOT NULL,
    difficulty   REAL NOT NULL,
    due          TEXT NOT NULL,
    last_review  TEXT NOT NULL,
    first_review TEXT NOT NULL,
    lapses       INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE card_rows (
    node_id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE
);
CREATE INDEX card_rows_card ON card_rows(card_id);
CREATE TABLE card_reviews (
    id          INTEGER PRIMARY KEY,
    card_id     INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    reviewed_at TEXT NOT NULL,
    grade       INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 4)
);
CREATE INDEX card_reviews_card ON card_reviews(card_id);
"""

# PPTX and DOCX import (task 8.5): the kept original is no longer always a PDF. Its ending says
# which type it is.
_M0018_SOURCE_FILE: Final = """
ALTER TABLE notes RENAME COLUMN source_pdf TO source_file;
"""

# Paused flashcards (task 9.12), by the id of the row, as a new card has no row in ``cards``. No
# foreign key to ``nodes``, as for ``card_rows``: a deleted row that comes back is still paused.
_M0019_PAUSED_CARDS: Final = """
CREATE TABLE paused_cards (
    node_id INTEGER PRIMARY KEY
);
"""

# A notebook's own initials (task 9.6), up to three; NULL: taken from its name.
_M0020_INITIALS: Final = """
ALTER TABLE notebooks ADD COLUMN initials TEXT
    CHECK (initials IS NULL OR length(initials) BETWEEN 1 AND 3);
"""

# A notebook's own font (task 9.8), by name; NULL: the fonts chosen in Settings. The name is kept
# on a computer that does not have the font.
_M0021_NOTEBOOK_FONT: Final = """
ALTER TABLE notebooks ADD COLUMN font TEXT CHECK (font IS NULL OR font <> '');
"""

# Links between notes (task 9.9). A link is a mark of the row it is in, ``[start, end, "link",
# id]``: ``node_links`` only lists them, kept by the triggers whatever writes the row, to find
# what leads to a row. No foreign key on ``target_id``: a link outlives the row it leads to.
#
# ``lost_rows`` says of a deleted row what its links need: the note it was in and, when an undo
# or an older version brought it back, its new id. Ids are never reused (migration 16).
_M0022_LINKS: Final = """
CREATE TABLE node_links (
    node_id   INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    target_id INTEGER NOT NULL,
    PRIMARY KEY (node_id, target_id)
) WITHOUT ROWID;
CREATE INDEX node_links_target ON node_links(target_id);

CREATE TABLE lost_rows (
    id           INTEGER PRIMARY KEY,
    note_id      INTEGER NOT NULL,
    came_back_as INTEGER
);

CREATE TRIGGER node_links_insert AFTER INSERT ON nodes
WHEN instr(new.marks, '"link"') > 0
BEGIN
    INSERT OR IGNORE INTO node_links(node_id, target_id)
        SELECT new.id, json_extract(value, '$[3]') FROM json_each(new.marks)
        WHERE json_extract(value, '$[2]') = 'link';
END;

CREATE TRIGGER node_links_update AFTER UPDATE OF marks ON nodes
WHEN new.marks <> old.marks AND instr(new.marks || old.marks, '"link"') > 0
BEGIN
    DELETE FROM node_links WHERE node_id = new.id;
    INSERT OR IGNORE INTO node_links(node_id, target_id)
        SELECT new.id, json_extract(value, '$[3]') FROM json_each(new.marks)
        WHERE json_extract(value, '$[2]') = 'link';
END;

CREATE TRIGGER lost_rows_keep BEFORE DELETE ON nodes
WHEN EXISTS (SELECT 1 FROM node_links WHERE target_id = old.id)
BEGIN
    INSERT OR REPLACE INTO lost_rows(id, note_id) VALUES (old.id, old.note_id);
END;
"""

# The bin (task 10.2). A deleted note, board or notebook gets the time it was deleted and stays
# where it is, so that nothing that leads to its rows needs mending when it comes back; NULL: in
# use. The notes of a notebook in the bin have none of their own, unless deleted before it.
_M0023_BIN: Final = """
ALTER TABLE notebooks ADD COLUMN deleted_at TEXT;
ALTER TABLE notes ADD COLUMN deleted_at TEXT;
"""

MIGRATIONS: Final[tuple[str, ...]] = (
    _M0001_INITIAL,
    _M0002_IMAGE_PATH,
    _M0003_COVER_IMAGES,
    _M0004_COVER_FOCUS,
    _M0005_NOTE_POSITION,
    _M0006_NOTE_DRAFTS,
    _M0007_NOTE_VERSIONS,
    _M0008_VERSION_RESTORED_FROM,
    _M0009_NODE_MARKS,
    _M0010_TABLES,
    _M0011_CARD_COLOUR,
    _M0012_EQUATIONS,
    _M0013_NOTEBOOK_PINNED,
    _M0014_TAGS,
    _M0015_GRAPHS,
    _M0016_BOARDS,
    _M0017_FLASHCARDS,
    _M0018_SOURCE_FILE,
    _M0019_PAUSED_CARDS,
    _M0020_INITIALS,
    _M0021_NOTEBOOK_FONT,
    _M0022_LINKS,
    _M0023_BIN,
)


class SchemaTooNewError(RuntimeError):
    """The database was written by a newer version of the app."""


def current_version(conn: sqlite3.Connection) -> int:
    """The highest migration applied to ``conn``, or 0 for a new database."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY,"
        f" applied_at TEXT NOT NULL DEFAULT ({_NOW}))"
    )
    row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def migrate(conn: sqlite3.Connection, migrations: Sequence[str] = MIGRATIONS) -> int:
    """Apply every migration ``conn`` has not had yet, in order. Returns how many ran.

    Each migration and its version row commit together, or not at all.
    ``conn`` must be in autocommit mode (``isolation_level=None``).
    """
    if conn.isolation_level is not None:
        raise ValueError("migrate() needs a connection opened with isolation_level=None")
    version = current_version(conn)
    if version > len(migrations):
        raise SchemaTooNewError(
            f"database schema is version {version}, but this app only knows "
            f"{len(migrations)}; update Notes Helper to open it"
        )
    applied = 0
    for number, sql in enumerate(migrations, start=1):
        if number <= version:
            continue
        try:
            conn.executescript(
                f"BEGIN;\n{sql}\n;"
                f"INSERT INTO schema_migrations(version) VALUES ({number});\nCOMMIT;"
            )
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        applied += 1
    return applied
