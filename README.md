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
icons:
	home:
		glyph_name: app-home
		codepoint: 0xE120
	search:
		glyph_name: loupe
```

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons --config ./icons.yaml
```

Configured codepoints are reserved first. Remaining icons reuse stable values from `icon-codepoints.json`, and new icons receive the next free BMP PUA codepoint.

## Development

See [docs/development.md](docs/development.md).
