# IconFonter 开发文档

## 1. 项目概述

**IconFonter** 是一个以 Python 为主实现的 SVG 图标转字体工具，将一组 SVG 图标文件转换为 TrueType 字体文件（.ttf），并生成 C++ 头文件供 Qt Widget 框架直接使用。

### 设计目标

- 默认走纯 Python 主路径；当 SVG 使用复杂渲染特性时，可自动切换到高兼容后备后端
- 采用工业标准管线：SVG → UFO → TTF
- 自动处理 SVG 规范化（transform 展平、形状转路径、坐标翻转）
- 尽可能兼容常见 SVG 内容格式，包括 evenodd、clipPath、mask 等复杂特性
- 输出即用的 .ttf 字体文件和 C++ 头文件
- 命令行工具，可集成到构建系统

---

## 2. 技术架构

### 2.1 管线总览

```
┌─────────┐    ┌────────────┐    ┌──────────────────────┐
│ SVG Dir │───>│ 特性分析/路由 │───>│ 主路径 / 兼容后备路径 │
│ (输入)   │    │              │    │                      │
└─────────┘    └────────────┘    └──────────┬───────────┘
                        │
            ┌───────────────────────┴───────────────────────┐
            │                                               │
        ┌───────▼───────┐                               ┌───────▼────────┐
        │ picosvg 主路径 │                               │ 兼容后备后端    │
        │ (纯 Python)    │                               │ (如 Inkscape)   │
        └───────┬───────┘                               └───────┬────────┘
            └───────────────────────┬───────────────────────┘
                        ▼
                      ┌───────────┐    ┌──────────┐    ┌────────────┐
                      │  ufoLib2  │───>│  ufo2ft  │───>│  Output    │
                      │ (构建UFO) │    │ (编译TTF) │    │ .ttf + .h  │
                      └───────────┘    └──────────┘    └────────────┘
```

### 2.2 各阶段职责

| 阶段 | 工具 | 输入 | 输出 | 职责 |
|------|------|------|------|------|
| 特性分析 | 自研 | 原始 SVG | SVG 特性集合 | 检测 fill-rule、clipPath、mask、filter、use、嵌套 transform 等复杂特性 |
| 主路径规范化 | picosvg | 简单 SVG | 简化 SVG | 展平 transform、形状转 path、路径标准化 |
| 兼容后备规范化 | 可插拔后端 | 复杂 SVG | 简化 SVG | 将复杂渲染语义尽量收敛为普通 path 轮廓 |
| 构建 UFO | ufoLib2 + fontTools | 简化 SVG | UFO Font 对象 | 解析路径、坐标变换、创建 glyph、设置 metrics |
| 编译字体 | ufo2ft | UFO Font 对象 | TTFont 对象 | 三次→二次曲线转换、生成 OpenType 表 |
| 输出 | fontTools + 自研 | TTFont 对象 | .ttf / .h / .html | 保存字体、生成代码、生成预览 |

---

## 3. 核心工具链

### 3.1 依赖清单

| 包名 | 版本 | 用途 |
|------|------|------|
| `fonttools` | ≥ 4.0 | 字体处理底层库，提供 SVG 路径解析、Pen 协议、TransformPen |
| `picosvg` | ≥ 0.22 | Google 维护，SVG 规范化（flatten transforms、shapes→paths） |
| `ufoLib2` | ≥ 0.17 | UFO 字体格式读写 |
| `ufo2ft` | ≥ 3.0 | UFO → TTF/OTF 编译 |
| `inkscape`（可选） | ≥ 1.3 | 高兼容 SVG 预处理后端，处理 clipPath、mask、复杂填充等内容 |

### 3.2 安装

```bash
pip install fonttools picosvg ufoLib2 ufo2ft
```

可选兼容后端示例：

```bash
winget install Inkscape.Inkscape
```

默认路径保持轻量；仅当检测到复杂 SVG 特性时，才调用兼容后端。

---

## 4. 项目结构

