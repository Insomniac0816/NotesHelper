"""What the help teaches (task 5.3): the editing guide's rows and the Getting started
notebook. Must not import Qt.

``EDITING_GUIDE`` is the editing guide, in groups of rows. Each row says what an action
does and how to do it: the names of its shortcuts in the shortcut table
(``ui.shortcuts``), a mouse action ("Shift+Click"), and the toolbar button that does the
same. The editing guide panel shows it, and the Getting started notebook's editing chapter
is written from it, so the two cover the same ground.

``guide_notes()`` writes the Getting started notebook: real notes made of real nodes, a
sandbox where the student can try anything (the app makes it again, clean, each time it is
opened). The keys in it are filled in when it is made, from the functions passed in, so
they match the platform and the keys in use. It needs no lecture PDF, so nothing in it is
copyrighted material.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from notes_helper.core.model import NodeType

GUIDE_NOTEBOOK_NAME: Final = "Getting started"
EDITING_TITLE: Final = "Edit mode"


@dataclass(frozen=True)
class GuideRow:
    text: str  # what it does
    shortcuts: tuple[str, ...] = ()  # names in the shortcut table, whose keys are shown
    mouse: str = ""  # a mouse action in key form: "Click", "Shift+Click", "Drag"
    icon: str = ""  # the toolbar button's icon, if it has one
    button: str = ""  # the toolbar button's name


@dataclass(frozen=True)
class GuideGroup:
    title: str
    rows: tuple[GuideRow, ...]


EDITING_GUIDE: Final[tuple[GuideGroup, ...]] = (
    GuideGroup(
        "Typing",
        (
            GuideRow("Split the row at the cursor", ("split_row",)),
            GuideRow("New line inside the row", ("line_break",)),
            GuideRow("At the start of a row, join it to the row above", ("join_rows",)),
            GuideRow("Go to the row above or below", ("row_moves",)),
            GuideRow("Paste several lines: one row for each", ("paste_lines",)),
            GuideRow("Paste a screenshot: it becomes a picture row", ("paste_rows",)),
            GuideRow("Open the row's menu (focus mode, pills)", ("row_menu",)),
        ),
    ),
    GuideGroup(
        "Selecting",
        (
            GuideRow("Select a row", mouse="Click"),
            GuideRow("Select every row up to this one", mouse="Shift+Click"),
            GuideRow("Add a row to the selection, or take it out", mouse="Ctrl+Click"),
            GuideRow("Add the row above or below", ("extend_selection",)),
            GuideRow("Stop typing, then clear the selection", ("stop_typing",)),
        ),
    ),
    GuideGroup(
        "Structure",
        (
            GuideRow("Indent: put the rows under the row above", icon="indent", button="Indent"),
            GuideRow("Outdent: move the rows up one level", icon="outdent", button="Outdent"),
            GuideRow("Move the rows up", ("move_up",)),
            GuideRow("Move the rows down", ("move_down",)),
            GuideRow(
                "Move under...: choose a new parent",
                ("move_under",),
                icon="move_under",
                button="Move under...",
            ),
            GuideRow(
                "Drag a row by its handle: a line shows where it will land",
                mouse="Drag",
                icon="grip",
                button="Handle",
            ),
            GuideRow(
                "While dragging, move sideways to change its level: further right puts it "
                "under the row above",
                mouse="Drag",
                icon="grip",
                button="Handle",
            ),
            GuideRow("Copy the selected rows with everything under them", ("copy_rows",)),
            GuideRow("Cut them: copy, then delete; paste to move them", ("cut_rows",)),
            GuideRow(
                "Paste below the selected row: copied rows (into any note), a picture, or "
                "text from another app as a block per line",
                ("paste_rows",),
            ),
            GuideRow(
                "Remove line: delete the row; what is under it moves up",
                icon="delete",
                button="Delete > Remove Line",
            ),
            GuideRow(
                "Drop block: delete the row and everything under it",
                icon="delete",
                button="Delete > Drop Block",
            ),
            GuideRow(
                "Toggle pill: show the selected lines as small pills, or as plain text again; "
                "right-click a line for Pill: automatic, the app's own choice",
                button="Block type > Toggle pill",
            ),
        ),
    ),
    GuideGroup(
        "Saving",
        (
            GuideRow("Save: keep the changes and stop editing", ("save",), button="Save"),
            GuideRow("Cancel: go back to the note as it was at the last Save", button="Cancel"),
            GuideRow("Undo the last change", ("undo",), icon="undo", button="Undo"),
            GuideRow("Redo it", ("redo",), icon="redo", button="Redo"),
            GuideRow(
                "Autosave keeps a draft as you type, so closing the app loses nothing; "
                "the note opens on the draft next time"
            ),
        ),
    ),
)


def guide_shortcuts() -> set[str]:
    """Every shortcut name the editing guide shows."""
    return {name for group in EDITING_GUIDE for row in group.rows for name in row.shortcuts}


@dataclass(frozen=True)
class GuideNode:
    type: NodeType
    content: str
    children: tuple[GuideNode, ...] = ()


@dataclass(frozen=True)
class GuideNote:
    title: str
    nodes: tuple[GuideNode, ...]


def _heading(text: str, *children: GuideNode) -> GuideNode:
    return GuideNode(NodeType.HEADING, text, children)


def _block(text: str, *children: GuideNode) -> GuideNode:
    return GuideNode(NodeType.BLOCK, text, children)


def _line(text: str) -> GuideNode:
    return GuideNode(NodeType.LINE, text)


def row_how(row: GuideRow, keys: Callable[[str], str], caps: Callable[[str], str]) -> str:
    """How to do a guide row, in words: "Ctrl+S, or the Save button"."""
    ways = [keys(name) for name in row.shortcuts]
    if row.mouse:
        ways.append(caps(row.mouse))
    if row.button:
        ways.append(f"the {row.button} button" if ">" not in row.button else row.button)
    return ", or ".join(ways)


def editing_nodes(keys: Callable[[str], str], caps: Callable[[str], str]) -> list[GuideNode]:
    """The editing chapter's groups: a heading each, a line per guide row."""
    nodes = []
    for group in EDITING_GUIDE:
        lines = []
        for row in group.rows:
            how = row_how(row, keys, caps)
            lines.append(_line(f"{row.text}: {how}." if how else f"{row.text}."))
        nodes.append(_heading(group.title, *lines))
    return nodes


