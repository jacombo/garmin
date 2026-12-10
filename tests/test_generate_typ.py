"""Unit tests for scripts/generate_typ.py."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.helpers import ensure_scripts_on_path

ensure_scripts_on_path()
import generate_typ  # noqa: E402


class TestPoiDefinitions(unittest.TestCase):
    def test_poi_defs_have_valid_18x18_grids_and_colors(self) -> None:
        all_pois = [*generate_typ.POI_DEFS, *generate_typ.GRAVEL_POI_DEFS]
        self.assertEqual(len(generate_typ.POI_DEFS), 9)
        self.assertEqual(len(generate_typ.GRAVEL_POI_DEFS), 2)
        seen_types: set[str] = set()
        for poi in all_pois:
            with self.subTest(poi=poi["label"]):
                self.assertRegex(poi["type"], r"^0x[0-9a-fA-F]{4}$")
                self.assertNotIn(poi["type"], seen_types)
                seen_types.add(poi["type"])

                grid = poi["grid"]
                self.assertEqual(len(grid), 18)
                allowed_chars = {".", "w", "k", *poi["colors"].keys()}
                for row in grid:
                    self.assertEqual(len(row), 18)
                    self.assertTrue(set(row).issubset(allowed_chars))

                for color in poi["colors"].values():
                    self.assertRegex(color, r"^#[0-9a-fA-F]{6}$")

    def test_render_poi_block_includes_header_palette_and_rows(self) -> None:
        poi = generate_typ.POI_DEFS[0]
        block = generate_typ._render_poi_block(poi)
        lines = block.splitlines()
        self.assertEqual(lines[0], "[_point]")
        self.assertEqual(lines[1], f"Type={poi['type']}")
        self.assertEqual(lines[2], f"String1=0x04,{poi['label']}")
        self.assertTrue(lines[3].startswith('DayXpm="18 18 '))
        self.assertTrue(lines[3].endswith(' 1"'))
        self.assertEqual(lines[-1], "[end]")
        self.assertIn('". c none"', block)
        self.assertIn('"w c #f8fcf8"', block)
        self.assertIn('"k c #000000"', block)


class TestOffsetRouteLine(unittest.TestCase):
    def test_top_offset_places_route_in_first_four_rows(self) -> None:
        block = generate_typ._offset_route_line("0x10f01", "Cervena", "#8c0000", "#c90000", side="top")
        rows = [line.strip('"') for line in block.splitlines() if line.startswith('"') and len(line) == 34]
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0], "b" * 32)
        self.assertEqual(rows[1], "f" * 32)
        self.assertEqual(rows[2], "f" * 32)
        self.assertEqual(rows[3], "b" * 32)
        for empty_row in rows[4:]:
            self.assertEqual(empty_row, " " * 32)

    def test_bottom_offset_places_route_in_last_four_rows(self) -> None:
        block = generate_typ._offset_route_line("0x10f05", "Cyklotrasa", "#a5338b", "#ec49c7", side="bottom")
        rows = [line.strip('"') for line in block.splitlines() if line.startswith('"') and len(line) == 34]
        self.assertEqual(len(rows), 10)
        for empty_row in rows[:6]:
            self.assertEqual(empty_row, " " * 32)
        self.assertEqual(rows[6], "b" * 32)
        self.assertEqual(rows[7], "f" * 32)
        self.assertEqual(rows[8], "f" * 32)
        self.assertEqual(rows[9], "b" * 32)

    def test_phased_hiking_offsets_do_not_overlap(self) -> None:
        occupied_per_phase: list[set[int]] = []
        for phase in (0, 8, 16, 24):
            block = generate_typ._offset_route_line("0x10f01", "Test", "#8c0000", "#c90000", side="top", phase=phase)
            rows = [line.strip('"') for line in block.splitlines() if line.startswith('"') and len(line) == 34]
            self.assertEqual(len(rows), 10)
            cols = {idx for idx, ch in enumerate(rows[0]) if ch != " "}
            self.assertEqual(len(cols), 8)
            occupied_per_phase.append(cols)

        union_all = set().union(*occupied_per_phase)
        self.assertEqual(len(union_all), 32)


class TestBuildTypText(unittest.TestCase):
    def test_id_section_and_balanced_blocks(self) -> None:
        for variant in ("mtb", "road", "gravel", "mtb_lite", "road_lite", "gravel_lite"):
            with self.subTest(variant=variant):
                text = generate_typ.build_typ_text(variant, family_id=6311, product_id=2, code_page=65001)
                self.assertIn("[_id]\nProductCode=2\nFID=6311\nCodePage=65001\n[end]", text)

                opens = len(re.findall(r"^\[_(?!end\b)[a-zA-Z]+\]$", text, flags=re.MULTILINE))
                ends = len(re.findall(r"^\[end\]$", text, flags=re.MULTILINE))
                self.assertEqual(opens, ends)
                self.assertGreater(opens, 20)

    def test_mtb_vs_road_differences(self) -> None:
        mtb_text = generate_typ.build_typ_text("mtb", family_id=6311)
        road_text = generate_typ.build_typ_text("road", family_id=6312)

        self.assertIn('Xpm="32 3 2 1"\n"  c none"\n"# c #333333"', mtb_text)
        self.assertIn('Xpm="32 1 2 1"\n"  c none"\n"# c #666666"', road_text)
        self.assertIn("Type=0x10f05", mtb_text)
        self.assertIn("Type=0x10f05", road_text)

        for hiking_type in ("0x10f01", "0x10f02", "0x10f03", "0x10f04"):
            self.assertIn(f"Type={hiking_type}", mtb_text)
            self.assertNotIn(f"Type={hiking_type}", road_text)

    def test_gravel_and_gravel_lite_features(self) -> None:
        gravel_text = generate_typ.build_typ_text("gravel", family_id=6313)
        lite_text = generate_typ.build_typ_text("gravel_lite", family_id=6314)

        self.assertIn("FID=6313", gravel_text)
        self.assertIn("FID=6314", lite_text)
        for token in (
            "Type=0x07",
            "Type=0x0b",
            "Type=0x0f",
            "Type=0x13",
            "Type=0x1b",
            "Type=0x2f13",
            "Type=0x2f08",
            "Type=0x6611",
            "Zpevnena sotolina (G2)",
            "Type=0x10f01",
            "Type=0x10f05",
        ):
            self.assertIn(token, gravel_text)
            self.assertIn(token, lite_text)

        self.assertIn("Type=0x06\nLineWidth=5\nBorderWidth=1\nExtendedLabels=Y\nFontStyle=NoLabel", gravel_text)

    def test_mtb_lite_and_road_lite_match_parent_typ_styling(self) -> None:
        self.assertEqual(
            generate_typ.build_typ_text("mtb", family_id=6315),
            generate_typ.build_typ_text("mtb_lite", family_id=6315),
        )
        self.assertEqual(
            generate_typ.build_typ_text("road", family_id=6316),
            generate_typ.build_typ_text("road_lite", family_id=6316),
        )

    def test_write_typ_file_and_cli_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "nested" / "gravel.txt"
            with patch.object(
                sys,
                "argv",
                ["generate_typ.py", "--variant", "gravel", "--family-id", "6313", "--product-id", "3", "--out", str(out_path)],
            ):
                rc = generate_typ.main()

            self.assertEqual(rc, 0)
            self.assertTrue(out_path.is_file())
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("FID=6313", content)
            self.assertIn("ProductCode=3", content)
            self.assertIn("CodePage=1252", content)


if __name__ == "__main__":
    unittest.main()
