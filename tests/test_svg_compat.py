from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

from iconfonter.config import FontConfig
from iconfonter.svg_normalize import extract_paths
from iconfonter.svg_compat import (
    CompatBackendOutputError,
    CompatBackendUnavailableError,
    _expand_gradient_fills,
    _expand_clip_and_mask_fills,
    _resolve_gradient_definition,
    _resolve_inkscape_command,
    normalize_with_compat_backend,
    run_inkscape_backend,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_run_inkscape_backend_builds_command(monkeypatch, tmp_path: Path) -> None:
    input_svg = tmp_path / "input.svg"
    input_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'></svg>", encoding="utf-8")
    output_svg = tmp_path / "output.svg"
    calls: list[list[str]] = []

    def fake_run(args, capture_output, text, timeout, check):
        calls.append(args)
        output_svg.write_text(
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'><path d='M0 0 L10 0 L10 10 Z'/></svg>",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("iconfonter.svg_compat.shutil.which", lambda _: "inkscape")
    monkeypatch.setattr("iconfonter.svg_compat.subprocess.run", fake_run)

    result = run_inkscape_backend(input_svg, output_svg, FontConfig(svg_dir=tmp_path))

    assert result.backend_name == "inkscape"
    assert calls
    assert "--export-plain-svg" in calls[0]
    assert any(arg.startswith("--export-filename=") for arg in calls[0])


def test_run_inkscape_backend_raises_when_binary_missing(tmp_path: Path, monkeypatch) -> None:
    input_svg = tmp_path / "input.svg"
    input_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'></svg>", encoding="utf-8")
    output_svg = tmp_path / "output.svg"

    monkeypatch.setattr("iconfonter.svg_compat._resolve_inkscape_command", lambda: None)

    with pytest.raises(CompatBackendUnavailableError):
        run_inkscape_backend(input_svg, output_svg, FontConfig(svg_dir=tmp_path))


def test_normalize_with_compat_backend_preserves_intermediate(monkeypatch, tmp_path: Path) -> None:
    input_svg = tmp_path / "masked.svg"
    input_svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'></svg>", encoding="utf-8")
    temp_dir = tmp_path / "temp"

    def fake_backend(svg_path, output_path, config):
        output_path.write_text(
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'><path d='M0 0 L10 0 L10 10 Z'/></svg>",
            encoding="utf-8",
        )
        return type("CompatResultStub", (), {"intermediate_path": output_path})()

    monkeypatch.setattr("iconfonter.svg_compat.run_inkscape_backend", fake_backend)

    normalized = normalize_with_compat_backend(
        input_svg,
        FontConfig(svg_dir=tmp_path, temp_dir=temp_dir, keep_intermediate=True),
    )

    assert "<path" in normalized
    preserved = list((temp_dir / "iconfonter-compat").rglob("*.plain.svg"))
    assert preserved


def test_resolve_inkscape_command_falls_back_to_windows_paths(monkeypatch, tmp_path: Path) -> None:
    fake_program_files = tmp_path / "Program Files"
    fake_binary = fake_program_files / "Inkscape" / "bin" / "inkscape.exe"
    fake_binary.parent.mkdir(parents=True)
    fake_binary.write_text("", encoding="utf-8")

    monkeypatch.setattr("iconfonter.svg_compat.shutil.which", lambda _: None)
    monkeypatch.setenv("ProgramFiles", str(fake_program_files))
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "Program Files (x86)"))

    assert _resolve_inkscape_command() == str(fake_binary)


@pytest.mark.parametrize("fixture_name", ["linear_gradient_href.svg", "linear_gradient_transform.svg"])
def test_expand_gradient_fills_materializes_linear_gradient_without_backend(fixture_name: str) -> None:
    expanded = _expand_gradient_fills((FIXTURES / fixture_name).read_text(encoding="utf-8"))

    assert "fill=\"url(#" not in expanded
    assert "linearGradient" not in expanded
    assert "clipPath" in expanded


def test_expand_gradient_fills_materializes_radial_gradient_without_backend() -> None:
    expanded = _expand_gradient_fills((FIXTURES / "radial_gradient.svg").read_text(encoding="utf-8"))

    assert "fill=\"url(#" not in expanded
    assert "radialGradient" not in expanded
    assert "fill-rule=\"evenodd\"" in expanded


