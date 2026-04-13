# Qt 实时预览示例

这个示例把 IconFonter 的完整流程放在了一个地方：

- 监听一个 SVG 图标目录
- 递归处理这个目录下的嵌套子文件夹
- 当 SVG 变化时重建 TTC 图标字体
- 在 Qt 应用里重新加载生成后的字体
- 并排对比原始 SVG 预览和生成后的字体图标

## 包含内容

- `live_preview.py`：监听 `watched_icons/` 的 PySide6 应用
- `icons.yaml`：用于稳定码点和 glyph 命名的示例配置文件
- `watched_icons/`：可以实时修改的示例 SVG 图标目录，支持嵌套子文件夹
- `generated/`：运行时生成 TTC / 头文件 / 映射文件的输出目录

## 安装

从仓库根目录执行：

```bash
pip install -e .[examples]
```

复杂 SVG 的可选兼容后端：

```bash
winget install Inkscape.Inkscape
```

## 运行

从仓库根目录执行：

```bash
python examples/qt_live_preview/live_preview.py
```

## 演示流程

1. 启动应用。
2. 修改 `examples/qt_live_preview/watched_icons/` 下的任意一个 SVG。
3. 保存文件。
4. 应用会重建字体、重新加载字体，并刷新预览卡片。

每张卡片会显示：

- 源 SVG 的渲染结果
- 生成后的粗体字形渲染结果
- 分配到的 Unicode 码点

SVG 预览背景会根据渲染后的图标颜色来选择，但始终是纯黑、纯白或纯灰的纯色面板，不会使用渐变。

侧边栏提供了构建进度条和字体大小滑杆。构建时会显示忙碌态进度，构建完成或失败后会更新状态；字体大小滑杆会统一调整所有字体预览卡片的字形尺寸。

实时预览还会缓存未变化 SVG 的规范化结果。重复构建时，未修改的图标会直接复用缓存，只有发生变化的 SVG 才会重新走兼容处理和路径提取，因此大多数二次构建会明显更快。

对于未命中缓存的 SVG，实时预览还会用受控的并行方式做预处理，默认最多使用 4 个 worker；这样在图标较多、且包含复杂 SVG 时，首次或局部重建也会更快。

## 说明

- 监听器会同时监控 SVG 目录和示例配置文件。
- 这个示例默认使用 TTC 输出，单个文件里同时包含 `Regular` 和 `Bold` 两个真实 face；预览卡片会明确请求 `Bold`，用来验证不会走 synthetic bold。
- 字体构建运行在 Qt 的后台 worker 线程里，因此在重建字体文件时窗口仍然保持响应。
- 这个应用使用的就是主工具同一条 `iconfonter.pipeline.run()` 代码路径。
- 输出文件会写入 `examples/qt_live_preview/generated/`。
