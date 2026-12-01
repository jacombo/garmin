#!/usr/bin/env python3
"""Generate mkgmap-compatible Garmin TYP text files matching BezPodpory PRO styling."""

from __future__ import annotations

import argparse
from pathlib import Path

# 18x18 pixel-art POI icons:
# '.' = none (transparent), 'w' = #f8fcf8 (halo), 'k' = #000000 (border/symbol),
# 'b' = fill color, 's' = secondary highlight, 'f' = foreground symbol (#ffffff or #000000)
POI_DEFS = [
    {
        "type": "0x5000",
        "label": "Pramen / Pitna voda",
        "colors": {"b": "#0860d8", "f": "#ffffff", "s": "#88c8f8"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbffffbbbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbffffffffffbbkw",
            "wkbbffsfffffffbbkw",
            "wkbbffsfffffffbbkw",
            "wkbbbffsfffffbbbkw",
            "wkbbbfffssfffbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2e02",
        "label": "Obchod",
        "colors": {"b": "#e86000", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbfffkw",
            "wkbbffffffffffbbkw",
            "wkbbffbfbbfbbfbbkw",
            "wkbbffbfbbfbbfbbkw",
            "wkbbffffffffffbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbbbbbffbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbffbbffbbbbkw",
            "wkbbbbffbbffbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2a02",
        "label": "Obcerstveni",
        "colors": {"b": "#904810", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffbfbffbfffkw",
            "wkbbbffbfbffbfbbkw",
            "wkbbbffbfbffbfbbkw",
            "wkbbbffbfbffbfbbkw",
            "wkbbbffbfbffbfffkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2b01",
        "label": "Ubytovani",
        "colors": {"b": "#8030b0", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbffbbbbbbbbbbkw",
            "wkbbffbbbbbbbbbbkw",
            "wkbbffbffbbbbbbbkw",
            "wkbbffbffbffffffkw",
            "wkbbffffffffffffkw",
            "wkbbffffffffffffkw",
            "wkbbffffffffffffkw",
            "wkbbffbbbbbbbbffkw",
            "wkbbffbbbbbbbbffkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2b03",
        "label": "Pristresek",
        "colors": {"b": "#587020", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbffffbbbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbffffffffffbbkw",
            "wkbbfffbbbbfffbbkw",
            "wkbbfffbbbbfffbbkw",
            "wkbbfffbffbfffbbkw",
            "wkbbfffbbbbfffbbkw",
            "wkbbfffbbbbfffbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x4e00",
        "label": "WC",
        "colors": {"b": "#586068", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbffbbffbbffffkw",
            "wkbbffbbffbbffbbkw",
            "wkbbffbbffbbffbbkw",
            "wkbbffffffbbffbbkw",
            "wkbbffffffbbffbbkw",
            "wkbbffffffbbffbbkw",
            "wkbbffbbffbbffbbkw",
            "wkbbffbbffbbffbbkw",
            "wkbbffbbffbbffffkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2e05",
        "label": "Lekarna",
        "colors": {"b": "#08a038", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2f06",
        "label": "Bankomat",
        "colors": {"b": "#007880", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbfffbbffbbbbkw",
            "wkbbbfffffbbbbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbbbbfffffbbbkw",
            "wkbbbffbfffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2f16",
        "label": "Nabijeni elektrokol",
        "colors": {"b": "#f8d000", "f": "#000000"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbffffbbbkw",
            "wkbbbbbbffffbbbbkw",
            "wkbbbbbffffbbbbbkw",
            "wkbbbbffffbbbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbbbbffffbbbkw",
            "wkbbbbbbffffbbbbkw",
            "wkbbbbbffffbbbbbkw",
            "wkbbbbffffbbbbbbkw",
            "wkbbbffffbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
]


def _render_poi_block(poi: dict) -> str:
    grid = poi["grid"]
    height = len(grid)
    width = len(grid[0])
    palette = {
        ".": "none",
        "w": "#f8fcf8",
        "k": "#000000",
        **poi["colors"],
    }
    used_chars = []
    for row in grid:
        for ch in row:
            if ch not in used_chars:
                used_chars.append(ch)

    lines = [
        "[_point]",
        f"Type={poi['type']}",
        f"String1=0x04,{poi['label']}",
        f'DayXpm="{width} {height} {len(used_chars)} 1"',
    ]
    for ch in used_chars:
        lines.append(f'"{ch} c {palette[ch]}"')
    for row in grid:
        lines.append(f'"{row}"')
    lines.append("[end]")
    return "\n".join(lines)


def _offset_route_line(type_code: str, label: str, border: str, fill: str, side: str) -> str:
    """Create a 32x10 offset line bitmap so routes sit alongside roads without hiding them."""
    # side == 'top': 4px route + 6px transparent; side == 'bottom': 6px transparent + 4px route
    if side == "top":
        rows = [
            "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "ffffffffffffffffffffffffffffffff",
            "ffffffffffffffffffffffffffffffff",
            "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "                                ",
            "                                ",
            "                                ",
            "                                ",
            "                                ",
            "                                ",
        ]
    else:
        rows = [
            "                                ",
            "                                ",
            "                                ",
            "                                ",
            "                                ",
            "                                ",
            "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "ffffffffffffffffffffffffffffffff",
            "ffffffffffffffffffffffffffffffff",
            "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        ]

    return "\n".join([
        "[_line]",
        f"Type={type_code}",
        "UseOrientation=Y",
        "ExtendedLabels=Y",
        "FontStyle=NoLabel",
        f"String1=0x04,{label}",
        'Xpm="32 10 3 1"',
        '"  c none"',
        f'"b c {border}"',
        f'"f c {fill}"',
        *[f'"{r}"' for r in rows],
        "[end]",
    ])


def build_typ_text(variant: str, family_id: int, product_id: int = 1, code_page: int = 1252) -> str:
    is_mtb = variant == "mtb"
    sections: list[str] = []

    sections.append(
        "\n".join([
            "[_id]",
            f"ProductCode={product_id}",
            f"FID={family_id}",
            f"CodePage={code_page}",
            "[end]",
        ])
    )

    # Draw order for polygons (1 = lowest)
    draw_order = [
        "[_drawOrder]",
        "Type=0x4b,1",
        "Type=0x4e,2",
        "Type=0x50,3",
        "Type=0x02,4",
        "Type=0x13,5",
        "Type=0x3c,6",
        "Type=0x32,6",
        "[end]",
    ]
    sections.append("\n".join(draw_order))

    polygons = [
        ("0x4b", "Pozadi", "#f8fcc8"),
        ("0x4e", "Pole", "#ffff6a"),
        ("0x50", "Les", "#48fc10"),
        ("0x02", "Zastavba", "#d5d5d5"),
        ("0x13", "Budova", "#d5d5d5"),
        ("0x3c", "Vodni plocha", "#55a4e0"),
        ("0x32", "More", "#55a4e0"),
    ]
    for ptype, plabel, pcolor in polygons:
        sections.append(
            "\n".join([
                "[_polygon]",
                f"Type={ptype}",
                f"String1=0x04,{plabel}",
                "ExtendedLabels=Y",
                "FontStyle=NoLabel",
                'Xpm="0 0 1 0"',
                f'"1 c {pcolor}"',
                "[end]",
            ])
        )

    # Solid bordered roads
    bordered_lines = [
        ("0x01", "Dalnice", 5, 2, "#98d371", "#71a558", "SmallFont"),
        ("0x02", "Silnice I. tridy", 6, 2, "#feca76", "#e8ad54", "SmallFont"),
        ("0x03", "Silnice II. a III. tridy", 6, 2, "#ffffff", "#999999", "SmallFont"),
        ("0x06", "Ostatni zpevnene cesty", 5, 1, "#ffffff", "#999999", "SmallFont"),
        ("0x0d", "Zpevnena pesina", 2, 1, "#ffffff", "#999999", "NoLabel"),
    ]
    for ltype, llabel, lw, bw, fill, border, font in bordered_lines:
        sections.append(
            "\n".join([
                "[_line]",
                f"Type={ltype}",
                f"LineWidth={lw}",
                f"BorderWidth={bw}",
                "ExtendedLabels=Y",
                f"FontStyle={font}",
                f"String1=0x04,{llabel}",
                'Xpm="0 0 2 0"',
                f'"1 c {fill}"',
                f'"2 c {border}"',
                "[end]",
            ])
        )

    # Solid single-color lines
    solid_lines = [
        ("0x0a", "Nezpevnena cesta", 3, "#444444", "NoLabel"),
        ("0x18", "Vodni tok", 1, "#55a4e0", "NoLabel"),
        ("0x20", "Vrstevnice", 1, "#999999", "NoLabel"),
        ("0x21", "Vrstevnice 100m", 1, "#888888", "SmallFont"),
        ("0x22", "Vrstevnice 200m", 2, "#777777", "SmallFont"),
    ]
    for ltype, llabel, lw, color, font in solid_lines:
        sections.append(
            "\n".join([
                "[_line]",
                f"Type={ltype}",
                f"LineWidth={lw}",
                "ExtendedLabels=Y",
                f"FontStyle={font}",
                f"String1=0x04,{llabel}",
                'Xpm="0 0 1 0"',
                f'"1 c {color}"',
                "[end]",
            ])
        )

    # Footpath (MTB vs ROAD)
    if is_mtb:
        sections.append(
            "\n".join([
                "[_line]",
                "Type=0x16",
                "UseOrientation=Y",
                "ExtendedLabels=Y",
                "FontStyle=NoLabel",
                "String1=0x04,Pesina",
                'Xpm="32 3 2 1"',
                '"  c none"',
                '"# c #333333"',
                '"####    ####    ####    ####    "',
                '"####    ####    ####    ####    "',
                '"####    ####    ####    ####    "',
                "[end]",
            ])
        )
    else:
        sections.append(
            "\n".join([
                "[_line]",
                "Type=0x16",
                "UseOrientation=Y",
                "ExtendedLabels=Y",
                "FontStyle=NoLabel",
                "String1=0x04,Pesina",
                'Xpm="32 1 2 1"',
                '"  c none"',
                '"# c #666666"',
                '"###     ###     ###     ###     "',
                "[end]",
            ])
        )

    # Railway (#7b3000)
    sections.append(
        "\n".join([
            "[_line]",
            "Type=0x14",
            "UseOrientation=Y",
            "ExtendedLabels=Y",
            "FontStyle=NoLabel",
            "String1=0x04,Zeleznice",
            'Xpm="32 4 2 1"',
            '"  c none"',
            '"# c #7b3000"',
            '"#####   #####   #####   #####   "',
            '"################################"',
            '"################################"',
            '"#####   #####   #####   #####   "',
            "[end]",
        ])
    )

    # Intermittent stream
    sections.append(
        "\n".join([
            "[_line]",
            "Type=0x26",
            "UseOrientation=Y",
            "ExtendedLabels=Y",
            "FontStyle=NoLabel",
            "String1=0x04,Obcasny vodni tok",
            'Xpm="32 1 2 1"',
            '"  c none"',
            '"# c #55a4e0"',
            '"####    ####    ####    ####    "',
            "[end]",
        ])
    )

    # Power line (used in MTB style)
    sections.append(
        "\n".join([
            "[_line]",
            "Type=0x29",
            "UseOrientation=Y",
            "ExtendedLabels=Y",
            "FontStyle=NoLabel",
            "String1=0x04,Elektricke vedeni",
            'Xpm="32 1 2 1"',
            '"  c none"',
            '"# c #808080"',
            '"###   ###   ###   ###   ###   ##"',
            "[end]",
        ])
    )

    # Marked cycle route overlay (magenta, bottom offset) - both MTB and ROAD
    sections.append(_offset_route_line("0x10f05", "Cyklotrasa", "#a5338b", "#ec49c7", side="bottom"))

    # Marked hiking trails (top offset) - rendered in MTB
    if is_mtb:
        sections.append(_offset_route_line("0x10f01", "Cervena turisticka", "#8c0000", "#c90000", side="top"))
        sections.append(_offset_route_line("0x10f02", "Zluta turisticka", "#b27d00", "#ffb400", side="top"))
        sections.append(_offset_route_line("0x10f03", "Modra turisticka", "#011487", "#021dc1", side="top"))
        sections.append(_offset_route_line("0x10f04", "Zelena turisticka", "#276816", "#399520", side="top"))

    # POI icons
    for poi in POI_DEFS:
        sections.append(_render_poi_block(poi))

    # Minimal clean peak & settlement points
    sections.append(
        "\n".join([
            "[_point]",
            "Type=0x6616",
            "String1=0x04,Vrchol",
            'DayXpm="7 7 2 1"',
            '"  c none"',
            '"k c #333333"',
            '"   k   "',
            '"  kkk  "',
            '"  kkk  "',
            '" kkkkk "',
            '" kkkkk "',
            '"kkkkkkk"',
            '"       "',
            "[end]",
        ])
    )

    return "\n\n".join(sections) + "\n"


def write_typ_file(out_path: Path, variant: str, family_id: int, product_id: int = 1, code_page: int = 1252) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    content = build_typ_text(variant=variant, family_id=family_id, product_id=product_id, code_page=code_page)
    out_path.write_text(content, encoding="utf-8")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate CykloPRO TYP text file")
    parser.add_argument("--variant", choices=["mtb", "road"], required=True)
    parser.add_argument("--family-id", type=int, required=True)
    parser.add_argument("--product-id", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_typ_file(args.out, variant=args.variant, family_id=args.family_id, product_id=args.product_id)
    print(f"Generated TYP file: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
