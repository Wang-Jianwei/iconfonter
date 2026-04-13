from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
import json
import logging
import os
import re
from pathlib import Path

from iconfonter.codegen import generate_cmake_fragment, generate_cpp_header, generate_html_preview, generate_qt_resource
from iconfonter.config import FontConfig, IconData, IconOverride
from iconfonter.font_compiler import compile_ttc, compile_ttf, save_ttc, save_ttf
from iconfonter.icon_config import load_icon_config, normalize_icon_key, parse_codepoint
from iconfonter.svg_normalize import analyze_svg_features, extract_paths, normalize_svg, should_use_compat_backend
from iconfonter.ufo_builder import build_ufo

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProcessedIconResult:
    source_name: str
    glyph_name: str
    codepoint: int
    paths: list[str]
    viewbox: tuple[float, float, float, float]
    used_compat: bool

BMP_PUA_START = 0xE000
BMP_PUA_END = 0xF8FF


def run(config: FontConfig) -> None:
    svg_files = _collect_svg_files(config.svg_dir)
    if not svg_files:
        raise FileNotFoundError(f"No SVG files found in {config.svg_dir}")
    source_names = {svg_file: _svg_source_name(config.svg_dir, svg_file) for svg_file in svg_files}

    icon_config = load_icon_config(config.config_file)
    resolved_config = _apply_icon_config_defaults(config, icon_config)

    resolved_config.output_dir.mkdir(parents=True, exist_ok=True)
    validate_icon_overrides(source_names.values(), icon_config.icons)
    assignments = load_or_create_codepoint_map(list(source_names.values()), resolved_config, icon_config.icons)

    processed_icons = process_svg_icons(svg_files, source_names, resolved_config, icon_config.icons, assignments, icon_config)
    icons = [
        IconData(
            source_name=processed.source_name,
            glyph_name=processed.glyph_name,
            codepoint=processed.codepoint,
            paths=processed.paths,
            viewbox=processed.viewbox,
        )
        for processed in processed_icons
    ]

    if not icons:
        raise RuntimeError("No valid SVG icons were produced")

    font_path = build_font_file(icons, resolved_config)

    header_path = resolved_config.output_dir / f"{resolved_config.family_name.lower()}.h"
    cmake_path = resolved_config.output_dir / f"{resolved_config.family_name.lower()}.cmake"
    qrc_path = resolved_config.output_dir / f"{resolved_config.family_name.lower()}.qrc"
    mapping_path = resolved_config.effective_mapping_file

    if resolved_config.generate_header:
        header = generate_cpp_header(icons, resolved_config)
        header_path.write_text(header, encoding="utf-8")

    if resolved_config.generate_qrc:
        qrc = generate_qt_resource(resolved_config, font_path)
        qrc_path.write_text(qrc, encoding="utf-8")

    if resolved_config.generate_cmake:
        cmake_fragment = generate_cmake_fragment(icons, resolved_config, font_path, header_path, mapping_path, qrc_path)
        cmake_path.write_text(cmake_fragment, encoding="utf-8")

    if resolved_config.generate_preview:
        html = generate_html_preview(icons, resolved_config, font_path)
        html_path = resolved_config.output_dir / "preview.html"
        html_path.write_text(html, encoding="utf-8")


def build_font_file(icons: list[IconData], config: FontConfig) -> Path:
    font_path = config.output_dir / config.effective_font_file_name
    _remove_stale_font_outputs(config, font_path)
    container = config.font_container.lower()
    if container == "ttf":
        ttfont = compile_ttf(build_ufo(icons, config))
        save_ttf(ttfont, font_path)
        return font_path
    if container == "ttc":
        ttfonts = [compile_ttf(build_ufo(icons, face_config)) for face_config in _collection_face_configs(config)]
        collection = compile_ttc(ttfonts)
        save_ttc(collection, font_path)
        return font_path
    raise ValueError(f"Unsupported font container: {config.font_container}")


def process_svg_icons(
    svg_files: list[Path],
    source_names: dict[Path, str],
    config: FontConfig,
    overrides: dict[str, IconOverride],
    assignments: dict[str, int],
    icon_config,
) -> list[ProcessedIconResult]:
    worker_count = resolve_parallel_workers(config.parallel_workers, len(svg_files))
    results: dict[str, ProcessedIconResult | Exception] = {}

    if worker_count <= 1:
        for svg_file in svg_files:
            source_name = source_names[svg_file]
            try:
                results[source_name] = process_svg_file(svg_file, source_name, config, overrides, assignments, icon_config)
            except Exception as exc:
                results[source_name] = exc
    else:
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="iconfonter-pipeline") as executor:
            futures = {
                executor.submit(process_svg_file, svg_file, source_names[svg_file], config, overrides, assignments, icon_config): source_names[svg_file]
                for svg_file in svg_files
            }
            for future in as_completed(futures):
                source_name = futures[future]
                try:
                    results[source_name] = future.result()
                except Exception as exc:
                    results[source_name] = exc

    icons: list[ProcessedIconResult] = []
    used_glyph_names: set[str] = set()
    for svg_file in svg_files:
        source_name = source_names[svg_file]
        result = results[source_name]
        if isinstance(result, Exception):
            logger.warning("Skip %s: %s", source_name, result)
            continue
        if result.glyph_name in used_glyph_names:
            logger.warning("Skip %s: Duplicate glyph name after sanitization: %s", source_name, result.glyph_name)
            continue

        used_glyph_names.add(result.glyph_name)
        logger.info(
            "Use %s path for %s",
            "compat" if result.used_compat else "pure",
            source_name,
        )
        icons.append(result)

    return icons


