from pathlib import Path
from concurrent.futures import Future
import json
import shutil

from fontTools.ttLib import TTCollection
from fontTools.ttLib import TTFont
import pytest

from iconfonter.config import FontConfig
from iconfonter.pipeline import resolve_parallel_workers, run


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
    cmake_path = output_dir / "testicons.cmake"
    qrc_path = output_dir / "testicons.qrc"
    preview_path = output_dir / "preview.html"
    mapping_path = output_dir / "icon-codepoints.json"

    assert ttf_path.exists()
    assert header_path.exists()
    assert cmake_path.exists()
    assert qrc_path.exists()
    assert preview_path.exists()
    assert mapping_path.exists()

    cmake_text = cmake_path.read_text(encoding="utf-8")
    qrc_text = qrc_path.read_text(encoding="utf-8")

    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    ttfont = TTFont(str(ttf_path))
    cmap = ttfont.getBestCmap()
    assert cmap is not None

    expected_icons = {"home", "search", "settings"}
    expected_codepoints = {int(mapping[name], 16) for name in expected_icons}

    assert 'set(ICONFONTER_TESTICONS_FONT_FILE "${CMAKE_CURRENT_LIST_DIR}/TestIcons.ttf")' in cmake_text
    assert '<qresource prefix="/iconfonter/TestIcons">' in qrc_text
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


@pytest.mark.parametrize(
    "fixture_name",
    [
        "masked.svg",
        "clipped.svg",
        "filtered.svg",
        "linear_gradient.svg",
        "linear_gradient_href.svg",
        "linear_gradient_repeat_inherit.svg",
        "linear_gradient_transform.svg",
        "radial_gradient.svg",
        "radial_gradient_focal_reflect.svg",
        "opacity.svg",
        "patterned.svg",
        "image.svg",
        "nested_use.svg",
    ],
)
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
    assert cmap is not None
    assert any(name == "home" for name in cmap.values())


