#!/usr/bin/env python3
"""Generate a 1200x630 Open Graph / Twitter social preview PNG using Python stdlib only."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

WIDTH = 1200
HEIGHT = 630

# Minimal 5x7 bitmap font for uppercase ASCII + digits + punctuation
FONT_5X7: dict[str, tuple[str, ...]] = {
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    "&": ("01100", "10010", "10100", "01000", "10101", "10010", "01101"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "/": ("00001", "00010", "00100", "00100", "01000", "10000", "00000"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "10010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10011", "10101", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "11110", "10001", "10001", "10001", "01110"),
}


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _fill_rect(buf: bytearray, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int]) -> None:
    x0 = max(0, x0)
    y0 = max(0, y0)
    x1 = min(WIDTH, x1)
    y1 = min(HEIGHT, y1)
    if x0 >= x1 or y0 >= y1:
        return
    span = bytes(rgb) * (x1 - x0)
    row_stride = WIDTH * 3
    for y in range(y0, y1):
        off = y * row_stride + x0 * 3
        buf[off : off + len(span)] = span


def _draw_circle(buf: bytearray, cx: int, cy: int, radius: int, rgb: tuple[int, int, int]) -> None:
    r2 = radius * radius
    col = bytes(rgb)
    row_stride = WIDTH * 3
    for dy in range(-radius, radius + 1):
        y = cy + dy
        if y < 0 or y >= HEIGHT:
            continue
        dx_max = int(math.sqrt(r2 - dy * dy))
        x0 = max(0, cx - dx_max)
        x1 = min(WIDTH, cx + dx_max + 1)
        if x0 < x1:
            off = y * row_stride + x0 * 3
            buf[off : off + (x1 - x0) * 3] = col * (x1 - x0)


def _draw_segment(
    buf: bytearray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    thickness: int,
    rgb: tuple[int, int, int],
) -> None:
    steps = max(1, int(math.hypot(x1 - x0, y1 - y0)))
    r = max(1, thickness // 2)
    for i in range(steps + 1):
        t = i / steps
        _draw_circle(buf, int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t), r, rgb)


def _draw_polyline(
    buf: bytearray,
    points: list[tuple[float, float]],
    thickness: int,
    rgb: tuple[int, int, int],
) -> None:
    for a, b in zip(points, points[1:]):
        _draw_segment(buf, a[0], a[1], b[0], b[1], thickness, rgb)


def _draw_text(
    buf: bytearray,
    x: int,
    y: int,
    text: str,
    scale: int,
    rgb: tuple[int, int, int],
) -> None:
    cursor_x = x
    for ch in text.upper():
        glyph = FONT_5X7.get(ch, FONT_5X7[" "])
        for row_idx, row in enumerate(glyph):
            for col_idx, bit in enumerate(row):
                if bit == "1":
                    px = cursor_x + col_idx * scale
                    py = y + row_idx * scale
                    _fill_rect(buf, px, py, px + scale, py + scale, rgb)
        cursor_x += 6 * scale


def render_og_png_bytes() -> bytes:
    """Render a crisp 1200x630 social preview card PNG as bytes."""
    buf = bytearray(WIDTH * HEIGHT * 3)
    # Vertical dark-green background gradient
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        r = int(20 - 5 * t)
        g = int(31 - 11 * t)
        b = int(23 - 6 * t)
        row_off = y * WIDTH * 3
        buf[row_off : row_off + WIDTH * 3] = bytes((r, g, b)) * WIDTH

    # Outer subtle border frame
    border = (43, 58, 49)
    _fill_rect(buf, 36, 36, WIDTH - 36, 38, border)
    _fill_rect(buf, 36, HEIGHT - 38, WIDTH - 36, HEIGHT - 36, border)
    _fill_rect(buf, 36, 36, 38, HEIGHT - 36, border)
    _fill_rect(buf, WIDTH - 38, 36, WIDTH - 36, HEIGHT - 36, border)

    # Top eyebrow pill
    _fill_rect(buf, 84, 96, 408, 138, (28, 56, 37))
    _draw_text(buf, 106, 107, "GARMIN EDGE & BASECAMP", 2, (63, 185, 80))

    # Main headline & subtitle
    _draw_text(buf, 84, 178, "CYKLO MAPY", 9, (238, 243, 239))
    _draw_text(buf, 86, 266, "OPENSTREETMAP + DEM", 4, (158, 176, 163))

    # Variant badges on left side
    badges = [
        ("MTB", (26, 61, 35), (183, 245, 190)),
        ("ROAD", (64, 29, 57), (251, 208, 241)),
        ("GRAVEL", (66, 48, 21), (253, 225, 180)),
        ("LITE", (22, 55, 72), (186, 230, 253)),
    ]
    bx = 84
    for label, bg_col, fg_col in badges:
        bw = len(label) * 18 + 34
        _fill_rect(buf, bx, 352, bx + bw, 402, bg_col)
        _draw_text(buf, bx + 17, 367, label, 3, fg_col)
        bx += bw + 14

    _draw_text(buf, 86, 456, "VRSTEVNICE  +  POVRCHY CEST", 3, (254, 202, 118))
    _draw_text(buf, 86, 502, "DENNE AKTUALIZOVANE", 3, (158, 176, 163))

    # Right-side Garmin Edge stylized map preview card
    mx0, my0, mx1, my1 = 700, 88, 1116, 542
    _fill_rect(buf, mx0 - 6, my0 - 6, mx1 + 6, my1 + 6, (43, 58, 49))
    _fill_rect(buf, mx0, my0, mx1, my1, (248, 252, 200))  # Cream Garmin background #f8fcc8

    # Forests (#48fc10 -> toned clean green for preview) & fields (#ffff6a)
    _fill_rect(buf, mx0 + 24, my0 + 28, mx0 + 190, my0 + 190, (124, 236, 92))
    _fill_rect(buf, mx0 + 230, my0 + 240, mx1 - 24, my1 - 36, (124, 236, 92))
    _fill_rect(buf, mx0 + 36, my0 + 260, mx0 + 175, my1 - 40, (255, 255, 130))

    # River (#55a4e0)
    _draw_polyline(
        buf,
        [(mx0 + 20, my0 + 215), (mx0 + 170, my0 + 195), (mx0 + 295, my0 + 130), (mx1 - 15, my0 + 95)],
        8,
        (85, 164, 224),
    )

    # Subtle contour lines (#999999)
    _draw_polyline(buf, [(mx0 + 195, my0 + 40), (mx0 + 275, my0 + 90), (mx0 + 365, my0 + 55)], 2, (165, 165, 155))
    _draw_polyline(buf, [(mx0 + 210, my0 + 320), (mx0 + 305, my0 + 295), (mx0 + 395, my0 + 355)], 2, (165, 165, 155))

    # Primary road (#feca76) and gravel track (#7a4b20)
    _draw_polyline(buf, [(mx0 + 20, my1 - 60), (mx0 + 185, my0 + 260), (mx1 - 20, my0 + 210)], 10, (232, 173, 84))
    _draw_polyline(buf, [(mx0 + 20, my1 - 60), (mx0 + 185, my0 + 260), (mx1 - 20, my0 + 210)], 6, (254, 202, 118))
    _draw_polyline(buf, [(mx0 + 80, my0 + 40), (mx0 + 185, my0 + 260), (mx0 + 310, my1 - 30)], 5, (122, 75, 32))

    # Cycle route (#ec49c7) & red hiking highlight (#c90000)
    _draw_polyline(buf, [(mx0 + 24, my0 + 120), (mx0 + 185, my0 + 260), (mx1 - 24, my0 + 320)], 8, (236, 73, 199))
    _draw_polyline(buf, [(mx0 + 185, my0 + 260), (mx0 + 290, my0 + 165), (mx1 - 30, my0 + 170)], 6, (201, 0, 0))

    # POI markers
    _draw_circle(buf, mx0 + 185, my0 + 260, 12, (0, 0, 0))
    _draw_circle(buf, mx0 + 185, my0 + 260, 9, (8, 96, 216))
    _draw_circle(buf, mx0 + 310, my0 + 165, 12, (0, 0, 0))
    _draw_circle(buf, mx0 + 310, my0 + 165, 9, (15, 118, 110))

    # Compress RGB scanlines with PNG filter type 0
    row_bytes = WIDTH * 3
    raw = bytearray((row_bytes + 1) * HEIGHT)
    for y in range(HEIGHT):
        src_off = y * row_bytes
        dst_off = y * (row_bytes + 1)
        raw[dst_off] = 0
        raw[dst_off + 1 : dst_off + 1 + row_bytes] = buf[src_off : src_off + row_bytes]

    ihdr = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"".join([
        b"\x89PNG\r\n\x1a\n",
        _png_chunk(b"IHDR", ihdr),
        _png_chunk(b"IDAT", idat),
        _png_chunk(b"IEND", b""),
    ])


def write_og_png(path: Path) -> Path:
    data = render_og_png_bytes()
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path


def _point_in_polygon(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_intersect = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < x_intersect:
                inside = not inside
    return inside


def _dist_to_quad_bezier(
    x: float,
    y: float,
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    steps: int = 32,
) -> float:
    min_d2 = float("inf")
    prev_x, prev_y = p0
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        cx = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        cy = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        vx, vy = cx - prev_x, cy - prev_y
        wx, wy = x - prev_x, y - prev_y
        seg_len2 = vx * vx + vy * vy
        proj = 0.0 if seg_len2 == 0.0 else max(0.0, min(1.0, (wx * vx + wy * vy) / seg_len2))
        dx = x - (prev_x + proj * vx)
        dy = y - (prev_y + proj * vy)
        d2 = dx * dx + dy * dy
        if d2 < min_d2:
            min_d2 = d2
        prev_x, prev_y = cx, cy
    return math.sqrt(min_d2)


def _render_favicon_png_bytes(size: int) -> bytes:
    """Render an RGBA PNG favicon matching the SVG motif (dark card, green ridge, magenta trail)."""
    mountain = [(12.0, 46.0), (26.0, 22.0), (38.0, 36.0), (46.0, 26.0), (52.0, 46.0)]
    bg = (23, 31, 26)
    green = (63, 185, 80)
    magenta = (236, 73, 199)
    half = 32.0
    box_half = half - 14.0  # rx=14 on 64x64 viewBox

    raw = bytearray((size * 4 + 1) * size)
    for py in range(size):
        row_off = py * (size * 4 + 1)
        raw[row_off] = 0
        for px in range(size):
            r_sum = g_sum = b_sum = a_sum = 0
            # 2x2 subpixel supersampling for smooth rounded corners and edges
            for sy in (0.25, 0.75):
                for sx in (0.25, 0.75):
                    vx = ((px + sx) / size) * 64.0
                    vy = ((py + sy) / size) * 64.0
                    qx = max(abs(vx - half) - box_half, 0.0)
                    qy = max(abs(vy - half) - box_half, 0.0)
                    if math.hypot(qx, qy) > 14.0:
                        continue
                    a_sum += 255
                    if _dist_to_quad_bezier(vx, vy, (12.0, 48.0), (32.0, 34.0), (52.0, 20.0)) <= 2.3:
                        col = magenta
                    elif _point_in_polygon(vx, vy, mountain):
                        col = green
                    else:
                        col = bg
                    r_sum += col[0]
                    g_sum += col[1]
                    b_sum += col[2]
            pix_off = row_off + 1 + px * 4
            if a_sum == 0:
                raw[pix_off : pix_off + 4] = b"\x00\x00\x00\x00"
            else:
                # Blend covered subpixels evenly
                alpha = a_sum // 4
                samples_hit = a_sum // 255
                raw[pix_off] = r_sum // samples_hit
                raw[pix_off + 1] = g_sum // samples_hit
                raw[pix_off + 2] = b_sum // samples_hit
                raw[pix_off + 3] = alpha

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return b"".join([
        b"\x89PNG\r\n\x1a\n",
        _png_chunk(b"IHDR", ihdr),
        _png_chunk(b"IDAT", idat),
        _png_chunk(b"IEND", b""),
    ])


def render_favicon_ico_bytes(sizes: tuple[int, ...] = (16, 32, 48)) -> bytes:
    """Build a multi-resolution ICO file wrapping RGBA PNG icons."""
    pngs = [(sz, _render_favicon_png_bytes(sz)) for sz in sizes]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries = []
    for sz, data in pngs:
        dim = sz if sz < 256 else 0
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    return header + b"".join(entries) + b"".join(data for _, data in pngs)


def write_favicon_ico(path: Path) -> Path:
    data = render_favicon_ico_bytes()
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path