```
iconfonter/
├── docs/
│   └── development.md          # 本文档
├── iconfonter/
│   ├── __init__.py             # 包初始化，导出版本号
│   ├── __main__.py             # python -m iconfonter 入口
│   ├── cli.py                  # 命令行参数解析（argparse）
│   ├── pipeline.py             # 主管线编排：串联各阶段
│   ├── svg_normalize.py        # SVG 规范化与特性分析
│   ├── svg_compat.py           # 复杂 SVG 的兼容后备后端适配层
│   ├── icon_config.py          # JSON/YAML 图标覆盖配置加载
│   ├── ufo_builder.py          # UFO 构建（路径解析、坐标变换、glyph 创建）
│   ├── font_compiler.py        # UFO → TTF 编译（调用 ufo2ft）
│   ├── codegen.py              # C++ 头文件 / HTML 预览生成
│   └── config.py               # 配置数据类
├── tests/
│   ├── test_svg_normalize.py
│   ├── test_ufo_builder.py
│   ├── test_font_compiler.py
│   ├── test_codegen.py
│   ├── test_pipeline.py
│   └── fixtures/               # 测试用 SVG 文件
│       ├── home.svg
│       ├── settings.svg
│       └── search.svg
├── pyproject.toml
└── README.md
```

---

## 5. 核心模块设计

### 5.1 `config.py` — 配置数据类

```python
from dataclasses import dataclass
from pathlib import Path

@dataclass
class FontConfig:
    # 输入
    svg_dir: Path                           # SVG 文件目录
    # 输出
    output_dir: Path = Path("./output")     # 输出目录
    # 字体属性
    family_name: str = "IconFont"           # 字体族名
    upm: int = 1024                         # Units Per Em
    ascender: int = 1024                    # 上升部
    descender: int = 0                      # 下降部（图标字体通常为 0）
    # 映射
    start_codepoint: int = 0xE000           # 起始 Unicode（Private Use Area）
    mapping_file: Path | None = None        # 码点映射文件（JSON），用于稳定输出
    config_file: Path | None = None         # JSON/YAML 图标覆盖配置
    # SVG 兼容策略
    compatibility_mode: str = "auto"        # auto | pure | compat
    compat_backend: str | None = "inkscape" # 兼容后备后端名称
    compat_timeout_sec: int = 15            # 兼容后备后端单文件超时秒数
    temp_dir: Path | None = None            # 中间文件目录；为空时使用系统临时目录
    keep_intermediate: bool = False         # 调试时保留兼容后端中间 SVG
    # 输出控制
    generate_header: bool = True            # 是否生成 C++ 头文件
    generate_preview: bool = False          # 是否生成 HTML 预览
    header_namespace: str = "IconFont"      # C++ 命名空间


@dataclass(frozen=True)
class IconData:
    source_name: str
    glyph_name: str
    codepoint: int
    paths: list[str]
    viewbox: tuple[float, float, float, float]


@dataclass(frozen=True)
class IconOverride:
    glyph_name: str | None = None
    codepoint: int | None = None
```

### 5.1.1 `icon_config.py` — 图标覆盖配置

- 接受 JSON 或 YAML 文件。
- 顶层可包含 `defaults` 和 `icons` 两个对象；若省略 `icons`，则除 `defaults` 外的顶层键会按图标项解释。
- `defaults.glyph_name_prefix` 可为整批图标追加统一前缀。
- `defaults.header_namespace` 可覆盖生成头文件时使用的 C++ 命名空间。
- `source_name` 必须与 SVG 文件名去扩展名后的 stem 一致。
- `glyph_name` 可选，用于覆盖导出的 glyph 名称；写入字体前仍会做合法化处理。
- `codepoint` 可选，支持整数或 `0xE120` 形式的十六进制字符串。
- 配置中出现不存在的图标名时，直接视为配置错误并终止。

### 5.2 `svg_normalize.py` — SVG 规范化

通过“特性分析 + 路由”将 SVG 转换为只包含 `<path>` 元素、绝对坐标、无 transform 的标准形式。

```python
from pathlib import Path

from picosvg.svg import SVG

def analyze_svg_features(svg_path: Path) -> set[str]:
    """分析 SVG 是否包含复杂特性，用于路由到主路径或兼容后备路径。"""
    ...


def should_use_compat_backend(features: set[str], config: FontConfig) -> bool:
    """
    路由决策：
    - pure: 永远 False
    - compat: 永远 True
    - auto: features 与复杂特性集合有交集时为 True

    建议纳入复杂集合的特性：
    {"evenodd", "clipPath", "mask", "filter", "pattern", "symbol-use", "nested-use"}
    """
    ...


def normalize_svg(
    svg_path: Path,
    config: FontConfig,
    features: set[str] | None = None,
) -> str:
    """
    规范化单个 SVG 文件。

    路由规则：
    - `pure`：强制走 picosvg 主路径
    - `compat`：强制走兼容后备后端
    - `auto`：根据 SVG 特性自动选择

    返回：规范化后的 SVG 字符串
    """
    features = features if features is not None else analyze_svg_features(svg_path)
    use_compat = should_use_compat_backend(features, config)

    if use_compat:
        return normalize_with_compat_backend(svg_path, config)

    svg = SVG.parse(str(svg_path))
    pico = svg.topicosvg()
    return pico.tostring()


def extract_paths(normalized_svg: str) -> tuple[list[str], tuple[float, float, float, float]]:
    """
    从规范化 SVG 中提取所有 path 的 d 属性和 viewBox。

    输入要求：
    - 传入的 normalized_svg 必须已经由主路径或兼容后备路径收敛为普通 path 轮廓
    - 若兼容后端无法完全保留原始语义，应在上游抛出异常或显式告警

    返回：(["M10 10 L90 ..."], (x, y, width, height))
    """
    ...
```

