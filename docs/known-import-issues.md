# Known import issues

Where the import result still differs from the expected files, and other problems seen in
the fixtures. Fixtures are named by letter, as in `docs/spike-extraction.md` (no fixture
names in committed files): B and E are slide exports with written expected trees, C and D
have none. F, G and H (task 7.2) are LaTeX notes and a two-column paper with partial trees.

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
- **Table cells become lines or blocks**. Fixed for tables drawn with lines (task 9.15), as on E's and
  D's pages; in a table without lines each cell is a paragraph, and an all-caps cell such as a column type can become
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
  on page 21 stayed a block. It is a cell of its table since task 9.15.
- **Different titles with the same first words** ("Direct Mapping - Step 1", "Step 2") are
  not merged; only titles that are the same once markers are dropped.

### Not yet tested

No fixture had these until task 7.2, so the rules for them were written but untested on real
PDFs: Word-export headings (1., 1.1), paragraphs that wrap across pages, and two-column text.
F, G and H now have them: see "Task 7.2" below.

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
- Also removed by the rule: small pictures of the very text drawn on top of them, such as
  word-art words (C, page 13). The text is kept as lines, so nothing is lost. B's grey
  copies of its formulas (pages 47 to 88) are their shadows: see "Task 7.3".

## Task 7.2: sub- and superscripts

A character that is smaller than the character of main text before it (its base) and raised
or lowered from that base's baseline becomes a Unicode sub- or superscript in its line
(`importer/scripts.py`, thresholds in `ScriptConfig`): "H₂O", "SO₄²⁻", "x²", "10⁻³", "Mg²⁺".
A raised character at the start of a line (a footnote) stays as it is, and so does a run
with a word space in it (words set apart from a symbol drawn on another baseline). A run
with a character that has no Unicode form stays as normal text ("A_R" is "AR", "x_n" is
"xn", "e^{2x}" is "e2x"), and so does a fraction or a limit stacked like scripts (task 7.3).
A script split off its line (stacked under another script, "a²₀") is put back. The space
PDFium reports around a script is dropped. A line's size, font and colour come from its main
text, not its scripts.

Scores (partial trees; each records its score as `min_score` in its expected file, so it
cannot drop): **F 4%** (1 of 25), **G 44%** (20 of 45; 30% before this task), **H 13%**
(2 of 15). B and E are unchanged (100%, 96%). Every sub- and superscript in F, G and H's
expected trees imports as Unicode with its neighbours in one node (85 did not before).
B also gains "2²⁴" and "2⁴.2²⁰" for "224" and "24 .220" (pages 47 to 88), and D "f₆ = f₅ + f₄".

### Failures against the expected files

The low scores are not about scripts:

- **Numbered LaTeX headings are not titles** (F, G). "6. Examples of limit computations" or
  "1.2.4 Concentration of a solution" is bold at body size or one step larger, with no
  smaller paragraph style after it, so it becomes a line and its section's text does not
  go under it. This is the Word-export heading case the 2.3 rules never met on a fixture.
- **Ligatures split words and lines** (F, G, H): fixed, see "Task 9.4".
- **Words run together in Times** (H). Tight word spacing reads as no space: "answeris",
  "ofthe", "Forexample".
- **Maths spacing** (F, G, H). Spaces around "+" and "=" in maths are often lost or added
  ("2H₂ +O₂", "−−−→ Na⁺(aq)+Cl⁻(aq)"). The expected files write maths as it looks.
- **≠ splits the line** (H). TeX draws it as a combining slash (U+0338) before "=", which
  PDFium places apart, so the line breaks between them. The expected file writes it as the
  PDF holds it.
- **Display equations** (F, G, H): fractions, limits under "lim", sums and text above an
  arrow ("NaCl(s) →(H₂O) ...") broke into many lines. Task 7.3 turns them into pictures.

Column order is right in H: on every page the left column is read before the right.

### Left as they are

- **Stacked script order**: "a₀²" imports as "a²₀" when the PDF draws the superscript first.
- **Formula lines joined** (D, page 6): "f₆ = f₆₋₁ + f₆₋₂" and the lines under it have no
  bullet or full stop, so they join into one paragraph, as "f₆ = f₅ + f₄ ..." already did.
  Before, two of them stayed apart only because their size came out as the subscripts' size;
  a line's size is now its main text's.
