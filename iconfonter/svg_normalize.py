from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from picosvg.svg import SVG

from iconfonter.config import FontConfig
from iconfonter.svg_compat import normalize_with_compat_backend

COMPLEX_FEATURES = {
    "evenodd",
    "clipPath",
    "mask",
    "filter",
    "linearGradient",
    "radialGradient",
    "pattern",
    "image",
    "symbol-use",
    "nested-use",
    "opacity",
}


def analyze_svg_features(svg_path: Path) -> set[str]:
    tree = ET.parse(svg_path)
    root = tree.getroot()
    features: set[str] = set()
    use_count = 0

    for element in root.iter():
        tag = _local_name(element.tag)
        attrs = {_local_name(key): value for key, value in element.attrib.items()}

        if tag == "clipPath":
            features.add("clipPath")
        elif tag == "mask":
            features.add("mask")
        elif tag == "filter":
            features.add("filter")
        elif tag == "linearGradient":
            features.add("linearGradient")
        elif tag == "radialGradient":
            features.add("radialGradient")
        elif tag == "pattern":
            features.add("pattern")
        elif tag == "image":
            features.add("image")
        elif tag == "symbol":
            features.add("symbol-use")
        elif tag == "use":
            use_count += 1

        fill_rule = attrs.get("fill-rule") or attrs.get("clip-rule")
        if fill_rule == "evenodd":
            features.add("evenodd")

        if _is_translucent(attrs.get("opacity")):
            features.add("opacity")
        if _is_translucent(attrs.get("fill-opacity")):
            features.add("opacity")
        if _is_translucent(attrs.get("stroke-opacity")):
            features.add("opacity")

    if use_count >= 1:
        features.add("symbol-use")
    if use_count > 1:
        features.add("nested-use")

    return features


def should_use_compat_backend(features: set[str], config: FontConfig) -> bool:
    mode = config.compatibility_mode.lower()
    if mode == "pure":
        return False
    if mode == "compat":
        return True
    if mode != "auto":
        raise ValueError(f"Unsupported compatibility mode: {config.compatibility_mode}")
    return bool(features & COMPLEX_FEATURES)


def normalize_svg(
    svg_path: Path,
    config: FontConfig,
    features: set[str] | None = None,
) -> str:
    resolved_features = features if features is not None else analyze_svg_features(svg_path)
    if should_use_compat_backend(resolved_features, config):
        return normalize_with_compat_backend(svg_path, config)

    svg = SVG.parse(str(svg_path))
    return svg.topicosvg().tostring()


def extract_paths(normalized_svg: str) -> tuple[list[str], tuple[float, float, float, float]]:
    root = ET.fromstring(normalized_svg)
    viewbox = _extract_viewbox(root)
    paths = [
        element.attrib["d"].strip()
        for element in root.iter()
        if _local_name(element.tag) == "path" and element.attrib.get("d", "").strip()
    ]

    if not paths:
        raise ValueError("SVG does not contain any usable path data after normalization")

    return paths, viewbox


def _extract_viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    viewbox_text = root.attrib.get("viewBox")
    if viewbox_text:
        parts = [float(part) for part in viewbox_text.replace(",", " ").split()]
        if len(parts) != 4:
            raise ValueError(f"Invalid viewBox: {viewbox_text}")
        return tuple(parts)  # type: ignore[return-value]

    width = _parse_length(root.attrib.get("width"))
    height = _parse_length(root.attrib.get("height"))
    if width is None or height is None:
        raise ValueError("SVG is missing viewBox and width/height fallback")
    return (0.0, 0.0, width, height)


def _parse_length(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip()
    for suffix in ("px", "pt", "pc", "cm", "mm", "in"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    try:
        return float(text)
    except ValueError:
        return None


def _is_translucent(value: str | None) -> bool:
    if value is None:
        return False
    try:
        return float(value) < 1.0
    except ValueError:
        return False


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