### 5.2.1 `svg_compat.py` — 兼容后备后端

当 SVG 含有 evenodd、clipPath、mask、filter、复杂 `<use>` 引用或其他主路径无法可靠展开的内容时，
由兼容后备后端先将其预处理为“plain SVG / path-only SVG”，再交回主流程。

```python
from dataclasses import dataclass
from pathlib import Path


class CompatBackendError(RuntimeError):
    pass


class CompatBackendUnavailableError(CompatBackendError):
    pass


class CompatBackendTimeoutError(CompatBackendError):
    pass


class CompatBackendOutputError(CompatBackendError):
    pass


@dataclass(frozen=True)
class CompatResult:
    normalized_svg: str
    backend_name: str
    intermediate_path: Path | None
    warnings: list[str]


def normalize_with_compat_backend(svg_path: Path, config: FontConfig) -> str:
    """
    统一兼容入口。

    步骤：
    1. 根据 config.compat_backend 解析后端实现
    2. 生成临时输出路径
    3. 调用后端，将原始 SVG 导出为 plain SVG
    4. 读取导出结果并做最小校验（文件存在、非空、仍为合法 SVG）
    5. 返回标准化 SVG 字符串
    """
    ...
```

#### Inkscape CLI 默认契约

第一版建议直接以命令行方式接入 Inkscape，而不是做通用图形抽象层。

```python
def run_inkscape_backend(svg_path: Path, output_path: Path, config: FontConfig) -> CompatResult:
    """
    推荐命令形式：
        inkscape input.svg --export-type=svg --export-plain-svg --export-filename=output.svg

    关键约束：
    - 使用绝对路径，避免工作目录导致输出位置错误
    - 通过 subprocess.run(..., timeout=config.compat_timeout_sec, check=False) 调用
    - 同时捕获 stdout/stderr，异常时写入日志
    - 仅接受 exit code = 0 且 output.svg 存在且非空
    """
    ...
```

命令构造要求：

```text
inkscape <input.svg>
  --export-type=svg
  --export-plain-svg
  --export-filename=<output.svg>
```

实现注意事项：
- 不依赖当前工作目录，所有输入输出路径都转为绝对路径
- Windows 上优先用 `shutil.which("inkscape")` 查找；找不到时抛出 `CompatBackendUnavailableError`
- 超时后终止进程并抛出 `CompatBackendTimeoutError`
- 若输出文件为空、不是合法 SVG、或缺少 `viewBox` 且无法从宽高恢复，抛出 `CompatBackendOutputError`

#### 临时文件策略

- 默认使用 `tempfile.TemporaryDirectory()` 为每个批次创建独立临时目录
- 单文件输出建议命名为 `<stem>.plain.svg`
- 若 `config.temp_dir` 非空，则在该目录下创建 `iconfonter-compat/<run-id>/`
- 若 `keep_intermediate=False`，批次结束后删除中间文件
- 若 `keep_intermediate=True`，在日志中输出中间文件路径，便于排查兼容问题

#### 异常模型

兼容后端相关异常建议分层：

| 异常 | 触发条件 | pipeline 行为 |
|------|----------|---------------|
| `CompatBackendUnavailableError` | 后端不存在、不可执行 | `auto` 模式下告警并跳过；`compat` 模式下直接失败 |
| `CompatBackendTimeoutError` | 单文件处理超时 | 记录警告并跳过该文件 |
| `CompatBackendOutputError` | 后端成功退出但输出不合法 | 记录警告并跳过该文件 |
| `CompatBackendError` | 其他兼容层异常 | 附带上下文后继续向上抛或转警告 |

### 5.3 `ufo_builder.py` — UFO 构建

这是核心模块，负责将 SVG 路径数据转换为 UFO 字体中的 glyph。

