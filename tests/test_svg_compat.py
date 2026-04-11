from pathlib import Path
import shutil
import subprocess

import pytest

from iconfonter.config import FontConfig
from iconfonter.svg_compat import CompatBackendUnavailableError, normalize_with_compat_backend, run_inkscape_backend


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

    monkeypatch.setattr("iconfonter.svg_compat.shutil.which", lambda _: None)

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


@pytest.mark.skipif(shutil.which("inkscape") is None, reason="Inkscape is not installed")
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
