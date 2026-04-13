from __future__ import annotations

import copy
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from picosvg.svg import SVG
import pathops

from iconfonter.config import FontConfig

logger = logging.getLogger(__name__)


class CompatBackendError(RuntimeError):
    pass


class CompatBackendUnavailableError(CompatBackendError):
    pass


class CompatBackendTimeoutError(CompatBackendError):
    pass


class CompatBackendOutputError(CompatBackendError):
    pass


@dataclass(frozen=True, slots=True)
class CompatResult:
    normalized_svg: str
    backend_name: str
    intermediate_path: Path | None
    warnings: list[str]


@dataclass(frozen=True, slots=True)
class _GradientStop:
    offset: float
    darkness: float


@dataclass(frozen=True, slots=True)
class _ResolvedGradient:
    kind: str
    units: str
    spread_method: str
    attrs: dict[str, str]
    transform: tuple[float, float, float, float, float, float]
    stops: list[_GradientStop]


def normalize_with_compat_backend(svg_path: Path, config: FontConfig) -> str:
    backend_name = (config.compat_backend or "").strip().lower()
    if backend_name != "inkscape":
        raise CompatBackendUnavailableError(f"Unsupported compat backend: {config.compat_backend}")

    work_dir = _prepare_work_dir(config)
    output_path = work_dir / f"{svg_path.stem}.plain.svg"
    cleanup_dir = not config.keep_intermediate

    try:
        result = run_inkscape_backend(svg_path, output_path, config)
        if result.intermediate_path is not None:
            logger.info("Compat backend produced %s", result.intermediate_path)
        return _convert_compat_output_to_picosvg(output_path, svg_path, config)
    finally:
        if cleanup_dir:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            logger.info("Preserved compat intermediate files in %s", work_dir)


def run_inkscape_backend(svg_path: Path, output_path: Path, config: FontConfig) -> CompatResult:
    command = _resolve_inkscape_command()
    if command is None:
        raise CompatBackendUnavailableError("Inkscape executable was not found in PATH")

    argv = [
        command,
        str(svg_path.resolve()),
        "--export-type=svg",
        "--export-plain-svg",
        f"--export-filename={output_path.resolve()}",
    ]

    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=config.compat_timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CompatBackendTimeoutError(
            f"Compat backend timed out after {config.compat_timeout_sec}s for {svg_path.name}"
        ) from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or completed.stdout or "").strip()
        raise CompatBackendError(
            f"Compat backend failed for {svg_path.name}: {stderr or f'exit code {completed.returncode}'}"
        )

    svg_text = _read_svg_text(output_path)
    _validate_svg_text(svg_text, output_path)

    return CompatResult(
        normalized_svg=svg_text,
        backend_name="inkscape",
        intermediate_path=output_path,
        warnings=[],
    )


def _prepare_work_dir(config: FontConfig) -> Path:
    if config.temp_dir is not None:
        run_id = uuid.uuid4().hex
        work_dir = config.temp_dir / "iconfonter-compat" / run_id
        work_dir.mkdir(parents=True, exist_ok=True)
        return work_dir

    temp_root = tempfile.mkdtemp(prefix="iconfonter-compat-")
    return Path(temp_root)


def _read_svg_text(path: Path) -> str:
    if not path.exists() or path.stat().st_size == 0:
        raise CompatBackendOutputError(f"Compat backend did not produce a valid SVG file: {path}")
    return path.read_text(encoding="utf-8")


def _validate_svg_text(svg_text: str, output_path: Path) -> None:
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise CompatBackendOutputError(f"Compat backend produced malformed SVG: {output_path}") from exc

    if _local_name(root.tag) != "svg":
        raise CompatBackendOutputError(f"Compat backend output is not an SVG root: {output_path}")


def _convert_compat_output_to_picosvg(output_path: Path, svg_path: Path, config: FontConfig) -> str:
    candidate_path = output_path
    svg_text = _read_svg_text(output_path)
    if _contains_clip_or_mask_reference(svg_text):
        expanded_mask_input = output_path.with_name(f"{output_path.stem}.mask-expanded.svg")
        expanded_mask_input.write_text(_expand_clip_and_mask_fills(svg_text), encoding="utf-8")
        candidate_path = expanded_mask_input
        svg_text = _read_svg_text(candidate_path)

    if _contains_pattern_fill(svg_text):
        expanded_pattern_input = output_path.with_name(f"{output_path.stem}.pattern-expanded.svg")
        expanded_pattern_input.write_text(_expand_pattern_fills(svg_text), encoding="utf-8")
        rerendered_output = output_path.with_name(f"{output_path.stem}.pattern-flattened.svg")
        run_inkscape_backend(expanded_pattern_input, rerendered_output, config)
        candidate_path = rerendered_output
        svg_text = _read_svg_text(candidate_path)

    if _contains_gradient_fill(svg_text):
        expanded_gradient_input = candidate_path.with_name(f"{candidate_path.stem}.gradient-expanded.svg")
        expanded_gradient_input.write_text(_expand_gradient_fills(svg_text), encoding="utf-8")
        rerendered_output = candidate_path.with_name(f"{candidate_path.stem}.gradient-flattened.svg")
        run_inkscape_backend(expanded_gradient_input, rerendered_output, config)
        candidate_path = rerendered_output

    try:
        return SVG.parse(str(candidate_path)).topicosvg().tostring()
    except Exception as exc:
        original_error = exc

    svg_text = _read_svg_text(candidate_path)
    try:
        expanded_svg = _expand_use_references(svg_text)
        expanded_path = candidate_path.with_name(f"{candidate_path.stem}.expanded.svg")
        expanded_path.write_text(expanded_svg, encoding="utf-8")
        return SVG.parse(str(expanded_path)).topicosvg().tostring()
    except Exception as exc:
        raise CompatBackendOutputError(
            f"Compat backend output could not be converted to picosvg for {svg_path.name}: {original_error}; "
            f"fallback use expansion also failed: {exc}"
        ) from exc


def _expand_use_references(svg_text: str) -> str:
    root = ET.fromstring(svg_text)
    namespace = _namespace_uri(root.tag)
    if namespace is not None:
        ET.register_namespace("", namespace)
    for _ in range(20):
        id_map = _build_id_map(root)
        if not _inline_use_elements(root, id_map):
            _prune_symbol_defs(root)
            return ET.tostring(root, encoding="unicode")
    raise CompatBackendOutputError("Compat backend output contains recursive <use> references")


def _contains_pattern_fill(svg_text: str) -> bool:
    root = ET.fromstring(svg_text)
    return any(_extract_fill_reference(element) is not None for element in root.iter())


def _contains_clip_or_mask_reference(svg_text: str) -> bool:
    root = ET.fromstring(svg_text)
    return any(_extract_clip_reference(element) is not None or _extract_mask_reference(element) is not None for element in root.iter())


