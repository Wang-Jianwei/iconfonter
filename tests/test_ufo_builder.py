from iconfonter.config import FontConfig, IconData
from iconfonter.ufo_builder import build_ufo


def test_build_ufo_creates_notdef_and_glyph() -> None:
    icon = IconData(
        source_name="square",
        glyph_name="square",
        codepoint=0xE000,
        paths=["M10 10 L90 10 L90 90 L10 90 Z"],
        viewbox=(0.0, 0.0, 100.0, 100.0),
    )
    font = build_ufo([icon], FontConfig(svg_dir="."))

    assert ".notdef" in font
    assert "square" in font
    assert font["square"].unicodes == [0xE000]
