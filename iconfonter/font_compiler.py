from __future__ import annotations

from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont
import ufoLib2
import ufo2ft


def compile_ttf(ufo_font: ufoLib2.Font) -> TTFont:
    return ufo2ft.compileTTF(ufo_font)


def compile_ttc(ttfonts: list[TTFont]) -> TTCollection:
    collection = TTCollection()
    collection.fonts = list(ttfonts)
    return collection


def save_ttf(ttfont: TTFont, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ttfont.save(str(output_path))


def save_ttc(collection: TTCollection, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    collection.save(str(output_path))
