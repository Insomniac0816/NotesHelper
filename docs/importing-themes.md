# Importing themes

Settings > Appearance > Style > **Import theme…** turns a colour scheme from elsewhere into a
style of your own (task 7.19). The app reads the file offline; it never downloads anything.

## What works

| Kind | File | Where to get it |
|------|------|-----------------|
| VS Code colour theme | An installed extension's `package.json`, or any `.json` in its `themes` folder | An installed VS Code extension (see below), or a theme's GitHub repository |
| base16 / base24 scheme | `.yaml` with `base00` … `base0F` (base24 adds `base10` … `base17`) | [tinted-theming/schemes](https://github.com/tinted-theming/schemes), the `base16/` and `base24/` folders: hundreds of schemes |
| Zevarix palette | `.json`: the **Selected palette · DTCG** or **Selected palette · JSON** download | [themes.zevarix.com](https://themes.zevarix.com): pick a palette, then Copy link / Export |
| Notes Helper style | `.json` made by **Export…** on a style's ⋮ menu | Another student who shared their style |

A file with only a dark (or only a light) version gets the other version from the closest
built-in style. Colours that would be hard to read are adjusted, and the app lists every change.

## What doesn't work, and why

| You picked | What happens | What to do |
|------------|--------------|------------|
| A VS Code file with only `"tokenColors"` (code colours), such as `Andromeda-colorizer.json`, outside its extension folder | "only holds the colours for code" | Import from the extension's folder: the app then offers its real themes |
| A VS Code file with `"include": "./other.json"` copied somewhere on its own (such as Night Owl's `token_colors.json`) | "takes its window colours from other.json" | Import it from the extension's folder, where both files are: the app then reads both |
| A see-through theme (page colour `#00000000`, such as "Mocha Transparent") | "This theme is see-through" | Use the theme's solid version; window transparency is planned for later (`LATER.md`) |
| Zevarix **CSS**, **DTCG** of a whole collection without a selected palette, **ZIP** or **Standalone preview** | CSS, ZIP and HTML: "not a theme the app knows". A whole collection gives its default palette | Download **Selected palette · DTCG** or **JSON** with your palette selected |
| A packed `.vsix`, or a theme for another editor (Sublime `.tmTheme`, JetBrains `.icls`, Vim) | "not a theme the app knows" | Install the `.vsix` in VS Code and import from its folder, or find the same scheme as a VS Code theme or a base16 scheme: most popular schemes have both |

## Importing a VS Code theme you have installed

1. Open the extensions folder:
   - Windows: `%USERPROFILE%\.vscode\extensions`
   - macOS: `~/.vscode/extensions`
2. Open the theme's folder (`publisher.name-version`).
3. Pick its `package.json`, or any `.json` file in its `themes` folder. You don't need to know
   which file is "the theme": the app reads `package.json`, which lists the extension's real
   themes by the names VS Code shows. With several, it asks which one (Andromeda: Andromeda,
   Bordered, Italic, Italic Bordered). Files that are only parts of a theme (colours another
   file includes, or code colours alone) lead to the theme they belong to.

The Getting started guide (Help, or F1) has the same steps, in its Themes note.

## Tips

- One file is one style. A theme with Night, Storm and Light variants is three files: import
  the ones you want.
- Light and dark: if you mostly use one, import that variant. The other version is filled in.
- The tile shows the file's name, author and licence, as far as the file says. You are
  responsible for the files you import and share.
