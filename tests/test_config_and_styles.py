"""Tests validating config/regions.json and mkgmap styles consistency."""

from __future__ import annotations

import json
import re
import unittest

from tests.helpers import CONFIG_PATH, STYLES_DIR, ensure_scripts_on_path

ensure_scripts_on_path()
import generate_typ  # noqa: E402


class TestRegionsConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.regions = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    def test_regions_not_empty_and_required_keys_present(self) -> None:
        self.assertGreater(len(self.regions), 0)
        required = {
            "name",
            "display_name",
            "geofabrik",
            "neighbors",
            "default_buffer_km",
            "family_id_base",
            "map_id_base",
            "coastal",
        }
        for key, cfg in self.regions.items():
            with self.subTest(region=key):
                self.assertRegex(key, r"^[a-z]{2,4}$")
                self.assertTrue(required.issubset(cfg.keys()))
                self.assertIsInstance(cfg["name"], str)
                self.assertIsInstance(cfg["display_name"], str)
                self.assertIsInstance(cfg["geofabrik"], str)
                self.assertIn("/", cfg["geofabrik"])
                self.assertIsInstance(cfg["neighbors"], list)
                self.assertIsInstance(cfg["default_buffer_km"], int)
                self.assertGreaterEqual(cfg["default_buffer_km"], 0)
                self.assertIsInstance(cfg["coastal"], bool)
                if "geofabrik_sources" in cfg:
                    self.assertIsInstance(cfg["geofabrik_sources"], list)
                    self.assertGreater(len(cfg["geofabrik_sources"]), 1)
                    for src in cfg["geofabrik_sources"]:
                        self.assertIn("/", src)

    def test_multi_country_regions_present(self) -> None:
        self.assertIn("czsk", self.regions)
        self.assertIn("ce", self.regions)
        self.assertEqual(self.regions["czsk"]["default_buffer_km"], 50)
        self.assertGreater(len(self.regions["ce"]["geofabrik_sources"]), 5)

    def test_family_and_map_ids_are_unique_and_non_overlapping(self) -> None:
        family_ids: set[int] = set()
        map_prefixes: set[int] = set()
        for key, cfg in self.regions.items():
            fid_base = cfg["family_id_base"]
            mid_base = cfg["map_id_base"]
            # MTB (+1), ROAD (+2), GRAVEL (+3), GRAVEL Lite (+4), MTB Lite (+5), ROAD Lite (+6)
            for offset in (1, 2, 3, 4, 5, 6):
                fid = fid_base + offset
                self.assertNotIn(fid, family_ids, f"Duplicate family ID {fid} for {key}")
                family_ids.add(fid)

                mid_prefix = mid_base + offset * 10000
                self.assertNotIn(mid_prefix, map_prefixes, f"Duplicate map ID prefix {mid_prefix} for {key}")
                map_prefixes.add(mid_prefix)


class TestStylesConsistency(unittest.TestCase):
    REQUIRED_STYLE_FILES = ("info", "version", "options", "lines", "points", "polygons", "relations")

    def test_style_directories_have_required_files(self) -> None:
        for variant in ("mtb", "road", "gravel"):
            style_dir = STYLES_DIR / variant
            self.assertTrue(style_dir.is_dir(), f"Missing style dir {style_dir}")
            for fname in self.REQUIRED_STYLE_FILES:
                path = style_dir / fname
                self.assertTrue(path.is_file(), f"Missing {path}")
                self.assertGreater(path.stat().st_size, 0, f"Empty style file {path}")
            # mkgmap ignores name-tag-list inside style options and requires it on CLI
            options_text = (style_dir / "options").read_text(encoding="utf-8")
            self.assertNotIn("name-tag-list", options_text)

    def test_custom_route_types_match_typ_definitions(self) -> None:
        mtb_typ = generate_typ.build_typ_text("mtb", family_id=6311)
        road_typ = generate_typ.build_typ_text("road", family_id=6312)
        gravel_typ = generate_typ.build_typ_text("gravel", family_id=6313)

        mtb_lines = (STYLES_DIR / "mtb" / "lines").read_text(encoding="utf-8")
        road_lines = (STYLES_DIR / "road" / "lines").read_text(encoding="utf-8")
        gravel_lines = (STYLES_DIR / "gravel" / "lines").read_text(encoding="utf-8")

        for code in ("0x10f01", "0x10f02", "0x10f03", "0x10f04", "0x10f05"):
            self.assertIn(code, mtb_lines)
            self.assertIn(f"Type={code}", mtb_typ)
            self.assertIn(code, gravel_lines)
            self.assertIn(f"Type={code}", gravel_typ)

        for code in ("0x07", "0x0a", "0x0b", "0x0f", "0x13", "0x1b"):
            self.assertIn(code, gravel_lines)
            self.assertIn(f"Type={code}", gravel_typ)

        self.assertIn("0x10f05", road_lines)
        self.assertIn("Type=0x10f05", road_typ)
        for hiking_code in ("0x10f01", "0x10f02", "0x10f03", "0x10f04"):
            self.assertNotIn(hiking_code, road_lines)
            self.assertNotIn(f"Type={hiking_code}", road_typ)

    def test_poi_and_polygon_types_used_in_styles_are_defined_in_typ(self) -> None:
        mtb_typ = generate_typ.build_typ_text("mtb", family_id=6311)
        gravel_typ = generate_typ.build_typ_text("gravel", family_id=6313)
        points_text = (STYLES_DIR / "mtb" / "points").read_text(encoding="utf-8")
        gravel_points_text = (STYLES_DIR / "gravel" / "points").read_text(encoding="utf-8")
        polygons_text = (STYLES_DIR / "mtb" / "polygons").read_text(encoding="utf-8")

        for poi in generate_typ.POI_DEFS:
            self.assertIn(poi["type"], points_text)
            self.assertIn(poi["type"], gravel_points_text)

        for poi in generate_typ.GRAVEL_POI_DEFS:
            self.assertIn(poi["type"], gravel_points_text)
            self.assertIn(f"Type={poi['type']}", gravel_typ)
        self.assertIn("0x6611", gravel_points_text)
        self.assertIn("Type=0x6611", gravel_typ)

        poly_codes = set(re.findall(r"\[(0x[0-9a-fA-F]+)\s+resolution", polygons_text))
        self.assertTrue(poly_codes)
        for code in poly_codes:
            self.assertIn(f"Type={code}", mtb_typ)
            self.assertIn(f"Type={code}", gravel_typ)


if __name__ == "__main__":
    unittest.main()
