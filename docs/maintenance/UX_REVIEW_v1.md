# UX review v1 (2026-12-30)

How the app feels to use at commit `4f896fd` (after task 9.13): the steps, the keyboard, the messages and the
dead ends. It was written before any code changed. The user approved the proposal the
same day; "What was done" at the end says what came of it.
How it looks is in [`UI_REVIEW_v3.md`](UI_REVIEW_v3.md).

## Verdict

The main path is short and clear: from an empty app to an imported lecture takes a name, a file and one more
click. A 103-page PDF was a note in about 2 seconds. The weak spots are the **keyboard focus after two common
actions**, **Settings**, which is hard to search, and **flashcard reviews**, where the count seems stuck.

## How it was reviewed

- A student's tasks, played through off screen with real clicks and keys and a throwaway library: first start,
  new notebook, import, read, edit, make a flashcard, review six cards, find a word, delete a notebook, and
  change settings. After each step: where is the keyboard, and what does the screen say?
- 47 everyday words typed into the Settings search.
- **Not reviewed:** real students, a real screen, macOS, a screen reader, dragging, and Chinese typing.

## Findings

P1 fix soon, P2 worth doing, P3 optional.

| # | Priority | Finding | Evidence |
|---|---|---|---|
| 1 | **P1** | After deleting a notebook, the keyboard is on nothing | No widget has the focus, by mouse or by keyboard. Nothing sets it in `NotebooksScreen.delete` |
| 2 | **P1** | After making a notebook, the keyboard is on nothing useful | It is on the window itself, and Tab goes to the side rail, not to "choose a file" or "New note" |
| 3 | P2 | Ctrl+F does nothing in Settings, though Settings has a search bar | The focus stays where it was. Home and notes have it |
| 4 | P2 | Settings search misses everyday words | 17 of 47 found nothing: "dark mode", "font size", "auto save", "hotkey", "bigger text", "trash", "startup", "privacy", "update" and others |
| 5 | P2 | In a review, "6 cards left" does not move for the first six cards | A new card marked Good comes back after 10 minutes, so it still counts. All six were answered, and the bar was still empty |
| 6 | P2 | Nothing happens when a student double-clicks or types in a note while reading | No hint either. Edit is the only way in, and a new student may think the note is locked |
| 7 | P2 | Workshop lists every notebook, also the empty ones | Eight rows, seven of them "No cards yet". "Review all due" gives no number, though "Review 6 due" does inside a notebook |
| 8 | P3 | "714 items were left out of this import" sounds like a loss | One 103-page lecture. A big number first, and what it was only after it |
| 9 | P3 | Five words for studying | Study, Review, Drill, Card box and Reschedule. Study hides highlights and has nothing to do with flashcards |
| 10 | P3 | The reader's header has up to six buttons with only an icon | Each has a tooltip, but no name on the screen |
| 11 | P3 | Settings is long | 112 rows, and 51 more for shortcuts, on one page |
| 12 | P3 | A deleted note or notebook cannot be brought back in the app | The message says so clearly, and Cancel has the focus. Only a backup helps |

## What works well

- Ctrl+N, a name, Enter: the new notebook opens by itself, with a drop zone and "New note" in the middle.
- After an import, Done, a closed pop-up or a graded card, the keyboard is where the student goes on.
- Dangerous questions start on Cancel, and Escape goes back to the card it came from.
- Empty screens say what to do next, such as how to make the first flashcard.
- A search with no result says so, in a note and on Home.

## Proposal

| Do | Items | How |
|---|---|---|
| In 9.17 | 1, 2 | After deleting: the nearest card, else "New Notebook". After making one: "choose a file" |
| In 9.17 | 3, 4 | Ctrl+F goes to the search bar of Settings. Add the everyday words to the rows they mean |
| In 9.17 | 5 | Say what is left in two parts, such as "4 new · 2 to repeat", and let the bar move with each answer |
| In 9.17 | 6 | A short message on a double-click: "Press Edit (Ctrl+E) to change this note". Reading mode stays |
| In 9.17 | 7 | Notebooks with cards or boards first, and the number on "Review all due" |
| In 9.17 | 8 | "Page numbers, headers and decorations were left out (714 items)." |
| In 9.18 | 9 | Explain the five words once, side by side, in the guide. New names now would confuse current students |
| `LATER.md` | 10, 11, 12 | Names on buttons need room the header does not have; a shorter Settings and a bin for deleted notes each need a plan of their own |

Items 5 to 8 change what students see, so each can be refused on its own.

## What was done

- **1 to 8, in 9.17.** For 5 the label is "5 cards left · 1 to repeat", and a card's first answer moves the
  bar half of that card's way. For 4, words were added only where a real setting answers them: "sound",
  "password" and "anki" have none ("password" finds the row that says the app has no accounts).
- **6 is for the double-click only.** Typing while reading still does nothing: single keys such as Space
  already have a use there.
- **9** is in task 9.18. **10, 11 and 12** are in `LATER.md`.
