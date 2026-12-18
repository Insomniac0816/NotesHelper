# Extraction spike (task 0.3)

What pypdfium2 tells us about the fixture PDFs, and whether that is enough to detect headings,
watermarks, footers and hidden text. Tool: `tools/dump_pdf.py` (spike only, not production
code). Versions: pypdfium2 5.15.2 (PDFium 159), pdfplumber 0.11.11.

```text
uv run python tools/dump_pdf.py fixtures/<file>.pdf [--pages 1-3] [--objects] [--plumber]
```

## Verdict

**pypdfium2 is enough. pdfplumber is not needed** for tasks 2.1 to 2.3, and can be dropped from
the dev group once task 2.1 has added pypdfium2 as a runtime dependency.

- pypdfium2 gives everything the import rules rely on: drawing order of every page object
  (text, image, path, form), text render mode (invisible text), fill colour with opacity,
  rotation, font name, per-character boxes, image positions and image bytes for hashing.
- pdfplumber gives none of the extra signals we need. On a test page it reported no render
  mode and no opacity, marked 45° text as `upright`, gave a 96 pt rotated word as 109 pt and
  split it into reversed letters. It has no cross-type drawing order in its public API (only
  the private `page.layout._objs`). It was also about 25 times slower (1.4 s against 0.06 s
  for plain text on a 103-page deck).
- pdfplumber's one strength is ruling lines and tables. No fixture needed it. Revisit only if
  a table-heavy handout is added.

The task's check passes: **headings are clearly separable on every fixture that has a usable
text layer (3 of 5)**. The other two are scanned, and are correctly detected as having no
visible text.

## Fixtures

Named by letter only (see `fixtures/README.md`: no fixture names in committed files).

| | Categories | Pages | Text layer |
|---|---|---|---|
| A | scanned | 54 | none: one rotated slide picture per page, `/Rotate 90` |
| B | slide_export, page_numbers, images | 103 | yes (PowerPoint, Arial) |
| C | slide_export, watermarked | 13 | yes (PowerPoint, Tw Cen MT) |
| D | scanned, hidden_text | 17 | yes, but covered by a picture on every page |
| E | slide_export, page_numbers, images | 38 | yes (Arial headings, Calibri body) |
| F | word_export, page_numbers | 134 | yes (LaTeX course notes, calculus; added in task 7.2) |
| G | word_export, page_numbers | 75 | yes (LaTeX notes with coloured boxes, chemistry; task 7.2) |
| H | two_column | 7 | yes (LaTeX paper in Times, maths; task 7.2) |

Missing categories at the time of the spike: `word_export` and `two_column`. There was no
such material to add, so handout headings (1., 1.1), wrapped paragraphs and column order were
**untested**. See the risks below. Task 7.2 added F, G and H: see
`docs/known-import-issues.md` for what they show.

## What separates headings

| | Slide title | Section / card titles | Body | Footer etc. |
|---|---|---|---|---|
| B | Arial 36 to 54, black, top of slide | level-1 bullets Arial 26 to 28, dark red | 20 to 24, sub-bullets 18 to 19 | 12 pt white on a coloured band |
| C | Tw Cen **Condensed** 36 to 50, caps | (bold 17 to 22 in places) | Tw Cen Regular / Calibri 15.5 to 22 | Tw Cen Condensed 10 |
| E | **Arial-Bold** 30 (title slide 52 to 60) | Arial-Bold 16 to 22, Calibri-Bold 11 to 16 coloured labels | **Calibri** 11 to 15, Courier New 8.5 to 12 for code | Calibri 10 grey |

- Size alone separates slide titles from body on all three. Within a document, **font family
  and weight are as strong a signal as size** (C: Condensed means title; E: Arial-Bold means
  heading, Calibri means body).
- Sizes are **not stable across slides**. PowerPoint auto-fit shrinks text per slide: B's titles
  are 40 on one slide and 44 on the next, and body text is 22, 24 or 28. E's body text spreads
  continuously from 11 to 15 in half-point steps. Levels must be ranked per page, or clustered
  with a tolerance, not read from fixed thresholds.
- Colour marks level 1 in B (dark red). Indentation is clean: in B, bullets start at x 94 and
  wrapped continuation lines at x 112, so a wrap is detectable.

## What footers, page numbers and watermarks look like

- **Footers** repeat at a fixed y on most pages, but not all. C has none on the title slide
  (10 of 13 pages), and B has 102 of 103. D's and C's footer is an author credit line ending in
  the page number.
- **Page numbers** are their own text run, often styled differently from the footer: B uses
  32 pt light blue, separate from its 12 pt white footer. E uses 10 pt grey at the bottom
  right. The digits change per page, so normalise digits before comparing, but see problem 4
  below.
- **Repeated image**: B has the same logo (same raw-data SHA-1) at the same place on all
  103 pages. Hashing `FPDFImageObj_GetImageDataRaw` works.
- **Watermarks**: C's watermark (confirmed with the fixture owner) is the small author
  credit line in the bottom-right corner of every content slide, which D's text layer also
  has. It is drawn like any other text: 10 pt, opaque, upright, not over the content, and
  ending in the page number. So **in the data it looks exactly like a footer**. No fixture
  has a classic translucent or diagonal overlay. A synthetic page (built in the spike, not
  committed) shows that pypdfium2 reports what one would need: fill alpha from the graphics
  state (`a60`), 45° rotation from the object matrix, and size 96.
- **Rotation alone is not a watermark**: B has slide titles set vertically (270°) on three
  slides, and they are real headings.

## Drawing order and hidden text

- `PdfPage.get_objects()` yields objects in content-stream order, which is painting order:
  later objects are on top. It recurses into form XObjects. `FPDFText_GetTextObject` maps
  each character back to its text object, so each character gets a z-index.
