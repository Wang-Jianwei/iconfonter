from iconfonter.codegen import generate_cpp_header
from iconfonter.config import FontConfig, IconData


def test_generate_cpp_header_uses_codepoints_and_namespace() -> None:
    icons = [
        IconData("home", "home", 0xE000, [], (0.0, 0.0, 100.0, 100.0)),
        IconData("search", "search", 0xE001, [], (0.0, 0.0, 100.0, 100.0)),
    ]
    header = generate_cpp_header(icons, FontConfig(svg_dir=".", header_namespace="UI::Icons"))

    assert "namespace UI::Icons" in header
    assert "Home = 0xE000" in header
    assert "Search = 0xE001" in header
