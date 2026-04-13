from pathlib import Path

from iconfonter.codegen import generate_cmake_fragment, generate_cpp_header, generate_qt_resource
from iconfonter.config import FontConfig, IconData


def test_generate_cpp_header_uses_codepoints_and_namespace() -> None:
    icons = [
        IconData("home", "home", 0xE000, [], (0.0, 0.0, 100.0, 100.0)),
        IconData("search", "search", 0xE001, [], (0.0, 0.0, 100.0, 100.0)),
    ]
    header = generate_cpp_header(icons, FontConfig(svg_dir=Path("."), header_namespace="UI::Icons"))

    assert "namespace UI {" in header
    assert "namespace Icons {" in header
    assert "namespace UI::Icons" not in header
    assert 'constexpr const char* FONT_FILE_NAME = "IconFont.ttf";' in header
    assert "enum class Icon : unsigned short" in header
    assert "QChar(static_cast<unsigned short>(icon))" in header
    assert "Home = 0xE000" in header
    assert "Search = 0xE001" in header
    assert "}  // namespace Icons" in header
    assert "}  // namespace UI" in header


def test_generate_cmake_fragment_exposes_output_variables_and_target() -> None:
    icons = [
        IconData("home", "app_home", 0xE120, [], (0.0, 0.0, 100.0, 100.0)),
        IconData("search", "app_search", 0xE121, [], (0.0, 0.0, 100.0, 100.0)),
    ]
    fragment = generate_cmake_fragment(
        icons,
        FontConfig(svg_dir=Path("."), family_name="DemoIcons", header_namespace="UI::Icons"),
        Path("DemoIcons.ttc"),
        Path("demoicons.h"),
        Path("icon-codepoints.json"),
        Path("demoicons.qrc"),
    )

    assert 'set(ICONFONTER_DEMOICONS_FONT_FILE "${CMAKE_CURRENT_LIST_DIR}/DemoIcons.ttc")' in fragment
    assert 'set(ICONFONTER_DEMOICONS_HEADER_FILE "${CMAKE_CURRENT_LIST_DIR}/demoicons.h")' in fragment
    assert 'set(ICONFONTER_DEMOICONS_RESOURCE_PREFIX "/iconfonter/DemoIcons")' in fragment
    assert 'set(ICONFONTER_DEMOICONS_ICON_HOME_CODEPOINT "0xE120")' in fragment
    assert "IconFonter::DemoIcons" in fragment


def test_generate_qt_resource_embeds_font_under_iconfonter_prefix() -> None:
    qrc = generate_qt_resource(FontConfig(svg_dir=Path("."), family_name="DemoIcons", font_container="ttc"), Path("DemoIcons.ttc"))

    assert '<qresource prefix="/iconfonter/DemoIcons">' in qrc
    assert '<file alias="DemoIcons.ttc">DemoIcons.ttc</file>' in qrc