def test_resolve_gradient_definition_inherits_spread_transform_and_stops() -> None:
    root = ET.fromstring((FIXTURES / "linear_gradient_repeat_inherit.svg").read_text(encoding="utf-8"))
    gradients = {
        element.attrib["id"]: element
        for element in root.iter()
        if element.attrib.get("id")
    }

    resolved = _resolve_gradient_definition("derived", gradients, {})

    assert resolved is not None
    assert resolved.kind == "linearGradient"
    assert resolved.spread_method == "repeat"
    assert len(resolved.stops) == 3
    assert resolved.transform != (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@pytest.mark.parametrize("fixture_name", ["linear_gradient_repeat_inherit.svg", "radial_gradient_focal_reflect.svg"])
def test_expand_gradient_fills_handles_spread_and_focus_without_backend(fixture_name: str) -> None:
    expanded = _expand_gradient_fills((FIXTURES / fixture_name).read_text(encoding="utf-8"))

    assert "fill=\"url(#" not in expanded
    assert "clipPath" in expanded


def test_expand_clip_and_mask_fills_materializes_clipped_geometry_without_backend() -> None:
    expanded = _expand_clip_and_mask_fills((FIXTURES / "clipped.svg").read_text(encoding="utf-8"))
    paths, _viewbox = extract_paths(expanded)

    assert "clip-path" not in expanded
    assert len(paths) == 1
    assert paths[0].startswith("M78")
    assert paths[0].count("C") >= 4


def test_expand_clip_and_mask_fills_materializes_mask_hole_without_backend() -> None:
    expanded = _expand_clip_and_mask_fills((FIXTURES / "masked.svg").read_text(encoding="utf-8"))
    paths, _viewbox = extract_paths(expanded)

    assert "mask=" not in expanded
    assert len(paths) == 1
    assert paths[0].startswith("M10")
    assert "ZM68" in paths[0] or "ZM68.0" in paths[0]


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
def test_run_inkscape_backend_real_file(tmp_path: Path) -> None:
    input_svg = tmp_path / "masked.svg"
    input_svg.write_text(
        """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
    <defs>
        <mask id="cutout">
            <rect width="100" height="100" fill="white" />
            <circle cx="50" cy="50" r="18" fill="black" />
        </mask>
    </defs>
    <rect x="10" y="10" width="80" height="80" mask="url(#cutout)" />
</svg>
""".strip(),
        encoding="utf-8",
    )
    output_svg = tmp_path / "masked.plain.svg"

    result = run_inkscape_backend(input_svg, output_svg, FontConfig(svg_dir=tmp_path))

    assert result.backend_name == "inkscape"
    assert output_svg.exists()
    assert "<svg" in result.normalized_svg


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
@pytest.mark.parametrize(
    "fixture_name",
    [
        "clipped.svg",
        "filtered.svg",
        "linear_gradient.svg",
        "linear_gradient_href.svg",
        "linear_gradient_repeat_inherit.svg",
        "linear_gradient_transform.svg",
        "opacity.svg",
        "patterned.svg",
        "radial_gradient.svg",
        "radial_gradient_focal_reflect.svg",
    ],
)
def test_normalize_with_compat_backend_handles_real_complex_vectors(fixture_name: str, tmp_path: Path) -> None:
    svg_path = tmp_path / fixture_name
    svg_path.write_text((FIXTURES / fixture_name).read_text(encoding="utf-8"), encoding="utf-8")

    normalized = normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))

    assert "<path" in normalized


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
def test_normalize_with_compat_backend_materializes_pattern_fill(tmp_path: Path) -> None:
    svg_path = tmp_path / "patterned.svg"
    svg_path.write_text((FIXTURES / "patterned.svg").read_text(encoding="utf-8"), encoding="utf-8")

    normalized = normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))
    paths, _viewbox = extract_paths(normalized)

    assert "url(#" not in normalized
    assert len(paths) > 10


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
def test_normalize_with_compat_backend_materializes_mask_hole(tmp_path: Path) -> None:
    svg_path = tmp_path / "masked.svg"
    svg_path.write_text((FIXTURES / "masked.svg").read_text(encoding="utf-8"), encoding="utf-8")

    normalized = normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))
    paths, _viewbox = extract_paths(normalized)

    assert "mask=" not in normalized
    assert len(paths) == 1
    assert paths[0].startswith("M10")
    assert "M68" in paths[0]


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
@pytest.mark.parametrize(
    "fixture_name",
    [
        "linear_gradient.svg",
        "linear_gradient_href.svg",
        "linear_gradient_repeat_inherit.svg",
        "linear_gradient_transform.svg",
    ],
)
def test_normalize_with_compat_backend_materializes_linear_gradient_fill(fixture_name: str, tmp_path: Path) -> None:
    svg_path = tmp_path / fixture_name
    svg_path.write_text((FIXTURES / fixture_name).read_text(encoding="utf-8"), encoding="utf-8")

    normalized = normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))
    paths, _viewbox = extract_paths(normalized)

    assert "url(#" not in normalized
    assert len(paths) > 10


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
@pytest.mark.parametrize("fixture_name", ["radial_gradient.svg", "radial_gradient_focal_reflect.svg"])
def test_normalize_with_compat_backend_materializes_radial_gradient_fill(fixture_name: str, tmp_path: Path) -> None:
    svg_path = tmp_path / fixture_name
    svg_path.write_text((FIXTURES / fixture_name).read_text(encoding="utf-8"), encoding="utf-8")

    normalized = normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))
    paths, _viewbox = extract_paths(normalized)

    assert "url(#" not in normalized
    assert len(paths) > 10


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
def test_normalize_with_compat_backend_rejects_bitmap_output(tmp_path: Path) -> None:
    svg_path = tmp_path / "image.svg"
    svg_path.write_text((FIXTURES / "image.svg").read_text(encoding="utf-8"), encoding="utf-8")

    with pytest.raises(CompatBackendOutputError):
        normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))


@pytest.mark.skipif(_resolve_inkscape_command() is None, reason="Inkscape is not installed")
def test_normalize_with_compat_backend_handles_nested_use_output(tmp_path: Path) -> None:
    svg_path = tmp_path / "nested_use.svg"
    svg_path.write_text((FIXTURES / "nested_use.svg").read_text(encoding="utf-8"), encoding="utf-8")

    normalized = normalize_with_compat_backend(svg_path, FontConfig(svg_dir=tmp_path))

    assert "<path" in normalized