- **Order checks** (`test_extract_fixtures.py`, and "no expected node is removed" in
  `test_clean_fixtures.py`) compare text without spaces, as maths spacing differs. They were
  expected failures on F and H until task 9.4. The margin check no longer
  takes an exercise labelled "(c)" (F, pages 60, 64 and 94) for a copyright line.
- **Fractions written as "1 over 12" inline** (G, page 1): the numerator stays on its line,
  the denominator joins the next one, as before; task 7.3.
- **Limits on ∫ and ∑** (F, H) stay apart from the line or join it as plain text: a symbol far
  larger than the text or far off its baseline is not a base, so they are not scripts.
- **A prime drawn as a raised "0"** (F): this PDF's font maps ′ to "0", so f′(x) imported as
  "f0(x)" and now as "f⁰(x)". The PDF's text says 0, so it is left as it is.
- **Search needs the script characters**: "H₂O" finds "H₂O", but "H2O" typed with plain
  digits does not.

## Task 7.3: display equations

A display equation (on its own lines, with pieces stacked: a fraction, a limit under "lim",
the bounds of ∫ or ∑, the rows of a matrix, text over an arrow) becomes one picture, cropped
from the page at 3×, with its text as the caption so search finds it
(`importer/maths.py`, thresholds in `MathsConfig`; switch, scale and margin in
`ExtractConfig`). Prose, bullet lines, code (monospace) and maths inside a sentence stay
text. Equations that need no stacking ("E = mc²", aligned rows of plain maths) stay text
too: task 7.2 already reads them well. An equation's caption is in reading order of its
pieces, top to bottom in a stack ("1 ∫ 0 x² dx"), so it reads oddly but holds every symbol.

Scores: **G 60%** (29 of 48; 44% before): the equations no longer break the paragraphs
around them, and the expected tree now holds its three pictures. F, H, B and E are
unchanged. F, G and H list their display equations under `equations` in their expected
files (12 in all); each imports as a picture found by search.

**Shadows** (B, pages 47 to 88). Each formula on these slides has a blurred grey picture of
itself drawn right before it, reaching a little past its ends. Read as covers, they hid the
end of the run before ("2⁴.2²⁰" lost its "4", "24 – 2 – 14 = 8" its dashes). A picture that
holds the text object drawn right after it, within 1.5 times its size on each side, is now
that text's shadow: it hides nothing and is removed as `decorative_image` (restorable).
"16MB = 2⁴.2²⁰ = 2²⁴", "Bit address = 24" and "Tag = 24 – 2 – 14 = 8" import whole.

