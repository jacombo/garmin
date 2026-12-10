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

GRAVEL_POI_DEFS = [
    {
        "type": "0x2f13",
        "label": "Cykloservis / Pumpicka",
        "colors": {"b": "#0f766e", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbffffbbbbkw",
            "wkbbbbbffbbffbbbkw",
            "wkbbbbbffffffbbbkw",
            "wkbbbbbbffffbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbbffbbbbbbkw",
            "wkbbbbbffffbbbbbkw",
            "wkbbbbbffffbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbbbbbbbbbbbkw",
            ".wkkkkkkkkkkkkkkw.",
            "..wwwwwwwwwwwwww..",
        ],
    },
    {
        "type": "0x2f08",
        "label": "Vlakova zastavka",
        "colors": {"b": "#334155", "f": "#ffffff"},
        "grid": [
            "..wwwwwwwwwwwwww..",
            ".wkkkkkkkkkkkkkkw.",
            "wkbbbbbbbbbbbbbbkw",
            "wkbbbbffffffbbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbfffbbfffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbfbbbbbbbfbbkw",
            "wkbbbffffffffbbbkw",
            "wkbbbbffbbffbbbbkw",
            "wkbbbbfbbbbbfbbbkw",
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


def _offset_route_line(
    type_code: str,
    label: str,
    border: str,
    fill: str,
    side: str,
    phase: int | None = None,
    dash_len: int = 8,
) -> str:
    """Create a 32x10 offset line bitmap so routes sit alongside roads without hiding them."""
    if phase is None:
        border_row = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        fill_row = "ffffffffffffffffffffffffffffffff"
    else:
        border_row = "".join("b" if (i - phase) % 32 < dash_len else " " for i in range(32))
        fill_row = "".join("f" if (i - phase) % 32 < dash_len else " " for i in range(32))
    empty_row = "                                "

    # side == 'top': 4px route + 6px transparent; side == 'bottom': 6px transparent + 4px route
    if side == "top":
        rows = [border_row, fill_row, fill_row, border_row, *([empty_row] * 6)]
    else:
        rows = [*([empty_row] * 6), border_row, fill_row, fill_row, border_row]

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


def _patterned_line(type_code: str, label: str, color: str, rows: list[str]) -> str:
    height = len(rows)
    width = len(rows[0])
    return "\n".join([
        "[_line]",
        f"Type={type_code}",
        "UseOrientation=Y",
        "ExtendedLabels=Y",
        "FontStyle=NoLabel",
        f"String1=0x04,{label}",
        f'Xpm="{width} {height} 2 1"',
        '"  c none"',
        f'"# c {color}"',
        *[f'"{r}"' for r in rows],
        "[end]",
    ])


def build_typ_text(variant: str, family_id: int, product_id: int = 1, code_page: int = 1252) -> str:
    is_mtb = variant in ("mtb", "mtb_lite")
    is_gravel = variant in ("gravel", "gravel_lite")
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
    minor_font = "NoLabel" if is_gravel else "SmallFont"
    bordered_lines = [
        ("0x01", "Dalnice", 5, 2, "#98d371", "#71a558", "SmallFont"),
        ("0x02", "Silnice I. tridy", 6, 2, "#feca76", "#e8ad54", "SmallFont"),
        ("0x03", "Silnice II. a III. tridy", 6, 2, "#ffffff", "#999999", "SmallFont"),
        ("0x06", "Ostatni zpevnene cesty", 5, 1, "#ffffff", "#999999", minor_font),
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
    track_g2_color = "#7a4b20" if is_gravel else "#444444"
    track_g2_label = "Zpevnena sotolina (G2)" if is_gravel else "Nezpevnena cesta"
    solid_lines = [
        ("0x0a", track_g2_label, 3, track_g2_color, "NoLabel"),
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

    # Gravel track grades 3..5, steps, and ferries
    if is_gravel:
        sections.append(
            _patterned_line(
                "0x07",
                "Sterk / Sut (G3)",
                "#7a4b20",
                [
                    "######  ######  ######  ######  ",
                    "######  ######  ######  ######  ",
                    "######  ######  ######  ######  ",
                ],
            )
        )
        sections.append(
            _patterned_line(
                "0x0b",
                "Polnacka / Hlina (G4)",
                "#8c5a2b",
                [
                    "####    ####    ####    ####    ",
                    "####    ####    ####    ####    ",
                ],
            )
        )
        sections.append(
            _patterned_line(
                "0x0f",
                "Blato / Mekka cesta (G5)",
                "#8c5a2b",
                ["##      ##      ##      ##      "],
            )
        )
        sections.append(
            _patterned_line(
                "0x13",
                "Schody",
                "#444444",
                [
                    "##  ##  ##  ##  ##  ##  ##  ##  ",
                    "##  ##  ##  ##  ##  ##  ##  ##  ",
                    "##  ##  ##  ##  ##  ##  ##  ##  ",
                ],
            )
        )
        sections.append(
            _patterned_line(
                "0x1b",
                "Privoz",
                "#0077b6",
                [
                    "#####   #####   #####   #####   ",
                    "#####   #####   #####   #####   ",
                ],
            )
        )

    # Footpath (MTB/GRAVEL vs ROAD)
    if is_mtb or is_gravel:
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

    # Marked cycle route overlay (magenta, bottom offset) - all variants
    sections.append(_offset_route_line("0x10f05", "Cyklotrasa", "#a5338b", "#ec49c7", side="bottom"))

    # Marked hiking trails (top offset) - solid in MTB, phased non-overlapping in GRAVEL
    if is_mtb:
        sections.append(_offset_route_line("0x10f01", "Cervena turisticka", "#8c0000", "#c90000", side="top"))
        sections.append(_offset_route_line("0x10f02", "Zluta turisticka", "#b27d00", "#ffb400", side="top"))
        sections.append(_offset_route_line("0x10f03", "Modra turisticka", "#011487", "#021dc1", side="top"))
        sections.append(_offset_route_line("0x10f04", "Zelena turisticka", "#276816", "#399520", side="top"))
    elif is_gravel:
        sections.append(_offset_route_line("0x10f01", "Cervena turisticka", "#8c0000", "#c90000", side="top", phase=0))
        sections.append(_offset_route_line("0x10f02", "Zluta turisticka", "#b27d00", "#ffb400", side="top", phase=8))
        sections.append(_offset_route_line("0x10f03", "Modra turisticka", "#011487", "#021dc1", side="top", phase=16))
        sections.append(_offset_route_line("0x10f04", "Zelena turisticka", "#276816", "#399520", side="top", phase=24))

    # POI icons
    for poi in POI_DEFS:
        sections.append(_render_poi_block(poi))
    if is_gravel:
        for poi in GRAVEL_POI_DEFS:
            sections.append(_render_poi_block(poi))

    # Minimal clean peak & saddle points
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
    if is_gravel:
        sections.append(
            "\n".join([
                "[_point]",
                "Type=0x6611",
                "String1=0x04,Sedlo",
                'DayXpm="7 7 2 1"',
                '"  c none"',
                '"k c #5b3a1d"',
                '"       "',
                '"k     k"',
                '"kk   kk"',
                '"kkkkkkk"',
                '" kkkkk "',
                '"       "',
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
    parser = argparse.ArgumentParser(description="Generate Cyklo TYP text file")
    parser.add_argument(
        "--variant",
        choices=["mtb", "road", "gravel", "mtb_lite", "road_lite", "gravel_lite"],
        required=True,
    )
    parser.add_argument("--family-id", type=int, required=True)
    parser.add_argument("--product-id", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_typ_file(args.out, variant=args.variant, family_id=args.family_id, product_id=args.product_id)
    print(f"Generated TYP file: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
