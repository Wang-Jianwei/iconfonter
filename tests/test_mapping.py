import json
from pathlib import Path

from iconfonter.config import FontConfig
from iconfonter.pipeline import load_or_create_codepoint_map


def test_load_or_create_codepoint_map_is_stable(tmp_path: Path) -> None:
    icons_dir = tmp_path / "icons"
    icons_dir.mkdir()
    for name in ("home", "search"):
        (icons_dir / f"{name}.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'></svg>", encoding="utf-8")

    config = FontConfig(svg_dir=icons_dir, output_dir=tmp_path / "out")
    files = sorted(icons_dir.glob("*.svg"))

    first = load_or_create_codepoint_map(files, config)

    (icons_dir / "settings.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'></svg>", encoding="utf-8")
    second = load_or_create_codepoint_map(sorted(icons_dir.glob("*.svg")), config)

    assert second["home"] == first["home"]
    assert second["search"] == first["search"]
    assert second["settings"] > first["search"]

    mapping_path = config.effective_mapping_file
    stored = json.loads(mapping_path.read_text(encoding="utf-8"))
    assert stored["home"].startswith("0x")