```python
import ufoLib2
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path

def build_ufo(icons: list[IconData], config: FontConfig) -> ufoLib2.Font:
    """构建 UFO 字体对象"""
    font = ufoLib2.Font()

    # 设置字体元数据
    font.info.familyName = config.family_name
    font.info.unitsPerEm = config.upm
    font.info.ascender = config.ascender
    font.info.descender = config.descender

    # 必须有 .notdef glyph
    notdef = font.newGlyph(".notdef")
    notdef.width = config.upm

    # 为每个图标创建 glyph
    for icon in icons:
        glyph = font.newGlyph(icon.glyph_name)
        glyph.unicodes = [icon.codepoint]
        glyph.width = config.upm

        # 获取目标 pen，包裹 TransformPen 做坐标变换
        pen = glyph.getPen()
        transform_pen = TransformPen(pen, _compute_transform(
            svg_viewbox=icon.viewbox,
            upm=config.upm,
            ascender=config.ascender,
            descender=config.descender,
        ))

        # 将 SVG path 绘制到 glyph
        for path_d in icon.paths:
            parse_path(path_d, transform_pen)

    return font


def _compute_transform(svg_viewbox, upm, ascender, descender):
    """
    计算 SVG → 字体坐标系的仿射变换矩阵。

    SVG 坐标系：原点左上角，Y 轴向下
    字体坐标系：原点基线左侧，Y 轴向上

    变换步骤：
    1. 平移：将 viewBox 原点移到 (0, 0)
    2. 缩放：将 viewBox 尺寸缩放到 UPM
    3. Y 轴翻转：y' = ascender - y * scale

    返回：(sx, 0, 0, -sy, tx, ty) 仿射变换 6 元组
    """
    vb_x, vb_y, vb_w, vb_h = svg_viewbox
    available_height = ascender - descender
    scale = min(upm / vb_w, available_height / vb_h)

    # 在等宽字面框中水平、垂直居中
    offset_x = (upm - vb_w * scale) / 2 - vb_x * scale
    offset_y = ascender - (available_height - vb_h * scale) / 2 + vb_y * scale

    return (scale, 0, 0, -scale, offset_x, offset_y)
```

#### 坐标变换详解

```
SVG 坐标系                    字体坐标系
(0,0)─────→ x               (0, ascender)
  │                              │
  │  viewBox                     │  EM Square
  │                              │
  ↓ y                     (0,0) ─┼──────→ x （基线）
                                 │
                          (0, descender)

变换矩阵: (scale, 0, 0, -scale, offset_x, offset_y)
- scale = min(advanceWidth / viewBox.width,
              (ascender - descender) / viewBox.height)
- Y 取反实现翻转
- 再按剩余留白做水平、垂直居中
```

### 5.4 `font_compiler.py` — 字体编译

```python
from pathlib import Path

import ufoLib2
import ufo2ft
from fontTools.ttLib import TTFont

def compile_ttf(ufo_font: ufoLib2.Font) -> TTFont:
    """
    将 UFO 字体编译为 TrueType 字体。

    ufo2ft 内部自动处理：
    - 三次贝塞尔曲线 → 二次贝塞尔曲线（TrueType 要求）
    - 生成 cmap、glyf、hmtx、head、hhea、maxp、name、OS/2、post 等表
    """
    return ufo2ft.compileTTF(ufo_font)


def save_ttf(ttfont: TTFont, output_path: Path) -> None:
    """保存 TTF 到文件"""
    ttfont.save(str(output_path))
```

### 5.5 `codegen.py` — 代码生成

#### C++ 头文件

```python
def generate_cpp_header(icons: list[IconData], config: FontConfig) -> str:
    """生成 C++ 头文件，供 Qt 项目使用"""
    lines = [
        "#pragma once",
        "",
        "#include <QString>",
        "#include <QChar>",
        "",
        f"namespace {config.header_namespace} {{",
        "",
        f'    constexpr const char* FONT_FAMILY = "{config.family_name}";',
        "",
        "    enum class Icon : char32_t {",
    ]

    for i, icon in enumerate(icons):
        name = _to_pascal_case(icon.glyph_name)  # home → Home
        comma = "," if i < len(icons) - 1 else ""
        lines.append(f"        {name} = 0x{icon.codepoint:04X}{comma}")

    lines += [
        "    };",
        "",
        "    inline QString iconText(Icon icon) {",
        "        return QString(QChar(static_cast<uint>(icon)));",
        "    }",
        "",
        "}  // namespace " + config.header_namespace,
        "",
    ]
    return "\n".join(lines)
```

#### 生成的头文件示例