def _expand_clip_and_mask_fills(svg_text: str) -> str:
    root = ET.fromstring(svg_text)
    namespace = _namespace_uri(root.tag)
    if namespace is not None:
        ET.register_namespace("", namespace)

    clip_paths = {
        element.attrib["id"]: element
        for element in root.iter()
        if _local_name(element.tag) == "clipPath" and element.attrib.get("id")
    }
    masks = {
        element.attrib["id"]: element
        for element in root.iter()
        if _local_name(element.tag) == "mask" and element.attrib.get("id")
    }
    if not clip_paths and not masks:
        return svg_text

    _expand_clip_and_mask_in_parent(root, clip_paths, masks, root.tag)
    _prune_clip_and_mask_defs(root)
    return ET.tostring(root, encoding="unicode")


def _expand_clip_and_mask_in_parent(
    parent: ET.Element,
    clip_paths: dict[str, ET.Element],
    masks: dict[str, ET.Element],
    sample_tag: str,
) -> bool:
    changed = False
    index = 0
    while index < len(parent):
        child = parent[index]
        replacements = _materialize_clip_or_mask(child, clip_paths, masks, sample_tag)
        if replacements is not None:
            tail = child.tail
            parent.remove(child)
            for offset, replacement in enumerate(replacements):
                if offset == len(replacements) - 1:
                    replacement.tail = tail
                parent.insert(index + offset, replacement)
            changed = True
            index += len(replacements)
            continue
        if _expand_clip_and_mask_in_parent(child, clip_paths, masks, sample_tag):
            changed = True
        index += 1
    return changed


def _materialize_clip_or_mask(
    element: ET.Element,
    clip_paths: dict[str, ET.Element],
    masks: dict[str, ET.Element],
    sample_tag: str,
) -> list[ET.Element] | None:
    path = _element_to_pathops_path(element)
    if path is None:
        return None

    clip_id = _extract_clip_reference(element)
    if clip_id is not None and clip_id in clip_paths:
        clip_path = _collect_geometry_path(clip_paths[clip_id])
        if clip_path is not None:
            clipped_path = _pathops_op(path, clip_path, pathops.PathOp.INTERSECTION)
            if clipped_path is not None:
                path = clipped_path

    mask_id = _extract_mask_reference(element)
    if mask_id is not None and mask_id in masks:
        masked_path = _materialize_mask_path(path, masks[mask_id])
        if masked_path is None:
            return None
        path = masked_path

    if clip_id is None and mask_id is None:
        return None

    path_data = _pathops_path_to_svg(path)
    if not path_data:
        return None

    replacement = ET.Element(_qualified_tag(sample_tag, "path"), {"d": path_data})
    _copy_supported_group_attrs(element, replacement)
    return [replacement]


def _materialize_mask_path(subject_path: pathops.Path, mask: ET.Element) -> pathops.Path | None:
    white_shapes: list[pathops.Path] = []
    black_shapes: list[pathops.Path] = []
    for child in mask:
        child_path = _element_to_pathops_path(child)
        if child_path is None:
            continue
        luminance = _mask_luminance(child)
        if luminance is None:
            return None
        if luminance >= 0.5:
            white_shapes.append(child_path)
        else:
            black_shapes.append(child_path)

    if not white_shapes:
        return None

    white_union = _union_paths(white_shapes)
    if white_union is None:
        return None
    result = _pathops_op(subject_path, white_union, pathops.PathOp.INTERSECTION)
    if result is None:
        return None

    if black_shapes:
        black_union = _union_paths(black_shapes)
        if black_union is not None:
            result = _pathops_op(result, black_union, pathops.PathOp.DIFFERENCE)
            if result is None:
                return None
    return result


def _mask_luminance(element: ET.Element) -> float | None:
    style_map = _parse_style_map(element.attrib.get("style"))
    fill_value = element.attrib.get("fill") or style_map.get("fill") or "#000000"
    fill_opacity = element.attrib.get("fill-opacity") or style_map.get("fill-opacity") or "1"
    opacity = element.attrib.get("opacity") or style_map.get("opacity") or "1"
    rgb = _parse_color(fill_value)
    fill_alpha = _parse_number(fill_opacity, 1.0)
    overall_alpha = _parse_number(opacity, 1.0)
    if rgb is None or fill_alpha is None or overall_alpha is None:
        return None
    red, green, blue = rgb
    luminance = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255.0
    return luminance * max(0.0, min(1.0, fill_alpha)) * max(0.0, min(1.0, overall_alpha))


def _union_paths(paths: list[pathops.Path]) -> pathops.Path | None:
    if not paths:
        return None
    union_path = paths[0]
    for current in paths[1:]:
        merged = _pathops_op(union_path, current, pathops.PathOp.UNION)
        if merged is None:
            return None
        union_path = merged
    return union_path


def _collect_geometry_path(container: ET.Element) -> pathops.Path | None:
    collected: list[pathops.Path] = []
    for child in container.iter():
        if child is container:
            continue
        child_path = _element_to_pathops_path(child)
        if child_path is not None:
            collected.append(child_path)
    return _union_paths(collected)


def _expand_pattern_fills(svg_text: str) -> str:
    root = ET.fromstring(svg_text)
    namespace = _namespace_uri(root.tag)
    if namespace is not None:
        ET.register_namespace("", namespace)

    patterns = {
        element.attrib["id"]: element
        for element in root.iter()
        if _local_name(element.tag) == "pattern" and element.attrib.get("id")
    }
    if not patterns:
        return svg_text

    viewbox = _extract_viewbox(root)
    defs = _find_or_create_defs(root)
    _expand_pattern_fills_in_parent(root, patterns, viewbox, defs)
    _prune_pattern_defs(root)
    return ET.tostring(root, encoding="unicode")


def _contains_gradient_fill(svg_text: str) -> bool:
    root = ET.fromstring(svg_text)
    gradient_ids = {
        element.attrib["id"]
        for element in root.iter()
        if _local_name(element.tag) in {"linearGradient", "radialGradient"} and element.attrib.get("id")
    }
    return any(
        (fill_id := _extract_fill_reference(element)) is not None and fill_id in gradient_ids
        for element in root.iter()
    )


def _expand_gradient_fills(svg_text: str) -> str:
    root = ET.fromstring(svg_text)
    namespace = _namespace_uri(root.tag)
    if namespace is not None:
        ET.register_namespace("", namespace)

    gradients = {
        element.attrib["id"]: element
        for element in root.iter()
        if _local_name(element.tag) in {"linearGradient", "radialGradient"} and element.attrib.get("id")
    }
    if not gradients:
        return svg_text

    defs = _find_or_create_defs(root)
    cache: dict[str, _ResolvedGradient | None] = {}
    _expand_gradients_in_parent(root, gradients, cache, defs, root.tag)
    _prune_gradient_defs(root)
    return ET.tostring(root, encoding="unicode")


