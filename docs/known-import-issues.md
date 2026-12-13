# Known import issues

Where the import result still differs from the expected files, and other problems seen in
the fixtures. Fixtures are named by letter, as in `docs/spike-extraction.md` (no fixture
names in committed files): B and E are slide exports with written expected trees, C and D
have none.

To see the current scores and every failure:

```text
uv run python tests/test_build_fixtures.py
```

## Task 2.3: building the tree

Scores (task 2.3 needs 80%), after task 2.4's merge: **B 100%** (19 of 19, partial), **E 96%**
(25 of 26), **all 98%** (44 of 45). Before the merge, B was 89%. A node is right when it has
the expected type, text and page, under the expected parent, in the expected order among
its siblings (see `tests/test_build_fixtures.py`).

### Failures against the expected files

| Fixture | Node | What happens | Fix |
|---|---|---|---|
| E | Picture on page 1 | Imported after two of the labels beside it instead of before them. Extraction reading order: the picture is in a column to the right of the first labels. | Reading order (extraction), not the tree builder |

### Seen on pages the expected files do not cover

- **Subtitle under a slide title becomes a block** (E, page 4). A short 15 pt subtitle above
  smaller card labels counts as a title, so the cards nest under it.
- **Table cells become lines or blocks** (E, pages 4 and 9 onward; D, page 6). Tables are not
  recognised: each cell is a paragraph, and an all-caps cell such as a column type can become
  a block.
- **Labels beside text interleave with it** (C, page 3). Titles in a right-hand column and
  text on the left come out in a mixed order, so some lines land under the wrong label.
- **Part of a sentence becomes a block** (C, page 8). A short first line of a paragraph that
  does not wrap onto the next line is read as a title.
- **Title slide duplicates** (C, D, page 1). The title appears twice in different styles: once
  as the chapter, once as a block holding the author line.
- **Decorative glyphs as lines** (E, page 5). Large symbols drawn as text, such as "{ }", become
  lines.
- **Diagram labels become blocks** (B, pages 25 and 26). A white label on a diagram counts as
  emphasised, so it can become a block holding the labels after it.

## Task 2.4: repeated slide titles

A slide title, or the kicker above it, repeated on a later slide while it is still open is
merged into it ("Key Characteristics", "Key Characteristics (Cont.)"), and so is a subtitle
repeated at the top of the next slide under it (B, "Physical characteristics", pages 14 and
15). Open sub-blocks stay open, so B's "Direct", "Random" and "Associative" (pages 8 to 10)
go beside "Sequential" under "Access method". The merged node keeps its first page and
records the last (`DraftNode.page_range`); its `sources` hold every copy's lines. Markers
dropped before comparing are in `BuildConfig.continued_patterns`.

`tests/test_build_fixtures.py` checks that no slide fixture shows a title twice in a row on
different pages, and that fixtures that are not slide exports build the same tree with the
merge turned off. There is no such fixture with text yet (only the scanned one), so that
second test is skipped until a Word-export handout is added.

Left as they are:

- **The same title twice on one page** is never merged: these are table cells (E, page 35,
  "INSERT" in two rows), not repeated slides.
- **A table header that repeats the slide title** (B, page 21): the slide titles
  "Terminology" and "Terminology (Cont.)" merge, but the table's "Terminology" column header
  on page 21 stays a block, as tables are not recognised yet.
- **Different titles with the same first words** ("Direct Mapping - Step 1", "Step 2") are
  not merged; only titles that are the same once markers are dropped.

### Not yet tested

No fixture has these, so the rules for them are written but untested on real PDFs:
Word-export headings (1., 1.1), paragraphs that wrap across pages, and two-column text.

### Pictures behind text

Two kinds of picture behind text are removed, with reason `decorative_image` (restorable).
Neither may be part of a bigger picture (another picture covering most of it). Thresholds
are in `BuildConfig` (`badge_*`, `panel_*`).

- A badge: one line on it, centred, the picture a few lines tall and a small share of the
  page (E, page 1).
- A card panel: two or more lines on it in two or more styles (a title and its text), and
  the picture plain. The extractor measures how much of its inside, without the edge where
  a shadow or rounded corners sit, is exactly one colour (`Image.plain_share`), only for
  pictures with text on top. A panel needs 99.5%: E's panels measure 100%, and any lines,
  boxes or marks drawn in a diagram bring it below that (E, pages 4 onward).

Kept as image nodes: diagrams with labels on top (B, pages 25 and 26), whose boxes hold one
label each, in one style.
- Also removed by the rule: small pictures of the very text drawn on top of them, such as a
  grey copy of a formula's words (B, pages 51 to 88) or word-art words (C, page 13). The text
  is kept as lines, so nothing is lost.