```cpp
#pragma once

#include <QString>
#include <QChar>

namespace IconFont {

    constexpr const char* FONT_FAMILY = "IconFont";

    enum class Icon : char32_t {
        Home = 0xE000,
        Settings = 0xE001,
        Search = 0xE002,
        User = 0xE003
    };

    inline QString iconText(Icon icon) {
        return QString(QChar(static_cast<uint>(icon)));
    }

}  // namespace IconFont
```

#### Qt 端使用方式

```cpp
#include "iconfont.h"

// 初始化（应用启动时调用一次）
int fontId = QFontDatabase::addApplicationFont(":/fonts/iconfont.ttf");
Q_ASSERT(fontId != -1);

// 使用图标
QLabel* label = new QLabel();
label->setFont(QFont(IconFont::FONT_FAMILY, 24));
label->setText(IconFont::iconText(IconFont::Icon::Home));

// 在按钮上使用
QPushButton* btn = new QPushButton();
btn->setFont(QFont(IconFont::FONT_FAMILY, 16));
btn->setText(IconFont::iconText(IconFont::Icon::Settings) + " 设置");
```

当前版本仍默认按 BMP PUA（`U+E000` - `U+F8FF`）生成 Qt 头文件接口，
这样 `QChar` 即可直接表示单个图标字符。SVG 内容兼容范围与 Unicode 范围是两个独立维度：
当前设计优先扩大 SVG 输入兼容性，码点范围仍保持 BMP PUA。

#### HTML 预览页（可选）

```python
def generate_html_preview(icons: list[IconData], config: FontConfig,
                          ttf_path: Path) -> str:
    """生成 HTML 预览页，内嵌 base64 字体，可直接在浏览器中查看所有图标"""
    ...
```

### 5.6 `pipeline.py` — 主管线

```python
from pathlib import Path

def run(config: FontConfig) -> None:
    """执行完整的转换管线"""

    # 1. 扫描 SVG 文件
    svg_files = sorted(config.svg_dir.glob("*.svg"))
    if not svg_files:
        raise FileNotFoundError(f"No SVG files found in {config.svg_dir}")

    # 2. 预分配稳定码点
    assignments = load_or_create_codepoint_map(svg_files, config)

    # 3. 规范化 + 提取路径
    icons = []
    for svg_file in svg_files:
        try:
            features = analyze_svg_features(svg_file)
            normalized = normalize_svg(svg_file, config, features=features)
            paths, viewbox = extract_paths(normalized)
        except Exception as exc:
            logger.warning("Skip %s: %s", svg_file.name, exc)
            continue

        logger.info(
            "Use %s path for %s",
            "compat" if should_use_compat_backend(features, config) else "pure",
            svg_file.name,
        )

        icons.append(IconData(
            source_name=svg_file.stem,
            glyph_name=svg_file.stem,
            codepoint=assignments[svg_file.stem],
            paths=paths,
            viewbox=viewbox,
        ))

    if not icons:
        raise RuntimeError("No valid SVG icons were produced")

    # 4. 构建 UFO
    ufo_font = build_ufo(icons, config)

    # 5. 编译 TTF
    ttfont = compile_ttf(ufo_font)

    # 6. 输出
    config.output_dir.mkdir(parents=True, exist_ok=True)

    ttf_path = config.output_dir / f"{config.family_name}.ttf"
    save_ttf(ttfont, ttf_path)

    if config.generate_header:
        header = generate_cpp_header(icons, config)
        header_path = config.output_dir / f"{config.family_name.lower()}.h"
        header_path.write_text(header, encoding="utf-8")

    if config.generate_preview:
        html = generate_html_preview(icons, config, ttf_path)
        html_path = config.output_dir / "preview.html"
        html_path.write_text(html, encoding="utf-8")
```

### 5.7 `cli.py` — 命令行接口