def _expand_gradients_in_parent(
    parent: ET.Element,
    gradients: dict[str, ET.Element],
    cache: dict[str, _ResolvedGradient | None],
    defs: ET.Element,
    sample_tag: str,
) -> bool:
    changed = False
    index = 0
    while index < len(parent):
        child = parent[index]
        gradient_id = _extract_fill_reference(child)
        if gradient_id is not None and gradient_id in gradients:
            resolved = _resolve_gradient_definition(gradient_id, gradients, cache)
            replacements = _materialize_gradient_fill(child, resolved, defs, sample_tag)
            if replacements is not None:
                tail = child.tail
                parent.remove(child)
                for offset, replacement in enumerate(replacements):
                    if offset == len(replacements) - 1:
                        replacement.tail = tail
                    parent.insert(index + offset, replacement)
                changed = True
                index += len(replacements)
                continue
        if _expand_gradients_in_parent(child, gradients, cache, defs, sample_tag):
            changed = True
        index += 1
    return changed


def _resolve_gradient_definition(
    gradient_id: str,
    gradients: dict[str, ET.Element],
    cache: dict[str, _ResolvedGradient | None],
    stack: tuple[str, ...] = (),
) -> _ResolvedGradient | None:
    if gradient_id in cache:
        return cache[gradient_id]
    if gradient_id in stack:
        cache[gradient_id] = None
        return None

    gradient = gradients.get(gradient_id)
    if gradient is None:
        cache[gradient_id] = None
        return None

    base: _ResolvedGradient | None = None
    href_id = _extract_href_reference(gradient)
    if href_id is not None:
        base = _resolve_gradient_definition(href_id, gradients, cache, stack + (gradient_id,))

    kind = _local_name(gradient.tag)
    if base is not None and base.kind != kind:
        cache[gradient_id] = None
        return None

    attrs = dict(base.attrs) if base is not None else {}
    for attr_name, attr_value in gradient.attrib.items():
        local_name = _local_name(attr_name)
        if local_name not in {"id", "href"}:
            attrs[local_name] = attr_value

    transform = base.transform if base is not None else _identity_matrix()
    local_transform = _parse_transform_matrix(gradient.attrib.get("gradientTransform"))
    if local_transform is not None:
        transform = _compose_matrices(transform, local_transform)

    stops = list(base.stops) if base is not None else []
    current_stops = _parse_gradient_stops(gradient)
    if current_stops:
        stops = current_stops

    resolved = _ResolvedGradient(
        kind=kind,
        units=attrs.get("gradientUnits", "objectBoundingBox"),
        spread_method=_normalize_spread_method(attrs.get("spreadMethod")),
        attrs=attrs,
        transform=transform,
        stops=stops,
    )
    cache[gradient_id] = resolved
    return resolved


def _materialize_gradient_fill(
    element: ET.Element,
    gradient: _ResolvedGradient | None,
    defs: ET.Element,
    sample_tag: str,
) -> list[ET.Element] | None:
    if gradient is None:
        return None
    if gradient.kind == "linearGradient":
        return _materialize_linear_gradient_fill(element, gradient, defs, sample_tag)
    if gradient.kind == "radialGradient":
        return _materialize_radial_gradient_fill(element, gradient, defs, sample_tag)
    return None


def _materialize_linear_gradient_fill(
    element: ET.Element,
    gradient: _ResolvedGradient,
    defs: ET.Element,
    sample_tag: str,
) -> list[ET.Element] | None:
    bbox = _compute_element_bbox(element)
    if bbox is None:
        return None

    x, y, width, height = bbox
    if width <= 0 or height <= 0:
        return None

    gradient_vector = _resolve_linear_gradient_vector(gradient, bbox)
    if gradient_vector is None:
        return None
    x1, y1, x2, y2 = gradient_vector

    stops = gradient.stops
    if len(stops) < 2:
        return None

    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return None

    angle_deg = math.degrees(math.atan2(dy, dx))
    span = math.hypot(width, height) + max(width, height)
    coverage_start = -span
    coverage_end = length + span
    coverage_length = coverage_end - coverage_start
    visible_length = _transformed_segment_length((coverage_start, 0.0), (coverage_end, 0.0), gradient.transform)
    steps = max(24, min(128, int(max(coverage_length, visible_length) / 2)))
    band_width = coverage_length / steps

    clip_id = f"iconfonter-linear-gradient-clip-{uuid.uuid4().hex}"
    clip_path = ET.Element(_qualified_tag(sample_tag, "clipPath"), {"id": clip_id})
    clip_path.append(_clip_shape_clone(element))
    defs.append(clip_path)

    gradient_group = ET.Element(
        _qualified_tag(sample_tag, "g"),
        {
            "clip-path": f"url(#{clip_id})",
        },
    )
    _copy_supported_group_attrs(element, gradient_group)
    group_matrix = _compose_matrices(
        _matrix_translate(x1, y1),
        _matrix_rotate(angle_deg),
        gradient.transform,
    )
    group_transform = _matrix_to_svg_transform(group_matrix)
    if group_transform is not None:
        gradient_group.attrib["transform"] = group_transform

    for step_index in range(steps):
        band_start = coverage_start + step_index * band_width
        band_center = band_start + band_width / 2
        darkness = _sample_gradient_darkness(stops, band_center / length, gradient.spread_method)
        if darkness <= 0.02:
            continue

        stripe_width = max(0.35, band_width * darkness)
        stripe_x = band_start + (band_width - stripe_width) / 2
        stripe = ET.Element(
            _qualified_tag(sample_tag, "rect"),
            {
                "x": f"{stripe_x:g}",
                "y": f"{-span:g}",
                "width": f"{stripe_width:g}",
                "height": f"{2 * span:g}",
                "fill": "#000000",
            },
        )
        gradient_group.append(stripe)

    if len(gradient_group) == 0:
        return None

    replacements = [gradient_group]
    outline_clone = _outline_clone_without_fill(element)
    if outline_clone is not None:
        replacements.append(outline_clone)
    return replacements


