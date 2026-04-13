# CMake Qt Widget 示例

这个示例展示了一个小型 Qt Widgets 应用：让 CMake 在构建阶段调用 IconFonter，然后编译生成的头文件，并通过生成的 `.qrc` 文件嵌入生成的字体文件。

## 要求

- Qt 5.6 或更高版本，并使用 MinGW
- 支持 C++11 或更高版本的编译器
- CMake 3.12+
- 一个能够导入 `iconfonter` 的 Python 解释器

示例中的 CMakeLists 以 Qt 5 API 为基线，同时保留了对 Qt 6 的兼容；设计目标下限是 Windows 上的 Qt 5.6 + MinGW。

当前仓库是在本地 Qt 5.14.2 + MinGW 环境下做过验证的；示例本身刻意限制在 Qt 5.6 时代可用的 API 和 C++11 范围内。

## 配置与构建

从仓库根目录执行：

```bash
cmake -S examples/cmake_qt_widget_app -B build/cmake_qt_widget_app -G "MinGW Makefiles" -DCMAKE_PREFIX_PATH="C:/Qt/5.12.12/mingw73_64"
cmake --build build/cmake_qt_widget_app
```

如果你的 Qt MinGW 套件安装在别的目录，把 `C:/Qt/5.12.12/mingw73_64` 替换成对应路径即可。

默认情况下，如果仓库内存在 `.venv`，这个示例会优先使用其中的 Python。如果你想强制指定别的解释器，可以在 CMake configure 时额外传入 `-DICONFONTER_EXAMPLE_PYTHON_EXECUTABLE=...`。

字体生成阶段默认会使用 IconFonter 的自动并行 SVG 预处理。如果你需要固定工作线程数，可以在自己的 `iconfonter_generate_font(...)` 调用里传入 `PARALLEL_WORKERS <N>`。

这个示例默认启用了 `FONT_CONTAINER ttc`，因此会生成一个同时包含 `Regular` 和 `Bold` face 的单个 TTC 文件，避免 Qt 在请求粗体时对图标做 synthetic bold。

构建完成后，会在示例的构建目录下生成这些文件：

- `generated/DemoIcons.ttc`
- `generated/demoicons.h`
- `generated/demoicons.cmake`
- `generated/demoicons.qrc`

如果你在 `icons/` 目录下新增或删除了 SVG 文件，需要重新执行一次 CMake configure，让生成的构建图重新识别文件列表。

## 重点文件

- `../../cmake/IconFonter.cmake`：把 IconFonter 接入 `add_custom_command` 的辅助函数
- `CMakeLists.txt`：面向 C++11 + Qt 5.6+ / MinGW 的集成方式，同时保留 Qt 6 兼容性
- `main.cpp`：从生成的 Qt 资源中加载字体，并使用生成的头文件
