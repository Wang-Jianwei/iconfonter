# CMake Qt Widget Example

This example shows a small Qt Widgets application that lets CMake call IconFonter during the build, then compiles the generated header and embeds the generated TTF through the generated `.qrc` file.

## Requirements

- Qt 5.12 with MinGW
- CMake 3.16+
- A Python interpreter that can import `iconfonter`

The example CMakeLists also keeps Qt 6 compatibility, but the default integration target here is Qt 5.12 + MinGW on Windows.

## Configure And Build

From the repository root:

```bash
cmake -S examples/cmake_qt_widget_app -B build/cmake_qt_widget_app -G "MinGW Makefiles" -DCMAKE_PREFIX_PATH="C:/Qt/5.12.12/mingw73_64"
cmake --build build/cmake_qt_widget_app
```

If your Qt 5.12 MinGW kit is installed in a different directory, replace `C:/Qt/5.12.12/mingw73_64` with the matching path.

By default the example prefers the repository-local `.venv` Python when it exists. If you want to force a different interpreter, add `-DICONFONTER_EXAMPLE_PYTHON_EXECUTABLE=...` during CMake configure.

The build generates these files under the example build directory:

- `generated/DemoIcons.ttf`
- `generated/demoicons.h`
- `generated/demoicons.cmake`
- `generated/demoicons.qrc`

If you add or remove SVG files under `icons/`, rerun the CMake configure step once so the generated build graph picks up the new file list.

## What To Look At

- `../../cmake/IconFonter.cmake`: helper function that wires IconFonter into `add_custom_command`
- `CMakeLists.txt`: Qt 5.12 / MinGW-oriented integration, while still allowing Qt 6
- `main.cpp`: loads the generated font from the generated Qt resource and uses the generated header