def _materialize_radial_gradient_fill(
    element: ET.Element,
    gradient: _ResolvedGradient,
    defs: ET.Element,
    sample_tag: str,
) -> list[ET.Element] | None:
    bbox = _compute_element_bbox(element)
    if bbox is None:
        return None

    radial = _resolve_radial_gradient_geometry(gradient, bbox)
    if radial is None:
        return None
    cx, cy, radius, fx, fy, focal_radius = radial
    if radius <= 1e-6:
        return None

    stops = gradient.stops
    if len(stops) < 2:
        return None

    gradient_span = max(radius - focal_radius, 1e-6)
    coverage_radius = max(
        radius,
        _max_distance_to_bbox(cx, cy, bbox),
        _max_distance_to_bbox(fx, fy, bbox),
    )
    transformed_radius = _transformed_radial_extent(cx, cy, coverage_radius, gradient.transform)
    steps = max(24, min(128, int(max(coverage_radius, transformed_radius) / 2)))
    radial_step = max((coverage_radius - focal_radius) / steps, 1e-6)

    clip_id = f"iconfonter-radial-gradient-clip-{uuid.uuid4().hex}"
    clip_path = ET.Element(_qualified_tag(sample_tag, "clipPath"), {"id": clip_id})
    clip_path.append(_clip_shape_clone(element))
    defs.append(clip_path)

    gradient_group = ET.Element(
        _qualified_tag(sample_tag, "g"),
        {"clip-path": f"url(#{clip_id})"},
    )
    _copy_supported_group_attrs(element, gradient_group)
    group_transform = _matrix_to_svg_transform(gradient.transform)
    if group_transform is not None:
        gradient_group.attrib["transform"] = group_transform

    for step_index in range(steps):
        band_outer = focal_radius + (step_index + 1) * radial_step
        band_center = focal_radius + (step_index + 0.5) * radial_step
        raw_t = (band_center - focal_radius) / gradient_span
        darkness = _sample_gradient_darkness(stops, raw_t, gradient.spread_method)
        if darkness <= 0.02:
            continue

        ring_width = max(0.35, radial_step * darkness)
        band_inner = max(focal_radius, band_outer - ring_width)
        outer_center = _resolve_radial_sample_center(fx, fy, cx, cy, (band_outer - focal_radius) / gradient_span, gradient.spread_method)
        inner_center = _resolve_radial_sample_center(fx, fy, cx, cy, (band_inner - focal_radius) / gradient_span, gradient.spread_method)
        ring_path = _build_annulus_path(
            outer_center[0],
            outer_center[1],
            band_outer,
            inner_center[0],
            inner_center[1],
            band_inner,
        )
        ring = ET.Element(
            _qualified_tag(sample_tag, "path"),
            {
                "d": ring_path,
                "fill": "#000000",
                "fill-rule": "evenodd",
            },
        )
        gradient_group.append(ring)

    if len(gradient_group) == 0:
        return None

    replacements = [gradient_group]
    outline_clone = _outline_clone_without_fill(element)
    if outline_clone is not None:
        replacements.append(outline_clone)
    return replacements


def _expand_pattern_fills_in_parent(
    parent: ET.Element,
    patterns: dict[str, ET.Element],
    viewbox: tuple[float, float, float, float],
    defs: ET.Element,
) -> bool:
    changed = False
    index = 0
    while index < len(parent):
        child = parent[index]
        pattern_id = _extract_fill_reference(child)
        if pattern_id is not None and pattern_id in patterns:
            replacements = _materialize_pattern_fill(child, patterns[pattern_id], viewbox, defs, parent.tag)
            if replacements is not None:
                tail = child.tail
                parent.remove(child)
                for offset, replacement in enumerate(replacements):
                    if offset == len(replacements) - 1:
                        replacement.tail = tail
                    parent.insert(index + offset, replacement)
                changed = True
                index += len(replacements)
                continue
        if _expand_pattern_fills_in_parent(child, patterns, viewbox, defs):
            changed = True
        index += 1
    return changed


def _materialize_pattern_fill(
    element: ET.Element,
    pattern: ET.Element,
    viewbox: tuple[float, float, float, float],
    defs: ET.Element,
    sample_tag: str,
) -> list[ET.Element] | None:
    if pattern.attrib.get("patternUnits", "userSpaceOnUse") != "userSpaceOnUse":
        return None

    tile_width = _parse_number(pattern.attrib.get("width"))
    tile_height = _parse_number(pattern.attrib.get("height"))
    if tile_width is None or tile_height is None or tile_width <= 0 or tile_height <= 0:
        return None

    pattern_x = _parse_number(pattern.attrib.get("x"), 0.0)
    pattern_y = _parse_number(pattern.attrib.get("y"), 0.0)
    pattern_transform = pattern.attrib.get("patternTransform")

    clip_id = f"iconfonter-pattern-clip-{uuid.uuid4().hex}"
    clip_path = ET.Element(_qualified_tag(sample_tag, "clipPath"), {"id": clip_id})
    clip_shape = _clip_shape_clone(element)
    clip_path.append(clip_shape)
    defs.append(clip_path)

    pattern_group = ET.Element(_qualified_tag(sample_tag, "g"), {"clip-path": f"url(#{clip_id})"})
    _copy_supported_group_attrs(element, pattern_group)

    view_x, view_y, view_w, view_h = viewbox
    min_col = math.floor((view_x - pattern_x) / tile_width) - 1
    max_col = math.ceil((view_x + view_w - pattern_x) / tile_width) + 1
    min_row = math.floor((view_y - pattern_y) / tile_height) - 1
    max_row = math.ceil((view_y + view_h - pattern_y) / tile_height) + 1

    for col in range(min_col, max_col + 1):
        for row in range(min_row, max_row + 1):
            tile_origin_x = pattern_x + col * tile_width
            tile_origin_y = pattern_y + row * tile_height
            tile_group = ET.Element(_qualified_tag(sample_tag, "g"))
            transform = _combine_transforms(
                f"translate({tile_origin_x:g} {tile_origin_y:g})",
                pattern_transform,
            )
            if transform is not None:
                tile_group.attrib["transform"] = transform
            for pattern_child in pattern:
                tile_group.append(_clone_without_ids(pattern_child))
            pattern_group.append(tile_group)

    replacements = [pattern_group]
    outline_clone = _outline_clone_without_fill(element)
    if outline_clone is not None:
        replacements.append(outline_clone)
    return replacements


def _extract_fill_reference(element: ET.Element) -> str | None:
    fill = element.attrib.get("fill")
    if fill and fill.startswith("url(#") and fill.endswith(")"):
        return fill[5:-1]

    style = element.attrib.get("style")
    if style:
        for part in style.split(";"):
            key, _, value = part.partition(":")
            if key.strip() == "fill":
                value = value.strip()
                if value.startswith("url(#") and value.endswith(")"):
                    return value[5:-1]
    return None


def _extract_clip_reference(element: ET.Element) -> str | None:
    clip_path = element.attrib.get("clip-path")
    if clip_path and clip_path.startswith("url(#") and clip_path.endswith(")"):
        return clip_path[5:-1]

    style = element.attrib.get("style")
    if style:
        for part in style.split(";"):
            key, _, value = part.partition(":")
            if key.strip() == "clip-path":
                value = value.strip()
                if value.startswith("url(#") and value.endswith(")"):
                    return value[5:-1]
    return None


