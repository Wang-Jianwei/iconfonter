from __future__ import annotations

import argparse
import logging
from pathlib import Path

from iconfonter.config import FontConfig
from iconfonter.pipeline import run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="iconfonter",
        description="将 SVG 图标转换为 TrueType 字体文件",
    )
    parser.add_argument("svg_dir", type=Path, help="包含 SVG 图标的目录")
    parser.add_argument("-o", "--output", type=Path, default=Path("./output"), help="输出目录（默认: ./output）")
    parser.add_argument("--config", type=Path, help="图标配置文件（JSON/YAML），用于自定义 glyph 名和码点")
    parser.add_argument("-n", "--name", default="IconFont", help="字体族名（默认: IconFont）")
    parser.add_argument("--upm", type=int, default=1024, help="Units Per Em（默认: 1024）")
    parser.add_argument("--start-codepoint", type=lambda value: int(value, 16), default=0xE000, help="起始 Unicode 码点，十六进制（默认: E000）")
    parser.add_argument("--mapping", type=Path, help="码点映射文件（JSON），用于固定图标 Unicode")
    parser.add_argument("--compatibility-mode", default="auto", choices=["auto", "pure", "compat"], help="SVG 兼容模式")
    parser.add_argument("--compat-backend", default="inkscape", help="复杂 SVG 的兼容后备后端（默认: inkscape）")
    parser.add_argument("--compat-timeout", type=int, default=15, help="兼容后备后端单文件超时秒数（默认: 15）")
    parser.add_argument("--font-container", default="ttf", choices=["ttf", "ttc"], help="字体输出容器（默认: ttf；ttc 会打包 Regular/Bold 两个 face）")
    parser.add_argument("--parallel-workers", type=int, default=0, help="SVG 预处理并行工作线程数（默认: 0，表示自动）")
    parser.add_argument("--temp-dir", type=Path, help="兼容后备后端中间文件目录")
    parser.add_argument("--keep-intermediate", action="store_true", help="保留兼容后备后端生成的中间 SVG")
    parser.add_argument("--no-header", action="store_true", help="不生成 C++ 头文件")
    parser.add_argument("--no-cmake", action="store_true", help="不生成 CMake 集成片段")
    parser.add_argument("--no-qrc", action="store_true", help="不生成 Qt 资源文件")
    parser.add_argument("--preview", action="store_true", help="生成 HTML 预览页")
    parser.add_argument("--namespace", default="IconFont", help="C++ 命名空间（默认: IconFont）")
    parser.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    config = FontConfig(
        svg_dir=args.svg_dir,
        output_dir=args.output,
        config_file=args.config,
        family_name=args.name,
        font_container=args.font_container,
        upm=args.upm,
        start_codepoint=args.start_codepoint,
        mapping_file=args.mapping,
        compatibility_mode=args.compatibility_mode,
        compat_backend=args.compat_backend,
        compat_timeout_sec=args.compat_timeout,
        parallel_workers=args.parallel_workers,
        temp_dir=args.temp_dir,
        keep_intermediate=args.keep_intermediate,
        generate_header=not args.no_header,
        generate_cmake=not args.no_cmake,
        generate_qrc=not args.no_qrc,
        generate_preview=args.preview,
        header_namespace=args.namespace,
    )
    run(config)
    return 0