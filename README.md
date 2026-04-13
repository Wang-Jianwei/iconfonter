# IconFonter

IconFonter converts SVG icon sets into TTF icon fonts and generates a Qt-friendly C++ header.

## Install

```bash
pip install -e .
```

Optional high-compatibility SVG preprocessing can use Inkscape:

```bash
winget install Inkscape.Inkscape
```

## Usage

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons
```

Per-icon glyph names and fixed codepoints can be supplied through a JSON or YAML config file:

```yaml
defaults:
  glyph_name_prefix: app-
  header_namespace: UI::Icons
icons:
  home:
    glyph_name: home
    codepoint: 0xE120
  search:
    glyph_name: loupe
```

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons --config ./icons.yaml
```

`defaults.glyph_name_prefix` is applied to all generated glyph names, and `defaults.header_namespace` overrides the generated C++ namespace for that config.

Configured codepoints are reserved first. Remaining icons reuse stable values from `icon-codepoints.json`, and new icons receive the next free BMP PUA codepoint.

For complex SVGs, the Inkscape compatibility path now also expands nested `<use>` / `<symbol>` references before the final picosvg normalization step.

## Examples

- `examples/qt_live_preview/`: a PySide6 Qt app that watches an SVG folder, rebuilds the font automatically, reloads the generated TTF, and shows source SVG vs final font icon side by side.

## Development

See [docs/development.md](docs/development.md).