def _extract_mask_reference(element: ET.Element) -> str | None:
    mask = element.attrib.get("mask")
    if mask and mask.startswith("url(#") and mask.endswith(")"):
        return mask[5:-1]

    style = element.attrib.get("style")
    if style:
        for part in style.split(";"):
            key, _, value = part.partition(":")
            if key.strip() == "mask":
                value = value.strip()
                if value.startswith("url(#") and value.endswith(")"):
                    return value[5:-1]
    return None


def _outline_clone_without_fill(element: ET.Element) -> ET.Element | None:
    stroke = element.attrib.get("stroke")
    style = element.attrib.get("style", "")
    has_style_stroke = any(part.strip().startswith("stroke:") and not part.strip().endswith("none") for part in style.split(";"))
    if stroke in {None, "none"} and not has_style_stroke:
        return None

    outline = _clone_without_ids(element)
    outline.attrib["fill"] = "none"
    return outline


def _copy_supported_group_attrs(source: ET.Element, target: ET.Element) -> None:
    for attr_name in ("opacity", "fill-opacity", "stroke-opacity", "display"):
        attr_value = source.attrib.get(attr_name)
        if attr_value is not None:
            target.attrib[attr_name] = attr_value


def _prune_clip_and_mask_defs(root: ET.Element) -> None:
    for defs in list(root.iter()):
        if _local_name(defs.tag) != "defs":
            continue
        for child in list(defs):
            if _local_name(child.tag) in {"clipPath", "mask"}:
                defs.remove(child)


def _prune_gradient_defs(root: ET.Element) -> None:
    for defs in list(root.iter()):
        if _local_name(defs.tag) != "defs":
            continue
        for child in list(defs):
            if _local_name(child.tag) in {"linearGradient", "radialGradient"}:
                defs.remove(child)


def _resolve_linear_gradient_vector(
    gradient: _ResolvedGradient,
    bbox: tuple[float, float, float, float],
) -> tuple[float, float, float, float] | None:
    units = gradient.units
    x, y, width, height = bbox

    x1 = _resolve_gradient_coordinate(gradient.attrs.get("x1"), 0.0, x, width, units)
    y1 = _resolve_gradient_coordinate(gradient.attrs.get("y1"), 0.0, y, height, units)
    x2 = _resolve_gradient_coordinate(gradient.attrs.get("x2"), 1.0, x, width, units)
    y2 = _resolve_gradient_coordinate(gradient.attrs.get("y2"), 0.0, y, height, units)
    if None in {x1, y1, x2, y2}:
        return None
    return (x1, y1, x2, y2)


def _resolve_radial_gradient_geometry(
    gradient: _ResolvedGradient,
    bbox: tuple[float, float, float, float],
) -> tuple[float, float, float, float, float, float] | None:
    units = gradient.units
    x, y, width, height = bbox
    cx = _resolve_gradient_coordinate(gradient.attrs.get("cx"), 0.5, x, width, units)
    cy = _resolve_gradient_coordinate(gradient.attrs.get("cy"), 0.5, y, height, units)
    radius = _resolve_radial_length(gradient.attrs.get("r"), 0.5, width, height, units)
    fx = _resolve_gradient_coordinate(gradient.attrs.get("fx"), 0.5, x, width, units)
    fy = _resolve_gradient_coordinate(gradient.attrs.get("fy"), 0.5, y, height, units)
    focal_radius = _resolve_radial_length(gradient.attrs.get("fr"), 0.0, width, height, units)
    if None in {cx, cy, radius, focal_radius}:
        return None
    if gradient.attrs.get("fx") is None:
        fx = cx
    if gradient.attrs.get("fy") is None:
        fy = cy
    if fx is None or fy is None:
        return None
    return (cx, cy, radius, fx, fy, focal_radius)


def _resolve_gradient_coordinate(
    raw_value: str | None,
    default_value: float,
    origin: float,
    size: float,
    units: str,
) -> float | None:
    if raw_value is None:
        raw_value = str(default_value)

    text = raw_value.strip()
    if text.endswith("%"):
        ratio = float(text[:-1]) / 100.0
        return origin + ratio * size

    numeric_value = _parse_number(text)
    if numeric_value is None:
        return None

    if units == "objectBoundingBox":
        return origin + numeric_value * size
    return numeric_value


def _resolve_radial_length(
    raw_value: str | None,
    default_value: float,
    width: float,
    height: float,
    units: str,
) -> float | None:
    if raw_value is None:
        raw_value = str(default_value)

    text = raw_value.strip()
    if text.endswith("%"):
        ratio = float(text[:-1]) / 100.0
        return ratio * max(width, height)

    numeric_value = _parse_number(text)
    if numeric_value is None:
        return None

    if units == "objectBoundingBox":
        return numeric_value * max(width, height)
    return numeric_value


def _parse_gradient_stops(gradient: ET.Element) -> list[_GradientStop]:
    stops: list[_GradientStop] = []
    for child in gradient:
        if _local_name(child.tag) != "stop":
            continue
        offset = _parse_stop_offset(child.attrib.get("offset"))
        darkness = _compute_stop_darkness(child)
        if offset is not None and darkness is not None:
            stops.append(_GradientStop(offset=offset, darkness=darkness))

    stops.sort(key=lambda item: item.offset)
    return stops


