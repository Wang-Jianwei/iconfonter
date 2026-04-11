from __future__ import annotations

from pathlib import Path

from fontTools.ttLib import TTFont
import ufoLib2
import ufo2ft


def compile_ttf(ufo_font: ufoLib2.Font) -> TTFont:
    return ufo2ft.compileTTF(ufo_font)


def save_ttf(ttfont: TTFont, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ttfont.save(str(output_path))
