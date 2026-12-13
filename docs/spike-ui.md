# UI spike (task 0.4)

Can Qt Widgets get close to `docs/design/General Notes — Edit mode.png`? Tool:
`tools/spike_ui.py` (spike only, not production code). Tested on Windows 11 at 125 % scaling,
PySide6 6.12.1, Fusion style + QSS built from the existing `DARK` tokens.

```text
uv run python tools/spike_ui.py                       # interactive
uv run python tools/spike_ui.py --screenshot out.png  # render and quit
```

Result: `docs/spike-ui.png`. It shows the chapter title, the heading and the three cards
(Location, Capacity, Unit of transfer) from the mockup.

## Verdict

**Stay with Qt Widgets.** Do not switch to QML.

- **It looks close to the mockup.** Rounded dark cards, dashed line boxes, accent-coloured card
  titles, the solid focus border and the drag handles all come from QSS plus one small painted
  widget. Every colour is an existing theme token. The spike needed no new tokens, so the
  token → QSS approach from 0.1 holds.
- **Inline editing and reordering work** with plain Qt: one wrapping `QTextEdit` per line that
  grows to fit its text, `QDrag` from the handle, a drop indicator line, and Alt+Up / Alt+Down
  as the keyboard equivalent (CLAUDE.md: every drag has a keyboard equivalent).
- **The gaps that remain are small** (list below). The one thing QML clearly does better is
  animated drag, where rows slide aside as you drag. The mockups don't show that, and a drop
  indicator line is enough.
- **Switching to QML would cost more than it saves.** We would need a second language, Python
  models exposed to QML, focus and keyboard handling done by hand, and the QSS token theme
  rebuilt. Testing with pytest-qt would also be harder: today the tests grab the widget and
  sample real pixels.

## What is hard or impossible in Widgets

| # | Issue | Severity | What to do |
|---|---|---|---|
| 1 | **Font.** The mockup uses a geometric sans (Inter-like); Windows falls back to Segoe UI, which is narrower. This is the biggest visible difference. | Medium | Bundle an OFL font with `QFontDatabase.addApplicationFont` (an asset, not a package; confirm the licence first). Decide before task 3.x. |
| 2 | **Dash pattern.** QSS `border: 1px dashed` has a fixed dash length and gap, finer than the mockup's. You can't set it in QSS. | Low | Accept it, or paint the border in a delegate if exact dashes matter. |
| 3 | **"Hug the text" width** for the focused chapter title. `QFontMetrics` measures narrower than `QTextDocument` lays out, and the document wraps about 16 px inside the viewport. It needed an unwrapped document clone, `idealWidth()` and a 20 px slack. Also, `addStretch(1)` beats an `Expanding` editor, so the hugging editor needs a fixed width. | Low (fiddly) | Keep the clone + `idealWidth()` approach. Write a test that the title does not wrap. |
| 4 | **QSS font weight arrives late.** It is applied at polish, after `__init__`, so any size computed in the constructor is wrong. | Low | Recompute on `QEvent.FontChange` (and on resize). |
| 5 | **QSS overrides palette states.** Once a QSS colour is set, disabled rows no longer dim. Every state needs its own rule (`:disabled`, `:focus`, …). | Low | Write state rules in `qss.py`. A `text_disabled` token would be cleaner than reusing `border`. |
| 6 | **No animated reordering.** Rows jump into place; making them slide means animating geometry by hand against the layout. | Low (cosmetic) | Use the 2 px accent drop indicator (done in the spike). |
| 7 | **No `box-shadow` in QSS.** `QGraphicsDropShadowEffect` per widget is slow. | None for now | The mockups are flat; nothing needed. |
| 8 | **One `QTextEdit` per line is heavy.** 500 lines took 0.78 s to build and show on this machine. A 200-page lecture can have thousands of nodes. | Medium, for task 5.4 | Build one chapter at a time, or move to a `QListView`/`QTreeView` with a custom delegate that paints cards and opens one editor on click. Make this choice in task 4.1; the reader (3.2) can use the delegate approach from the start. |
| 9 | **Layout settles after `show()`.** Row geometry is stale until Qt processes the posted LayoutRequest. | Low | Tests that read geometry must `qtbot.wait` / `waitUntil` first. |
| 10 | **`QTextEdit` inserts a newline on Enter.** The spike swallows Enter. CLAUDE.md gives Enter to "next match", which only applies in the search box. | Decision for 4.1 | Decide what Enter does in a line (new sibling line is the usual choice). |
| 11 | **Drag pixmap on HiDPI.** `grab()` returns device pixels, so the hotspot must be in logical pixels. | Low | Handled in the spike: divide by `devicePixelRatio()`. |

## What was not checked

- **macOS.** Only Windows 11 at 125 % was tested; drag cursors and pixmaps differ on macOS.
- **A real mouse drag in automation.** `QDrag.exec()` runs a native drag loop that QTest
  cannot drive. The reorder logic (`Card.drop_at`, `move_line`), Alt+Up/Down, in-place typing,
  Enter and auto-height were checked by script; the drag gesture itself needs a hand check.
- **The light theme**, and the toolbar, sidebar and top bar from the mockup. They are out of
  scope here.
- **Dragging between cards or re-parenting.** That belongs to task 4.5; the card's title
  handle is drawn but not draggable here.