def _collection_face_configs(config: FontConfig) -> list[FontConfig]:
    return [
        replace(config, style_name="Regular", font_weight=400),
        replace(config, style_name="Bold", font_weight=700),
    ]


def _remove_stale_font_outputs(config: FontConfig, font_path: Path) -> None:
    for suffix in (".ttf", ".ttc"):
        candidate = config.output_dir / f"{config.family_name}{suffix}"
        if candidate != font_path and candidate.exists():
            candidate.unlink()


def resolve_parallel_workers(configured_workers: int, pending_count: int) -> int:
    if configured_workers < 0:
        raise ValueError("parallel_workers must be greater than or equal to 0")
    if pending_count <= 1:
        return pending_count
    if configured_workers == 0:
        return max(1, min(4, pending_count, os.cpu_count() or 1))
    return min(configured_workers, pending_count)


def process_svg_file(
    svg_file: Path,
    source_name: str,
    config: FontConfig,
    overrides: dict[str, IconOverride],
    assignments: dict[str, int],
    icon_config,
) -> ProcessedIconResult:
    override = overrides.get(source_name, IconOverride())
    features = analyze_svg_features(svg_file)
    normalized = normalize_svg(svg_file, config, features=features)
    paths, viewbox = extract_paths(normalized)
    glyph_name = sanitize_glyph_name(_resolve_glyph_name(source_name, override, icon_config))
    return ProcessedIconResult(
        source_name=source_name,
        glyph_name=glyph_name,
        codepoint=assignments[source_name],
        paths=paths,
        viewbox=viewbox,
        used_compat=should_use_compat_backend(features, config),
    )


def load_or_create_codepoint_map(
    svg_source_names: list[str] | set[str] | tuple[str, ...],
    config: FontConfig,
    overrides: dict[str, IconOverride] | None = None,
) -> dict[str, int]:
    mapping_path = config.effective_mapping_file
    mapping_path.parent.mkdir(parents=True, exist_ok=True)
    overrides = overrides or {}

    if mapping_path.exists():
        raw_mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        mapping: dict[str, int] = {}
        for name, value in raw_mapping.items():
            normalized_name = normalize_icon_key(name)
            if normalized_name in mapping:
                raise ValueError(f"Duplicate mapping entry after normalization: {normalized_name}")
            mapping[normalized_name] = _parse_codepoint(value)
    else:
        mapping = {}

    for source_name, override in overrides.items():
        if override.codepoint is not None:
            mapping[source_name] = override.codepoint

    _validate_mapping(mapping)

    used_codepoints = set(mapping.values())
    next_codepoint = config.start_codepoint

    for source_name in svg_source_names:
        if source_name in mapping:
            continue
        while next_codepoint in used_codepoints:
            next_codepoint += 1
        if next_codepoint > BMP_PUA_END:
            raise ValueError("Icon count exceeded BMP PUA capacity")
        mapping[source_name] = next_codepoint
        used_codepoints.add(next_codepoint)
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
    codepoint = parse_codepoint(value)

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


def validate_icon_overrides(svg_source_names, overrides: dict[str, IconOverride]) -> None:
    svg_names = set(svg_source_names)
    unknown = sorted(set(overrides) - svg_names)
    if unknown:
        raise ValueError(f"Config file contains unknown icons: {', '.join(unknown)}")


def _apply_icon_config_defaults(config: FontConfig, icon_config) -> FontConfig:
    if icon_config.defaults.header_namespace is None:
        return config
    return replace(config, header_namespace=icon_config.defaults.header_namespace)


def _resolve_glyph_name(source_name: str, override: IconOverride, icon_config) -> str:
    base_name = override.glyph_name or source_name
    return f"{icon_config.defaults.glyph_name_prefix}{base_name}"


def _collect_svg_files(svg_dir: Path) -> list[Path]:
    return sorted((path for path in svg_dir.rglob("*.svg") if path.is_file()), key=lambda path: _svg_source_name(svg_dir, path))


def _svg_source_name(svg_dir: Path, svg_file: Path) -> str:
    relative = svg_file.relative_to(svg_dir).with_suffix("")
    return normalize_icon_key(relative.as_posix())