def _parse_stop_offset(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip()
    if text.endswith("%"):
        return max(0.0, min(1.0, float(text[:-1]) / 100.0))
    parsed = _parse_number(text)
    if parsed is None:
        return None
    return max(0.0, min(1.0, parsed))


def _compute_stop_darkness(stop: ET.Element) -> float | None:
    style_map = _parse_style_map(stop.attrib.get("style"))
    color_value = stop.attrib.get("stop-color") or style_map.get("stop-color") or "#000000"
    opacity_value = stop.attrib.get("stop-opacity") or style_map.get("stop-opacity") or "1"
    rgb = _parse_color(color_value)
    opacity = _parse_number(opacity_value, 1.0)
    if rgb is None or opacity is None:
        return None

    red, green, blue = rgb
    luminance = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255.0
    darkness = (1.0 - luminance) * max(0.0, min(1.0, opacity))
    return max(0.0, min(1.0, darkness))


def _sample_gradient_darkness(stops: list[_GradientStop], t: float, spread_method: str = "pad") -> float:
    t = _normalize_gradient_position(t, spread_method)
    if t <= stops[0].offset:
        return stops[0].darkness
    if t >= stops[-1].offset:
        return stops[-1].darkness

    for index in range(1, len(stops)):
        left_stop = stops[index - 1]
        right_stop = stops[index]
        if t <= right_stop.offset:
            left_offset = left_stop.offset
            right_offset = right_stop.offset
            span = max(right_offset - left_offset, 1e-6)
            ratio = (t - left_offset) / span
            return left_stop.darkness + (right_stop.darkness - left_stop.darkness) * ratio

    return stops[-1].darkness


def _build_annulus_path(
    outer_cx: float,
    outer_cy: float,
    outer_radius: float,
    inner_cx: float,
    inner_cy: float,
    inner_radius: float,
) -> str:
    outer = _build_circle_path(outer_cx, outer_cy, outer_radius)
    if inner_radius <= 1e-6:
        return outer
    inner = _build_circle_path(inner_cx, inner_cy, inner_radius)
    return f"{outer} {inner}"


def _build_circle_path(cx: float, cy: float, radius: float) -> str:
    return (
        f"M {cx + radius:g} {cy:g} "
        f"A {radius:g} {radius:g} 0 1 0 {cx - radius:g} {cy:g} "
        f"A {radius:g} {radius:g} 0 1 0 {cx + radius:g} {cy:g} Z"
    )


def _normalize_spread_method(value: str | None) -> str:
    if value in {"pad", "repeat", "reflect"}:
        return value
    return "pad"


def _normalize_gradient_position(t: float, spread_method: str) -> float:
    if spread_method == "repeat":
        return t % 1.0
    if spread_method == "reflect":
        reflected = t % 2.0
        return reflected if reflected <= 1.0 else 2.0 - reflected
    return max(0.0, min(1.0, t))


def _resolve_radial_sample_center(
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    t: float,
    spread_method: str,
) -> tuple[float, float]:
    center_t = _normalize_gradient_position(t, spread_method)
    return (
        fx + (cx - fx) * center_t,
        fy + (cy - fy) * center_t,
    )


def _transformed_segment_length(
    start: tuple[float, float],
    end: tuple[float, float],
    transform: tuple[float, float, float, float, float, float],
) -> float:
    transformed_start = _apply_matrix(transform, *start)
    transformed_end = _apply_matrix(transform, *end)
    return math.hypot(transformed_end[0] - transformed_start[0], transformed_end[1] - transformed_start[1])


def _transformed_radial_extent(
    cx: float,
    cy: float,
    radius: float,
    transform: tuple[float, float, float, float, float, float],
) -> float:
    center = _apply_matrix(transform, cx, cy)
    sample_points = [
        _apply_matrix(transform, cx + radius, cy),
        _apply_matrix(transform, cx - radius, cy),
        _apply_matrix(transform, cx, cy + radius),
        _apply_matrix(transform, cx, cy - radius),
    ]
    return max(math.hypot(point[0] - center[0], point[1] - center[1]) for point in sample_points)


def _max_distance_to_bbox(
    cx: float,
    cy: float,
    bbox: tuple[float, float, float, float],
) -> float:
    x, y, width, height = bbox
    corners = [
        (x, y),
        (x + width, y),
        (x, y + height),
        (x + width, y + height),
    ]
    return max(math.hypot(px - cx, py - cy) for px, py in corners)


def _extract_href_reference(element: ET.Element) -> str | None:
    href = element.attrib.get("href") or element.attrib.get("{http://www.w3.org/1999/xlink}href")
    if href and href.startswith("#"):
        return href[1:]
    return None


def _identity_matrix() -> tuple[float, float, float, float, float, float]:
    return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _matrix_translate(tx: float, ty: float) -> tuple[float, float, float, float, float, float]:
    return (1.0, 0.0, 0.0, 1.0, tx, ty)


def _matrix_scale(sx: float, sy: float) -> tuple[float, float, float, float, float, float]:
    return (sx, 0.0, 0.0, sy, 0.0, 0.0)


def _matrix_rotate(angle_deg: float) -> tuple[float, float, float, float, float, float]:
    angle_rad = math.radians(angle_deg)
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)
    return (cos_a, sin_a, -sin_a, cos_a, 0.0, 0.0)


def _matrix_skew_x(angle_deg: float) -> tuple[float, float, float, float, float, float]:
    return (1.0, 0.0, math.tan(math.radians(angle_deg)), 1.0, 0.0, 0.0)


def _matrix_skew_y(angle_deg: float) -> tuple[float, float, float, float, float, float]:
    return (1.0, math.tan(math.radians(angle_deg)), 0.0, 1.0, 0.0, 0.0)


def _compose_matrices(
    *matrices: tuple[float, float, float, float, float, float],
) -> tuple[float, float, float, float, float, float]:
    result = _identity_matrix()
    for matrix in matrices:
        result = _multiply_matrices(result, matrix)
    return result


def _multiply_matrices(
    left: tuple[float, float, float, float, float, float],
    right: tuple[float, float, float, float, float, float],
) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return (
        a2 * a1 + c2 * b1,
        b2 * a1 + d2 * b1,
        a2 * c1 + c2 * d1,
        b2 * c1 + d2 * d1,
        a2 * e1 + c2 * f1 + e2,
        b2 * e1 + d2 * f1 + f2,
    )


def _apply_matrix(
    matrix: tuple[float, float, float, float, float, float],
    x: float,
    y: float,
) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


def _parse_transform_matrix(text: str | None) -> tuple[float, float, float, float, float, float] | None:
    if text is None or not text.strip():
        return None

    matrix = _identity_matrix()
    for match in re.finditer(r"([A-Za-z]+)\s*\(([^)]*)\)", text):
        transform_name = match.group(1)
        args = [float(part) for part in re.split(r"[\s,]+", match.group(2).strip()) if part]
        current: tuple[float, float, float, float, float, float]
        if transform_name == "matrix" and len(args) == 6:
            current = (args[0], args[1], args[2], args[3], args[4], args[5])
        elif transform_name == "translate" and args:
            current = _matrix_translate(args[0], args[1] if len(args) > 1 else 0.0)
        elif transform_name == "scale" and args:
            current = _matrix_scale(args[0], args[1] if len(args) > 1 else args[0])
        elif transform_name == "rotate" and args:
            if len(args) == 1:
                current = _matrix_rotate(args[0])
            elif len(args) == 3:
                current = _compose_matrices(
                    _matrix_translate(-args[1], -args[2]),
                    _matrix_rotate(args[0]),
                    _matrix_translate(args[1], args[2]),
                )
            else:
                continue
        elif transform_name == "skewX" and len(args) == 1:
            current = _matrix_skew_x(args[0])
        elif transform_name == "skewY" and len(args) == 1:
            current = _matrix_skew_y(args[0])
        else:
            continue
        matrix = _compose_matrices(matrix, current)
    return matrix


def _matrix_to_svg_transform(matrix: tuple[float, float, float, float, float, float]) -> str | None:
    if _is_identity_matrix(matrix):
        return None
    a, b, c, d, e, f = matrix
    return f"matrix({a:.8g} {b:.8g} {c:.8g} {d:.8g} {e:.8g} {f:.8g})"


