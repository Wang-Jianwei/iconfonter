from __future__ import annotations

from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path
import ufoLib2

from iconfonter.config import FontConfig, IconData


def build_ufo(icons: list[IconData], config: FontConfig) -> ufoLib2.Font:
    font = ufoLib2.Font()
    font.info.familyName = config.family_name
    font.info.styleName = config.style_name
    font.info.styleMapFamilyName = config.family_name
    font.info.styleMapStyleName = _style_map_style_name(config.style_name, config.font_weight)
    font.info.unitsPerEm = config.upm
    font.info.ascender = config.ascender
    font.info.descender = config.descender
    font.info.openTypeHheaAscender = config.ascender
    font.info.openTypeHheaDescender = config.descender
    font.info.openTypeHheaLineGap = 0
    font.info.openTypeOS2TypoAscender = config.ascender
    font.info.openTypeOS2TypoDescender = config.descender
    font.info.openTypeOS2TypoLineGap = 0
    font.info.openTypeOS2WeightClass = config.font_weight
    font.info.openTypeOS2WinAscent = config.ascender
    font.info.openTypeOS2WinDescent = abs(config.descender)
    font.info.openTypeNamePreferredFamilyName = config.family_name
    font.info.openTypeNamePreferredSubfamilyName = config.style_name
    font.info.postscriptFontName = _postscript_font_name(config.family_name, config.style_name)

    glyph_order = [".notdef"]

    notdef = font.newGlyph(".notdef")
    notdef.width = config.upm

    for icon in icons:
        glyph = font.newGlyph(icon.glyph_name)
        glyph.unicodes = [icon.codepoint]
        glyph.width = config.upm
        pen = glyph.getPen()
        transform_pen = TransformPen(
            pen,
            _compute_transform(
                svg_viewbox=icon.viewbox,
                upm=config.upm,
                ascender=config.ascender,
                descender=config.descender,
            ),
        )

        for path_d in icon.paths:
            parse_path(path_d, transform_pen)

        glyph_order.append(icon.glyph_name)

    font.glyphOrder = glyph_order
    return font


def _compute_transform(
    svg_viewbox: tuple[float, float, float, float],
    upm: int,
    ascender: int,
    descender: int,
) -> tuple[float, float, float, float, float, float]:
    vb_x, vb_y, vb_w, vb_h = svg_viewbox
    if vb_w <= 0 or vb_h <= 0:
        raise ValueError(f"Invalid viewBox dimensions: {svg_viewbox}")

    available_height = ascender - descender
    scale = min(upm / vb_w, available_height / vb_h)
    offset_x = (upm - vb_w * scale) / 2 - vb_x * scale
    offset_y = ascender - (available_height - vb_h * scale) / 2 + vb_y * scale
    return (scale, 0.0, 0.0, -scale, offset_x, offset_y)


def _style_map_style_name(style_name: str, font_weight: int) -> str:
    style_lower = style_name.strip().lower()
    is_bold = "bold" in style_lower or font_weight >= 700
    is_italic = "italic" in style_lower
    if is_bold and is_italic:
        return "bold italic"
    if is_bold:
        return "bold"
    if is_italic:
        return "italic"
    return "regular"


def _postscript_font_name(family_name: str, style_name: str) -> str:
    family = "".join(char for char in family_name if char.isalnum())
    style = "".join(char for char in style_name if char.isalnum())
    return f"{family}-{style or 'Regular'}"