@pytest.mark.skipif(shutil.which("inkscape") is None and not Path(r"C:/Program Files/Inkscape/bin/inkscape.exe").exists(), reason="Inkscape is not installed")
def test_pipeline_handles_nested_use_svg_with_inkscape(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    for fixture_name in ("home.svg", "nested_use.svg"):
        (fixtures / fixture_name).write_text(
            (FIXTURES / fixture_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    output_dir = tmp_path / "dist"
    run(FontConfig(svg_dir=fixtures, output_dir=output_dir, family_name="CompatNested"))

    ttfont = TTFont(str(output_dir / "CompatNested.ttf"))
    cmap = ttfont.getBestCmap()
    assert cmap is not None
    assert any(name == "home" for name in cmap.values())
    assert any(name == "nested_use" for name in cmap.values())


def test_pipeline_applies_config_file_glyph_names_and_codepoints(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    for fixture_name in ("home.svg", "search.svg"):
        (fixtures / fixture_name).write_text(
            (FIXTURES / fixture_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    config_file = tmp_path / "icons.yaml"
    config_file.write_text(
        """
defaults:
    glyph_name_prefix: app-
    header_namespace: UI::Icons
icons:
    home:
        glyph_name: home
        codepoint: 0xE120
    search:
        glyph_name: loupe
""".strip(),
        encoding="utf-8",
    )

    output_dir = tmp_path / "dist"
    run(
        FontConfig(
            svg_dir=fixtures,
            output_dir=output_dir,
            family_name="ConfiguredIcons",
            config_file=config_file,
        )
    )

    header = (output_dir / "configuredicons.h").read_text(encoding="utf-8")
    mapping = json.loads((output_dir / "icon-codepoints.json").read_text(encoding="utf-8"))
    ttfont = TTFont(str(output_dir / "ConfiguredIcons.ttf"))
    cmap = ttfont.getBestCmap()
    assert cmap is not None

    assert "namespace UI {" in header
    assert "namespace Icons {" in header
    assert "AppHome = 0xE120" in header
    assert "AppLoupe = 0xE000" in header
    assert mapping["home"] == "0xE120"
    assert mapping["search"] == "0xE000"
    assert cmap[0xE120] == "app_home"
    assert cmap[0xE000] == "app_loupe"


def test_pipeline_supports_nested_svg_folders_and_relative_config_keys(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    (fixtures / "actions").mkdir(parents=True)
    (fixtures / "navigation").mkdir(parents=True)
    for destination in (fixtures / "actions" / "home.svg", fixtures / "navigation" / "home.svg"):
        destination.write_text((FIXTURES / "home.svg").read_text(encoding="utf-8"), encoding="utf-8")

    config_file = tmp_path / "icons.yaml"
    config_file.write_text(
        """
defaults:
    header_namespace: UI::Icons
icons:
    navigation/home:
        glyph_name: nav-home
        codepoint: 0xE120
""".strip(),
        encoding="utf-8",
    )

    output_dir = tmp_path / "dist"
    run(
        FontConfig(
            svg_dir=fixtures,
            output_dir=output_dir,
            family_name="NestedIcons",
            config_file=config_file,
        )
    )

    header = (output_dir / "nestedicons.h").read_text(encoding="utf-8")
    mapping = json.loads((output_dir / "icon-codepoints.json").read_text(encoding="utf-8"))
    ttfont = TTFont(str(output_dir / "NestedIcons.ttf"))
    cmap = ttfont.getBestCmap()
    assert cmap is not None

    assert "ActionsHome = 0xE000" in header
    assert "NavHome = 0xE120" in header
    assert mapping["actions/home"] == "0xE000"
    assert mapping["navigation/home"] == "0xE120"
    assert cmap[0xE000] == "actions_home"
    assert cmap[0xE120] == "nav_home"


def test_pipeline_rejects_unknown_config_entries(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "home.svg").write_text((FIXTURES / "home.svg").read_text(encoding="utf-8"), encoding="utf-8")

    config_file = tmp_path / "icons.json"
    config_file.write_text('{"icons": {"missing": {"glyph_name": "nope"}}}', encoding="utf-8")

    with pytest.raises(ValueError):
        run(FontConfig(svg_dir=fixtures, output_dir=tmp_path / "dist", config_file=config_file))


def test_resolve_parallel_workers_supports_auto_mode(monkeypatch) -> None:
    monkeypatch.setattr("iconfonter.pipeline.os.cpu_count", lambda: 8)

    assert resolve_parallel_workers(0, 6) == 4
    assert resolve_parallel_workers(3, 6) == 3
    assert resolve_parallel_workers(3, 1) == 1


def test_pipeline_uses_parallel_executor_when_configured(monkeypatch, tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    for fixture_name in ("home.svg", "search.svg"):
        (fixtures / fixture_name).write_text(
            (FIXTURES / fixture_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    executor_calls: list[tuple[int, str]] = []

    class InlineExecutor:
        def __init__(self, max_workers: int, thread_name_prefix: str) -> None:
            executor_calls.append((max_workers, thread_name_prefix))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def submit(self, fn, *args, **kwargs):
            future = Future()
            try:
                future.set_result(fn(*args, **kwargs))
            except Exception as exc:
                future.set_exception(exc)
            return future

    monkeypatch.setattr("iconfonter.pipeline.ThreadPoolExecutor", InlineExecutor)

    output_dir = tmp_path / "dist"
    run(
        FontConfig(
            svg_dir=fixtures,
            output_dir=output_dir,
            family_name="ParallelIcons",
            parallel_workers=2,
        )
    )

    assert executor_calls == [(2, "iconfonter-pipeline")]
    assert (output_dir / "ParallelIcons.ttf").exists()


def test_pipeline_rejects_negative_parallel_workers(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "home.svg").write_text((FIXTURES / "home.svg").read_text(encoding="utf-8"), encoding="utf-8")

    with pytest.raises(ValueError, match="parallel_workers"):
        run(
            FontConfig(
                svg_dir=fixtures,
                output_dir=tmp_path / "dist",
                family_name="BrokenParallel",
                parallel_workers=-1,
            )
        )


def test_pipeline_generates_ttc_with_regular_and_bold_faces(tmp_path: Path) -> None:
    output_dir = tmp_path / "dist"
    config = FontConfig(
        svg_dir=FIXTURES,
        output_dir=output_dir,
        family_name="CollectedIcons",
        font_container="ttc",
    )

    run(config)

    collection_path = output_dir / "CollectedIcons.ttc"
    assert collection_path.exists()

    collection = TTCollection(str(collection_path))
    assert len(collection.fonts) == 2
    assert [font["name"].getDebugName(2) for font in collection.fonts] == ["Regular", "Bold"]