```python
import argparse
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(
        prog="iconfonter",
        description="将 SVG 图标转换为 TrueType 字体文件",
    )
    parser.add_argument("svg_dir", type=Path,
                        help="包含 SVG 图标的目录")
    parser.add_argument("-o", "--output", type=Path, default=Path("./output"),
                        help="输出目录（默认: ./output）")
    parser.add_argument("-n", "--name", default="IconFont",
                        help="字体族名（默认: IconFont）")
    parser.add_argument("--upm", type=int, default=1024,
                        help="Units Per Em（默认: 1024）")
    parser.add_argument("--start-codepoint", type=lambda x: int(x, 16),
                        default=0xE000,
                        help="起始 Unicode 码点，十六进制（默认: E000）")
    parser.add_argument("--mapping", type=Path,
                        help="码点映射文件（JSON），用于固定图标 Unicode")
    parser.add_argument("--config", type=Path,
                        help="图标覆盖配置（JSON/YAML），可指定 glyph_name 与 codepoint")
    parser.add_argument("--compatibility-mode", default="auto",
                        choices=["auto", "pure", "compat"],
                        help="SVG 兼容模式：auto 自动路由，pure 仅走纯 Python 主路径，compat 强制走兼容后端")
    parser.add_argument("--compat-backend", default="inkscape",
                        help="复杂 SVG 的兼容后备后端（默认: inkscape）")
    parser.add_argument("--compat-timeout", type=int, default=15,
                        help="兼容后备后端单文件超时秒数（默认: 15）")
    parser.add_argument("--temp-dir", type=Path,
                        help="兼容后备后端中间文件目录")
    parser.add_argument("--keep-intermediate", action="store_true",
                        help="保留兼容后备后端生成的中间 SVG，便于调试")
    parser.add_argument("--no-header", action="store_true",
                        help="不生成 C++ 头文件")
    parser.add_argument("--preview", action="store_true",
                        help="生成 HTML 预览页")
    parser.add_argument("--namespace", default="IconFont",
                        help="C++ 命名空间（默认: IconFont）")

    args = parser.parse_args()

    config = FontConfig(
        svg_dir=args.svg_dir,
        output_dir=args.output,
        family_name=args.name,
        upm=args.upm,
        start_codepoint=args.start_codepoint,
        mapping_file=args.mapping,
        config_file=args.config,
        compatibility_mode=args.compatibility_mode,
        compat_backend=args.compat_backend,
        compat_timeout_sec=args.compat_timeout,
        temp_dir=args.temp_dir,
        keep_intermediate=args.keep_intermediate,
        generate_header=not args.no_header,
        generate_preview=args.preview,
        header_namespace=args.namespace,
    )

    run(config)
```

---

## 6. 关键技术细节

### 6.1 SVG 路径规范化（picosvg）

主路径中，picosvg 的 `topicosvg()` 方法执行以下变换：

| 变换 | 说明 |
|------|------|
| 形状 → path | `<rect>`, `<circle>`, `<ellipse>`, `<polygon>` 等全部转为 `<path>` |
| 展平 transform | 递归解析所有 `transform` 属性，直接应用到路径坐标上 |
| 路径命令标准化 | 统一为 `M`(moveTo), `L`(lineTo), `C`(curveTo), `Z`(close) |
| 展平 `<g>` 嵌套 | 尽可能消除 group 层级 |
| 处理 `<use>` 引用 | 内联展开引用元素 |

**注意事项：**
- picosvg 会丢弃非渲染属性（id, class, 动画等），这对图标字体场景无影响
- 对 `fill-rule="evenodd"`、clipPath、mask、filter、复杂 `<use>` 等内容，不再直接拒绝；而是优先路由到兼容后备后端
- 若兼容后端能够将复杂渲染语义收敛成 path 轮廓，则继续正常进入字体构建流程
- 若兼容后端也无法可靠收敛，则该文件记录警告并跳过

### 6.1.1 输入兼容策略

按照实现复杂度和保真度，分三层处理：

| 层级 | 输入特征 | 处理方式 | 目标 |
|------|----------|----------|------|
| L1 | 普通 path、shape、transform、viewBox | picosvg 主路径 | 低依赖、快速、稳定 |
| L2 | evenodd、clipPath、mask、复杂 `<use>` | 兼容后备后端预处理后，再走主流程；必要时再做 `<use>/<symbol>` 内联展开 | 提高常见复杂 SVG 的可用率 |
| L3 | 依赖滤镜、半透明叠加、位图混合等复杂效果 | 尽力而为；无法矢量保真时告警或跳过 | 明确能力边界，避免静默错误 |

### 6.1.2 自动路由规则

`auto` 模式建议按以下规则实现：

| 检测结果 | 默认路由 |
|----------|----------|
| 仅包含 path、shape、transform、viewBox | 主路径 |
| 出现 `fill-rule="evenodd"` | 兼容后端 |
| 出现 `clipPath` / `mask` / `pattern` | 兼容后端 |
| 出现 `filter`、位图 `<image>`、半透明叠加 | 兼容后端；若输出不可矢量保真，则告警 |
| 出现深层 `<use>` / `<symbol>` 引用 | 兼容后端 |

