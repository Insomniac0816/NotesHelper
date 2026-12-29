# Expected-file format

Each PDF in `fixtures/` has a matching file here with the same name:
`fixtures/lecture-slides-memory.pdf` goes with `fixtures/expected/lecture-slides-memory.json`.

The file describes what Notes Helper **should** produce from that PDF: the final node tree the
student sees after import (after slide headings are merged), and the items the import should
remove. `_example.json` is a complete worked example; copy it to start a new file. Files whose
name starts with `_` are examples and are not treated as fixtures.

## Top level

| Key          | Required | Meaning |
|--------------|----------|---------|
| `categories` | yes      | List of one or more of: `slide_export`, `word_export`, `watermarked`, `page_numbers`, `two_column`, `images`, `scanned`, `hidden_text`. See the table in `fixtures/README.md`. |
| `pages`      | no       | Pages the expected output covers, e.g. `[1, 2, 3]`. Leave it out to mean the whole PDF. Tests only compare these pages. |
| `partial`    | no       | `true` if you left some content on those pages out. See "Leaving things out" below. |
| `min_score`  | no       | The score the import must reach on this fixture, from 0 to 1 (default 0.8, task 2.3's target). For a fixture whose hard parts belong to a later task, write its current score so it cannot drop, and raise it as tasks improve it. |
| `order_issue` | no      | Why the reading-order check is known to fail on this fixture, for a problem a later task fixes (the check then reports an expected failure with this reason). Remove it once that task is done. |
| `equations` | no      | Display equations that must import as pictures (task 7.3): a list of `{ "page": 28, "text": "lim x→2 f(x) = 0" }`. The image node on that page must hold `text` in its caption (spaces are ignored), and search must find it. Use it when the tree around the equation is not written; the page need not be in `pages`. |
| `formulas` | no       | Inline maths that must import with the Formula mark (task 7.23): a list of `{ "page": 6, "text": "H₂SO₄ → Na₂SO₄" }`. A node on that page must have a Formula mark whose text holds `text` (spaces are ignored). List a few per fixture, set in a maths font in the PDF; the page need not be in `pages`. |
| `nodes`      | no       | The expected tree: a list of top-level nodes. Leave out until you have written it. |
| `removed`    | with `nodes` | Items the import should remove. Use `[]` if nothing should be removed. |
| `notes`      | no       | Free text: anything tricky about this PDF. |

A file with only `categories` is valid. It records the PDF's categories while the tree is not
written yet.

## Node

```json
{ "type": "line", "content": "Chunking increases what we can hold", "source_page": 2, "children": [] }
```

| Key           | Required | Meaning |
|---------------|----------|---------|
| `type`        | yes      | `chapter`, `heading`, `block`, `line`, `image` or `table` |
| `content`     | yes, except for `image` | The text, copied exactly from the PDF. For an image it is optional: a few words of your own so you can tell images apart (not alt text, and never compared). |
| `source_page` | yes      | Page number the node comes from, counting from 1 as the PDF viewer shows it. |
| `children`    | no       | Nodes under this one. |

Choosing a type (compare `docs/design/General Notes.png`):

| Type      | In the mockup | What it is |
|-----------|---------------|------------|
| `chapter` | "Chapter4 Memory System" (page title, and the entry in the sidebar) | The top level: the lecture or a major part of it. Usually one per lecture. |
| `heading` | "1. Key Characteristics of Computer Memory" | A section title. It groups blocks (or sub-headings) and is not drawn as a card. |
| `block`   | Each card: "Location", "Capacity", "Unit of transfer" | A short title (a few words) with the lines directly under it. Shown as one card. |
| `line`    | Each sentence inside a card | One sentence or bullet point. Nest sub-bullets as `children` of their bullet. |
| `table`   | (none in the mockup) | A table drawn with lines. `content` holds its rows, one on each line, with ` \| ` between the cells; a merged cell is empty after its first place. A table drawn without lines imports as `line` nodes. |
| `image`   | (none in the mockup) | A picture, chart or diagram that carries content (not a logo on every page). |

Heading or block? If the title has other titled parts under it, it is a **heading**. If only
lines follow it, it is a **block**.

Text rules:

- Join a sentence that wraps over several lines in the PDF into one `line` node.
- Drop bullet symbols (`•`, `▪`, `–`). Keep numbering such as `1.2` or `a)` as written.
- If a slide title repeats on the next slide ("Memory", "Memory (cont.)"), write it once. Put
  all children under it, and use the first page as `source_page`.

## Removed item

```json
{ "content": "Page 3 of 20", "page": 3, "reason": "page_number" }
{ "content": "Databases - Handout 3", "pages": [3, 4, 5], "reason": "header" }
```

| Key       | Required | Meaning |
|-----------|----------|---------|
| `content` | yes      | The text as it appears (for an image, a few words of your own) |
| `page` or `pages` | one of them | The page it is on, or a list of pages when the same text repeats. Pages must be in your top-level `pages`. |
| `reason`  | yes      | `watermark`, `header`, `footer`, `page_number`, `repeated_image`, `table_of_contents` or `hidden_text` (text covered by a picture drawn on top of it) |

Use `pages` only when the text is identical on each page. Page numbers change from page to
page, so each one is its own entry.

A table of contents (also an "Outline" or "Agenda" slide) is one entry per page, not one per
line. Write its title as `content`; the entry stands for the whole table on that page:

```json
{ "content": "Contents", "pages": [2, 3], "reason": "table_of_contents" }
```

## Leaving things out

On the pages you list in `pages`, you can either write everything, or write only part of it.

- **Everything** (the default): tests check that the import result matches your tree exactly.
  Anything extra counts as a mistake, for example a footer the import failed to remove.
- **Partial**: add `"partial": true`. Tests check that every node you wrote appears in the
  result, in the same order and under the same parent. Other nodes in the result are allowed.
  The items you list in `removed` must be removed; anything you didn't list is not checked.

Partial files are quicker to write but catch fewer mistakes, so write at least one file in full
if you can. Either way, never leave a parent out while keeping its children: if you write a
line, also write the block or heading it sits under.

## Scanned PDFs

A scanned PDF has no text layer: its text is read from the pictures (OCR, task 8.4). Write the
tree you want in `nodes`, like for any other PDF, and set a `min_score`, as some of it will be
misread. `tests/test_ocr_fixtures.py` reads only the pages in `pages`, so list a few pages of a
long PDF. With `"nodes": [], "removed": []` (or neither) the tree is not checked.

When every page is a picture covering text that doesn't match it, use
`["scanned", "hidden_text"]`. If only some text is covered, list it in `removed` with
`"reason": "hidden_text"` and write the rest of the page as usual.

## Checking your file

```text
uv run python tests/fixture_loader.py
```

This prints every fixture and its status, plus any mistakes such as a typo in a key, an unknown
type or a page that is not in `pages`. `uv run pytest` checks the same rules.