**A picture of its own text** (CLAUDE.md's exception): where an equation picture made by
the PDF covers nothing but its own equation (most of the picture's width, a few lines), the
picture is kept and the text under it becomes its caption instead of being removed as
covered. Other covered text is still removed as `hidden_text`.

### Left as they are

- **Rows with words** stay text: "lim x→0 sign(x) does not exist." or "Here f(x) = ... and
  a = 2" have too many words to be maths, so their stacked parts still break apart (F).
- **A limit beside a wrapped line**: a line of maths right under a prose line, at line
  spacing and starting where it starts, is the end of that sentence and stays text, even
  if it was meant as a short display line.
- **Tables of maths** stay text unless the page draws their lines (task 9.15): rows of a table are
  not a fraction's parts.
- **A PDF of nothing but display equations** imports as pictures, but the builder finds no
  title and reports an empty note; no fixture has one.
- **Search needs the caption's characters**, as for scripts: "x²" finds "x²", not "x^2".

## Task 9.4: ligatures

LaTeX draws "ff", "fi", "fl", "ffi" and "ffl" as one glyph. PDFium reports its letters one by one,
each with the box of the whole glyph, so the second letter seemed to step back by more than half
the text size and started a new line ("dif" / "ferent"). The extractor now shares the box out
between the letters of one glyph (`_share_ligatures`): the same text object, box and starting point,
with no space between them. No gap rule changed and no dictionary is used, so words drawn apart stay
apart. It works for turned and slanted text too (a "Confidential" watermark).

- Every word with a ligature is whole in one row in F (798 words), G (169) and H (70). A word that
  wraps at a hyphen counts as two here.
- The crop tool collects characters with the same function, so it has the fix. OCR reads a picture,
  where there are no ligature glyphs, so it needs none.
- The order checks pass on F and H, so they no longer have an `order_issue`.

Scores: **G 62.5%** (30 of 48; 60% before). **F 11%** (5 of 45): its expected tree gained sections 5
to 10 of the licence on page 133; the same tree scores 9% (4 of 45) without the fix. **H 13%** (2 of
15) does not rise: its paragraphs are whole now, but a stray block ("limx→∞", page 1) takes in most of
them, and others differ in maths spacing or wrap hyphens. B and E are unchanged (100%, 96%).

Still open, and seen more often now that the words are whole: **a word that wraps at a hyphen keeps
it** ("mod-ified", "inter-sects"), as the app cannot tell it from "multi-store". On F's page 133 this
is what most of the missing rows have wrong.

## Seen after task 7.11: symbol-font characters

Found in a student's own slide export (not a fixture), imported after task 7.11. The arrows are
fixed since task 9.15 (`importer/symbol_fonts.py`): the font's name decides which sign a code is.

- **Arrows from a Symbol or Wingdings font come in as private-use characters.** The PDF's
  font has no real Unicode mapping for its arrow glyphs, so "Y ← A + B" imports as
  "Y \uF0DF A + B": U+F0xx is the Symbol/Wingdings font's own code (0xDF here) moved into
  the Private Use Area. The note shows a box or nothing where the arrow was, and search
  cannot find it. Seen on 8 rows across two lectures of one deck, all U+F0DF, meaning ←
  in one lecture and → in the other in context, so the glyph alone does not settle the
  direction.
  Possible fix: in extraction, map U+F020–U+F0FF from a font named Symbol to Unicode by
  the Adobe Symbol encoding (0xAC ←, 0xAE →, 0xDC ⇐, 0xDE ⇒ ...), and from Wingdings by
  its own table, keeping any character it cannot map as it is. Check first which arrow
  the PDF really draws for 0xDF: the font name decides the table, and a wrong table
  turns one arrow into another.
- **A stray letter from another script** (U+0D25, Malayalam letter tha, alone on a row in
  the same deck): most likely a shape or symbol glyph whose font maps it to the wrong
  character. Qt then logs "OpenType support missing for ..., script 19" for every font it
  tries while drawing it. The PDF's text says this letter, so it is left as it is; the
  student can delete the row.

## Task 9.15: accuracy

| Fixture | Before | After | |
|---|---:|---:|---|
| H | 13%  | 73%  | 11 of 15 |
| G | 62%  | 100% | 48 of 48 |
| F | 11%  | 96%  | 44 of 46 (its tree gained the title of chapter 3) |
| E | 96%  | 96%  | 25 of 26 |
| B | 100% | 100% | 19 of 19 |

Fixed, each with a test on made-up pages:

- **Numbered sections** ("6. Examples", "6.1 ...") are headings at the level their number gives, when
  they are bold or larger than the text and the numbers go on. Points right after one another are a
  list. A document that starts with "1. ..." and has no title over it gets a chapter for each section.
- **"Chapter 3" over its title** is one title.
- **A table of contents that goes on over the page** is removed whole, one item for each page.
- **A word that wraps at a hyphen** is joined when the whole word is elsewhere in the PDF.
- **Maths**: pieces of a formula are not titles, "≠" is one sign, narrow spaces in LaTeX text are kept,
  and two equations under each other stay two rows.
- **Tables drawn with lines** are table nodes, with merged cells (`importer/grids.py`).
- **The last text of a slide** is not a title of the next slide.
- **Word's "o" bullets** in a PDF are bullets.
- **SmartArt in PowerPoint and Word**: its pictures go under their text, and a diagram with no text in it
  is flagged. Both were lost without a word before.
- **Markdown export**: a table under a bullet is part of the list. The rows after it showed as code.

Left as they are:

- **A hyphen stays** when the whole word is nowhere else in the PDF ("re-flection", H).
- **Tables with no lines** stay text. A graph with a grid behind it could look like a table: grids that
  are half empty, or cross without a frame, are not taken as one.
- **A text box in the middle of a paragraph** (Word saved as PDF): the lines run round it on both sides,
  and that paragraph comes out in pieces, in the wrong order. The Word file itself imports whole.
- **A SmartArt chart of levels in a PDF** gives its boxes as a flat list, as the PDF holds no levels. The
  PowerPoint file gives them.
- **A table's header row in a PDF** is found by its style, so one that looks like the rows is a row.
- **Fractions inside a line** still break apart (F, H).
