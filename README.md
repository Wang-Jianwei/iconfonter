# IconFonter

IconFonter 可以把 SVG 图标集转换成 Qt 可用的字体文件，并同时生成适合 Qt 使用的 C++ 头文件、CMake 集成片段和 Qt 资源文件。

## 安装

```bash
pip install -e .
```

如果需要更高兼容性的 SVG 预处理，可以安装 Inkscape：

```bash
winget install Inkscape.Inkscape
```

## 用法

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons
```

IconFonter 默认会自动并行预处理 SVG。这个并行只作用于单图标的分析、规范化和路径提取阶段；最终 UFO/TTF 编译仍然是串行的。

如果你要在 Qt 中避免对 Regular face 做 synthetic bold，可以改用 TTC 输出。当前 TTC 模式会把同一套图标轮廓打包成一个 collection 文件，内含 `Regular` 和 `Bold` 两个真实 face：

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons --font-container ttc
```

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons
```

如果你想显式控制工作线程数，可以传入 `--parallel-workers`：

```bash
python -m iconfonter ./icons -o ./dist -n MyIcons --parallel-workers 4
```

将 `--parallel-workers` 设为 `0` 时，会自动按当前机器 CPU 数选择工作线程数，最多 4 个；这也是当前默认行为。

默认情况下，输出目录会包含以下文件：

- `MyIcons.ttf`
- `myicons.h`
- `myicons.cmake`
- `myicons.qrc`
- `icon-codepoints.json`

如果使用 `--font-container ttc`，字体文件会变成 `MyIcons.ttc`，其余配套文件名不变。

SVG 图标目录支持嵌套子文件夹。对于子文件夹中的图标，配置文件键和 `icon-codepoints.json` 映射键使用相对于输入目录的路径，并且不带 `.svg` 后缀，例如 `actions/home`。

你可以通过 JSON 或 YAML 配置文件为单个图标指定 glyph 名和固定码点：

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

`defaults.glyph_name_prefix` 会应用到所有最终 glyph 名上。例如，`app-` 会把 `home` 变成 `app_home`，也会把配置里的 `glyph_name: loupe` 在清洗后变成 `app_loupe`。`defaults.header_namespace` 会覆盖这份配置对应的生成 C++ 命名空间。

显式配置的码点会优先保留。其余图标会优先复用 `icon-codepoints.json` 中已有的稳定映射，新图标则会分配下一个可用的 BMP PUA 码点。

对于复杂 SVG，Inkscape 兼容路径现在还会在最终执行 picosvg 规范化前展开嵌套的 `<use>` / `<symbol>` 引用。

## 示例

- `examples/qt_live_preview/`：一个 PySide6 Qt 应用，会监听 SVG 目录、自动重建字体、重新加载生成后的字体文件，并并排展示源 SVG 与最终字体图标。
- `examples/cmake_qt_widget_app/`：一个面向 Windows 上 Qt 5.6+ + MinGW 的 Qt Widgets + CMake 示例，会在构建阶段运行 IconFonter、编译生成的头文件，并通过生成的 `.qrc` 文件嵌入字体。

## CMake 集成

仓库现在提供了 `cmake/IconFonter.cmake`，其中包含一个辅助函数：

```cmake
list(APPEND CMAKE_MODULE_PATH "${PROJECT_SOURCE_DIR}/cmake")
include(IconFonter)

iconfonter_generate_font(
  NAME DemoIcons
  SVG_DIR "${CMAKE_CURRENT_SOURCE_DIR}/icons"
  OUTPUT_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated"
  CONFIG_FILE "${CMAKE_CURRENT_SOURCE_DIR}/icons.yaml"
  NAMESPACE Demo::Icons
  FONT_CONTAINER ttc
  PARALLEL_WORKERS 0
)
```

这个辅助模块面向 CMake 3.12 及以上版本。

`PARALLEL_WORKERS` 会透传到 `iconfonter --parallel-workers`。传 `0` 表示自动并行，最多 4 个工作线程；不传时也会使用命令行默认值，也就是自动并行。

`FONT_CONTAINER` 会透传到 `iconfonter --font-container`。当前支持 `ttf` 和 `ttc`；其中 `ttc` 会把 `Regular` / `Bold` 两个真实 face 打包进一个 collection 文件，适合 Qt 侧避免伪加粗。

该函数会导出如下变量：

- `ICONFONTER_DEMOICONS_TARGET`
- `ICONFONTER_DEMOICONS_INTERFACE_TARGET`
- `ICONFONTER_DEMOICONS_FONT_FILE`
- `ICONFONTER_DEMOICONS_HEADER_FILE`
- `ICONFONTER_DEMOICONS_CMAKE_FILE`
- `ICONFONTER_DEMOICONS_QRC_FILE`

这个辅助模块会在 CMake configure 阶段递归扫描当前的 SVG 目录树。修改已有图标时可以正常触发重建；如果新增或删除了图标文件，需要重新执行一次 CMake configure 来刷新依赖列表。

## 开发

参见 [docs/development.md](docs/development.md)。