路由实现要求：
- `analyze_svg_features()` 只做轻量 XML 扫描，不做几何计算
- 路由结论应写入日志，便于定位为什么某个文件触发兼容后端
- 主路径失败后不自动回退到兼容后端，避免隐藏纯路径 bug；只有在特性分析阶段命中复杂特性时才走兼容后端

### 6.2 坐标系变换

这是整个管线中最关键的数学部分。

```
仿射变换矩阵 (a, b, c, d, e, f):

    x' = a * x + c * y + e
    y' = b * x + d * y + f

对于 SVG → Font 的变换：
    a = scale       (X 缩放)
    b = 0
    c = 0
    d = -scale      (Y 缩放 + 翻转)
    e = offset_x    (X 平移，用于居中)
    f = offset_y    (Y 平移，翻转后再按剩余留白居中)

其中：
    scale = min(advanceWidth / viewBox.width,
                (ascender - descender) / viewBox.height)
```

### 6.3 曲线转换

- SVG 和 UFO/CFF 使用**三次贝塞尔曲线**（cubic Bézier）
- TrueType 使用**二次贝塞尔曲线**（quadratic Bézier）
- `ufo2ft.compileTTF()` 内部使用 `cu2quPen` 自动完成转换
- 转换存在微小精度损失，默认误差容限足够图标使用

### 6.4 .notdef glyph

OpenType 规范要求字体必须包含 `.notdef` glyph（索引 0）。即使是图标字体也不能省略，否则某些渲染器会拒绝加载。

### 6.5 字体 Metrics 设计

对于图标字体，推荐如下 metrics 设置：

```
UPM (unitsPerEm): 1024
Ascender:         1024    (图标占满整个上升部)
Descender:        0       (无下降部)
Line Gap:         0

所有 glyph 的 advance width = UPM (等宽设计)
```

这样图标会完全填充 em square，在 Qt 中设置字号即为图标尺寸。

### 6.6 Unicode 映射策略

使用 Private Use Area (PUA) 映射图标：

```
BMP PUA:     U+E000 — U+F8FF    (6,400 个码点)
```

当前版本仅使用 BMP PUA，以兼容 Qt 侧基于 `QChar` 的单字符接口。

码点分配规则：
- 首次构建时，按文件名排序为未映射图标分配码点
- 若 `config_file.defaults.glyph_name_prefix` 存在，则对最终 glyph 名统一追加此前缀
- 若提供 `config_file` 中的显式 `codepoint`，则先为这些图标预留码点
- 若提供 `mapping_file`，则优先复用已有稳定映射；未分配项再从剩余 BMP PUA 中顺延分配
- 构建完成后应将最终映射持久化，后续新增图标只追加新码点，不重排旧图标

这样可以同时满足：
- 相同输入的幂等输出
- 新增图标时不破坏既有 C++ 枚举值和 Unicode 映射

---

## 7. 错误处理

| 错误场景 | 处理方式 |
|----------|----------|
| SVG 目录为空 | 抛出 `FileNotFoundError`，提示无 SVG 文件 |
| SVG 解析失败 | 记录警告，跳过该文件，继续处理其余文件 |
| SVG 无有效 path | 记录警告，跳过 |
| viewBox 缺失 | 尝试从 width/height 推断；若仍无法确定则跳过 |
| 检测到复杂 SVG 特性 | 自动路由到兼容后备后端 |
| 兼容后备后端未安装或不可用 | 若模式为 `auto`，记录警告并跳过；若模式为 `compat`，直接抛出异常 |
| 兼容后备后端处理超时 | 记录警告并跳过该文件 |
| 兼容后备后端转换失败 | 记录警告并跳过该文件 |
| 兼容后端输出不是合法 plain SVG | 记录警告并跳过该文件 |
| 所有 SVG 均被跳过 | 抛出 `RuntimeError`，提示无有效图标 |
| 码点映射冲突或超出 BMP PUA | 抛出 `ValueError` |
| 图标数量超过 PUA 容量 | 抛出 `ValueError` |
| 输出目录无写入权限 | 抛出 `PermissionError` |
| 字体编译失败 | 透传 ufo2ft 异常，附加上下文信息 |

---

## 8. 测试策略

### 8.1 单元测试

