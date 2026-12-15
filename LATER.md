# Later (not v1)
Features for after v1, grouped by priority. Within a group, items are in suggested build order.

## High priority

**Equations** (calculus, chemistry). No schema change needed; re-importing the kept PDF upgrades
old notes. Needs a calculus and a chemistry fixture first.
- Sub/superscripts: detect smaller, raised or lowered characters and convert them to Unicode
  (₀–₉, ⁰–⁹, ⁺, ⁻, ⁽⁾, ⁿ) so "H₂O" and "SO₄²⁻" survive as plain text. Keep the rest as is.
- Display equations (fractions, integrals with limits, matrices, reaction conditions): detect
  maths regions by maths fonts (Cambria Math, CMMI/CMSY, Symbol), share of maths symbols and
  stacked characters; import as an image node cropped from the page render, extracted text as
  the caption.
- Equation pictures drawn over their own text (spike problem 7, fixture B): keep the picture and
  use the covered text as its caption instead of flagging it removed. This changes the CLAUDE.md
  import rule. Until then, task 2.2 (v1.0.0) applies the current rule (removed, flagged, restorable).

**Home wallpaper rotation** (Home / Notebooks screen only; the notebook wallpaper stays one image).
With several images in the wallpaper gallery, a mode setting: Default (one chosen image, as
now), Cycle or Slideshow. For Cycle and Slideshow the student picks which gallery images (and so
how many) are in the set. Cycle shows a new image from the set each time the Home screen opens,
like a shuffle bag: every image once in random order before any repeats. Slideshow changes image
while Home is open; choosing it reveals a speed setting (time before the next image). Respect the
Play animations setting. New keys under `wallpaper/home/` in `ui/settings/store.py`; Reset to
defaults returns to Default. Details to plan later.

**Theme presets:** named colour themes beyond Dark/Light/System (e.g. Sepia, High contrast, a few
accent variants), each a set of theme-token values that builds the QSS. Picked in Settings >
Appearance and in the Home appearance popover (below). Per-panel and per-card colours from UI
polish override the preset. Details to plan later.

**Appearance shortcut on Home:** a brush icon in a corner of the Home / Notebooks screen opening an
appearance popover with theme presets and the wallpaper rotation set (above), so the look can be
changed without going to Settings. Details to plan later.

**UI polish:** animation tweaks and small UX improvements across the app. Details to decide;
follow `docs/design/` and respect the Play animations setting (task 5.2). Allow individual panel
customisation (colour, opacity up to a limit) and a colour per notebook card.

**Multi-file import.**

**PDF pane extras** (after 5.8): selecting and copying text from the original (pypdfium2 gives
character boxes). Until then, 5.8's "Open in PDF viewer". (Continuous scrolling was added to 5.8.)

**Bookmarks.** Details to plan later (what gets bookmarked, where the list lives).

**OCR** for scanned PDFs (new dependency: ask first).

**PPTX/DOCX import.**

**PDF export.**

## Medium priority

**Cover initials for numbered names:** `initials()` in `core/library.py` takes the first letters
of the first two words, so "Programming II" gives "PI", the same as "Physics I". Skip a
trailing Roman numeral or number ("Programming II" gives "PR", like a one-word name), and keep
other words as now.

**Flashcards with spaced repetition (FSRS).** Ctrl/Cmd+Shift+F flags a node as a card: the
parent is the question, its children the answer. Grade each review Missed, Hard, Good or Easy;
keep per-card stability, difficulty and lapses with the `fsrs` library (MIT; ask before
adding). Cards and the review log go in SQLite (numbered migration) and point at the node id;
plan what a card does when its node is deleted, undone or restored from version history.
Drill a notebook, a note or one branch, and jump from a missed card to focus mode on it. The
review screen is built here.

**Links between notes and backlinks.** `[[…]]` stored as an inline mark holding the target
node id, so the link text follows the target's title. A collapsible backlinks list shows where
a heading is referenced; a link whose target is deleted shows as broken. Markdown export writes
the link as plain text (Markdown cannot hold node ids).

**Drawing annotations** with a pen tablet or the mouse (Qt `QTabletEvent` gives pressure, tilt and
eraser). Details to plan later; options: a `drawing` node type, ink on image nodes, or an ink
layer over PDF pages. Strokes go in SQLite (numbered migration), export as an image. Freehand
drawing needs an exception to the "every drag has a keyboard equivalent" rule.

**Notes side by side or in tabs.** When notes are side by side, turn off the split view of note
and original PDF. Details to plan later.

**Sync groundwork** (for syncing with a tablet or iPad app later; useful on its own). Sync
sends changes, never the whole `.db` file. In build order:
1. Migration: a UUID on each notebook, note and node (SQLite row ids clash between devices),
   and fractional sibling positions (keys that sort between neighbours, so an insert changes
   one row and doesn't renumber its siblings).
2. Change log: every command (edit, move, restyle, delete, undo) also writes
   `op_id, device_id, hybrid logical clock timestamp, target_uuid, kind, payload`. Undo writes
   a new reversing change, so it syncs like any edit.
3. Merge engine, tested between two desktop databases in pytest, with no network yet. Text,
   style and caption: the latest edit wins, per field. Deletes keep a marker (tombstone). Moves
   apply in timestamp order and skip any move under the node's own descendant. Maybe keep the
   losing text of a conflict as a flagged, restorable copy. PDFs and images are stored under a
   hash of their content and copied only when missing. Build it in-house, not with cr-sqlite
   (MIT licence, young; ask first if reconsidered).

## Low priority

**Postpone for flashcards.** In a heavy week, defer the most stable cards first to shrink the
backlog.

**Workshop screen.** A top-level screen that gathers the study tools (flashcard review and
others), separate from the Reader. Build it once a second tool needs it.

**Concept map.** A board where chapter and heading nodes are placed and joined by labeled,
directed edges across notes; clicking a node previews its branch or opens it in focus mode.
Try generating it from note links first. Every drag needs a keyboard equivalent.

**Sync transports and the mobile app** (after the sync groundwork). Needs a CLAUDE.md change to
the "no network calls" rule, e.g. "network use only for sync with paired devices on the local
network, or through a folder the student chooses". No accounts or servers.
- Folder transport: each device appends its own `sync/<device_id>/<n>.log` in a folder the
  student picks (iCloud Drive, OneDrive, Dropbox) and only reads the others' files. Optionally
  encrypt with a key shared at pairing.
- Wi-Fi transport: the laptop shows a QR code (address and public key); the tablet scans it
  once, then the devices find each other with mDNS/Bonjour and sync over TLS with the key pinned.
  Pairings are listed and revocable in Settings.
- Mobile app (Flutter for iPad and Android tablets; PySide6 has no supported iOS build). Version
  1 is a companion: read, search, edit, reorder and sync; PDFs are imported on the laptop. It
  uses the documented SQLite schema and the exported theme tokens.
- PDF import on the tablet, checked against `fixtures/`.
