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
LATEX_TITLE: Final = "LaTeX guide"


@dataclass(frozen=True)
class GuideLink:
    """A web page a guide note points to. It opens in the student's browser only when
    they click it (the app itself never goes online)."""

    text: str
    url: str


# Links shown above a guide note, by its title (task 7.14).
GUIDE_LINKS: Final[dict[str, tuple[GuideLink, ...]]] = {
    LATEX_TITLE: (
        GuideLink(
            "LaTeX maths guide (Wikibooks)", "https://en.wikibooks.org/wiki/LaTeX/Mathematics"
        ),
        GuideLink("LaTeX documentation", "https://www.latex-project.org/help/documentation/"),
    ),
}

# The LaTeX guide's examples (task 7.14): what each shows, and its source. Each draws
# (tests check them with ``core.equation.problem``).
LATEX_EXAMPLES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("Fractions: \\frac{top}{bottom}", ("\\frac{a}{b}", "\\frac{1}{1+x^2}")),
    (
        "Powers and indices: ^ and _, with braces for more than one character",
        ("x^2", "x_1", "e^{-kt}", "a_{n+1}"),
    ),
    ("Roots: \\sqrt, and \\sqrt[n] for other roots", ("\\sqrt{x}", "\\sqrt[3]{8}")),
    (
        "Sums and integrals: limits with _ and ^",
        ("\\sum_{i=1}^{n} i", "\\int_0^1 x^2 \\, dx", "\\lim_{x \\to 0} \\frac{\\sin x}{x}"),
    ),
    ("Greek letters: their names", ("\\alpha + \\beta = \\gamma", "\\Delta G")),
    (
        "Brackets that grow: \\left( and \\right)",
        ("\\left( \\frac{a}{b} \\right)^2",),
    ),
    (
        "Matrices: & between columns, \\\\ between rows",
        ("\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}",),
    ),
    (
        "Cases: the same, with a condition after the &",
        ("f(x) = \\begin{cases} x & x \\geq 0 \\\\ -x & x < 0 \\end{cases}",),
    ),
    ("Words in an equation: \\text{}", ("v = \\frac{d}{t} \\text{ (speed)}",)),
)


def latex_sources() -> list[str]:
    """Every source in the LaTeX guide."""
    return [source for _, sources in LATEX_EXAMPLES for source in sources]


