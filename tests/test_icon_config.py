from pathlib import Path

from iconfonter.icon_config import load_icon_config


def test_load_icon_config_from_json(tmp_path: Path) -> None:
    config_path = tmp_path / "icons.json"
    config_path.write_text(
        """
{
  "icons": {
    "home": {"glyph_name": "house", "codepoint": "0xE120"},
    "search": {"glyph_name": "magnifier"}
  }
}
""".strip(),
        encoding="utf-8",
    )

    icon_config = load_icon_config(config_path)

    assert icon_config.icons["home"].glyph_name == "house"
    assert icon_config.icons["home"].codepoint == 0xE120
    assert icon_config.icons["search"].glyph_name == "magnifier"


def test_load_icon_config_from_yaml(tmp_path: Path) -> None:
    config_path = tmp_path / "icons.yaml"
    config_path.write_text(
        """
defaults:
  glyph_name_prefix: app-
  header_namespace: UI::Icons
icons:
  home:
    glyph_name: main_home
    codepoint: 0xE222
""".strip(),
        encoding="utf-8",
    )

    icon_config = load_icon_config(config_path)

    assert icon_config.defaults.glyph_name_prefix == "app-"
    assert icon_config.defaults.header_namespace == "UI::Icons"
    assert icon_config.icons["home"].glyph_name == "main_home"
    assert icon_config.icons["home"].codepoint == 0xE222


def test_load_icon_config_normalizes_nested_icon_keys(tmp_path: Path) -> None:
    config_path = tmp_path / "icons.yaml"
    config_path.write_text(
        """
icons:
  nested\\home.svg:
    glyph_name: nested-home
    codepoint: 0xE123
""".strip(),
        encoding="utf-8",
    )

    icon_config = load_icon_config(config_path)

    assert "nested/home" in icon_config.icons
    assert icon_config.icons["nested/home"].glyph_name == "nested-home"
    assert icon_config.icons["nested/home"].codepoint == 0xE123