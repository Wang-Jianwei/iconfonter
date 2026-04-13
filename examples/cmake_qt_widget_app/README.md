# CMake Qt Widget Example

This example shows a small Qt Widgets application that lets CMake call IconFonter during the build, then compiles the generated header and embeds the generated TTF through the generated `.qrc` file.

## Requirements

- Qt 5.6 or newer with MinGW
- A compiler with C++11 support or newer
- CMake 3.16+
- A Python interpreter that can import `iconfonter`

The example CMakeLists is written against Qt 5 APIs and keeps Qt 6 compatibility, but the intended floor is Qt 5.6 + MinGW on Windows.

This repository was validated locally with Qt 5.14.2 + MinGW; the sample itself is intentionally limited to Qt 5.6-era APIs and C++11.

## Configure And Build

From the repository root:

```bash
cmake -S examples/cmake_qt_widget_app -B build/cmake_qt_widget_app -G "MinGW Makefiles" -DCMAKE_PREFIX_PATH="C:/Qt/5.12.12/mingw73_64"
cmake --build build/cmake_qt_widget_app
```

If your Qt MinGW kit is installed in a different directory, replace `C:/Qt/5.12.12/mingw73_64` with the matching path.

By default the example prefers the repository-local `.venv` Python when it exists. If you want to force a different interpreter, add `-DICONFONTER_EXAMPLE_PYTHON_EXECUTABLE=...` during CMake configure.

The build generates these files under the example build directory:

- `generated/DemoIcons.ttf`
- `generated/demoicons.h`
- `generated/demoicons.cmake`
- `generated/demoicons.qrc`

If you add or remove SVG files under `icons/`, rerun the CMake configure step once so the generated build graph picks up the new file list.

## What To Look At

- `../../cmake/IconFonter.cmake`: helper function that wires IconFonter into `add_custom_command`
- `CMakeLists.txt`: C++11 + Qt 5.6+ / MinGW-oriented integration, while still allowing Qt 6
- `main.cpp`: loads the generated font from the generated Qt resource and uses the generated header