@dataclass(frozen=True)
class GuideRow:
    text: str  # what it does
    shortcuts: tuple[str, ...] = ()  # names in the shortcut table, whose keys are shown
    mouse: str = ""  # a mouse action in key form: "Click", "Shift+Click", "Drag"
    icon: str = ""  # the toolbar button's icon, if it has one
    button: str = ""  # the toolbar button's name
    # A short bold label: the editing guide shows it with the keys on one line and ``text``
    # across the whole panel below (task 7.14, Saving).
    label: str = ""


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
            GuideRow(
                "Paste a screenshot: it becomes a picture row; with a block selected, it "
                "goes in that block as its last row",
                ("paste_rows",),
            ),
            GuideRow("Open the row's menu (focus mode, pills)", ("row_menu",)),
            GuideRow(
                "Open every tool of the edit bar as a list; in a narrow window, ⋯ lists the "
                "ones that do not fit",
                ("more_tools",),
                icon="more_tools",
                button="More tools",
            ),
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
                "Paste below the selected row: copied rows (into any note), or text from "
                "another app as a block per line; a picture goes into the selected block",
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
        "Formatting",
        (
            GuideRow("Bold the selected text, or the selected rows", ("bold",)),
            GuideRow("Italic", ("italic",)),
            GuideRow("Code", ("code",)),
            GuideRow("Formula: maths in the maths font; or type $x^2$", ("formula",)),
            GuideRow("Subscript, as in H₂O", ("subscript",)),
            GuideRow("Superscript, as in x²", ("superscript",)),
            GuideRow(
                "Pick a Greek letter, maths symbol or arrow; or type \\sigma and a space",
                ("symbol",),
                button="Format > Symbol…",
            ),
            GuideRow(
                "Write an equation in LaTeX, drawn on its own row",
                ("equation",),
                button="Format > Equation…",
            ),
            GuideRow(
                "Highlight the selected text in the last colour used; again to take it off",
                ("highlight",),
                icon="highlight",
                button="Highlight",
            ),
            GuideRow(
                "Hide a highlight in study mode: the eye in the Highlight menu, with the "
                "cursor in the highlight",
                icon="eye_off",
                button="Highlight > eye",
            ),
            GuideRow("Insert a chapter after the selected row", ("insert_chapter",)),
            GuideRow("Insert a heading", ("insert_heading",)),
            GuideRow("Insert a block", ("insert_block",)),
            GuideRow("Insert a line", ("insert_line",)),
            GuideRow("Insert a picture", ("insert_image",)),
            GuideRow("Insert a table", ("insert_table",), button="Insert (+) > Table"),
        ),
    ),
    GuideGroup(
        "Saving",
        (
            GuideRow(
                "Save the changes and go back to reading", ("save",), button="\u2713", label="Done"
            ),
            GuideRow("Undo the last change", ("undo",), icon="undo", button="Undo", label="Undo"),
            GuideRow("Redo the undone change", ("redo",), icon="redo", button="Redo", label="Redo"),
            GuideRow("Edit again and undo to go back past a save", ("undo",), label="Undo a save"),
            GuideRow(
                "Opening another note or closing the app saves your changes too",
                label="Leaving",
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


def _equation(source: str) -> GuideNode:
    return GuideNode(NodeType.EQUATION, source)


def latex_nodes(keys: Callable[[str], str]) -> list[GuideNode]:
    """The LaTeX guide: a heading per form, each source on a line, then its equation."""
    nodes = [
        _block(
            "Each line below is the LaTeX you type, and the row under it is what it draws. "
            f"Press {keys('equation')} (or Format > Equation…) in edit mode to write one; "
            "Enter inserts it. Edit any of them here to try."
        ),
    ]
    for title, sources in LATEX_EXAMPLES:
        rows: list[GuideNode] = []
        for source in sources:
            rows += [_line(source), _equation(source)]
        nodes.append(_heading(title, *rows))
    nodes.append(
        _heading(
            "More",
            _line(f"{keys('symbol')} picks a symbol from a list, also while writing an equation."),
            _line(
                "For everything else, open one of the LaTeX guides from the links above "
                "this note: they open in your browser."
            ),
        )
    )
    return nodes


def row_how(row: GuideRow, keys: Callable[[str], str], caps: Callable[[str], str]) -> str:
    """How to do a guide row, in words: "Ctrl+S, or the ✓ button"."""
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
            text = f"{row.label}: {row.text}" if row.label else row.text
            lines.append(_line(f"{text}: {how}." if how else f"{text}."))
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
                        "Importing a PDF is not perfect: every lecture note is laid out "
                        "differently, with different watermarks, text on images, table formats "
                        "and wrongly written equations, and the app can only guess at its "
                        "structure."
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
                    _line(
                        "A notebook is a subject, such as Physics, Biology, Calculus, Chinese etc."
                    ),
                    _line("Each note in it is one lecture note, or something you wrote yourself."),
                    _line("A note is a tree of rows: chapters, headings, blocks and lines."),
                ),
                _heading(
                    "Personalise your workflow",
                    _line(
                        f"Settings (at the bottom of the left edge, or {k('settings')}) has a "
                        "search bar: type what you want to change, such as font or page."
                    ),
                    _line(
                        "Every key can be changed in Settings > Shortcuts: click Change, "
                        "then press the keys you want."
                    ),
                    _line(
                        "The brush button on the Notebooks screen goes straight to the look: "
                        "theme, style, accent and wallpaper (see Look and feel)."
                    ),
                ),
                _heading(
                    "This notebook is a sandbox",
                    _line("Each note here explains one part of the app. Try things out in it."),
                    _line("Do whatever you want to it, you can't break it."),
                    _line(
                        "It starts again clean each time you open it, so keep your own "
                        "notes in a notebook of your own."
                    ),
                    _line(
                        "Want to keep what you did here? Copy to my notebooks, in the banner "
                        "at the top, makes an ordinary notebook of it as it is now."
                    ),
                    _line(
                        f"Open it again any time: Help > Getting started (the ? on the left, "
                        f"or {k('help')})."
                    ),
                    _line("Close it with the ✕ at the top right to go back to where you were."),
                ),
                _heading(
                    "Found a problem?",
                    _line(
                        "Settings > About > Report a problem or request a feature opens the "
                        "app's GitHub Issues page in your browser. Nothing is sent on its own."
                    ),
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
                    _line(
                        "Drop or choose several PDFs at once: each becomes its own note, "
                        "in order of their names, and a summary says how it went."
                    ),
                    _line("The PDF is read in the background; you can cancel at any time."),
                ),
                _heading(
                    "What the import does",
                    _line("Headings, bullets and indentation become the rows of the tree."),
                    _line("Slides with the same title are merged into one heading."),
                    _line(
                        "Subscripts and superscripts stay as they are (H₂O, x²), and text in "
                        "a maths font becomes a formula."
                    ),
                    _line(
                        "An equation plain text cannot hold (a fraction, an integral, a "
                        "matrix) becomes a picture cut from the page, with its text as the "
                        "caption, so search still finds it."
                    ),
                    _line(
                        "Watermarks, headers, footers, page numbers and the table of "
                        "contents are left out. The new note says how many items that was."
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
                        "So expect to edit on your own, treat it as studying the note as you go."
                    ),
                    _line(
                        "Fix the tree in edit mode (see Edit mode and Move under), and crop "
                        "anything wrongly left out from the original PDF."
                    ),
                ),
                _block(
                    "A scanned PDF (pictures of pages) has its text read from the pictures: "
                    "check it against the original PDF.",
                ),
            ),
        ),
        GuideNote(
            "Review and restore",
            (
                _block(
                    "An import is saved at once, and a message above the new note says how many "
                    "items were left out."
                ),
                _heading(
                    "Bring something back",
                    _line(
                        "The original PDF is kept whole. Show it beside the note, press "
                        f"{k('pdf_crop')} and draw a box around what is missing."
                    ),
                    _line("Insert it as text or as a picture."),
                ),
                _heading(
                    "Review before saving",
                    _line(
                        "To check each import first, turn on Review before saving in "
                        "Settings > Import."
                    ),
                    _line(
                        "The review screen then shows three things side by side: the tree, the "
                        "original page and what was left out."
                    ),
                    _line("Every item the import left out is listed, with its page."),
                    _line("Click one to see it on the page."),
                    _line("Restore brings it back into the note. Remove takes it out again."),
                ),
                _heading(
                    "Saving a review",
                    _line(f"Save note ({k('save')}) puts the note in its notebook."),
                    _line("Back leaves without saving anything."),
                ),
                _block(
                    "The review screen does not open again after the note is saved: from then "
                    "on, crop what is missing from the original PDF.",
                ),
            ),
        ),
        GuideNote(
            "Write a blank note",
            (
                _block("Not every note needs a PDF."),
                _heading(
                    "Start a fresh note",
                    _line("Open a notebook and choose + at the top of the sidebar > New note."),
                    _line("Name it in the sidebar, then press Enter to start typing."),
                    _line("A new note you leave without typing anything is not kept."),
                ),
                _heading(
                    "Rename or delete it",
                    _line(
                        "Use the ⋮ menu beside the note's name, or right click the note in "
                        "the sidebar."
                    ),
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
                    _line("Escape, or the ✕ in the search bar, ends the search."),
                    _line(f"{k('find')} puts the cursor in the search bar."),
                    _line(
                        "In study mode, hidden highlights are no match, so the search cannot "
                        "give the answers away."
                    ),
                ),
                _heading(
                    "Searching all notes",
                    _line(
                        "On the Notebooks screen, the search bar finds notebooks by name and "
                        f"text in every note. {k('search_notes')} goes there from any screen."
                    ),
                    _line("Click a result, or press Enter on it, to open the note at that row."),
                    _line(
                        f"Escape clears the search. After {k('search_notes')} in a note, "
                        "Escape in the empty search bar goes back to that note."
                    ),
                    _line(
                        "Only saved text is found: finish editing a note to find what you changed. "
                        "This practice notebook is never searched."
                    ),
                    _line(
                        "To find notebooks by name only, untick Search in notes in the menu "
                        "beside the search bar."
                    ),
                ),
                _heading(
                    "Moving between notes",
                    _line(
                        "At the end of a note, Next and Previous open the notes beside it "
                        f"({k('note_next')} and {k('note_previous')})."
                    ),
                    _line("They do nothing in edit mode: press \u2713 first."),
                ),
                _heading(
                    "Your font",
                    _line(
                        "Settings > Appearance > Note text picks the text size and the font "
                        "of your notes, from the fonts on this computer."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Focus mode and outline",
            (
                _block(
                    "A long note is easier to work through one part at a time.",
                ),
                _heading(
                    "Focus mode",
                    _line(
                        f"Click a row, then press {k('hoist')} or the Focus mode button in "
                        "the header (in a narrow window, ⋮ there has it): only that row and "
                        "what is under it show."
                    ),
                    _line(
                        "The bar above the note shows the path back: click a level to go "
                        f"there, or the note's title for the whole note. {k('step_out')} "
                        "goes up one level."
                    ),
                    _line("Editing, Undo and \u2713 work the same while focused."),
                    _line(
                        "Searching finds only in the focused part and says how many matches "
                        "are outside it. Settings > Reader > Focus mode can make search "
                        "look in the whole note (it leaves focus mode) or hide the path bar."
                    ),
                ),
                _heading(
                    "Outline",
                    _line(
                        f"{k('outline')}, or Outline in a note's ⋮ menu, lists its chapters "
                        "and headings under its name in the sidebar."
                    ),
                    _line(
                        "Click an entry to go there. The part you are reading is drawn in "
                        "the accent colour. Right-click an entry to focus on it."
                    ),
                    _line(
                        "Settings > Reader > Outline depth lists chapters only, or one to "
                        "three heading levels, for long notes."
                    ),
                ),
            ),
        ),
        GuideNote(
            EDITING_TITLE,
            (
                _block(
                    f"Press {k('edit')}, or Edit at the top right, to edit the note. Click any "
                    f"text to type in it. The editing guide ({k('help')}, or Help > "
                    "Editing guide) lists all of this while you work.",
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
            "Formatting and tables",
            (
                _block(
                    "In edit mode, the Format menu and the keys in the Edit mode note style "
                    "part of a row: bold, italic, code and formulas."
                ),
                _heading(
                    "Subscripts and superscripts",
                    _line(
                        f"Select text and press {k('subscript')} for a subscript (H₂O) or "
                        f"{k('superscript')} for a superscript (x²)."
                    ),
                    _line(
                        "With nothing selected, the keys switch it on for what you type "
                        "next; press them again to switch it off."
                    ),
                ),
                _heading(
                    "Highlights",
                    _line(
                        "Select text and choose a colour in Highlight, or press "
                        f"{k('highlight')} for the colour used last."
                    ),
                    _line("No highlight, or the keys again, takes it off."),
                ),
                _heading(
                    "Tables",
                    _line(f"Insert (+) > Table, or {k('insert_table')}, adds a table."),
                    _line(
                        "Tab moves to the next cell. Right-click a cell to add or remove "
                        "rows and columns."
                    ),
                ),
                _heading(
                    "Quick insert",
                    _line(
                        f"{k('insert_chapter')}, {k('insert_heading')}, {k('insert_block')}, "
                        f"{k('insert_line')} and {k('insert_image')} add a chapter, heading, "
                        "block, line or picture after the row you are on."
                    ),
                    _line("Typing # and a space at the start of a row makes it a heading."),
                ),
                _heading(
                    "Pills",
                    _line(
                        "Short lines right under a chapter show as small pills. Block type "
                        "> Toggle pill turns any line into a pill or back into plain text."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Maths and equations",
            (
                _block(
                    "Type maths straight into a note, as on paper or in LaTeX. All of it is "
                    "plain text that search finds and exports keep."
                ),
                _heading(
                    "Symbols",
                    _line(
                        f"While typing, {k('symbol')} (or Format > Symbol…) opens the symbol "
                        "picker: Greek letters, operators, arrows and more. Type to search it "
                        "by name, and pick as many as you like; Esc closes it."
                    ),
                    _line(
                        "Or type a LaTeX name and a space: \\sigma becomes σ, \\to becomes "  # noqa: RUF001
                        f"→. {k('undo')} right after puts the name back."
                    ),
                ),
                _heading(
                    "Formulas in a line",
                    _line(
                        "Type $x^2+1$: the dollar signs go and the text between them becomes "
                        "a formula, drawn in a maths font as in LaTeX."
                    ),
                    _line(
                        f"Or select text and press {k('formula')}. Prices such as $5 are "
                        "left alone."
                    ),
                    _line(
                        "Settings > Editing > Type maths as in LaTeX turns off the typed names "
                        "and dollar signs, for notes with backslashes or dollars in them."
                    ),
                ),
                _heading(
                    "Equations on their own row",
                    _line(
                        f"{k('equation')}, or Format > Equation… or the row menu, opens the "
                        "equation editor under the row: type LaTeX and see it drawn live."
                    ),
                    _line(
                        "Enter inserts it, Shift+Enter adds a line, Esc cancels. Typing "
                        "$$...$$ alone on a row makes one too."
                    ),
                    _line(
                        "Search finds an equation by its LaTeX, and σ finds \\sigma. In study "  # noqa: RUF001
                        "mode a highlighted equation is hidden whole."
                    ),
                    _line("The LaTeX guide, the next note, shows the forms you need most."),
                ),
            ),
        ),
        GuideNote(LATEX_TITLE, tuple(latex_nodes(keys))),
        GuideNote(
            "Study mode",
            (
                _block("Turn highlights into fill-in-the-blank questions to test yourself."),
                _heading(
                    "Make the blanks",
                    _line(
                        "In edit mode, put the cursor in a highlight and press the eye in "
                        "the Highlight menu (also in Format and the row's menu): it is "
                        "hidden in study mode."
                    ),
                    _line("Hide a keyword, or highlight a whole line to hide all of it."),
                    _line(
                        "To hide a heading and its section, fold the heading and hide the "
                        "heading's own text."
                    ),
                ),
                _heading(
                    "Study",
                    _line(
                        "Press Study in the header: each hidden highlight is covered by a "
                        "block of the same width, so its length gives nothing away."
                    ),
                    _line(
                        "Type the answer in the block and press Enter: green is right, red "
                        "shows your answer struck through beside the right one."
                    ),
                    _line(
                        "Small typos on long words still count. Case, extra spaces and "
                        "punctuation at the ends never matter."
                    ),
                    _line(
                        "Tab and Shift+Tab move between blanks. Escape shows one answer "
                        "without answering. Hold the eye at a block's end to peek."
                    ),
                    _line(
                        "Reset covers every blank again; Reveal all shows them all. Nothing "
                        "you type here is saved."
                    ),
                    _line(
                        "Settings > Reader > Study mode can make blanks as long as their "
                        "answers, or turn off the typo allowance."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Original PDF",
            (
                _block(f"{k('pdf_mode')} switches between Notes only, Split and PDF only."),
                _heading(
                    "Same page",
                    _line(
                        "Switching views goes to the same page: the PDF opens where the "
                        "note was, and the note where the PDF was."
                    ),
                    _line(
                        "Settings > Reader > Original PDF turns this off, so each side "
                        "keeps its own place."
                    ),
                ),
                _heading(
                    "With the mouse",
                    _line("Shift and the wheel scroll a zoomed-in page sideways."),
                    _line(
                        "Click the middle button to autoscroll, or hold it and drag to "
                        "move the page. Settings can turn the drag off."
                    ),
                    _line(f"Like a PDF viewer, {caps('Ctrl+Wheel')} zooms in or out."),
                ),
            ),
        ),
        GuideNote(
            "Version history",
            (
                _block(
                    "Every import, and every edit once it is saved, keeps a version of the "
                    "note to go back to."
                ),
                _heading(
                    "Going back",
                    _line(
                        "Choose ⋮ in the header > Version history: versions are listed "
                        "newest first. "
                        "Give one a name to keep it for good."
                    ),
                    _line(
                        "Click one to read it. Restore copies it back as a new version, so "
                        "a restore can be undone by restoring again."
                    ),
                    _line("Restore is off in edit mode: press \u2713 first."),
                    _line(
                        f"Changed something by mistake? Edit again and press {k('undo')}: it "
                        "goes back past the save."
                    ),
                ),
                _heading(
                    "What is kept",
                    _line(
                        "Every version from the last 7 days, then one a day for a month, "
                        "then one a week. Named versions are always kept, and so is the first "
                        "one: Imported note, or Before first edit."
                    ),
                    _line(
                        "Settings > Storage > Version history changes how long every "
                        "version is kept and how many a note may have."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Export and backup",
            (
                _heading(
                    "Export as Markdown or PDF",
                    _line("Use the ⋮ menu beside a note's name > Export..., then pick a format."),
                    _line("Markdown: a .md file, and its pictures in an images folder beside it."),
                    _line(
                        "Markdown has no colours or sizes, so keep working in the app: "
                        "the export is a copy."
                    ),
                    _line(
                        "PDF: the note as it looks, with colours, sizes, highlights, tables, "
                        "pictures and equations, in the light version of your style. "
                        "Good for printing and sharing."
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
        GuideNote(
            "Look and feel",
            (
                _block(
                    "Settings > Appearance sets how the app looks. The brush on the "
                    "Notebooks screen opens it."
                ),
                _heading(
                    "Style and colours",
                    _line(
                        "Style picks one of eight colour schemes, each with a light and a "
                        "dark version; Accent picks the colour of buttons and links."
                    ),
                    _line(
                        "Customise… tints the panels, such as the sidebar and the page, and "
                        "sets the text colour, only as far as text stays easy to read."
                    ),
                    _line("A notebook's ⋮ menu > Colour gives its card a colour of its own."),
                ),
                _heading(
                    "Wallpaper",
                    _line(
                        "Settings > Wallpaper > Rotation: Cycle shows a different picture each "
                        "time the Notebooks screen opens, Slideshow changes it while you look."
                    ),
                    _line("Choose... picks the pictures to rotate: two or more."),
                ),
                _heading(
                    "Motion",
                    _line(
                        "Short animations show what changed: where a jump landed, what folded, "
                        "what was added or deleted. They never make you wait."
                    ),
                    _line(
                        "Settings > Appearance > Interface motion: Follow system, Full, "
                        "Reduced (fades only) or Off."
                    ),
                ),
            ),
        ),
        # Task 7.19
        GuideNote(
            "Themes",
            (
                _block(
                    "Settings > Appearance > Style has eight styles. Import theme..., after "
                    "them, adds a colour scheme you like from elsewhere as a style of your own."
                ),
                _heading(
                    "From VS Code",
                    _line(
                        "Install the theme in VS Code. Its files are in "
                        "%USERPROFILE%\\.vscode\\extensions on Windows, or "
                        "~/.vscode/extensions on a Mac, in a folder named after the theme."
                    ),
                    _line(
                        "Pick its package.json, or any file in its themes folder. If the "
                        "theme comes in several versions, the app lists them by the names "
                        "VS Code shows: pick one."
                    ),
                    _line(
                        "Want the Light and the Dark version? Import each: one import is one style."
                    ),
                ),
                _heading(
                    "Other places",
                    _line(
                        "base16 and base24 schemes: hundreds of .yaml files in the schemes "
                        "collection of tinted-theming on GitHub."
                    ),
                    _line(
                        "themes.zevarix.com: pick a palette, then Export > Selected palette "
                        "(DTCG or JSON)."
                    ),
                    _line(
                        "A friend's style: they use Export... on its ⋮ menu and send you the "
                        ".json file."
                    ),
                ),
                _heading(
                    "What happens",
                    _line(
                        "A theme with only a dark or only a light version gets the other from "
                        "the built-in style closest to it."
                    ),
                    _line(
                        "Colours that would be hard to read are adjusted, and the app lists "
                        "every change."
                    ),
                    _line(
                        "See-through themes, and files for other editors (Sublime, JetBrains, "
                        "Vim), can't be imported: the app says why."
                    ),
                    _line(
                        "The ⋮ menu on a style renames, exports or removes it. Removing the "
                        "style in use goes back to Default."
                    ),
                ),
            ),
        ),
    ]


def count_nodes(nodes: tuple[GuideNode, ...] | list[GuideNode]) -> int:
    return sum(1 + count_nodes(node.children) for node in nodes)
