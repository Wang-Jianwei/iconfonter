from pathlib import Path

from fontTools.ttLib import TTFont

from iconfonter.config import FontConfig
from iconfonter.pipeline import run


FIXTURES = Path(__file__).parent / "fixtures"


def test_pipeline_generates_ttf_and_header(tmp_path: Path) -> None:
    output_dir = tmp_path / "dist"
    config = FontConfig(
        svg_dir=FIXTURES,
        output_dir=output_dir,
        family_name="TestIcons",
        generate_preview=True,
    )

    run(config)

    ttf_path = output_dir / "TestIcons.ttf"
    header_path = output_dir / "testicons.h"
    preview_path = output_dir / "preview.html"
    mapping_path = output_dir / "icon-codepoints.json"

    assert ttf_path.exists()
    assert header_path.exists()
    assert preview_path.exists()
    assert mapping_path.exists()

    ttfont = TTFont(str(ttf_path))
    cmap = ttfont.getBestCmap()
    assert 0xE000 in cmap
    assert 0xE001 in cmap
    assert 0xE002 in cmap
