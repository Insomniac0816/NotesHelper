"""Links between notes (task 9.9): what the open note's links lead to, what links to it, and the
way there and back.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Slot,
)

from notes_helper.core.links import (
    Backlink,
    LinkTarget,
    backlinks_in,
    choices_in,
    targets_of,
    title_of,
)
from notes_helper.core.search import (
    reading_order,
)
from notes_helper.ui.editor.link_picker import OTHERS, THIS_NOTE, THIS_NOTEBOOK, Group
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.reader_part import ReaderPart

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

FROM_LINK_TEXT: Final = "Opened from a link."
BACK_TO_LINK_TEXT: Final = "Back to the link"
NO_LINK_HERE_TEXT: Final = "Links go into a row's text: click into it first."


@dataclass(frozen=True)
class LinkPlace:
    """Where a link was followed from (task 9.9)."""

    notebook_id: int
    note_id: int
    node_id: int
    title: str  # the note's


def back_to_note_text(title: str) -> str:
    short = title if len(title) <= 40 else title[:39].rstrip() + "…"
    return f"Back to {short}".replace("&", "&&")


class ReaderLinks(ReaderPart):
    """The links of the open note, and the trail back from those followed."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        # Links between notes (task 9.9): the rows of other notes that links lead to (None:
        # gone), the links to this note's rows from other notes, and the way back.
        self._linked_rows: dict[int, LinkTarget | None] = {}
        self._links_here: dict[int, tuple[Backlink, ...]] = {}
        self.link_trail: list[LinkPlace] = []
        self.following = False

    def read_links(self) -> None:
        """Forget what is known of other notes, and read the links to this one again."""
        self._linked_rows.clear()
        note = self.reader.note
        self._links_here = self.reader.repo.backlinks(note.id) if note is not None else {}

    def refresh_links(self) -> None:
        """Another note changed: show the links of the open one as they are now."""
        if self.reader.note is not None:
            self.read_links()
            self.reader.note_view.links.set_links(*self.links_shown())

    def _here(self) -> LinkTarget:
        """The open note, as the place of its rows."""
        note = self.reader.note
        assert note is not None
        title = self.reader.editor.title if self.reader.editor is not None else note.title
        return LinkTarget(0, "", note.id, title, note.notebook_id, self.reader.notebook_name)

    def links_shown(self) -> tuple[dict[int, LinkTarget], dict[int, tuple[Backlink, ...]]]:
        """What the links of the note as shown lead to, and what links to its rows."""
        nodes = [item.node for root in self.reader.forest for item in root.walk()]
        here = self._here()
        wanted = {target for node in nodes if node.marks for target in targets_of(node.marks)}
        found: dict[int, LinkTarget] = {}
        if wanted:
            found = {
                node.id: replace(here, node_id=node.id, title=title_of(node))
                for node in nodes
                if node.id in wanted
            }
            outside = wanted - found.keys()
            missing = outside - self._linked_rows.keys()
            if missing:
                read = self.reader.repo.link_targets(missing)
                self._linked_rows.update({i: read.get(i) for i in missing})
            own = here.note_id  # a row of this note that is not shown was deleted in this edit
            found |= {
                i: row
                for i in outside
                if (row := self._linked_rows[i]) is not None
                and (row.note_id != own or self.reader.viewing is not None)
            }
        if self.reader.viewing is not None:
            return found, {}
        links = backlinks_in(nodes, here)
        ids = {node.id for node in nodes}
        for target, others in self._links_here.items():
            outer = tuple(link for link in others if link.note_id != here.note_id)
            if outer and target in ids:
                links[target] = links.get(target, ()) + outer
        return found, links

    def link_choices(self, node_id: int, query: str) -> tuple[list[Group], int]:
        """The rows to link to from row ``node_id``, for what was typed after the brackets."""
        note, editor = self.reader.note, self.reader.editor
        if note is None or editor is None:
            return [], 0
        repo = self.reader.repo
        groups = [
            (THIS_NOTE, choices_in(editor.tree, query, self._here(), skip=node_id)),
            (THIS_NOTEBOOK, repo.link_choices(query, note.id, here=True)),
        ]
        if query.strip():  # links to other notebooks are rare: only once they are looked for
            guide = guide_id(repo, self.reader.prefs)
            others = repo.link_choices(query, note.id, here=False, skip_notebook=guide)
            groups.append((OTHERS, others))
        return groups, note.notebook_id

    def open_links(self) -> bool:
        """The key, or Link... in the Format menu: the list of rows to link to, under the
        cursor. On a row not being typed in, the link goes to its end."""
        if self.reader.editor is None or popup_open(self.reader):
            return False
        view = self.reader.note_view
        if view.editing_row is None:
            row = view.current_row
            if row is None or not view.holds(row) or not view.edit(row.node_id):
                self.reader.edit_status.setText(NO_LINK_HERE_TEXT)
                return False
        box = view.editor
        if box is None or not box.open_links():
            self.reader.edit_status.setText(NO_LINK_HERE_TEXT)
            return False
        return True

    def follow_link(self, source: int, target: int) -> bool:
        """Go to the row ``target``, from the row ``source`` of the open note, with a strip
        that offers the way back. An edit is saved as on any way out of a note."""
        note = self.reader.note
        found = self._link_place(target)
        if note is None or found is None or popup_open(self.reader):
            return False
        title = self.reader.editor.title if self.reader.editor is not None else note.title
        self.link_trail.append(LinkPlace(note.notebook_id, note.id, source, title))
        if not self._go_to(found.notebook_id, found.note_id, found.node_id):
            if self.link_trail:
                self.link_trail.pop()
            return False
        self._show_link_notice()
        return True

    @Slot()
    def back_from_link(self) -> bool:
        """Back to the row with the link that was followed last."""
        if not self.link_trail or popup_open(self.reader):
            return False
        place = self.link_trail.pop()
        found = self._link_place(place.node_id)
        node_id = found.node_id if found is not None else place.node_id
        done = self._go_to(place.notebook_id, place.note_id, node_id)
        there = self.reader.repo.get_note(place.note_id) is not None
        if not done and there and self.reader.note_id != place.note_id:
            self.link_trail.append(place)  # the open note could not be saved: still here
        self._show_link_notice()
        if not done:
            self.reader.focus_note()
        return done

    def _link_place(self, node_id: int) -> LinkTarget | None:
        """Where the row is now; None if it is gone."""
        if any(item.node.id == node_id for root in self.reader.forest for item in root.walk()):
            return replace(self._here(), node_id=node_id)
        return self.reader.repo.link_targets([node_id]).get(node_id)

    def _go_to(self, notebook_id: int, note_id: int, node_id: int) -> bool:
        """Open the note if it is another one, and put the focus on the row."""
        self.following = True
        try:
            if self.reader.note_id != note_id:
                if self.reader.notebook_id == notebook_id:
                    self.reader.open_note(note_id)
                else:
                    self.reader.notebook_link_followed.emit(notebook_id, note_id)
            elif self.reader.viewing is not None and node_id not in reading_order(
                self.reader.forest
            ):
                self.reader.versions.view_current()
        finally:
            self.following = False
        return self.reader.note_id == note_id and self.go_to_row(node_id)

    def go_to_row(self, node_id: int) -> bool:
        """Show a row of the open note, with the focus on it."""
        target = self.reader.finder.make_way_to(node_id)
        if target is None:
            return False
        view = self.reader.note_view

        def move() -> bool:
            row = view.row(target)
            if row is None or not view.reveal(target):
                return False
            view.close_editor()
            view.focus_row(row)
            return True

        return view.jump_to(target, move)

    def _show_link_notice(self) -> None:
        """The strip above the note, while there is a way back from a link."""
        if not self.link_trail:
            self.reader.link_notice.hide()
            return
        place = self.link_trail[-1]
        same = place.note_id == self.reader.note_id
        self.reader.link_button.setText(
            BACK_TO_LINK_TEXT if same else back_to_note_text(place.title)
        )
        self.reader.link_notice.show_text(FROM_LINK_TEXT)

    def forget_link_trail(self) -> None:
        self.link_trail.clear()
        self.reader.link_notice.hide()

    @Slot()
    def dismiss_link_notice(self) -> None:
        self.link_trail.clear()
        self.reader.focus_note()
