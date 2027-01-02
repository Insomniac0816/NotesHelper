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

from notes_helper.core.callout import Callout
from notes_helper.core.marks import Format, Mark, Marks
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table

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
    ("Fractions, \\frac{top}{bottom}", ("\\frac{a}{b}", "\\frac{1}{1+x^2}")),
    (
        "Powers and indices with ^ and _ (braces around more than one character)",
        ("x^2", "x_1", "e^{-kt}", "a_{n+1}"),
    ),
    ("Roots with \\sqrt, and \\sqrt[n] for other roots", ("\\sqrt{x}", "\\sqrt[3]{8}")),
    (
        "Sums and integrals, with their limits after _ and ^",
        ("\\sum_{i=1}^{n} i", "\\int_0^1 x^2 \\, dx", "\\lim_{x \\to 0} \\frac{\\sin x}{x}"),
    ),
    ("Greek letters by their names", ("\\alpha + \\beta = \\gamma", "\\Delta G")),
    (
        "Brackets that grow, \\left( and \\right)",
        ("\\left( \\frac{a}{b} \\right)^2",),
    ),
    (
        "Matrices, with & between columns and \\\\ between rows",
        ("\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}",),
    ),
    (
        "Cases, the same with a condition after the &",
        ("f(x) = \\begin{cases} x & x \\geq 0 \\\\ -x & x < 0 \\end{cases}",),
    ),
    ("Words in an equation, \\text{}", ("v = \\frac{d}{t} \\text{ (speed)}",)),
)


def latex_sources() -> list[str]:
    """Every source in the LaTeX guide."""
    return [source for _, sources in LATEX_EXAMPLES for source in sources]


# What a notemate pack looks like (task 8.18), one row of the Notemate note.
PACK_TREE: Final = """\
my-notemate.zip
├── main.gif        Idle, the main picture
├── yawn.gif        Idle, a variant
├── typing/
│   ├── main.gif    Typing, the main picture
│   └── fast.gif    Typing, a variant
├── happy/
│   └── jump.gif    Happy
└── sleeping/
    └── main.webp   Sleeping"""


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
            GuideRow("New line inside the row or the table cell", ("line_break",)),
            GuideRow("At the start of a row, join it to the row above", ("join_rows",)),
            GuideRow("Go to the row above or below", ("row_moves",)),
            GuideRow("Paste several lines, one row for each", ("paste_lines",)),
            GuideRow(
                "Paste a screenshot as a picture; with a block selected, it goes in at the end "
                "of that block",
                ("paste_rows",),
            ),
            GuideRow(
                "Open the row's menu, with callouts, flashcards, links to a page and more",
                ("row_menu",),
            ),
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
            GuideRow(
                "Indent the rows, so they go under the row above", icon="indent", button="Indent"
            ),
            GuideRow("Outdent the rows, one level up", icon="outdent", button="Outdent"),
            GuideRow("Move the rows up", ("move_up",)),
            GuideRow("Move the rows down", ("move_down",)),
            GuideRow(
                "Choose another row to put them under",
                ("move_under",),
                icon="move_under",
                button="Move under…",
            ),
            GuideRow(
                "Drag a row by its handle; a line shows where it will land",
                mouse="Drag",
                icon="grip",
                button="Handle",
            ),
            GuideRow(
                "Move sideways while you drag to change its level; further right puts it under "
                "the row above",
                mouse="Drag",
                icon="grip",
                button="Handle",
            ),
            GuideRow("Copy the selected rows with everything under them", ("copy_rows",)),
            GuideRow("Cut them, to paste somewhere else", ("cut_rows",)),
            GuideRow(
                "Paste below the selected row, also in another note; text from another app "
                "becomes a block per line",
                ("paste_rows",),
            ),
            GuideRow(
                "Remove line deletes the row; what is under it moves up",
                icon="delete",
                button="Delete > Remove Line",
            ),
            GuideRow(
                "Drop block deletes the row and everything under it",
                icon="delete",
                button="Delete > Drop Block",
            ),
            GuideRow("Change the rows to a chapter", ("type_chapter",), button="Block type"),
            GuideRow("Change them to a heading", ("type_heading",)),
            GuideRow("Change them to a block", ("type_block",)),
            GuideRow("Change them to a line", ("type_line",)),
            GuideRow(
                "Show the selected lines as small pills, or as plain text again; Pill: automatic, "
                "in the row's menu, lets the app choose",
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
            GuideRow("A formula in the maths font; or type $x^2$", ("formula",)),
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
                "Hide the highlight the cursor is in, for study mode",
                icon="eye_off",
                button="Highlight > eye",
            ),
            GuideRow(
                "Put a line or block, and what is under it, in a coloured box",
                button="Format > Callout",
            ),
            GuideRow("Make the row a flashcard, or stop it being one", ("flashcard",)),
            GuideRow("Insert a chapter after the selected row", ("insert_chapter",)),
            GuideRow("Insert a heading", ("insert_heading",)),
            GuideRow("Insert a block", ("insert_block",)),
            GuideRow("Insert a line", ("insert_line",)),
            GuideRow("Insert a picture", ("insert_image",)),
            GuideRow("Insert a table", ("insert_table",), button="Insert (+) > Table"),
            GuideRow("Insert a graph you draw", button="Insert (+) > Graph…"),
            GuideRow("Insert a chart of your numbers", button="Insert (+) > Chart…"),
            GuideRow("Insert a geometry diagram", button="Insert (+) > Diagram…"),
            GuideRow(
                "Link to a heading of any note; or type [[ and its name",
                ("link",),
                button="Format > Link to a heading…",
            ),
            GuideRow("Follow the link the cursor is in", ("follow_link",), mouse="Ctrl+Click"),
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
    callout: Callout | None = None  # the box drawn around it (task 8.13)
    marks: Marks = ()
    picture: str = ""  # an image row's file in ``ui/help/pictures`` (task 9.18)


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


def _callout(preset: Callout, text: str) -> GuideNode:
    """A line in a box. Only for what a student must not miss: with many, none stands out."""
    return GuideNode(NodeType.LINE, text, callout=preset)


def _code(text: str) -> GuideNode:
    """A line in the code font, where every letter is as wide, so columns stay in line."""
    return GuideNode(NodeType.LINE, text, marks=(Mark(0, len(text), Format.CODE),))


def _picture(name: str, caption: str) -> GuideNode:
    """A screenshot of a step. ``tools/guide_pictures.py`` takes them; the caption is found
    by the search, so it says what the picture shows."""
    return GuideNode(NodeType.IMAGE, caption, picture=f"{name}.webp")


def _table(*rows: tuple[str, ...]) -> GuideNode:
    """A table whose first row is its header."""
    return GuideNode(NodeType.TABLE, Table(rows, header=True).to_json())


def _equation(source: str) -> GuideNode:
    return GuideNode(NodeType.EQUATION, source)


def latex_nodes(keys: Callable[[str], str]) -> list[GuideNode]:
    """The LaTeX guide: a heading per form, each source on a line, then its equation."""
    nodes = [
        _block(
            "You type the first line of each pair, and the row under it is what you get. Press "
            f"{keys('equation')} in edit mode to write one yourself, or change one of these to "
            "see what happens."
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
            _line(
                f"If you can't remember the name of a symbol, {keys('symbol')} works while you "
                "write an equation too."
            ),
            _line("The links above this note open longer guides in your browser."),
        )
    )
    return nodes


