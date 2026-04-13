# Qt Live Preview Demo

This example shows the full IconFonter loop in one place:

- watch a folder of SVG icons
- rebuild a TTF icon font when SVGs change
- reload the generated font inside a Qt application
- compare the original SVG preview with the generated font icon side by side

## What Is Included

- `live_preview.py`: PySide6 app that watches `watched_icons/`
- `icons.yaml`: example config file for stable codepoints and glyph naming
- `watched_icons/`: sample SVG icons you can edit live
- `generated/`: runtime output directory for the generated TTF/header/mapping

## Install

From the repository root:

```bash
pip install -e .[examples]
```

Optional complex-SVG compatibility backend:

```bash
winget install Inkscape.Inkscape
```

## Run

From the repository root:

```bash
python examples/qt_live_preview/live_preview.py
```

## Demo Flow

1. Launch the app.
2. Edit an SVG under `examples/qt_live_preview/watched_icons/`.
3. Save the file.
4. The app rebuilds the font, reloads it, and refreshes the preview cards.

Each card shows:

- the source SVG rendering
- the generated font glyph rendering
- the assigned Unicode codepoint

The SVG preview background is chosen from the rendered icon colors so very light artwork gets a dark backdrop and darker artwork gets a lighter one.

## Notes

- The watcher monitors both the SVG folder and the example config file.
- Font builds run in a background Qt worker thread, so the window stays responsive while the TTF is rebuilt.
- The app uses the same `iconfonter.pipeline.run()` code path as the main tool.
- Output files are written to `examples/qt_live_preview/generated/`.
