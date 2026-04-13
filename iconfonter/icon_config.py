from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from iconfonter.config import IconOverride


@dataclass(frozen=True, slots=True)
class IconDefaults:
    glyph_name_prefix: str = ""
    header_namespace: str | None = None


@dataclass(frozen=True, slots=True)
class IconConfig:
    defaults: IconDefaults = field(default_factory=IconDefaults)
    icons: dict[str, IconOverride] = field(default_factory=dict)


def normalize_icon_key(key: str) -> str:
    normalized = key.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.strip("/")
    if normalized.lower().endswith(".svg"):
        normalized = normalized[:-4]
    return normalized.strip("/")


def load_icon_config(path: Path | None) -> IconConfig:
    if path is None:
        return IconConfig()

    data = _read_config_file(path)
    if data is None:
        return IconConfig()
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain an object at the root: {path}")

    raw_defaults = data.get("defaults", {})
    defaults = _parse_defaults(raw_defaults, path)

    raw_icons = data["icons"] if "icons" in data else {key: value for key, value in data.items() if key != "defaults"}
    if not isinstance(raw_icons, dict):
        raise ValueError(f"Config file 'icons' field must be an object: {path}")

    icons: dict[str, IconOverride] = {}
    for source_name, raw_override in raw_icons.items():
        if not isinstance(source_name, str):
            raise ValueError(f"Config icon keys must be strings: {path}")
        source_name = normalize_icon_key(source_name)
        if not source_name:
            raise ValueError(f"Config icon key cannot be empty: {path}")
        if not isinstance(raw_override, dict):
            raise ValueError(f"Config for icon '{source_name}' must be an object")

        glyph_name = raw_override.get("glyph_name")
        if glyph_name is not None and not isinstance(glyph_name, str):
            raise ValueError(f"glyph_name for '{source_name}' must be a string")

        raw_codepoint = raw_override.get("codepoint")
        codepoint = None if raw_codepoint is None else parse_codepoint(raw_codepoint)
        if source_name in icons:
            raise ValueError(f"Duplicate config entry for icon '{source_name}' after normalization: {path}")
        icons[source_name] = IconOverride(glyph_name=glyph_name, codepoint=codepoint)

    return IconConfig(defaults=defaults, icons=icons)


def _parse_defaults(raw_defaults: object, path: Path) -> IconDefaults:
    if raw_defaults is None:
        return IconDefaults()
    if not isinstance(raw_defaults, dict):
        raise ValueError(f"Config file 'defaults' field must be an object: {path}")

    glyph_name_prefix = raw_defaults.get("glyph_name_prefix", "")
    if not isinstance(glyph_name_prefix, str):
        raise ValueError(f"glyph_name_prefix in defaults must be a string: {path}")

    header_namespace = raw_defaults.get("header_namespace")
    if header_namespace is not None and not isinstance(header_namespace, str):
        raise ValueError(f"header_namespace in defaults must be a string: {path}")

    return IconDefaults(
        glyph_name_prefix=glyph_name_prefix,
        header_namespace=header_namespace,
    )


def parse_codepoint(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return int(value, 16)
    raise ValueError(f"Unsupported codepoint value: {value!r}")


def _read_config_file(path: Path) -> object:
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")
    if suffix == ".json":
        return json.loads(text)
    if suffix in {".yaml", ".yml"}:
        return yaml.safe_load(text)
    raise ValueError(f"Unsupported config file type: {path}")