- `FPDFTextObj_GetTextRenderMode` reports mode 3 (invisible) correctly, checked on a synthetic
  page. **Invisible text is still returned by the text page**, so the importer must drop it
  explicitly.
- **D can be detected.** On every page an opaque image drawn last (z40 of 41) covers the body
  text: 97 lines on 17 pages are flagged "covered by a later image". The footer credit line
  sits outside the picture, stays uncovered and visible, and is also in the picture's margin.
- **A is detected as scanned**: no characters on any page, one image per page.

## What is missing or misleading in raw pdfium output

1. **Font size**: `FPDFText_GetFontSize` and `FPDFTextObj_GetFontSize` return only the
   nominal `Tf` size. In E every character reports 1.0, because the scale is in the text
   matrix. Use nominal size × `hypot(c, d)` of `FPDFText_GetMatrix`. B has 20 lines where the
   two differ too.
2. **Lines**: pdfium's generated line breaks join runs that share a baseline even when they
   are far apart. B's footer year, footer text and page number become one line. E joins five
   side-by-side cards into one line. **`FPDFText_CountRects` / `GetRect` split these
   correctly** and are the right unit for task 2.1.
3. **Letter-spaced text** comes out with generated spaces between letters
   ("A LG O R I T H M" on C's title slide). Spacing must be rebuilt from character gaps
   relative to font size.
4. **Coordinates are in unrotated page space.** A has `/Rotate 90`, and its boxes only make
   sense against the unrotated crop box.
5. **Stroke-only paths still report a fill colour.** Check `FPDFPath_GetDrawMode`, or an
   outline box looks like an opaque cover. C had a red outline box flagged as covering four
   lines until this was fixed.
6. **Content-stream order is not reading order.** On E's title slide, small diagram labels
   come before the 52 pt title.
7. Font names carry subset prefixes (`BCDIEE+TwCenMT-Condensed`). Strip `^[A-Z]{6}\+`.
8. `FPDFText_GetCharAngle` runs clockwise (a 45° object reads 315°). Use the object matrix
   for rotation.

## Problems for task 2.2 (remove watermarks, footers, page numbers)

1. Use text rects, not pdfium lines, so a footer, its year and the page number are separate
   items (as the expected files list them).
2. Repetition threshold: a footer can be missing on the title and closing slides. Use a share
   of pages, not "every page", plus a stable position band.
3. Repeated slide titles must survive: C has one title on 5 pages at three different y
   positions. Repetition without a fixed position is not a footer.
4. Digit normalisation collides with content: E's numbered section badges ("01" to "10")
   normalise to the same key as page numbers. Require a fixed position, and ideally a value
   that follows the page index.
5. Table of contents titles are not always "Contents", "Outline" or "Agenda": B uses
   "Coverage" and E uses "What We'll Cover". Neither has page numbers or dot leaders. Detect
   them mainly by **entries that match later headings** (numbering stripped, case ignored),
   and keep the title words in the config object.
6. Hidden text: "a full-page picture" is never 100%. D's cover image spans 76% of the page and
   A's letterboxed slide 80%. Define it as "covers all remaining body text" or "≥ about 60% of
   the page", and judge *after* footers are removed. Otherwise D's surviving credit line stops
   it being treated as scanned.
7. **Small covers are a false-positive risk.** B draws small pictures of equations exactly
   over the same equation's text (13 lines on 5 pages; what is under looks the same as the
   picture). The rule "text covered by an image is not imported" removes those digits. Decide
   whether a cover needs a minimum size, or whether this is accepted because the items are
   flagged and restorable. *Settled in task 7.3:* they are the text's shadows, each drawn
   right before its text and just around it, so they hide nothing and are flagged as
   decorative pictures.
8. Colour does not show faintness: B's footer is pure white on a red band. Opacity (alpha) and
   render mode are reliable signals. "Light colour" is not, without rendering the background.
9. There is no fixture with a real translucent or diagonal watermark, so that path can only be
   unit-tested with synthetic PDFs, built with pypdfium2 as in the spike.
10. **Watermark or footer?** A small credit line repeated in a corner (C) counts as a
    watermark, but it has the same position, repetition and style as a footer. Nothing in
    pypdfium2's output tells them apart. Task 2.2 needs a rule for the `reason` (for example:
    text repeated in the margin that is translucent, rotated, drawn over content, or matches a
    config list of credit patterns is `watermark`, the rest `footer`), or the tests should
    accept either reason for margin text. Either way it is removed and restorable.

## Problems for task 2.3 (build the hierarchy)

1. Rank sizes per page, or cluster with about 1 pt tolerance, because auto-fit changes sizes per
   slide.
2. Combine size with font family and weight. Bold or Condensed family changes mark titles even
   at body size (E's card titles are Calibri-Bold 16 against Calibri 13).
3. Join titles that wrap over two lines with the same style (B's "… of / … Systems"), and body
   lines indented to the text start after a bullet.
4. Bullets are separate characters, sometimes separate coloured objects (C, D). Drop them but
   keep their x as the indent level.
5. Some titles mix colours (C: four colours in one title). The node style holds one colour, so
   pick the dominant one.
6. Card layouts (E) need geometric grouping: a small coloured label above a card, with the
   lines inside the card's filled rectangle under it. Stream order puts decorative labels
   before titles.
7. Small all-caps section labels can outrank larger text: E's 11 pt "01 · INTRODUCTION"
   label above the 30 pt slide title is the **section heading** in the expected tree, and the
   slide title is a block under it. Size order alone gets this upside down. Numbering
   ("01 ·"), all caps, letter case and a repeat of a table-of-contents entry are the signals.
8. Untested because no fixtures exist: Word-export heading numbering (1., 1.1), paragraphs
   wrapping across pages, and two-column reading order.
