# Fixtures: sample lecture PDFs

Real lecture PDFs used to test the importer, each with a hand-written note of what the import
should produce.

**The fixtures are not in git.** Lecture material is usually copyrighted and may show names of
lecturers, universities or courses, and this repository is public. `.gitignore` excludes every
PDF, PPTX and DOCX in this folder and every expected file in `expected/`, because those quote the lecture's
text. Each developer keeps their own copies here. Tests that need a PDF skip when it is missing.

What is committed: this README, the format in `expected/SCHEMA.md`, and the worked examples
`expected/_example*.json`. Do not put fixture names or lecture details in committed files such
as this README or the docs.

## Categories needed

Aim for 5 to 10 PDFs that cover most of these. One PDF can cover several.

| Category       | What it is | How to tell | What the import must get right |
|----------------|------------|-------------|--------------------------------|
| `slide_export` | Slides saved as PDF from PowerPoint, Keynote or Google Slides | Wide pages, one slide per page, big title and short bullets | Turn slide titles into blocks or headings; merge a title repeated on the next slide ("Memory (cont.)") |
| `word_export`  | A handout or notes saved as PDF from Word or Google Docs | Tall pages, full paragraphs, numbered headings (1., 1.1) | Use heading sizes and numbering to build the levels; join wrapped sentences |
| `watermarked`  | Text or a logo stamped across every page | Faint, grey, see-through or diagonal text ("DRAFT", a course code), often behind the content | Remove it without removing the body text it overlaps |
| `page_numbers` | Page numbers, and text repeated at the top or bottom of each page | The same line in the margin on most pages, with only the number changing ("Page 3 of 12") | Remove them, even though the digits differ on each page |
| `two_column`   | Text laid out in two columns side by side | Like a journal paper or some handouts | Read down the left column first, then the right, not across |
| `images`       | Pictures inside the content | Diagrams, charts, photos, screenshots | Keep them as image nodes in the right place; tell them apart from a logo on every page |
| `scanned`      | A scan or photo of paper, with no text layer | You can't select a word with the mouse | Read its text from the pictures (OCR) |
| `hidden_text`  | A picture of the page placed over text that doesn't match it | You can select text, but what you copy differs from what you see | Ignore the covered text (flag it as removed). If only the picture is left, treat the page as scanned |

A PDF usually has several categories: slides with a page number and a logo on each slide are
`slide_export`, `page_numbers` and `watermarked` (a logo on every page counts).

To test for a text layer, open the PDF and try to select a word with the mouse. If nothing
highlights, it is scanned.

## Adding a PDF

1. Name it in lowercase with hyphens and say what it is, without names or student IDs. For
   example: `slides-psych-memory.pdf`, `handout-db-normalisation.pdf`, `scan-week1.pdf`.
2. Copy it into this folder: `fixtures/<name>.pdf`.
3. Create `expected/<name>.json`. To start, it can contain only the categories:

   ```json
   { "categories": ["slide_export", "page_numbers"] }
   ```

4. For at least two PDFs (not the scanned one), write the full expected output: `nodes` and
   `removed`, following `expected/SCHEMA.md`. You do not have to cover every page. Pick 2 to 4
   pages that show the hard parts and list them in `pages`. If you leave some points on those
   pages out, add `"partial": true`.
5. Check your work:

   ```text
   uv run python tests/fixture_loader.py
   uv run pytest
   ```

The first command lists each fixture, which categories are covered, and whether task 0.2's
targets are met (5 to 10 PDFs, two hand-written trees). It is also the coverage list: it reads
your local files, so nothing about them needs to be written down here.

## For test code

`tests/fixture_loader.py` loads fixtures:

- `fixture_names()` gives every fixture with an expected file.
- `load_fixture(name)` returns the PDF path and the parsed expected file.
- `require_fixture(name)` does the same, but skips the test if the PDF is not on this machine.

## PowerPoint and Word files

Copy a `.pptx` or `.docx` into this folder too: `tests/test_office_import.py` imports each one and
checks that a note comes out. To check the whole note, write `expected/office/<file name>.json`
(for example `week3.pptx.json`), with every slide in it, in the shape of the committed samples
`tests/data/office-slides.json` and `office-handout.json`. They are not listed by the command above.