def guide_notes(keys: Callable[[str], str], caps: Callable[[str], str]) -> list[GuideNote]:
    """The Getting started notebook's notes. ``keys(name)`` gives the keys of shortcut
    ``name`` as text ("Ctrl+S", "⌘S"); ``caps("Shift+Click")`` writes a mouse action the
    same way."""
    k = keys
    return [
        GuideNote(
            "Welcome",
            (
                _block(
                    "Notes Helper turns lecture PDFs into clean notes you can edit, search "
                    "and export. Everything stays on this computer: no accounts, no internet.",
                ),
                _heading(
                    "Imported notes need checking",
                    _line(
                        "Importing a PDF is not always accurate: every lecture is laid out "
                        "differently, and the app can only guess at its structure."
                    ),
                    _line(
                        "Expect to adjust and edit an imported note by hand: a row at the "
                        "wrong level, a heading read as a line, a missing or extra item."
                    ),
                    _line(
                        "Compare it with the original as you go: Split shows the PDF beside "
                        f"the note ({k('pdf_mode')} switches the view)."
                    ),
                ),
                _heading(
                    "How it is organised",
                    _line("A notebook is a subject, such as Physics."),
                    _line("Each note in it is one lecture, or something you wrote yourself."),
                    _line("A note is a tree of rows: chapters, headings, blocks and lines."),
                ),
                _heading(
                    "This notebook is a sandbox",
                    _line("Each note here explains one part of the app. Try things out in it."),
                    _line("Edit, move or delete anything: you cannot break it."),
                    _line(
                        "It starts again clean each time you open it, so keep your own "
                        "notes in a notebook of your own."
                    ),
                    _line(
                        f"Open it again any time: Help > Getting started (the ? on the left, "
                        f"or {k('help')})."
                    ),
                    _line("Close it with the ✕ at the top right to go back to where you were."),
                ),
            ),
        ),
        GuideNote(
            "Import a lecture PDF",
            (
                _heading(
                    "Bring a PDF in",
                    _line("Drop a PDF anywhere on the window, or open a notebook and use +."),
                    _line("In an empty notebook, drop it on the box, or choose a file."),
                    _line("The PDF is read in the background; you can cancel at any time."),
                ),
                _heading(
                    "What the import does",
                    _line("Headings, bullets and indentation become the rows of the tree."),
                    _line("Slides with the same title are merged into one heading."),
                    _line(
                        "Watermarks, headers, footers, page numbers and the table of "
                        "contents are left out, but kept so you can restore them."
                    ),
                    _line("The original PDF is kept with the note. Each row remembers its page."),
                ),
                _heading(
                    "Check the result",
                    _line(
                        "The import is a best guess, not always accurate: it often needs "
                        "manual adjustment and editing."
                    ),
                    _line(
                        "Fix the tree in edit mode (see Edit mode and Move under), and "
                        "restore anything wrongly left out on the review screen."
                    ),
                ),
                _block(
                    "A scanned PDF (pictures of pages, with no text) cannot be imported yet.",
                ),
            ),
        ),
        GuideNote(
            "Review and restore",
            (
                _block(
                    "Before a note is saved, the review screen shows three things side by "
                    "side: the tree, the original page and what was left out."
                ),
                _heading(
                    "Left out is not deleted",
                    _line("Every item the import left out is listed, with its page."),
                    _line("Click one to see it on the page."),
                    _line("Restore brings it back into the note. Remove takes it out again."),
                ),
                _heading(
                    "Saving",
                    _line(f"Save note ({k('save')}) puts the note in its notebook."),
                    _line("Back leaves without saving anything."),
                ),
            ),
        ),
        GuideNote(
            "Write a blank note",
            (
                _block("Not every note needs a PDF."),
                _heading(
                    "Start one",
                    _line("Open a notebook and choose + > New note."),
                    _line("Name it in the sidebar, then press Enter to start typing."),
                    _line("A new note you leave without typing anything is not kept."),
                ),
                _heading(
                    "Rename or delete it",
                    _line("Use the ⋮ menu beside the note's name in the sidebar."),
                ),
            ),
        ),
        GuideNote(
            "Read and search",
            (
                _heading(
                    "Reading",
                    _line(
                        "The sidebar lists the notes. Drag one to reorder them, or use "
                        f"{caps('Alt+Up')} and {caps('Alt+Down')} on it."
                    ),
                    _line(
                        f"Fold a section with its arrow or {k('toggle_row')}. "
                        f"Collapse all: {k('collapse_all')}. Expand all: {k('expand_all')}."
                    ),
                    _line(
                        "A row's page tag opens the original page; "
                        f"so does {k('open_page')} on the row."
                    ),
                ),
                _heading(
                    "Searching",
                    _line("Type in the search bar: every match in the note is highlighted."),
                    _line(
                        f"{k('next_match')} goes to the next match, "
                        f"{k('previous_match')} to the one before."
                    ),
                    _line("Escape, or Clear search, ends the search."),
                    _line("On the Notebooks screen, the search bar finds notebooks by name."),
                ),
            ),
        ),
        GuideNote(
            EDITING_TITLE,
            (
                _block(
                    f"Press {k('edit')}, or the pencil, to edit the note. Click any text to "
                    "type in it. The editing guide (the ? at the end of the edit bar, or "
                    f"{k('help')}) lists all of this while you work.",
                ),
                *editing_nodes(keys, caps),
            ),
        ),
        GuideNote(
            "Remove line vs Drop block",
            (
                _block("Both are in the Delete menu of the edit bar. Both can be undone."),
                _heading(
                    "Remove line",
                    _line("Deletes only the selected row."),
                    _line("The rows under it move up a level and stay in the note."),
                    _line("Use it for a stray title or a line that should not be there."),
                ),
                _heading(
                    "Drop block",
                    _line("Deletes the selected row and everything under it."),
                    _line("Use it for a whole section you do not need."),
                ),
            ),
        ),
        GuideNote(
            "Move under",
            (
                _block(
                    "Move under... puts the selected rows under another row, which becomes "
                    "their parent. Rows always move with everything under them."
                ),
                _heading(
                    "How",
                    _line(
                        "Select the rows, then press the Move under... button "
                        f"or {k('move_under')}."
                    ),
                    _line("Type to find the new parent in the list, then choose it."),
                    _line("A row cannot move under itself or under its own rows."),
                    _line("All of it is one step: one Undo takes it back."),
                ),
                _heading(
                    "Other ways to move",
                    _line(f"{k('move_up')} and {k('move_down')} move rows past their neighbours."),
                    _line("Drag a row by its handle; a line shows where it will land."),
                    _line(
                        "While dragging, move sideways to change its level: the line starts "
                        "where the row will, and further right puts it under the row above."
                    ),
                    _line("Indent and Outdent move rows one level in or out."),
                ),
            ),
        ),
        GuideNote(
            "Export and backup",
            (
                _heading(
                    "Export as Markdown",
                    _line("Use the ⋮ menu beside a note's name > Export as Markdown..."),
                    _line("You get a .md file, and its pictures in an images folder beside it."),
                    _line(
                        "Markdown has no colours or sizes, so keep working in the app: "
                        "the export is a copy."
                    ),
                ),
                _heading(
                    "Backup",
                    _line(
                        "Settings > Storage > Back up... saves all your notebooks, PDFs, "
                        "pictures and settings in one .zip file."
                    ),
                    _line(
                        "Automatic backups: choose Daily or Weekly and a folder. The newest "
                        "backups are kept there and older ones deleted."
                    ),
                    _line("Restore... replaces your library with a backup and restarts the app."),
                ),
            ),
        ),
    ]


def count_nodes(nodes: tuple[GuideNode, ...] | list[GuideNode]) -> int:
    return sum(1 + count_nodes(node.children) for node in nodes)
