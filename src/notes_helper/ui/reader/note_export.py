"""Export a note (tasks 5.1 and 7.13): the pop-up, and how a PDF looks."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QUrl,
)
from PySide6.QtGui import (
    QDesktopServices,
)

from notes_helper.db.export import ExportResult, write_markdown
from notes_helper.ui.chart.drawing import drawing_png
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.overlay import (
    ConfirmPopup,
    popup_open,
    show_popup,
)
from notes_helper.ui.reader.export_popup import ExportPopup, exported_message
from notes_helper.ui.reader.pdf_export import PdfLook, locale_page_size, paper_tokens, write_pdf
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.reader.row_look import COMPACT_LEADING, LEADING
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import (
    LineSpacing,
)
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file

if TYPE_CHECKING:
    pass


class NoteExport(ReaderPart):
    """Asks where to, and writes the file."""

    def export_note(self, note_id: int | None = None) -> ExportPopup | None:
        """Ask for a format, file name and folder, then write a note (the open one by
        default) as Markdown with its pictures, or as a PDF (task 7.13: the whole note,
        whatever is collapsed or hoisted, as Markdown does). It exports the note as last
        saved: in edit mode the pop-up says that unsaved changes are left out."""
        if note_id is None:
            note = self.reader.note
        else:
            note = next((n for n in self.reader.notes if n.id == note_id), None)
        if note is None or popup_open(self.reader):
            return None
        editing = (
            self.reader.editor is not None
            and self.reader.note is not None
            and self.reader.note.id == note.id
        )

        def export(target: Path) -> ExportResult:
            # A graph is drawn on paper colours, as in a PDF: the file is read anywhere.
            paper = GraphLook.of(
                paper_tokens(
                    self.reader.prefs.get(store.STYLE), self.reader.prefs.get(store.ACCENT)
                )
            )
            forest = self.reader.repo.load_tree(note.id)
            return write_markdown(
                forest, self.reader.library_dir, target, lambda graph: drawing_png(graph, paper)
            )

        def export_pdf(target: Path) -> Callable[[], ExportResult]:
            # The tree and the look are read here, on the UI thread; the job runs on a worker.
            forest = self.reader.repo.load_tree(note.id)
            look = self.pdf_look(note.title)
            library = self.reader.library_dir
            return lambda: write_pdf(forest, library, target, look)

        folder = self.reader.prefs.export_folder(self.reader.state.export_folder())
        popup = ExportPopup(
            note.title,
            folder,
            export,
            export_pdf=export_pdf,
            format_name=self.reader.state.export_format(),
            editing=editing,
        )
        popup.format_changed.connect(self.reader.state.set_export_format)
        popup.exported.connect(self._on_exported)
        show_popup(self.reader, popup)
        return popup

    def pdf_look(self, title: str = "") -> PdfLook:
        """How a PDF export looks now: the Light version of the style, the reader's text
        size, line spacing and the notebook's fonts, and the locale's page size."""
        prefs, fonts = self.reader.prefs, self.reader.note_fonts()
        load_maths_fonts()
        compact = prefs.get(store.LINE_SPACING) is LineSpacing.COMPACT
        return PdfLook(
            tokens=paper_tokens(prefs.get(store.STYLE), prefs.get(store.ACCENT)),
            family=fonts.family or self.reader.font().family(),
            languages=fonts.languages,
            text_size=prefs.get(store.TEXT_SIZE),
            leading=COMPACT_LEADING if compact else LEADING,
            page=locale_page_size(),
            math_font=math_font_file(),
            title=title,
        )

    def _on_exported(self, result: ExportResult) -> ConfirmPopup:
        """Remember the folder and say where the file went, with a way to open it."""
        folder = result.markdown.parent
        self.reader.state.set_export_folder(folder)
        popup = ConfirmPopup(
            "Note exported",
            exported_message(result),
            "Show in folder",
            danger=False,
            cancel_label="Close",
        )
        popup.accepted.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
        show_popup(self.reader, popup)
        return popup