```python
# test_svg_normalize.py
# - 测试基本形状（rect, circle）是否正确转为 path
# - 测试 transform 展平
# - 测试 viewBox 提取
# - 测试复杂特性检测与主路径/兼容路径路由

# test_ufo_builder.py
# - 测试坐标变换矩阵计算
# - 测试简单路径（正方形）的 glyph 生成与居中
# - 测试 .notdef glyph 存在
# - 测试 unicode 映射正确性

# test_font_compiler.py
# - 测试编译后的 TTFont 包含必要的 OpenType 表
# - 测试 cmap 表中的码点映射正确

# test_codegen.py
# - 测试生成的 C++ 头文件语法正确（可用正则验证）
# - 测试 enum 值与预期码点一致

# test_mapping.py
# - 测试首次分配码点时生成稳定映射
# - 测试新增 SVG 后旧图标码点不变
# - 测试 mapping_file 中的冲突与越界校验
# - 测试 config_file 显式码点预留不会污染自动分配顺序

# test_svg_compat.py
# - 测试 evenodd SVG 被正确路由到兼容后端
# - 测试 clipPath / mask SVG 通过兼容后端预处理后可继续构建
# - 测试 compat 后处理可以展开 nested <use> / <symbol> 输出
# - 测试 compat 模式下后端缺失时抛出明确异常
# - 测试 Inkscape 命令构造、超时和非法输出处理
```

### 8.2 集成测试

```python
# test_pipeline.py
# - 端到端：fixtures/ 目录的 SVG → .ttf + .h
# - 验证生成的 .ttf 能被 fontTools 加载
# - 验证 glyph 数量 = SVG 文件数 + 1 (.notdef)
# - 验证 cmap 映射覆盖所有图标
# - 验证单个损坏 SVG 被跳过，不影响其他图标输出
# - 验证复杂 SVG 在安装兼容后端时可成功产出 glyph
# - 验证 nested <use> 在 compat 后处理展开后可成功产出 glyph
# - 验证 config_file 可以覆盖 glyph_name / codepoint / header_namespace
# - 验证 keep_intermediate 开关对中间文件清理行为的影响
```

### 8.3 测试用例 SVG

在 `tests/fixtures/` 中准备：
- `home.svg` — 简单路径（直线 + 三角形）
- `settings.svg` — 包含 `<circle>` 和 `transform`
- `search.svg` — 包含曲线的复杂路径

---

## 9. CLI 使用示例

```bash
# 基本用法
python -m iconfonter ./icons

# 指定输出目录和字体名
python -m iconfonter ./icons -o ./dist -n MyIcons

# 指定稳定码点映射文件
python -m iconfonter ./icons --mapping ./icon-codepoints.json

# 通过 JSON/YAML 覆盖 glyph 名称、码点和头文件命名空间
python -m iconfonter ./icons --config ./icons.yaml

# 自动兼容复杂 SVG（默认）
python -m iconfonter ./icons --compatibility-mode auto

# 强制所有 SVG 都走兼容后端
python -m iconfonter ./icons --compatibility-mode compat --compat-backend inkscape

# 保留兼容后端生成的中间 SVG，便于排查问题
python -m iconfonter ./icons --keep-intermediate --temp-dir ./tmp/iconfonter

# 生成 HTML 预览，不生成头文件
python -m iconfonter ./icons --preview --no-header

# 指定 UPM 和起始码点
python -m iconfonter ./icons --upm 2048 --start-codepoint F000

# 指定 C++ 命名空间
python -m iconfonter ./icons --namespace UI::Icons
```

### 输出示例

```
output/
├── IconFont.ttf          # TrueType 字体文件
├── iconfont.h            # C++ 头文件
└── preview.html          # HTML 预览页（--preview 时生成）
```

---

## 10. 开发计划

### Phase 1：最小可用版本
1. 项目骨架搭建（pyproject.toml, 包结构）
2. `svg_normalize.py` — 特性分析 + picosvg 主路径
3. `svg_compat.py` — 兼容后备后端适配层（默认实现 Inkscape CLI）
4. 稳定码点映射（`mapping_file`）与 BMP PUA 校验
5. `ufo_builder.py` — 核心坐标变换 + glyph 构建
6. `font_compiler.py` — ufo2ft 编译
7. `pipeline.py` — 自动路由 + 单文件跳过策略
8. `cli.py` — 基本命令行
9. 端到端测试（含复杂 SVG）

### Phase 2：代码生成与完善
10. `codegen.py` — C++ 头文件生成
11. `codegen.py` — HTML 预览页生成
12. 完善错误处理与日志
13. 补充单元测试

### Phase 3：增强功能（按需）
14. 支持配置文件（YAML/JSON）自定义 glyph 名、分组与元数据
15. 支持 SVG 目录的增量更新（只重新处理变更文件）
16. 支持 OTF (CFF) 输出
17. 支持 WOFF2 输出（Web 场景）
18. 支持 BMP 之外的码点，并同步升级 Qt 侧字符串生成接口
