from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class FontConfig:
    svg_dir: Path
    output_dir: Path = Path("./output")
    config_file: Path | None = None
    family_name: str = "IconFont"
    style_name: str = "Regular"
    upm: int = 1024
    ascender: int = 1024
    descender: int = 0
    start_codepoint: int = 0xE000
    mapping_file: Path | None = None
    compatibility_mode: str = "auto"
    compat_backend: str | None = "inkscape"
    compat_timeout_sec: int = 15
    parallel_workers: int = 0
    temp_dir: Path | None = None
    keep_intermediate: bool = False
    generate_header: bool = True
    generate_cmake: bool = True
    generate_qrc: bool = True
    generate_preview: bool = False
    header_namespace: str = "IconFont"

    @property
    def effective_mapping_file(self) -> Path:
        return self.mapping_file or self.output_dir / "icon-codepoints.json"


@dataclass(frozen=True, slots=True)
class IconData:
    source_name: str
    glyph_name: str
    codepoint: int
    paths: list[str]
    viewbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class IconOverride:
    glyph_name: str | None = None
    codepoint: int | None = None
