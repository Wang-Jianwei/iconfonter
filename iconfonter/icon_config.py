from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from iconfonter.config import IconOverride


@dataclass(frozen=True, slots=True)
class IconConfig:
    icons: dict[str, IconOverride] = field(default_factory=dict)


def load_icon_config(path: Path | None) -> IconConfig:
    if path is None:
        return IconConfig()

    data = _read_config_file(path)
    if data is None:
        return IconConfig()
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain an object at the root: {path}")

    raw_icons = data.get("icons", data)
    if not isinstance(raw_icons, dict):
        raise ValueError(f"Config file 'icons' field must be an object: {path}")

    icons: dict[str, IconOverride] = {}
    for source_name, raw_override in raw_icons.items():
        if not isinstance(source_name, str):
            raise ValueError(f"Config icon keys must be strings: {path}")
        if not isinstance(raw_override, dict):
            raise ValueError(f"Config for icon '{source_name}' must be an object")

        glyph_name = raw_override.get("glyph_name")
        if glyph_name is not None and not isinstance(glyph_name, str):
            raise ValueError(f"glyph_name for '{source_name}' must be a string")

        raw_codepoint = raw_override.get("codepoint")
        codepoint = None if raw_codepoint is None else parse_codepoint(raw_codepoint)
        icons[source_name] = IconOverride(glyph_name=glyph_name, codepoint=codepoint)

    return IconConfig(icons=icons)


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