from __future__ import annotations

import copy
import logging
import math
import os
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from picosvg.svg import SVG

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
    if _contains_pattern_fill(svg_text):
        expanded_pattern_input = output_path.with_name(f"{output_path.stem}.pattern-expanded.svg")
        expanded_pattern_input.write_text(_expand_pattern_fills(svg_text), encoding="utf-8")
        rerendered_output = output_path.with_name(f"{output_path.stem}.pattern-flattened.svg")
        run_inkscape_backend(expanded_pattern_input, rerendered_output, config)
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
    clip_shape = _clone_without_ids(element)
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
