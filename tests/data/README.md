`scan-en-zh.pdf` is a made-up lecture of four pages, each only a picture (slightly askew, blurred
and noisy, like a scan): two in English, one in Simplified and one in Traditional Chinese. It has no
text layer. `scan-en-zh.json` is the tree it should import as (`fixtures/expected/SCHEMA.md`).

`office-slides.pptx` and `office-handout.docx` are made-up lectures written by
`tools/make_office_samples.py` (task 8.5). The `.json` beside each is what it should import as, in
the shape of `fixtures/expected/SCHEMA.md`, with two differences: a `table`'s `content` is its rows,
and nothing from a Word file has a page.
