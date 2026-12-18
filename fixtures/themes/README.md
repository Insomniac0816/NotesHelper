# Theme fixtures (task 7.19)

Sample theme files for the Import themes tests, one per format the app reads. Most were
written for this repository and are under its MIT License; the two Zevarix files are
copies from another project, credited below.

| File | Format | What it tests |
|------|--------|---------------|
| `harbour-light.json` | VS Code colour theme | Light only (dark comes from a built-in style); comments, trailing commas, `#rrggbbaa` colours; muted text and link colour too faint, so the import must fix them |
| `ember.yaml` | base16 scheme, classic layout (`scheme`, `base00: "1c1714"`) | Dark only, bare hex colours |
| `lagoon-base24.yaml` | base24 scheme, tinted-theming layout (`system`, `variant`, `palette`) | Dark only, base24's darker backgrounds |
| `moss.json` | Notes Helper's own format (as Export writes it) | Both versions with only some tokens; the rest are filled in; a muted text that fails contrast; its own True black |
| `zevarix-asus.tokens.json` | Zevarix DTCG design tokens (a whole pack) | Both versions; `{hex}` colour objects, `{palettes...ink}` alias for the accent, shared status colours |
| `zevarix-asus.json` | Zevarix JSON (`colorations`, `semantic`) | The same palette as plain `#rrggbb` strings |

The Zevarix files are `technology/gaming/consoles/asus/themes.tokens.json` and `themes.json`
from https://github.com/zevarix/themes (palette "ASUS ROG Ally", id `rogally`), copied
unchanged on 2026-12-18. MIT License, Copyright (c) 2026 Peder Klockmann; the full text is in
the DTCG file's `$extensions`.

To try a real theme by hand, use Settings > Appearance > Style > Import theme.