HOW_TITLES: Final = ("To do this", "Press or click")


def row_how(row: GuideRow, keys: Callable[[str], str], caps: Callable[[str], str]) -> str:
    """How to do a guide row, in words: "Ctrl+S, or the ✓ button"."""
    ways = [keys(name) for name in row.shortcuts]
    if row.mouse:
        ways.append(caps(row.mouse))
    if row.button:
        ways.append(f"the {row.button} button" if ">" not in row.button else row.button)
    return ", or ".join(ways)


def editing_nodes(keys: Callable[[str], str], caps: Callable[[str], str]) -> list[GuideNode]:
    """The editing chapter's groups: a heading each, with a table of what to do and how."""
    nodes = []
    for group in EDITING_GUIDE:
        rows = [(row.text, row_how(row, keys, caps)) for row in group.rows]
        nodes.append(_heading(group.title, _table(HOW_TITLES, *rows)))
    return nodes


def guide_notes(keys: Callable[[str], str], caps: Callable[[str], str]) -> list[GuideNote]:
    """The Getting started notebook's notes. ``keys(name)`` gives the keys of shortcut
    ``name`` as text ("Ctrl+S", "⌘S"); ``caps("Shift+Click")`` writes a mouse action the
    same way.

    Written as a student who knows the app would tell a friend (task 9.18): what to do and why
    it helps, in short and long sentences, with nothing the screen already says. Keep it so."""
    k = keys
    return [
        GuideNote(
            "Welcome",
            (
                _block(
                    "Notes Helper takes your lecture files and turns them into notes you can "
                    "change, search and study from. It all stays on this computer. You need no "
                    "account, and it works without internet."
                ),
                _heading(
                    "Where things are",
                    _line(
                        "Make a notebook for each subject. Every lecture you import becomes a "
                        "note in it, and you can write notes of your own as well."
                    ),
                    _picture("notebook", "A notebook, with its notes on the left"),
                    _line(
                        "A note is made of rows that sit under each other, like bullets in an "
                        "outline. That is why you can fold a chapter away, move a whole section "
                        "at once, or turn a single row into a flashcard."
                    ),
                ),
                _heading(
                    "Where to start",
                    _line(
                        "Import a lecture, the next note, and see what you get. Imports are not "
                        "perfect, so expect to adjust and edit a few rows."
                    ),
                    _line(
                        "The other notes can wait until you need them. Search for a word at the "
                        "top and you'll find the right one soon enough."
                    ),
                ),
                _heading(
                    "Make it yours",
                    _line(
                        f"Settings is the gear at the bottom left, or {k('settings')}. No need to "
                        "go looking through it. Type what you want to change, like font or page, "
                        "in its search bar."
                    ),
                    _line(
                        "Don't like a shortcut? Go to Settings > Shortcuts, click Change and press "
                        "the keys you'd rather use."
                    ),
                    _line(
                        "The brush on the Notebooks screen takes you straight to the colours and "
                        "the wallpaper."
                    ),
                ),
                _heading(
                    "This notebook is for trying things",
                    _line("Type in it, delete half of it, drag things around. You can't break it."),
                    _callout(
                        Callout.WARNING,
                        "It starts again clean each time you open it, so keep your real notes in a "
                        "notebook of your own.",
                    ),
                    _line(
                        "If you made something here that you'd like to keep, press Copy to my "
                        "notebooks at the top."
                    ),
                    _line(
                        "To come back later, choose Help > Getting started (the ? on the left, or "
                        f"{k('help')}). The ✕ at the top right returns you to where you were."
                    ),
                ),
                _heading(
                    "If something goes wrong",
                    _line(
                        "When the app says Something went wrong, it has also written down what "
                        "happened, in a file called errors.log. Settings > Storage > Open folder "
                        "takes you to it."
                    ),
                    _line(
                        "You can tell us about it with Report a problem or request a feature, in "
                        "Settings > About. That only opens a page in your browser. The app never "
                        "sends the file, so attach it yourself if you want to, and look through it "
                        "first, because it can hold the names of your files."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Import a lecture",
            (
                _block(
                    "Most notes start here. You have the lecture file already, so there is no "
                    "need to type it all out again."
                ),
                _heading(
                    "Bring in a file",
                    _line(
                        "Open the notebook it belongs to, press + above the list of notes and "
                        "pick Import file…"
                    ),
                    _picture("import-menu", "The + above the notes, and Import file… under it"),
                    _line(
                        "Choose the file, then press Import. PDF, PowerPoint (.pptx) and Word "
                        "(.docx) all work."
                    ),
                    _picture("import-files", "A PDF chosen, ready to import"),
                    _line(
                        "Once you know your way around, just drop the file on the open notebook. "
                        "It starts straight away."
                    ),
                    _line(
                        "A whole semester at once is fine too. Every file gets its own note, with "
                        "Lecture 2 before Lecture 10, and Open first note takes you to the start "
                        "when they are done."
                    ),
                    _line(
                        "Picked the wrong file? ✕ stops the import. If you try it from Getting "
                        "started, it asks which of your own notebooks to use, because this one is "
                        "wiped every time."
                    ),
                ),
                _heading(
                    "Read it through once",
                    _line(
                        "The note opens by itself. A strip at the top tells you what was left out, "
                        "which is mostly page numbers, headers and watermarks."
                    ),
                    _picture(
                        "import-done", "A new note, and the strip that says what was left out"
                    ),
                    _line(
                        "The app has to guess how your lecturer laid out the slides, and it won't "
                        "always guess right. You'll find a line at the wrong level, or a heading "
                        "that isn't one."
                    ),
                    _line(
                        "Fix those as you read, with the original beside the note if it helps "
                        f"({k('pdf_mode')}). You'd be reading the lecture anyway, and by the end "
                        "you know what is in it."
                    ),
                ),
                _heading(
                    "What comes along",
                    _line(
                        "Bullets and indents turn into rows you can fold and move. Slides that "
                        "share a title end up under one heading."
                    ),
                    _line(
                        "H₂O and x² stay as they are. Bigger equations come in as pictures, and "
                        "searching for their text still finds them."
                    ),
                    _line(
                        "Tables become real tables if the PDF draws lines around the cells. "
                        "Without lines you get plain rows, since a wrong guess would put numbers "
                        "in the wrong column."
                    ),
                    _line(
                        "Your file is kept with the note, untouched. Whatever the import gets "
                        "wrong, the original is a click away."
                    ),
                ),
                _heading(
                    "Scanned pages",
                    _line(
                        "A scan is really a stack of photos, so the app has to read the words off "
                        "them. That takes a while longer. It still works without internet."
                    ),
                    _callout(
                        Callout.WARNING,
                        "Check numbers and names in a scan against the PDF. A 1 and an l look "
                        "much the same in a photo.",
                    ),
                    _line(
                        "Printed English and Chinese (Simplified or Traditional) come out well. "
                        "Handwriting is hit and miss, and vertical text isn't supported."
                    ),
                    _line("Diagrams on a scan stay behind. Crop the ones you need from the PDF."),
                ),
                _heading(
                    "PowerPoint and Word",
                    _line(
                        "If your lecturer shares the .pptx as well as the PDF, take the .pptx. It "
                        "says which text is a title and which is a bullet, so the app has much "
                        "less to guess."
                    ),
                    _line(
                        "Bar, line and pie charts arrive as charts you can change. A few kinds "
                        "can't be drawn here, and those are left out."
                    ),
                    _line(
                        "Speaker notes are left out as well. If yours are worth keeping, turn off "
                        "Remove speaker notes in Settings > Import first."
                    ),
                    _line(
                        "These notes can't show the original side by side. Open original, in the ⋮ "
                        "menu at the top, opens a copy in PowerPoint or Word."
                    ),
                    _line("An old .ppt or .doc has to be saved as .pptx or .docx first."),
                ),
            ),
        ),
        GuideNote(
            "Review and restore",
            (
                _block(
                    "An import leaves out what nobody wants in their notes, like page numbers and "
                    "watermarks. Now and then it takes something you did want."
                ),
                _heading(
                    "Get something back",
                    _line(
                        f"Your PDF is still there in full. Press {k('pdf_crop')}, draw a box "
                        "around the part you miss, and it goes into the note as text or as a "
                        "picture."
                    ),
                    _line(
                        "PowerPoint and Word files have no crop. Choose ⋮ in the header > Open "
                        "original and copy it from there."
                    ),
                ),
                _heading(
                    "Look before it is saved",
                    _line(
                        "Some people like to check first. Turn on Review before saving in "
                        "Settings > Import, and each import stops at this screen."
                    ),
                    _picture(
                        "review", "The review screen: the note, the page and what was left out"
                    ),
                    _line(
                        "What was left out is sorted by reason, so all the page numbers are "
                        "together and you can skip them. Open a group and click an item to see it "
                        "on the page."
                    ),
                    _line(
                        "Restore puts an item back where it was, and Restore all does it for the "
                        "whole group. Remove all again takes them out once more."
                    ),
                    _line(f"Then press Save note ({k('save')}). Back leaves without keeping it."),
                    _callout(
                        Callout.IMPORTANT,
                        "You only get this screen once. It does not open again after the note is "
                        "saved, so from then on you crop.",
                    ),
                ),
            ),
        ),
        GuideNote(
            "Write a blank note",
            (
                _block(
                    "You can start from nothing too, for a tutorial, a chapter you're reading, or "
                    "a lecture with no slides."
                ),
                _heading(
                    "Start one",
                    _line(
                        "Press + above the list of notes and pick New note. Type a name, press "
                        "Enter, and you're writing."
                    ),
                    _picture("blank-note", "A note of your own, a minute into the lecture"),
                    _line(
                        "If you leave a new note without typing anything in it, it's gone again."
                    ),
                ),
                _heading(
                    "While the lecturer is talking",
                    _line(
                        f"{k('split_row')} gives you the next row. Start a row with # and a space "
                        "and it becomes a heading."
                    ),
                    _line(
                        "Don't bother with the layout yet. Get it down first, and tidy it "
                        "afterwards by dragging rows to where they belong."
                    ),
                ),
                _heading(
                    "Rename or delete it",
                    _line(
                        "Right-click its name in the list, or use the ⋮ beside it. A note you "
                        "delete goes to the bin on the Notebooks screen, so you can get it back."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Organise your notebooks",
            (
                _block(
                    "Three subjects on the Notebooks screen are easy to keep an eye on. After a "
                    "few semesters you may want some order."
                ),
                _picture("home", "The Notebooks screen"),
                _heading(
                    "Keep the ones you use in front",
                    _line(
                        "Click the bookmark in the corner of a cover. That notebook stays first, "
                        "however the rest are sorted."
                    ),
                ),
                _heading(
                    "Tell them apart",
                    _line(
                        "A notebook without a cover picture gets a colour and the first letters of "
                        "its name. If two of yours end up looking the same, pick another Colour in "
                        "the card's ⋮ menu, or type your own letters with Rename and initials…"
                    ),
                    _line(
                        "Change cover, in the same menu, puts a picture there. To see more of it, "
                        "set Card size to Large in Settings > Appearance."
                    ),
                    _line(
                        "Font… gives one notebook a font of its own, say a typewriter font for "
                        "programming. It goes before the font you chose in Settings."
                    ),
                ),
                _heading(
                    "Tags",
                    _line(
                        "Sem 2, Exam soon, whatever helps you. Choose Edit tags… in the ⋮ menu, "
                        "type a name and press Enter."
                    ),
                    _line(
                        "The funnel beside the search bar then shows only the tags you tick. It "
                        "sorts the notebooks as well. Clear filters brings them all back."
                    ),
                    _picture("home-filter", "The funnel, with the tags to filter by"),
                    _line(
                        "To rename a tag, give it another colour or delete it, use the ⋯ beside "
                        "it. Deleting a tag never deletes a notebook."
                    ),
                ),
                _heading(
                    "Get back what you deleted",
                    _line(
                        "Notebooks, notes and concept maps you delete go to the bin first. It's "
                        "the button beside + New notebook."
                    ),
                    _picture("bin", "The bin, with what was deleted this month"),
                    _line(
                        "Restore puts one back where it was, with its pictures, older versions and "
                        "flashcards."
                    ),
                    _line(
                        "After 30 days it's deleted for good. Settings > Storage has 7 days, 90 "
                        "days and Never as well."
                    ),
                    _line(
                        "A single row doesn't go to the bin. Use undo for that, or look in Version "
                        "history. Notes of this guide don't go there either, because the guide "
                        "starts again clean anyway."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Read and search",
            (
                _heading(
                    "Get around a note",
                    _line(
                        f"Fold a heading with its arrow or {k('toggle_row')}. "
                        f"{k('collapse_all')} folds everything, which is a good way to see what a "
                        f"lecture was about, and {k('expand_all')} opens it again."
                    ),
                    _line(
                        "In a note from a PDF, point at a row and a small p. 4 shows at its end. "
                        f"Click that, or press {k('open_page')} on the row, to look at the page it "
                        "came from."
                    ),
                    _line(
                        "At the end of a note, Next and Previous take you on to the notes beside "
                        f"it ({k('note_next')} and {k('note_previous')}). They wait while you're "
                        "editing."
                    ),
                    _line(
                        "The notes on the left are in whatever order you like. Drag one, or press "
                        f"{caps('Alt+Up')} or {caps('Alt+Down')} on it."
                    ),
                ),
                _heading(
                    "Highlight as you read",
                    _line(
                        "Drag over some text and a small icon appears above it. Click that and "
                        "pick a colour. You don't have to press Edit first, and it's saved at once."
                    ),
                    _picture("highlight", "Text selected while reading, and the colours for it"),
                    _line(
                        "Going through a whole chapter? Choose Keep highlighting there, and "
                        "everything you drag over is highlighted until you press Esc."
                    ),
                    _line(
                        f"{k('highlight')} is quicker still, and uses the colour you had last. "
                        f"{k('undo')} takes back what you highlighted while reading. Text in a "
                        "table can only be copied."
                    ),
                ),
                _heading(
                    "Find a word in this note",
                    _line(
                        f"Press {k('find')} and type. Every match lights up, {k('next_match')} "
                        f"goes to the next one and {k('previous_match')} to the one before. Escape "
                        "ends it."
                    ),
                    _picture("search", "Searching a note"),
                ),
                _heading(
                    "Find a word in any note",
                    _line(
                        "You remember the term but not the lecture. "
                        f"{k('search_notes')} looks through the text in every note, from any "
                        "screen. Press Enter on a result and you're at that row."
                    ),
                    _picture("search-all", "One word, found in two notes"),
                    _line(
                        "Cards you wrote on a concept map are found too. This guide isn't, and "
                        "neither is an edit you haven't finished."
                    ),
                    _line(
                        "If you only want notebook names, untick Search in notes in the funnel's "
                        "menu."
                    ),
                ),
                _heading(
                    "Only the note, nothing else",
                    _line(
                        f"{k('full_screen')} gives the note the full screen. Esc brings the rest "
                        "back."
                    ),
                ),
                _heading(
                    "Easier on your eyes",
                    _line(
                        "Text size and the font are under Settings > Appearance > Note text. "
                        "Reader width, a bit further on, makes the lines longer or shorter."
                    ),
                    _line(
                        "If your notes mix languages, Font for other languages gives Chinese, "
                        "Japanese or Arabic a font of its own, even in the middle of an English "
                        "sentence."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Focus mode and outline",
            (
                _block("Two ways to keep your place in a long note."),
                _heading(
                    "Focus mode",
                    _line(
                        f"Click a heading and press {k('hoist')}, or the Focus mode button at the "
                        "top. The rest of the note goes away, so you can work on that one part."
                    ),
                    _picture("focus", "One section in focus mode, with the way back above it"),
                    _line(
                        "The bar above it shows where you are. Click a step to go there, or press "
                        f"{k('step_out')} to go up one. Editing works as usual."
                    ),
                    _line(
                        "Searching stays inside the part you're in and says how many matches are "
                        "elsewhere. Settings > Reader > Focus mode can make it search the whole "
                        "note."
                    ),
                ),
                _heading(
                    "Outline",
                    _line(
                        f"{k('outline')} lists the chapters and headings under the note's name on "
                        "the left. Click one to go there. The part you're reading has the accent "
                        "colour."
                    ),
                    _picture("outline", "The outline of a note, in the list of notes"),
                    _line(
                        "Right-click an entry to focus on it. If the list gets too long, Outline "
                        "depth in Settings > Reader shows fewer levels."
                    ),
                ),
            ),
        ),
        GuideNote(
            EDITING_TITLE,
            (
                _block(
                    f"Press Edit ({k('edit')}), click any row and type. The page stays where it "
                    "was, so you can fix a typo the moment you see it."
                ),
                _picture("edit-mode", "Edit mode, with its tools above the note"),
                _callout(
                    Callout.IMPORTANT,
                    "Leaving a note saves it, and there is no Cancel. If you didn't mean a change, "
                    f"press {k('undo')}. In edit mode it even goes back past the save.",
                ),
                _heading(
                    "What you'll use most",
                    _line(
                        f"{k('split_row')} splits a row in two. {k('join_rows')} at the start of a "
                        "row joins it to the one above."
                    ),
                    _line(
                        f"Press {k('stop_typing')} when you're done with the words and want to "
                        f"work with whole rows. {caps('Shift+Click')} selects all the rows up to "
                        f"there, and {caps('Ctrl+Click')} adds one more."
                    ),
                    _line(
                        "Text you copied from a website turns into a row per line. A screenshot "
                        "turns into a picture, inside the selected block if there is one."
                    ),
                    _line(
                        f"Right-click a row, or press {k('row_menu')}, to see what else you can do "
                        "with it."
                    ),
                    _line(
                        "In a narrow window some of the tools move into the ⋯ at the end of the "
                        f"bar ({k('more_tools')})."
                    ),
                ),
                _heading(
                    "Everything else",
                    _line(
                        f"There is no need to learn all this. {k('help')} opens the same list "
                        "beside your note while you work."
                    ),
                ),
                *editing_nodes(keys, caps),
            ),
        ),
        GuideNote(
            "Remove line vs Drop block",
            (
                _block(
                    "There are two ways to delete, both under Delete in the edit bar, and it "
                    "matters which one you pick."
                ),
                _picture("delete-menu", "Remove Line and Drop Block in the Delete menu"),
                _heading(
                    "Remove line",
                    _line(
                        "Only that row goes. The rows under it move up a level and stay. Use it "
                        "for a heading the import made up, or a stray line."
                    ),
                ),
                _heading(
                    "Drop block",
                    _line(
                        "The row goes, and so does everything under it. Use it for a whole section "
                        "you don't need, like last year's exam dates."
                    ),
                ),
                _line(f"It's easy to pick the wrong one. {k('undo')} brings it all back."),
            ),
        ),
        GuideNote(
            "Move under",
            (
                _block(
                    "Rows sometimes land under the wrong heading. You don't have to cut and paste "
                    "them. Move them, and everything under them comes along."
                ),
                _heading(
                    "Pick the new place from a list",
                    _line(
                        "Select the rows and press Move under… in the edit bar, or "
                        f"{k('move_under')}. Type a few letters of the heading they belong to and "
                        "press Enter."
                    ),
                    _picture("move-under", "Choosing the heading to move the rows under"),
                    _line("Even with twenty rows it's one step, so one undo takes it back."),
                ),
                _heading(
                    "Drag them",
                    _line("Take a row by the handle on its left. A line shows where it will land."),
                    _line(
                        "Move the mouse sideways before you let go to choose the level. Further "
                        "right puts it under the row above."
                    ),
                ),
                _heading(
                    "Use the keys",
                    _line(
                        f"{k('move_up')} and {k('move_down')} take rows past their neighbours. "
                        "Indent and Outdent in the edit bar move them a level in or out."
                    ),
                    _line(
                        "Sometimes a row is in the right place but it's the wrong kind. "
                        f"{k('type_chapter')}, {k('type_heading')}, {k('type_block')} and "
                        f"{k('type_line')} turn it into a chapter, heading, block or line."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Formatting and tables",
            (
                _block("All of this needs edit mode. Most of it is in the Format menu."),
                _heading(
                    "Bold, italic and small numbers",
                    _line(
                        f"Select some text and press {k('bold')} or {k('italic')}, the same as "
                        "everywhere else."
                    ),
                    _line(
                        f"For H₂O, select the 2 and press {k('subscript')}. For x² it's "
                        f"{k('superscript')}. With nothing selected, the key switches it on for "
                        "what you type next, and off when you press it again."
                    ),
                ),
                _heading(
                    "Highlights",
                    _line(
                        f"Select text and press {k('highlight')}, or pick a colour under "
                        "Highlight. No highlight takes it off. You can turn a highlight into a "
                        "question later (see Study mode)."
                    ),
                ),
                _heading(
                    "Callouts",
                    _line(
                        "A callout is a coloured box for the thing you keep forgetting. Click the "
                        "row and choose Format > Callout, or right-click the row > Callout."
                    ),
                    _callout(
                        Callout.TIP,
                        "This one is a Tip. Press Edit and turn it into something else.",
                    ),
                    _line(
                        "Everything under the row goes in the box too. A box can't go inside "
                        "another, and if half the note is in boxes, none of them stands out."
                    ),
                ),
                _heading(
                    "Tables",
                    _line(
                        f"Insert (+) > Table adds one, and so does {k('insert_table')}. Tab goes "
                        f"to the next cell. {k('line_break')} starts a new line in the same cell."
                    ),
                    _picture("table", "Right-click a cell to change the table"),
                    _line(
                        "Drag a column's right edge to make it wider, or double-click the edge to "
                        "fit the text. If it ends up a mess, Column width > Reset all columns "
                        "starts over."
                    ),
                    _line(
                        "A very wide table scrolls sideways with "
                        f"{caps('Shift+Wheel')}, or {caps('Shift+Left')} and {caps('Shift+Right')} "
                        "once you're in it."
                    ),
                ),
                _heading(
                    "New rows without the mouse",
                    _line(
                        f"{k('insert_chapter')}, {k('insert_heading')}, {k('insert_block')} and "
                        f"{k('insert_line')} add a row of that kind after the one you're on, and "
                        f"{k('insert_image')} adds a picture. Typing # and a space at the start of "
                        "a row makes it a heading."
                    ),
                ),
                _heading(
                    "Pills",
                    _line(
                        "Short lines right under a chapter show as small pills. Block type "
                        "> Toggle pill turns one into plain text, or back into a pill."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Links between notes",
            (
                _block(
                    "Week 7 builds on something from week 2. Link the two, and it's one click away "
                    "when you revise."
                ),
                _heading(
                    "Make a link",
                    _line(
                        "While typing in a row, type [[ and a few letters of the heading you want. "
                        f"Pick it and press Enter. {k('link')} opens the same list."
                    ),
                    _picture("link-list", "Type [[ and pick a heading"),
                    _line(
                        "You see this note first, then the rest of the notebook. Headings in other "
                        "notebooks show up once you've typed something."
                    ),
                    _line(
                        "A link always has the name of the heading it goes to. Rename the heading, "
                        "and the link changes with it."
                    ),
                ),
                _heading(
                    "Follow it",
                    _line(
                        "Click it. While you're editing, a click has to put the cursor somewhere, "
                        f"so there it's {caps('Ctrl+Click')} or {k('follow_link')}."
                    ),
                    _line("A strip at the top takes you back to the note you came from."),
                ),
                _heading(
                    "See where a topic comes back",
                    _line(
                        "A heading that something links to has a small chip under it, such as 3 "
                        "links. Click it to see where they are, and go there."
                    ),
                    _picture("link-chip", "The chip under a heading, opened"),
                    _line(
                        "Delete the heading and its links show as broken. Bring it back, with undo "
                        "or from an older version, and they work again."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Charts and diagrams",
            (
                _block(
                    "Both are in Insert (+) in the edit bar. To change one later, go into edit "
                    "mode and double-click it. Graphs of equations have a note of their own, Graph "
                    "sketcher."
                ),
                _heading(
                    "Charts",
                    _line(
                        "Choose Insert (+) > Chart…, pick Bar, Line or Pie, and type your numbers. "
                        "You see the chart change as you type."
                    ),
                    _picture("chart", "The numbers on the left, and the chart they make"),
                    _line(
                        "If the numbers are in a table already, right-click it > Make chart… The "
                        "chart keeps its own copy, so changing the table afterwards doesn't touch "
                        "it."
                    ),
                    _line(
                        "A pie chart gets hard to read with many slices, so it shows the five "
                        "biggest and adds up the rest as Other."
                    ),
                ),
                _heading(
                    "Geometry diagrams",
                    _line(
                        "Insert (+) > Diagram… is for triangles, circles and angles. Pick a tool, "
                        "then click where the points go."
                    ),
                    _picture("diagram", "A triangle in a circle"),
                    _line(
                        "Shapes hold on to their points. Drag one point, and every line that ends "
                        "there follows."
                    ),
                    _line(
                        "Construct does what you'd do with a ruler and compass. It finds a "
                        "midpoint, halves an angle, draws a parallel, a perpendicular or the "
                        "tangents to a circle, and marks where two lines meet. The drawing tells "
                        "you what to click."
                    ),
                    _picture("diagram-construct", "Two tangents to a circle, with their lengths"),
                    _line(
                        "All of that stays right when you drag the points it came from. The points "
                        "it makes are small diamonds while you draw, and you can't drag those. If "
                        "you want to, click one and choose Make free."
                    ),
                    _line(
                        "Nothing is measured unless you ask. Click a line or an angle and turn on "
                        "Measure, and its size stands beside it and changes as you drag. One "
                        "square counts as 1."
                    ),
                    _line(
                        "What you type yourself is never changed. If the question says 30°, write "
                        "30°, and it doesn't have to look like 30° either."
                    ),
                    _line(
                        "For a report, switch from Drawing to LaTeX at the top. That gives you the "
                        "diagram as TikZ code."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Maths and equations",
            (
                _block(
                    "You can type maths without taking your hands off the keyboard, and search "
                    "still finds it."
                ),
                _heading(
                    "A single symbol",
                    _line(
                        "If you know its LaTeX name, type it with a space after it. \\sigma turns "
                        f"into σ and \\to into →. {k('undo')} right away gives you the name back."  # noqa: RUF001
                    ),
                    _line(
                        f"If you don't, {k('symbol')} opens the symbol picker. Search it for theta "
                        "or arrow, click as many as you need, then press Esc."
                    ),
                    _picture("symbols", "The symbol picker"),
                ),
                _heading(
                    "In the middle of a sentence",
                    _line(
                        "Put it between dollar signs, like $x^2+1$. The signs disappear and the "
                        "rest looks like maths. Prices such as $5 are left alone."
                    ),
                    _line(
                        f"{k('formula')} does the same for text you've selected. If your notes are "
                        "full of backslashes anyway, turn off Type maths as in LaTeX in Settings > "
                        "Editing."
                    ),
                ),
                _heading(
                    "On a row of its own",
                    _line(
                        f"{k('equation')} opens the equation editor. Type LaTeX and it's drawn "
                        "while you type. Enter puts it in the note, and Shift+Enter starts another "
                        "line."
                    ),
                    _picture("equation", "The equation editor"),
                    _line("Typing $$…$$ on an empty row gets you there as well."),
                    _line("Never used LaTeX? The next note has the handful of forms you'll need."),
                ),
            ),
        ),
        GuideNote(LATEX_TITLE, tuple(latex_nodes(keys))),
        GuideNote(
            "Study mode",
            (
                _block(
                    "Reading a page again feels like studying. Covering its key words and filling "
                    "them in shows you what you know."
                ),
                _heading(
                    "Choose what to hide",
                    _line(
                        "In edit mode, click in a highlight, open Highlight and press the eye. "
                        "From then on that highlight is a blank in study mode."
                    ),
                    _picture("study-eye", "The eye in the Highlight menu"),
                    _line(
                        "One keyword in a row is usually enough. You can also hide a whole line, "
                        "or a whole section: fold the heading and hide the heading's own text."
                    ),
                ),
                _heading(
                    "Test yourself",
                    _line(
                        "Press Study at the top. Type your answer in a blank and press Enter. "
                        "Green is right. If it's wrong, you see your answer beside the real one."
                    ),
                    _picture("study", "Study mode, with one right, one wrong and one to go"),
                    _line(
                        "Capitals don't matter, and a small typo in a long word is forgiven. Tab "
                        "takes you to the next blank."
                    ),
                    _line(
                        "Stuck? Hold the eye at the end of the blank to peek, or press Escape to "
                        "give up on that one. The search bar won't give the answers away."
                    ),
                    _line(
                        "Reset covers everything again. What you type here isn't kept anywhere, so "
                        "get it wrong as often as you like."
                    ),
                    _line(
                        "Every blank has the same width, so you can't guess from its length. If "
                        "that's too hard, change Blank length in Settings > Reader."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Workshop",
            (
                _block(
                    "Flashcards, concept maps and the graph sketcher live in the Workshop, the "
                    "second button on the left edge."
                ),
                _picture("workshop", "The Workshop, with the switch for its three tools"),
                _heading(
                    "Study, Review, Drill: which one?",
                    _line("The names sound alike, so here they are side by side."),
                    _table(
                        ("", "What it does", "When you want it"),
                        (
                            "Study",
                            "Covers the highlights in a note. It's in the note itself and has "
                            "nothing to do with flashcards.",
                            "You're reading and want to check yourself",
                        ),
                        (
                            "Review",
                            "Asks the flashcards that are due today",
                            "A few minutes every day",
                        ),
                        (
                            "Drill",
                            "Asks all the flashcards of a notebook, a note or a part of it, due or "
                            "not",
                            "The night before a test",
                        ),
                        (
                            "Card box",
                            "Lists every flashcard and shows when each comes back",
                            "You're looking for a card, or want to move or pause some",
                        ),
                        (
                            "Reschedule",
                            "Moves a lot of cards to other days in one go",
                            "A heavy week, or an exam coming up",
                        ),
                    ),
                ),
                _heading(
                    "Back and forth",
                    _line(
                        "Open it from a notebook and you see that notebook's cards and boards. "
                        "Click Workshop in front of its name to see all of them."
                    ),
                    _line(
                        "Back to notes puts you where you were, even if you left in the middle of "
                        "an edit."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Flashcards",
            (
                _block(
                    "You don't have to write flashcards. Any row can be one, with the row as the "
                    "question and whatever is under it as the answer."
                ),
                _heading(
                    "Make a card",
                    _line(
                        f"Click the row and press {k('flashcard')}, or right-click it > Make a "
                        "flashcard. You can do it while you read."
                    ),
                    _picture("card-make", "Make a flashcard, in the row's menu"),
                    _line(
                        "The card is the row, not a copy. Correct the note and you've corrected "
                        "the card. The same keys turn it back into an ordinary row."
                    ),
                ),
                _heading(
                    "Review",
                    _line(
                        "Go to Workshop > Flashcards and press Review all due. You get the cards "
                        "you're about to forget, and a few new ones."
                    ),
                    _picture("card-question", "First the question"),
                    _line(f"Say the answer in your head, then press {k('review_show')}."),
                    _picture("card-answer", "Then the answer, and how well you knew it"),
                    _line(
                        "Be honest here. Missed asks you again in a few minutes. Hard, Good and "
                        "Easy send the card away for longer and longer, and each button says how "
                        "long. That way your time goes to the cards you find difficult."
                    ),
                    _line(
                        f"The keys {caps('1')} to {caps('4')} are quicker than clicking. "
                        f"{k('undo')} takes back a grade, and {k('review_open')} opens the card in "
                        "its note."
                    ),
                    _line("Stop whenever you want. Every answer is saved as you go."),
                ),
                _heading(
                    "Drill",
                    _line(
                        "Start a drill from the Workshop or from the ⋮ at the top of a note. To "
                        "drill just one part of a note, right-click its heading."
                    ),
                    _line(
                        "It's extra practice, so the review dates stay as they are. If you want it "
                        "to count, turn on Drills count towards the schedule in Settings > "
                        "Flashcards."
                    ),
                    _line("The cards in this guide are never due, but you can drill them."),
                ),
                _heading(
                    "Card box",
                    _line(
                        "Press Card box in Workshop > Flashcards to see all your cards, with a "
                        "graph of the days they come back."
                    ),
                    _picture("card-box", "The Card box: the coming month, and every card"),
                    _line(
                        "Click a day to select its cards. Move to day gives them another one, or "
                        "spreads them over a week if it's too many."
                    ),
                    _line(
                        "Pause is for a topic that isn't in this exam. The cards stay away until "
                        "you press Resume. If you've forgotten a card completely, Start again as "
                        "new wipes its dates."
                    ),
                    _line(
                        "Open in note shows you the row, and a strip there brings you back to the "
                        "box."
                    ),
                ),
                _heading(
                    "When you fall behind",
                    _line(
                        "Choose Reschedule > Postpone. It puts off a quarter, half or all of the "
                        "due cards, starting with the ones you know best, and they come back over "
                        "the next 7 days."
                    ),
                    _line(
                        "Bring forward is the opposite, for before an exam. It makes the cards of "
                        "the coming days due today."
                    ),
                    _line(
                        "If that was a mistake, Undo is there until you start a review or leave "
                        "the Workshop."
                    ),
                ),
                _heading(
                    "Good to know",
                    _line(
                        "Delete a row and its card goes too. Bring the row back and the card still "
                        "has its dates."
                    ),
                    _line(
                        "Too many cards a day? In Settings > Flashcards, lower New cards a day "
                        "(20). How well to remember (90%) works the other way round: the higher it "
                        "is, the more often you see a card."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Concept maps",
            (
                _block(
                    "Put ideas on a board and draw the lines between them yourself. Working out "
                    "how two things are connected is the part that helps."
                ),
                _picture("board", "A concept map of one lecture"),
                _heading(
                    "Start a board",
                    _line(
                        "In Workshop > Concept maps, press + beside a notebook. Add from notes "
                        "lists all its rows. Tick a few and place them, or drag them onto the "
                        "board."
                    ),
                    _line(
                        "Double-click an empty spot to write a card of your own. "
                        f"{k('board_new')} makes one that is already joined to the card you chose."
                    ),
                ),
                _heading(
                    "Join the cards",
                    _line(
                        "Drag from a dot on a card's edge to another card. With the keys, press "
                        f"{k('board_connect')}, go to the other card and press Enter."
                    ),
                    _line(
                        "Click a line to write on it. Words like causes or is part of tell you a "
                        "lot more than a bare line."
                    ),
                    _line(
                        "If it gets messy, choose the card that belongs in the middle and press "
                        f"Tidy as mind map. You can still drag cards after that, or move them with "
                        f"{caps('Ctrl+Shift+Up')} and the other arrows."
                    ),
                ),
                _heading(
                    "Cards from your notes",
                    _line(
                        "They stay connected to the row. Change it in the note and the card "
                        "changes. Double-click a card to see what is under that row, or to open "
                        "the note."
                    ),
                    _line(
                        "Delete the row and its card stays on the board, greyed out, with its "
                        "lines."
                    ),
                ),
                _heading(
                    "Saving",
                    _line(
                        f"Leaving the board saves it, and so does {k('save')}. Older versions and "
                        "Export as Markdown… are in its ⋮ menu."
                    ),
                    _line("A board you delete goes to the bin, like a note."),
                ),
            ),
        ),
        GuideNote(
            "Graph sketcher",
            (
                _block(
                    "Type an equation and see its graph. It's in the Workshop, and in edit mode "
                    "under Insert (+) > Graph… for a graph in your note."
                ),
                _picture("graph", "Two curves, and a slider for a"),
                _heading(
                    "What you can type",
                    _line(
                        "y = x^2 or y = sin(x) gives a curve, x^2 + y^2 = 4 a circle, and "
                        "(1, 2), (3, 4) two points."
                    ),
                    _line(
                        "Type a = 2 and you get a slider. Use a in another line, as in y = a x^2, "
                        "and drag it to see what it does."
                    ),
                    _line(
                        "To draw only part of a curve, put 0 < x < 3 behind it in curly brackets."
                    ),
                    _line("When it can't read a line, it says why beside it."),
                ),
                _heading(
                    "Radians or degrees",
                    _callout(
                        Callout.NOTE,
                        "A new graph is in radians, so sin(pi) is 0 and sin(180) is not.",
                    ),
                    _line(
                        "To change that, open Axes and grid, the gear on the graph itself, and "
                        "choose Degrees. The angles you already typed change with it, so "
                        "sin(pi/6) becomes sin(30) and its value stays the same."
                    ),
                    _line(
                        "You can number an axis in multiples of π there too, or in degrees. Every "
                        "graph keeps its own unit."
                    ),
                ),
                _heading(
                    "Inequalities",
                    _line(
                        "Type y < 2x + 1 and that side of the line is filled. The edge is dashed "
                        "for < and >, and solid for <= and >=."
                    ),
                    _line(
                        "With two or more, the part they share stands out. If they share nothing, "
                        "it says so under the lines."
                    ),
                    _picture(
                        "graph-region", "Three inequalities, and the corners of their overlap"
                    ),
                    _line(
                        "For linear programming, go to Axes and grid and tick Mark the corners of "
                        "the overlap. If your teacher shades the part that isn't wanted, there's a "
                        "tick for that as well."
                    ),
                ),
                _heading(
                    "Shade the area under a curve",
                    _line(
                        "Click the coloured dot of the curve. Shade fills the space down to the "
                        "x-axis or to another line, and Value writes the integral or the area on "
                        "it. In an integral, what is below the axis counts as negative."
                    ),
                    _picture("graph-shade", "An area shaded, with its value"),
                    _line("The same dot has the colour of the line, makes it dashed, or hides it."),
                ),
                _heading(
                    "Data from a lab",
                    _line(
                        "Copy two columns from a spreadsheet and paste them into an empty line. "
                        "They become points."
                    ),
                    _line(
                        "Best fit, in the menu of their dot, draws the line through them, with its "
                        "equation and r² if you want. If your points bend, try Quadratic or "
                        "Exponential instead of Line."
                    ),
                    _picture("graph-fit", "Points from a table, and their line of best fit"),
                ),
                _heading(
                    "Distributions",
                    _line(
                        "Add distribution, under your lines, has the normal, binomial, Poisson, t "
                        "and chi-squared ones. Each comes with sliders, so you can watch what n "
                        "and p do."
                    ),
                    _line(
                        "For a probability, put the part you want behind it in curly brackets, "
                        "like 4 <= x <= 6. That part is filled in, with its probability on the "
                        "graph."
                    ),
                    _picture("graph-chance", "A binomial distribution, and one probability"),
                    _line(
                        "Binomial and Poisson are bars, so < and <= give different answers. x < 4 "
                        "leaves out the bar at 4."
                    ),
                ),
                _heading(
                    "Complex numbers",
                    _line(
                        "Tick Complex plane in Axes and grid, and the axes become Re and Im. "
                        "z = 3 + 4i is now an arrow from 0. Click the small arrow beside "
                        "what you typed to show its modulus and argument."
                    ),
                    _line(
                        "Leave z without a value and you can type a locus. |z - 2| = 3 is a "
                        "circle, arg(z - 1) = pi/4 a half-line, and |z| < 2 a filled disc. z^3 = 8 "
                        "marks all three roots."
                    ),
                    _picture(
                        "graph-complex", "A number with its modulus and argument, and a locus"
                    ),
                    _line("Without the tick, i and z are letters like any other."),
                ),
                _heading(
                    "Look around",
                    _line(
                        f"Drag to move, turn the wheel to zoom ({caps('+')} and {caps('-')} work "
                        "as well), "
                        f"and press {k('view_reset')} to see all of it again. "
                        f"{k('full_screen')} gives the graph the whole screen."
                    ),
                ),
                _heading(
                    "Keep it",
                    _line(
                        "Save gives a graph a name, and Saved graphs has them all. Insert into "
                        "note puts it in the note you came from."
                    ),
                    _line(
                        "Double-click a graph in edit mode to change it. The note has its own "
                        "copy, so the saved one stays as it was. Give it a caption with "
                        f"{caps('F2')} and search will find it."
                    ),
                    _line(
                        "For a report in LaTeX, switch from Lines to LaTeX and copy the pgfplots "
                        "code. You can paste some in there too."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Original PDF",
            (
                _block(
                    "If something in a note looks odd, check the real page. "
                    f"{k('pdf_mode')} shows the PDF beside the note, then the PDF alone, then the "
                    "note again."
                ),
                _picture("split", "Split: the note, and the page it came from"),
                _heading(
                    "Side by side",
                    _line("You always land on the same page, whichever way you switch."),
                    _line(
                        "Press the link button above the PDF, or "
                        f"{k('pdf_link')}, and the two follow each other as you scroll. That waits "
                        "while you're typing in a row."
                    ),
                    _line("Both can be turned off in Settings > Reader > Original PDF."),
                ),
                _heading(
                    "Crop what the import missed",
                    _line(
                        "Press the crop button above the PDF, or "
                        f"{k('pdf_crop')}, and draw a box around it. Esc stops."
                    ),
                    _picture("crop", "A box drawn on the page, and what to do with it"),
                    _line(
                        "For a diagram, choose Insert as cropped image. Extract text in box gives "
                        "you text you can edit. A scan has no text to extract, so there you get "
                        "Text from picture."
                    ),
                    _line("It goes in the note after the row you were on."),
                    _line(
                        "Without a mouse, press an arrow key to put a box on the page. The arrows "
                        f"move it, {caps('Shift+Up')} and the others change its size, and Enter "
                        "confirms."
                    ),
                ),
                _heading(
                    "Point a row at a page",
                    _line(
                        "Rows you wrote yourself don't know which page they belong to. In edit "
                        "mode, right-click one > Link to PDF page… and type the number. Unlink, in "
                        "the same menu, takes it off."
                    ),
                ),
                _heading(
                    "Zoom",
                    _line(
                        f"{caps('Ctrl+Wheel')} zooms, like in any PDF viewer. Hold the middle "
                        "button and drag to move the page."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Version history",
            (
                _block(
                    "Every time a note is saved, the app keeps a copy of it. So go ahead and "
                    "change things."
                ),
                _heading(
                    "Go back to an older one",
                    _line(
                        "Choose ⋮ in the header > Version history, and click a version to read it."
                    ),
                    _picture("versions", "The versions of a note, newest first"),
                    _line(
                        "Restore this version makes it the note again. What you had until then is "
                        "kept too, so you can change your mind once more. Finish editing first."
                    ),
                    _line(
                        "For something you did a minute ago there's a quicker way. Press Edit, "
                        f"then {k('undo')}, and it goes back past the save."
                    ),
                ),
                _heading(
                    "How long they are kept",
                    _line(
                        "You have every version of the last 7 days, then one a day for a month, "
                        "then one a week. The very first one always stays."
                    ),
                    _line(
                        "Before you rework a whole note, give its version a name. Those are never "
                        "cleaned up. Settings > Storage has the numbers, if you want to keep more "
                        "or fewer."
                    ),
                ),
            ),
        ),
        GuideNote(
            "Export and backup",
            (
                _heading(
                    "Export a note",
                    _line("Open the ⋮ beside the note's name and choose Export…"),
                    _picture("export", "PDF or Markdown"),
                    _line(
                        "Take PDF for printing or sharing. It looks like the note does, with its "
                        "colours, tables and equations, on a light page."
                    ),
                    _line(
                        "Markdown is plain text with the pictures in a folder beside it, for other "
                        "note apps. Colours and text sizes don't fit in it, so keep working on the "
                        "note in here."
                    ),
                ),
                _heading(
                    "Back up everything",
                    _line(
                        "Your notes are on this computer and nowhere else. If it breaks, so do "
                        "they. Settings > Storage > Back up… puts everything in one .zip file you "
                        "can keep somewhere safe."
                    ),
                    _line(
                        "Or let the app do it. Under Automatic backups, choose Daily or Weekly and "
                        "a folder, on another drive if you have one. Old ones are cleaned up."
                    ),
                    _callout(
                        Callout.WARNING,
                        "Restore… replaces everything you have now with what is in the backup.",
                    ),
                    _line("It's also how you move to a new computer: back up here, restore there."),
                ),
            ),
        ),
        GuideNote(
            "Look and feel",
            (
                _block(
                    "All of this is in Settings > Appearance, and the brush on the Notebooks "
                    "screen goes straight there."
                ),
                _heading(
                    "Colours",
                    _line(
                        "There are eight styles, each in light and dark. Click through a few, the "
                        "app changes at once and the new colours spread over it like ink."
                    ),
                    _picture("styles", "Some of the styles"),
                    _line(
                        "Accent is the colour of buttons and links. Customise… goes further and "
                        "tints the sidebar, the page and the text, as long as you can still read "
                        "it."
                    ),
                ),
                _heading(
                    "Wallpaper",
                    _line(
                        "Put a picture behind the app in Settings > Wallpaper. If you "
                        "like several, set Rotation to Cycle for another one each time you open "
                        "the Notebooks screen, or to Slideshow to have it change while you look."
                    ),
                ),
                _heading(
                    "Movement",
                    _line(
                        "The small animations are there to show where something went. If they "
                        "bother you, set Interface motion to Reduced or Off."
                    ),
                ),
            ),
        ),
        # Task 7.19
        GuideNote(
            "Themes",
            (
                _block(
                    "You're not limited to the eight styles. Import theme…, after the last one in "
                    "Settings > Appearance, brings in a colour scheme from somewhere else."
                ),
                _heading(
                    "From VS Code",
                    _line(
                        "Install the theme in VS Code first. Then press Import theme… and find the "
                        "folder with the theme's name in %USERPROFILE%\\.vscode\\extensions, or on "
                        "a Mac in ~/.vscode/extensions."
                    ),
                    _line(
                        "Pick its package.json. If the theme comes in several versions, the app "
                        "asks which one you want. Import it twice to have both the light and the "
                        "dark one."
                    ),
                ),
                _heading(
                    "From the web",
                    _line(
                        "The tinted-theming collection on GitHub has hundreds of base16 and base24 "
                        "schemes. Any of its .yaml files will do."
                    ),
                    _line(
                        "On themes.zevarix.com, pick a palette, then Export > Selected palette, as "
                        "DTCG or JSON."
                    ),
                ),
                _heading(
                    "From a friend",
                    _line(
                        "They choose Export… in the ⋮ menu of their style and send you the .json "
                        "file. You import it like any other."
                    ),
                ),
                _heading(
                    "What the app does with it",
                    _line(
                        "Many themes are only dark, or only light. The missing half comes from the "
                        "built-in style that is closest."
                    ),
                    _line(
                        "Colours you could hardly read are changed a little, and you get a list of "
                        "which."
                    ),
                    _line(
                        "See-through themes don't work, and neither do files for Sublime, "
                        "JetBrains or Vim. The app tells you when that is the problem."
                    ),
                    _line("To rename or remove your style, use its ⋮ menu."),
                ),
            ),
        ),
        # Tasks 8.20-8.22
        GuideNote(
            "Notemate",
            (
                _block(
                    "A small picture that sits in the corner while you study. Pick yours in "
                    "Settings > Notemate."
                ),
                _picture("notemate", "A notemate beside a note"),
                _heading(
                    "Choose one",
                    _line(
                        "GIFs and animated WebPs move, a PNG or JPEG sits still. The app keeps a "
                        "copy, so you can delete the file you downloaded."
                    ),
                    _line(
                        "Drag it to where you want it, and drag its corner to make it bigger or "
                        f"smaller. {k('notemate')} hides it when you need to concentrate."
                    ),
                    _line(
                        "If it keeps getting in the way of your clicks, turn on Click-through in "
                        "its settings."
                    ),
                ),
                _heading(
                    "Let it react",
                    _line(
                        "You can give it a picture for Typing, one for Happy (you saved, or "
                        "finished a study round) and one for Sleeping (after 5 minutes without a "
                        "key or the mouse). Skip the ones you don't have. The Reactions switch "
                        "turns all three off."
                    ),
                ),
                _heading(
                    "When an idle variant plays",
                    _line(
                        "Give Idle more than one picture and the extra ones, a yawn or a stretch, "
                        "play once in a while."
                    ),
                    _line(
                        "It takes some patience. The main picture always has 45 to 70 seconds to "
                        "itself first, and the count only runs while you can see it."
                    ),
                    _line(
                        "What comes next depends on its loop. If that is 10 seconds or shorter, a "
                        "variant follows within 15 to 45 seconds. A longer one gets a chance each "
                        "time the loop ends, 20% at first and certain about 48 seconds later. A "
                        "still picture counts as a loop of 4 seconds."
                    ),
                    _line(
                        "Too slow for you? Set Liveliness to Lively and those waits are half as "
                        "long. Calm doubles them."
                    ),
                    _line(
                        "If nothing ever plays, check that Interface motion and Play animated "
                        "pictures are on."
                    ),
                ),
                _heading(
                    "Make a pack",
                    _line(
                        "A whole set of pictures can go in one .zip file. Name the folders like "
                        "this, and choose it with Add…"
                    ),
                    _code(PACK_TREE),
                    _line(
                        "The file called main is the one you see most. Without one, the app takes "
                        "the first by name. The Idle pictures may also sit in a folder called idle."
                    ),
                    _line(
                        "Idle takes up to 40 pictures from a pack (6 with Add…, one by one), and "
                        "each reaction up to 4. Whatever doesn't fit is skipped, and you're told "
                        "which."
                    ),
                ),
            ),
        ),
    ]


def count_nodes(nodes: tuple[GuideNode, ...] | list[GuideNode]) -> int:
    return sum(1 + count_nodes(node.children) for node in nodes)
