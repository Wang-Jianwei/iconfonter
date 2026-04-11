from pathlib import Path
import json
import shutil

from fontTools.ttLib import TTFont
import pytest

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

    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    ttfont = TTFont(str(ttf_path))
    cmap = ttfont.getBestCmap()

    expected_icons = {"home", "search", "settings"}
    expected_codepoints = {int(mapping[name], 16) for name in expected_icons}

    assert expected_codepoints <= set(cmap)
    assert expected_icons <= set(cmap.values())


def test_pipeline_routes_masked_svg_with_mocked_compat_backend(monkeypatch, tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "masked.svg").write_text(
        (FIXTURES / "masked.svg").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    compat_calls: list[str] = []

    def fake_compat(svg_path, config):
        compat_calls.append(svg_path.name)
        return (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
            "<path d='M10 10 L90 10 L90 90 L10 90 Z M32 32 L68 32 L68 68 L32 68 Z' />"
            "</svg>"
        )

    monkeypatch.setattr("iconfonter.svg_normalize.normalize_with_compat_backend", fake_compat)

    output_dir = tmp_path / "dist"
    run(
        FontConfig(
            svg_dir=fixtures,
            output_dir=output_dir,
            family_name="CompatIcons",
        )
    )

    assert compat_calls == ["masked.svg"]
    assert (output_dir / "CompatIcons.ttf").exists()


@pytest.mark.parametrize("fixture_name", ["masked.svg", "clipped.svg", "patterned.svg", "image.svg"])
def test_pipeline_routes_complex_svg_with_mocked_compat_backend(monkeypatch, tmp_path: Path, fixture_name: str) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / fixture_name).write_text(
        (FIXTURES / fixture_name).read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    compat_calls: list[str] = []

    def fake_compat(svg_path, config):
        compat_calls.append(svg_path.name)
        return (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
            "<path d='M10 10 L90 10 L90 90 L10 90 Z' />"
            "</svg>"
        )

    monkeypatch.setattr("iconfonter.svg_normalize.normalize_with_compat_backend", fake_compat)

    output_dir = tmp_path / "dist"
    run(FontConfig(svg_dir=fixtures, output_dir=output_dir, family_name="CompatRouted"))

    assert compat_calls == [fixture_name]
    assert (output_dir / "CompatRouted.ttf").exists()


@pytest.mark.skipif(shutil.which("inkscape") is None and not Path(r"C:/Program Files/Inkscape/bin/inkscape.exe").exists(), reason="Inkscape is not installed")
def test_pipeline_handles_real_masked_svg_with_inkscape(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "masked.svg").write_text(
        (FIXTURES / "masked.svg").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    output_dir = tmp_path / "dist"
    run(FontConfig(svg_dir=fixtures, output_dir=output_dir, family_name="CompatReal"))

    assert (output_dir / "CompatReal.ttf").exists()


@pytest.mark.skipif(shutil.which("inkscape") is None and not Path(r"C:/Program Files/Inkscape/bin/inkscape.exe").exists(), reason="Inkscape is not installed")
def test_pipeline_handles_bitmap_svg_gracefully_with_inkscape(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    for fixture_name in ("home.svg", "image.svg"):
        (fixtures / fixture_name).write_text(
            (FIXTURES / fixture_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    output_dir = tmp_path / "dist"
    run(FontConfig(svg_dir=fixtures, output_dir=output_dir, family_name="CompatBitmap"))

    ttfont = TTFont(str(output_dir / "CompatBitmap.ttf"))
    cmap = ttfont.getBestCmap()
    assert any(name == "home" for name in cmap.values())