def _is_identity_matrix(matrix: tuple[float, float, float, float, float, float]) -> bool:
    identity = _identity_matrix()
    return all(abs(current - expected) <= 1e-9 for current, expected in zip(matrix, identity))


def _compute_element_bbox(element: ET.Element) -> tuple[float, float, float, float] | None:
    tag = _local_name(element.tag)
    if tag == "rect":
        x = _parse_number(element.attrib.get("x"), 0.0)
        y = _parse_number(element.attrib.get("y"), 0.0)
        width = _parse_number(element.attrib.get("width"))
        height = _parse_number(element.attrib.get("height"))
        if None in {x, y, width, height}:
            return None
        return (x, y, width, height)

    if tag == "circle":
        cx = _parse_number(element.attrib.get("cx"), 0.0)
        cy = _parse_number(element.attrib.get("cy"), 0.0)
        radius = _parse_number(element.attrib.get("r"))
        if radius is None:
            return None
        return (cx - radius, cy - radius, radius * 2, radius * 2)

    if tag == "ellipse":
        cx = _parse_number(element.attrib.get("cx"), 0.0)
        cy = _parse_number(element.attrib.get("cy"), 0.0)
        rx = _parse_number(element.attrib.get("rx"))
        ry = _parse_number(element.attrib.get("ry"))
        if None in {rx, ry}:
            return None
        return (cx - rx, cy - ry, rx * 2, ry * 2)

    if tag == "line":
        x1 = _parse_number(element.attrib.get("x1"), 0.0)
        y1 = _parse_number(element.attrib.get("y1"), 0.0)
        x2 = _parse_number(element.attrib.get("x2"), 0.0)
        y2 = _parse_number(element.attrib.get("y2"), 0.0)
        return (min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))

    if tag in {"polygon", "polyline"}:
        points = _parse_points_list(element.attrib.get("points"))
        if not points:
            return None
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    if tag == "path":
        path_data = element.attrib.get("d", "").strip()
        if not path_data:
            return None
        pen = BoundsPen(None)
        parse_path(path_data, pen)
        if pen.bounds is None:
            return None
        left, bottom, right, top = pen.bounds
        return (left, bottom, right - left, top - bottom)

    return None


def _element_to_pathops_path(element: ET.Element) -> pathops.Path | None:
    path_data = _element_to_path_data(element)
    if not path_data:
        return None

    path = pathops.Path()
    parse_path(path_data, path.getPen())
    path.fillType = _element_fill_type(element)
    transform = _parse_transform_matrix(element.attrib.get("transform"))
    if transform is not None:
        path.transform(*transform)
    return path


def _element_to_path_data(element: ET.Element) -> str | None:
    tag = _local_name(element.tag)
    if tag == "path":
        return element.attrib.get("d", "").strip() or None

    if tag == "rect":
        x = _parse_number(element.attrib.get("x"), 0.0)
        y = _parse_number(element.attrib.get("y"), 0.0)
        width = _parse_number(element.attrib.get("width"))
        height = _parse_number(element.attrib.get("height"))
        if None in {x, y, width, height}:
            return None
        return f"M{x:g} {y:g} H{x + width:g} V{y + height:g} H{x:g} Z"

    if tag == "circle":
        cx = _parse_number(element.attrib.get("cx"), 0.0)
        cy = _parse_number(element.attrib.get("cy"), 0.0)
        radius = _parse_number(element.attrib.get("r"))
        if radius is None:
            return None
        return _build_circle_path(cx, cy, radius)

    if tag == "ellipse":
        cx = _parse_number(element.attrib.get("cx"), 0.0)
        cy = _parse_number(element.attrib.get("cy"), 0.0)
        rx = _parse_number(element.attrib.get("rx"))
        ry = _parse_number(element.attrib.get("ry"))
        if None in {rx, ry}:
            return None
        return (
            f"M{cx + rx:g} {cy:g} "
            f"A{rx:g} {ry:g} 0 1 0 {cx - rx:g} {cy:g} "
            f"A{rx:g} {ry:g} 0 1 0 {cx + rx:g} {cy:g} Z"
        )

    if tag == "line":
        x1 = _parse_number(element.attrib.get("x1"), 0.0)
        y1 = _parse_number(element.attrib.get("y1"), 0.0)
        x2 = _parse_number(element.attrib.get("x2"), 0.0)
        y2 = _parse_number(element.attrib.get("y2"), 0.0)
        return f"M{x1:g} {y1:g} L{x2:g} {y2:g}"

    if tag in {"polygon", "polyline"}:
        points = _parse_points_list(element.attrib.get("points"))
        if not points:
            return None
        commands = [f"M{points[0][0]:g} {points[0][1]:g}"]
        commands.extend(f"L{x:g} {y:g}" for x, y in points[1:])
        if tag == "polygon":
            commands.append("Z")
        return " ".join(commands)

    return None


def _element_fill_type(element: ET.Element) -> pathops.FillType:
    attrs = {_local_name(key): value for key, value in element.attrib.items()}
    fill_rule = attrs.get("fill-rule") or attrs.get("clip-rule")
    if fill_rule == "evenodd":
        return pathops.FillType.EVEN_ODD
    return pathops.FillType.WINDING


def _pathops_op(left: pathops.Path, right: pathops.Path, op: pathops.PathOp) -> pathops.Path | None:
    result = pathops.Path()
    try:
        left_contours = list(left.contours)
        right_contours = list(right.contours)
        if op == pathops.PathOp.INTERSECTION:
            pathops.intersection(left_contours, right_contours, result.getPen())
        elif op == pathops.PathOp.DIFFERENCE:
            pathops.difference(left_contours, right_contours, result.getPen())
        elif op == pathops.PathOp.UNION:
            pathops.union(left_contours, right_contours, result.getPen())
        elif op == pathops.PathOp.XOR:
            pathops.xor(left_contours, right_contours, result.getPen())
        else:
            pathops.op(left, right, op, result.getPen())
    except Exception:
        return None
    if not list(result.contours):
        return None
    return result


def _pathops_path_to_svg(path: pathops.Path) -> str:
    pen = SVGPathPen(None)
    path.draw(pen)
    return pen.getCommands().strip()


def _parse_points_list(value: str | None) -> list[tuple[float, float]]:
    if not value:
        return []
    parts = value.replace(",", " ").split()
    if len(parts) % 2 != 0:
        return []

    points: list[tuple[float, float]] = []
    for index in range(0, len(parts), 2):
        points.append((float(parts[index]), float(parts[index + 1])))
    return points


def _parse_style_map(style: str | None) -> dict[str, str]:
    if not style:
        return {}

    style_map: dict[str, str] = {}
    for part in style.split(";"):
        key, _, value = part.partition(":")
        key = key.strip()
        value = value.strip()
        if key and value:
            style_map[key] = value
    return style_map


