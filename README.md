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

## Development

See [docs/development.md](docs/development.md).
