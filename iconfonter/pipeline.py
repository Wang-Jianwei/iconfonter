from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from iconfonter.codegen import generate_cpp_header, generate_html_preview
from iconfonter.config import FontConfig, IconData
from iconfonter.font_compiler import compile_ttf, save_ttf
from iconfonter.svg_normalize import analyze_svg_features, extract_paths, normalize_svg, should_use_compat_backend
from iconfonter.ufo_builder import build_ufo

logger = logging.getLogger(__name__)

BMP_PUA_START = 0xE000
BMP_PUA_END = 0xF8FF


def run(config: FontConfig) -> None:
    svg_files = sorted(config.svg_dir.glob("*.svg"))
    if not svg_files:
        raise FileNotFoundError(f"No SVG files found in {config.svg_dir}")

    config.output_dir.mkdir(parents=True, exist_ok=True)
    assignments = load_or_create_codepoint_map(svg_files, config)

    icons: list[IconData] = []
    used_glyph_names: set[str] = set()
    for svg_file in svg_files:
        try:
            features = analyze_svg_features(svg_file)
            normalized = normalize_svg(svg_file, config, features=features)
            paths, viewbox = extract_paths(normalized)
            glyph_name = sanitize_glyph_name(svg_file.stem)
            if glyph_name in used_glyph_names:
                raise ValueError(f"Duplicate glyph name after sanitization: {glyph_name}")
            used_glyph_names.add(glyph_name)
        except Exception as exc:
            logger.warning("Skip %s: %s", svg_file.name, exc)
            continue

        logger.info(
            "Use %s path for %s",
            "compat" if should_use_compat_backend(features, config) else "pure",
            svg_file.name,
        )
        icons.append(
            IconData(
                source_name=svg_file.stem,
                glyph_name=glyph_name,
                codepoint=assignments[svg_file.stem],
                paths=paths,
                viewbox=viewbox,
            )
        )

    if not icons:
        raise RuntimeError("No valid SVG icons were produced")

    ufo_font = build_ufo(icons, config)
    ttfont = compile_ttf(ufo_font)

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


def load_or_create_codepoint_map(svg_files: list[Path], config: FontConfig) -> dict[str, int]:
    mapping_path = config.effective_mapping_file
    mapping_path.parent.mkdir(parents=True, exist_ok=True)

    if mapping_path.exists():
        raw_mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        mapping = {name: _parse_codepoint(value) for name, value in raw_mapping.items()}
    else:
        mapping = {}

    _validate_mapping(mapping)

    next_codepoint = max([config.start_codepoint, *(mapping.values() or [config.start_codepoint])])
    if mapping:
        next_codepoint += 1

    for svg_file in svg_files:
        stem = svg_file.stem
        if stem in mapping:
            continue
        next_codepoint = max(next_codepoint, config.start_codepoint)
        if next_codepoint > BMP_PUA_END:
            raise ValueError("Icon count exceeded BMP PUA capacity")
        mapping[stem] = next_codepoint
        next_codepoint += 1

    serialized = {name: f"0x{codepoint:04X}" for name, codepoint in sorted(mapping.items())}
    mapping_path.write_text(json.dumps(serialized, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return mapping


def sanitize_glyph_name(name: str) -> str:
    sanitized = re.sub(r"[^0-9A-Za-z_.]+", "_", name).strip("_.")
    if not sanitized:
        sanitized = "icon"
    if sanitized[0].isdigit():
        sanitized = f"icon_{sanitized}"
    return sanitized


def _parse_codepoint(value: object) -> int:
    if isinstance(value, int):
        codepoint = value
    elif isinstance(value, str):
        codepoint = int(value, 16)
    else:
        raise ValueError(f"Unsupported codepoint mapping value: {value!r}")

    if not (BMP_PUA_START <= codepoint <= BMP_PUA_END):
        raise ValueError(f"Codepoint out of BMP PUA range: 0x{codepoint:04X}")
    return codepoint


def _validate_mapping(mapping: dict[str, int]) -> None:
    seen: dict[int, str] = {}
    for name, codepoint in mapping.items():
        if codepoint in seen:
            raise ValueError(f"Duplicate codepoint 0x{codepoint:04X} for {name} and {seen[codepoint]}")
        seen[codepoint] = name
        if not (BMP_PUA_START <= codepoint <= BMP_PUA_END):
            raise ValueError(f"Codepoint out of BMP PUA range: 0x{codepoint:04X}")
