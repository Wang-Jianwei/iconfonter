from pathlib import Path

import pytest

from iconfonter.config import FontConfig
from iconfonter import svg_normalize


FIXTURES = Path(__file__).parent / "fixtures"


def test_normalize_svg_converts_shapes_to_paths() -> None:
    config = FontConfig(svg_dir=FIXTURES)
    normalized = svg_normalize.normalize_svg(FIXTURES / "settings.svg", config)
    paths, viewbox = svg_normalize.extract_paths(normalized)

    assert paths
    assert viewbox == (0.0, 0.0, 100.0, 100.0)


def test_analyze_svg_features_detects_evenodd(tmp_path: Path) -> None:
    svg_path = tmp_path / "ring.svg"
    svg_path.write_text(
        """
<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 100 100\">
  <path fill-rule=\"evenodd\" d=\"M50 10 A40 40 0 1 1 49.9 10 Z M50 30 A20 20 0 1 0 50.1 30 Z\" />
</svg>
""".strip(),
        encoding="utf-8",
    )

    features = svg_normalize.analyze_svg_features(svg_path)

    assert "evenodd" in features


@pytest.mark.parametrize(
    ("fixture_name", "feature_name"),
    [
        ("clipped.svg", "clipPath"),
        ("filtered.svg", "filter"),
        ("linear_gradient_href.svg", "linearGradient"),
        ("linear_gradient_repeat_inherit.svg", "linearGradient"),
        ("linear_gradient.svg", "linearGradient"),
        ("opacity.svg", "opacity"),
        ("patterned.svg", "pattern"),
        ("radial_gradient_focal_reflect.svg", "radialGradient"),
        ("radial_gradient.svg", "radialGradient"),
        ("image.svg", "image"),
        ("nested_use.svg", "nested-use"),
    ],
)
def test_analyze_svg_features_detects_complex_features(fixture_name: str, feature_name: str) -> None:
    features = svg_normalize.analyze_svg_features(FIXTURES / fixture_name)

    assert feature_name in features


@pytest.mark.parametrize(
    "fixture_name",
    ["linear_gradient_repeat_inherit.svg", "linear_gradient_transform.svg", "radial_gradient.svg", "radial_gradient_focal_reflect.svg"],
)
def test_analyze_svg_features_detects_gradient_transforms(fixture_name: str) -> None:
    features = svg_normalize.analyze_svg_features(FIXTURES / fixture_name)

    assert "linearGradient" in features or "radialGradient" in features


def test_normalize_svg_routes_to_compat_backend(monkeypatch, tmp_path: Path) -> None:
    svg_path = tmp_path / "masked.svg"
    svg_path.write_text(
        """
<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 10 10\">
  <mask id=\"m\"><rect width=\"10\" height=\"10\" fill=\"white\" /></mask>
  <rect width=\"10\" height=\"10\" mask=\"url(#m)\" />
</svg>
""".strip(),
        encoding="utf-8",
    )
    config = FontConfig(svg_dir=tmp_path, compatibility_mode="auto")

    monkeypatch.setattr(svg_normalize, "normalize_with_compat_backend", lambda path, _: "compat-result")

    assert svg_normalize.normalize_svg(svg_path, config) == "compat-result"
