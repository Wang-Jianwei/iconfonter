from __future__ import annotations

import base64
import html
import re
from pathlib import Path

from iconfonter.config import FontConfig, IconData


def generate_cpp_header(icons: list[IconData], config: FontConfig) -> str:
    lines = [
        "#pragma once",
        "",
        "#include <QString>",
        "#include <QChar>",
        "",
        f"namespace {config.header_namespace} {{",
        "",
        f'constexpr const char* FONT_FAMILY = "{config.family_name}";',
        "",
        "enum class Icon : char32_t {",
    ]

    for index, icon in enumerate(icons):
        enum_name = _to_pascal_case(icon.glyph_name)
        comma = "," if index < len(icons) - 1 else ""
        lines.append(f"    {enum_name} = 0x{icon.codepoint:04X}{comma}")

    lines.extend(
        [
            "};",
            "",
            "inline QString iconText(Icon icon) {",
            "    return QString(QChar(static_cast<char16_t>(icon)));",
            "}",
            "",
            f"}}  // namespace {config.header_namespace}",
            "",
        ]
    )
    return "\n".join(lines)


def generate_html_preview(icons: list[IconData], config: FontConfig, ttf_path: Path) -> str:
    font_base64 = base64.b64encode(ttf_path.read_bytes()).decode("ascii")
    cards = "\n".join(
        _preview_card(icon)
        for icon in icons
    )
    return f"""<!DOCTYPE html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>{html.escape(config.family_name)} Preview</title>
  <style>
    @font-face {{
      font-family: '{html.escape(config.family_name)}';
      src: url(data:font/ttf;base64,{font_base64}) format('truetype');
    }}
    body {{
      margin: 0;
      font-family: 'Segoe UI', sans-serif;
      background: linear-gradient(160deg, #f6f3ec, #e7eef4);
      color: #1c2a33;
    }}
    main {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 32px 20px 48px;
    }}
    h1 {{
      margin: 0 0 12px;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 16px;
      margin-top: 24px;
    }}
    .card {{
      border-radius: 18px;
      padding: 18px;
      background: rgba(255, 255, 255, 0.72);
      box-shadow: 0 8px 24px rgba(19, 38, 54, 0.08);
      backdrop-filter: blur(8px);
    }}
    .glyph {{
      font-family: '{html.escape(config.family_name)}';
      font-size: 40px;
      line-height: 1;
      margin-bottom: 12px;
    }}
    .name {{
      font-weight: 700;
    }}
    .meta {{
      margin-top: 6px;
      font-size: 12px;
      color: #55656f;
    }}
  </style>
</head>
<body>
  <main>
    <h1>{html.escape(config.family_name)}</h1>
    <p>{len(icons)} icons mapped into BMP PUA.</p>
    <section class=\"grid\">{cards}</section>
  </main>
</body>
</html>
"""


def _preview_card(icon: IconData) -> str:
    codepoint = f"{icon.codepoint:04X}"
    return (
        "<article class=\"card\">"
        f"<div class=\"glyph\">&#x{codepoint};</div>"
        f"<div class=\"name\">{html.escape(icon.glyph_name)}</div>"
        f"<div class=\"meta\">U+{codepoint}</div>"
        "</article>"
    )


def _to_pascal_case(name: str) -> str:
    parts = [part for part in re.split(r"[^0-9A-Za-z]+", name) if part]
    if not parts:
        return "Icon"
    transformed = "".join(part[:1].upper() + part[1:] for part in parts)
    if transformed[0].isdigit():
        return f"Icon{transformed}"
    return transformed
