# CMake Qt Widget Example

This example shows a small Qt Widgets application that lets CMake call IconFonter during the build, then compiles the generated header and embeds the generated TTF through the generated `.qrc` file.

## Requirements

- Qt 6 with `Core`, `Gui`, and `Widgets`
- CMake 3.24+
- A Python interpreter that can import `iconfonter`

## Configure And Build

From the repository root:

```bash
cmake -S examples/cmake_qt_widget_app -B build/cmake_qt_widget_app
cmake --build build/cmake_qt_widget_app
```

The build generates these files under the example build directory:

- `generated/DemoIcons.ttf`
- `generated/demoicons.h`
- `generated/demoicons.cmake`
- `generated/demoicons.qrc`

If you add or remove SVG files under `icons/`, rerun the CMake configure step once so the generated build graph picks up the new file list.

## What To Look At

- `../../cmake/IconFonter.cmake`: helper function that wires IconFonter into `add_custom_command`
- `CMakeLists.txt`: example integration and target wiring
- `main.cpp`: loads the generated font from the generated Qt resource and uses the generated header