def _parse_color(value: str) -> tuple[int, int, int] | None:
    text = value.strip().lower()
    named_colors = {
        "black": (0, 0, 0),
        "white": (255, 255, 255),
        "red": (255, 0, 0),
        "green": (0, 128, 0),
        "blue": (0, 0, 255),
    }
    if text in named_colors:
        return named_colors[text]

    if text.startswith("#") and len(text) == 7:
        return (int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))
    if text.startswith("#") and len(text) == 4:
        return (int(text[1] * 2, 16), int(text[2] * 2, 16), int(text[3] * 2, 16))
    if text.startswith("rgb(") and text.endswith(")"):
        parts = [part.strip() for part in text[4:-1].split(",")]
        if len(parts) != 3:
            return None
        return (int(float(parts[0])), int(float(parts[1])), int(float(parts[2])))
    return None


def _find_or_create_defs(root: ET.Element) -> ET.Element:
    for child in root:
        if _local_name(child.tag) == "defs":
            return child

    defs = ET.Element(_qualified_tag(root.tag, "defs"))
    root.insert(0, defs)
    return defs


def _prune_pattern_defs(root: ET.Element) -> None:
    for defs in list(root.iter()):
        if _local_name(defs.tag) != "defs":
            continue
        for child in list(defs):
            if _local_name(child.tag) == "pattern":
                defs.remove(child)


def _extract_viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    viewbox_text = root.attrib.get("viewBox")
    if not viewbox_text:
        raise CompatBackendOutputError("Compat backend output is missing viewBox required for pattern expansion")
    parts = [float(part) for part in viewbox_text.replace(",", " ").split()]
    if len(parts) != 4:
        raise CompatBackendOutputError(f"Invalid viewBox for pattern expansion: {viewbox_text}")
    return (parts[0], parts[1], parts[2], parts[3])


def _parse_number(value: str | None, default: float | None = None) -> float | None:
    if value is None:
        return default
    text = value.strip()
    for suffix in ("px", "pt", "pc", "cm", "mm", "in"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    try:
        return float(text)
    except ValueError:
        return default


def _build_id_map(root: ET.Element) -> dict[str, ET.Element]:
    id_map: dict[str, ET.Element] = {}
    for element in root.iter():
        element_id = element.attrib.get("id")
        if element_id:
            id_map[element_id] = element
    return id_map


def _inline_use_elements(parent: ET.Element, id_map: dict[str, ET.Element]) -> bool:
    changed = False
    index = 0
    while index < len(parent):
        child = parent[index]
        if _local_name(child.tag) == "use":
            replacements = _materialize_use_element(child, id_map, parent.tag)
            tail = child.tail
            parent.remove(child)
            for offset, replacement in enumerate(replacements):
                if offset == len(replacements) - 1:
                    replacement.tail = tail
                parent.insert(index + offset, replacement)
            changed = True
            index += len(replacements)
            continue
        if _inline_use_elements(child, id_map):
            changed = True
        index += 1
    return changed


def _materialize_use_element(use_element: ET.Element, id_map: dict[str, ET.Element], sample_tag: str) -> list[ET.Element]:
    href = use_element.attrib.get("href") or use_element.attrib.get("{http://www.w3.org/1999/xlink}href")
    if href is None or not href.startswith("#"):
        raise CompatBackendOutputError("Compat backend output contains an unresolved <use> reference")

    target = id_map.get(href[1:])
    if target is None:
        raise CompatBackendOutputError(f"Compat backend output references unknown id {href}")

    use_attrs = {
        key: value
        for key, value in use_element.attrib.items()
        if _local_name(key) not in {"href", "x", "y", "width", "height", "transform", "id"}
    }
    combined_transform = _combine_transforms(
        _translate_from_use(use_element),
        use_element.attrib.get("transform"),
        target.attrib.get("transform"),
    )

    if _local_name(target.tag) == "symbol":
        wrapper = ET.Element(_qualified_tag(sample_tag, "g"))
        wrapper.attrib.update(use_attrs)
        if combined_transform:
            wrapper.attrib["transform"] = combined_transform
        for grandchild in target:
            wrapper.append(_clone_without_ids(grandchild))
        return [wrapper]

    clone = _clone_without_ids(target)
    clone.attrib.pop("transform", None)
    clone.attrib.update(use_attrs)
    if combined_transform:
        clone.attrib["transform"] = combined_transform
    return [clone]


def _clone_without_ids(element: ET.Element) -> ET.Element:
    clone = copy.deepcopy(element)
    for node in clone.iter():
        node.attrib.pop("id", None)
    return clone


def _clip_shape_clone(element: ET.Element) -> ET.Element:
    clone = _clone_without_ids(element)
    for node in clone.iter():
        node.attrib.pop("fill", None)
        node.attrib.pop("stroke", None)
        style_map = _parse_style_map(node.attrib.get("style"))
        for style_name in ("fill", "stroke", "stroke-width", "stroke-opacity", "fill-opacity"):
            style_map.pop(style_name, None)
        if style_map:
            node.attrib["style"] = ";".join(f"{key}: {value}" for key, value in style_map.items())
        else:
            node.attrib.pop("style", None)
    return clone


def _translate_from_use(use_element: ET.Element) -> str | None:
    x = use_element.attrib.get("x")
    y = use_element.attrib.get("y")
    if x is None and y is None:
        return None
    return f"translate({x or '0'} {y or '0'})"


def _combine_transforms(*parts: str | None) -> str | None:
    cleaned = [part.strip() for part in parts if part and part.strip()]
    if not cleaned:
        return None
    return " ".join(cleaned)


def _qualified_tag(sample_tag: str, local_name: str) -> str:
    if sample_tag.startswith("{"):
        namespace = sample_tag.split("}", 1)[0]
        return namespace + "}" + local_name
    return local_name


def _prune_symbol_defs(root: ET.Element) -> None:
    for defs in list(root.iter()):
        if _local_name(defs.tag) != "defs":
            continue
        for child in list(defs):
            if _local_name(child.tag) == "symbol":
                defs.remove(child)
        if not list(defs):
            parent = _find_parent(root, defs)
            if parent is not None:
                parent.remove(defs)


def _find_parent(root: ET.Element, child: ET.Element) -> ET.Element | None:
    for candidate in root.iter():
        for descendant in candidate:
            if descendant is child:
                return candidate
    return None


def _namespace_uri(tag: str) -> str | None:
    if not tag.startswith("{"):
        return None
    return tag[1:].split("}", 1)[0]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _resolve_inkscape_command() -> str | None:
    command = shutil.which("inkscape")
    if command is not None:
        return command

    if os.name != "nt":
        return None

    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inkscape" / "bin" / "inkscape.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inkscape" / "inkscape.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inkscape" / "bin" / "inkscape.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inkscape" / "inkscape.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None
