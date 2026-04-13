# IconFonter

IconFonter converts SVG icon sets into TTF icon fonts and generates a Qt-friendly C++ header, a CMake integration fragment, and a Qt resource file.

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

By default the output directory now contains:

- `MyIcons.ttf`
- `myicons.h`
- `myicons.cmake`
- `myicons.qrc`
- `icon-codepoints.json`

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

`defaults.glyph_name_prefix` is applied to all final glyph names. For example, `app-` turns `home` into `app_home`, and a configured `glyph_name: loupe` into `app_loupe` after sanitization. `defaults.header_namespace` overrides the generated C++ namespace for that config.

Configured codepoints are reserved first. Remaining icons reuse stable values from `icon-codepoints.json`, and new icons receive the next free BMP PUA codepoint.

For complex SVGs, the Inkscape compatibility path now also expands nested `<use>` / `<symbol>` references before the final picosvg normalization step.

## Examples

- `examples/qt_live_preview/`: a PySide6 Qt app that watches an SVG folder, rebuilds the font automatically, reloads the generated TTF, and shows source SVG vs final font icon side by side.
- `examples/cmake_qt_widget_app/`: a Qt Widgets + CMake example aimed at Qt 5.6+ + MinGW on Windows that runs IconFonter during the build, compiles the generated header, and embeds the generated font through the generated `.qrc` file.

## CMake Integration

The repository now includes `cmake/IconFonter.cmake` with a helper function:

```cmake
list(APPEND CMAKE_MODULE_PATH "${PROJECT_SOURCE_DIR}/cmake")
include(IconFonter)

iconfonter_generate_font(
  NAME DemoIcons
  SVG_DIR "${CMAKE_CURRENT_SOURCE_DIR}/icons"
  OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated"
  CONFIG_FILE "${CMAKE_CURRENT_SOURCE_DIR}/icons.yaml"
  NAMESPACE Demo::Icons
)
```

The helper is intended to work with CMake 3.12 or newer.

That function exposes variables such as:

- `ICONFONTER_DEMOICONS_TARGET`
- `ICONFONTER_DEMOICONS_INTERFACE_TARGET`
- `ICONFONTER_DEMOICONS_FONT_FILE`
- `ICONFONTER_DEMOICONS_HEADER_FILE`
- `ICONFONTER_DEMOICONS_CMAKE_FILE`
- `ICONFONTER_DEMOICONS_QRC_FILE`

The helper scans the current `*.svg` set during CMake configure time. Editing existing icons rebuilds normally; after adding or removing icon files, rerun CMake configure so the dependency list is refreshed.

## Development

See [docs/development.md](docs/development.md).
