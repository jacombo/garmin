"""Unit tests for scripts/generate_web.py."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.helpers import ensure_scripts_on_path

ensure_scripts_on_path()
import generate_web  # noqa: E402


class TestFormatSizeAndFileInfo(unittest.TestCase):
    def test_format_size_units(self) -> None:
        self.assertEqual(generate_web.format_size(512), "512 B")
        self.assertEqual(generate_web.format_size(1024), "1 KB")
        self.assertEqual(generate_web.format_size(2048), "2 KB")
        self.assertEqual(generate_web.format_size(5 * 1024 * 1024), "5.0 MB")
        self.assertEqual(generate_web.format_size(2 * 1024 * 1024 * 1024), "2.00 GB")

    def test_file_info_handles_missing_empty_dir_and_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            self.assertIsNone(generate_web._file_info(tmp_path / "missing.img"))
            self.assertIsNone(generate_web._file_info(tmp_path))

            empty_file = tmp_path / "empty.img"
            empty_file.write_bytes(b"")
            self.assertIsNone(generate_web._file_info(empty_file))

            valid_file = tmp_path / "cz_mtb.img"
            valid_file.write_bytes(b"x" * 2048)
            info = generate_web._file_info(valid_file)
            self.assertIsNotNone(info)
            assert info is not None
            self.assertEqual(info["filename"], "cz_mtb.img")
            self.assertEqual(info["size"], "2 KB")
            self.assertIsInstance(info["mtime"], float)
            self.assertRegex(info["date_str"], r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")


class TestResolveAllowedRegions(unittest.TestCase):
    def test_explicit_string_and_list(self) -> None:
        self.assertIsNone(generate_web.resolve_allowed_regions("all"))
        self.assertIsNone(generate_web.resolve_allowed_regions(" ALL "))
        self.assertEqual(generate_web.resolve_allowed_regions("cz, SK , at"), ["cz", "sk", "at"])
        self.assertEqual(generate_web.resolve_allowed_regions(["CZ", " at "]), ["cz", "at"])

    def test_env_var_precedence(self) -> None:
        with patch.dict(os.environ, {"WEB_REGIONS": "de,pl", "SCHEDULE_REGIONS": "cz"}, clear=False):
            self.assertEqual(generate_web.resolve_allowed_regions(None), ["de", "pl"])

        with patch.dict(os.environ, {"SCHEDULE_REGIONS": "sk,at"}, clear=False):
            os.environ.pop("WEB_REGIONS", None)
            self.assertEqual(generate_web.resolve_allowed_regions(None), ["sk", "at"])

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WEB_REGIONS", None)
            os.environ.pop("SCHEDULE_REGIONS", None)
            self.assertEqual(generate_web.resolve_allowed_regions(None), ["cz"])


class TestCollectAndRenderHtml(unittest.TestCase):
    def setUp(self) -> None:
        self.regions_cfg = {
            "cz": {"name": "Cesko", "display_name": "Cesko Cyklo", "default_buffer_km": 50},
            "at": {"name": "Rakousko & <Test>", "display_name": "Rakousko Cyklo", "default_buffer_km": 0},
            "czsk": {
                "name": "Cesko + Slovensko",
                "display_name": "CZSK Cyklo",
                "default_buffer_km": 50,
                "geofabrik_sources": ["europe/czech-republic", "europe/slovakia"],
            },
        }

    def test_collect_regions_filters_and_computes_latest_mtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            mtb = out / "cz_mtb.img"
            gravel = out / "cz_gravel.img"
            bc = out / "cz_gravel_lite_basecamp.zip"
            at_road = out / "at_road.img"
            mtb.write_bytes(b"a" * 1500)
            gravel.write_bytes(b"g" * 1800)
            bc.write_bytes(b"b" * 3000)
            at_road.write_bytes(b"c" * 1024)

            os.utime(mtb, (1_700_000_000, 1_700_000_000))
            os.utime(bc, (1_700_003_600, 1_700_003_600))

            collected = generate_web.collect_regions(self.regions_cfg, out, allowed_regions=["cz"])
            self.assertEqual(len(collected), 1)
            self.assertEqual(collected[0]["key"], "cz")
            self.assertIsNotNone(collected[0]["mtb_img"])
            self.assertIsNotNone(collected[0]["gravel_img"])
            self.assertIsNone(collected[0]["road_img"])
            self.assertIsNotNone(collected[0]["gravel_lite_bc"])

            all_collected = generate_web.collect_regions(self.regions_cfg, out, allowed_regions=None)
            self.assertEqual([r["key"] for r in all_collected], ["cz", "at"])

    def test_build_html_empty_state_and_populated_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            empty_html = generate_web.build_html(self.regions_cfg, out, regions_filter="all")
            self.assertIn("Zatím nebyly vygenerovány žádné mapy", empty_html)
            self.assertIn("Dostupné regiony: <strong>0</strong>", empty_html)

            (out / "cz_mtb.img").write_bytes(b"m" * 2048)
            (out / "cz_mtb_lite.img").write_bytes(b"ml" * 512)
            (out / "cz_gravel.img").write_bytes(b"g" * 2048)
            (out / "cz_gravel_lite.img").write_bytes(b"l" * 1024)
            (out / "czsk_gravel_basecamp.zip").write_bytes(b"z" * 4096)
            (out / "at_road.img").write_bytes(b"r" * 2048)
            (out / "at_road_lite.img").write_bytes(b"rl" * 512)

            populated = generate_web.build_html(self.regions_cfg, out, regions_filter="all")
            self.assertIn("Dostupné regiony: <strong>3</strong>", populated)
            self.assertIn("+50 km přesah", populated)
            self.assertIn("Více zemí", populated)
            self.assertIn('href="cz_mtb.img"', populated)
            self.assertIn('<span class="btn-meta">cz_mtb.img • 2 KB</span>', populated)
            self.assertIn('href="cz_mtb_lite.img"', populated)
            self.assertIn('href="cz_gravel.img"', populated)
            self.assertIn('href="cz_gravel_lite.img"', populated)
            self.assertIn('href="czsk_gravel_basecamp.zip"', populated)
            self.assertIn('<span class="btn-meta">czsk_gravel_basecamp.zip • 4 KB</span>', populated)
            self.assertIn('href="at_road.img"', populated)
            self.assertIn('href="at_road_lite.img"', populated)
            self.assertIn("Rakousko &amp; &lt;Test&gt;", populated)
            self.assertNotIn("Rakousko & <Test>", populated)
            self.assertIn("Česko (CZ) – včetně 50km pohraničního přesahu", populated)
            self.assertIn("Česko + Slovensko (CZSK) – včetně 50km pohraničního přesahu", populated)
            self.assertIn("<h1>Cyklo mapy pro Garmin Edge a BaseCamp zdarma (", populated)
            self.assertIn("Přehledové srovnání variant: MTB, ROAD, GRAVEL a Lite", populated)
            self.assertIn("Časté dotazy a kompatibilita se zařízeními Garmin", populated)
            self.assertIn("Historie úprav a zdrojová data", populated)
            self.assertNotIn("FAQPage", populated)
            self.assertNotIn("HowTo", populated)
            self.assertIn('href="https://github.com/jacombo/garmin/discussions/1"', populated)

    def test_write_sharing_page_and_cli_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "regions.json"
            out_dir = tmp_path / "output"
            cfg_path.write_text(json.dumps(self.regions_cfg), encoding="utf-8")
            out_dir.mkdir()
            (out_dir / "cz_road.img").write_bytes(b"z" * 4096)

            with patch.object(
                sys,
                "argv",
                ["generate_web.py", "--config", str(cfg_path), "--output-dir", str(out_dir), "--regions", "cz"],
            ):
                rc = generate_web.main()

            self.assertEqual(rc, 0)
            index_file = out_dir / "index.html"
            self.assertTrue(index_file.is_file())
            self.assertFalse((out_dir / ".index.html.tmp").exists())
            content = index_file.read_text(encoding="utf-8")
            self.assertIn("cz_road.img", content)
            self.assertIn('<meta name="description"', content)
            self.assertIn('<meta property="og:title"', content)
            self.assertIn('<meta name="twitter:card"', content)
            self.assertIn('<link rel="icon" href="favicon.ico" sizes="any">', content)
            self.assertIn('<link rel="icon" type="image/svg+xml"', content)
            favicon_ico = out_dir / "favicon.ico"
            self.assertTrue(favicon_ico.is_file())
            ico_bytes = favicon_ico.read_bytes()
            self.assertTrue(ico_bytes.startswith(b"\x00\x00\x01\x00\x03\x00"))
            self.assertIn(b"\x89PNG\r\n\x1a\n", ico_bytes)
            self.assertIn('application/ld+json', content)
            for shot_name in ("mtb.png", "mtb_lite.png", "road.png", "road_lite.png", "gravel.png", "gravel_lite.png"):
                self.assertTrue((out_dir / "screenshots" / shot_name).is_file())
                self.assertFalse((out_dir / "screenshots" / f".{shot_name}.tmp").exists())
                self.assertIn(f'src="screenshots/{shot_name}"', content)
            self.assertTrue((out_dir / "robots.txt").is_file())
            self.assertEqual((out_dir / "robots.txt").read_text(encoding="utf-8"), "User-agent: *\nAllow: /\n")
            self.assertFalse((out_dir / "sitemap.xml").exists())

    def test_seo_canonical_json_ld_and_sitemap_with_base_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "regions.json"
            out_dir = tmp_path / "output"
            cfg_path.write_text(json.dumps(self.regions_cfg), encoding="utf-8")
            out_dir.mkdir()
            (out_dir / "cz_gravel.img").write_bytes(b"g" * 2048)
            os.utime(out_dir / "cz_gravel.img", (1_700_000_000, 1_700_000_000))

            with patch.object(
                sys,
                "argv",
                [
                    "generate_web.py",
                    "--config", str(cfg_path),
                    "--output-dir", str(out_dir),
                    "--regions", "cz",
                    "--base-url", "https://mapy.example.cz/",
                ],
            ):
                rc = generate_web.main()

            self.assertEqual(rc, 0)
            html_text = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="index, follow, max-image-preview:large">', html_text)
            self.assertIn('<link rel="canonical" href="https://mapy.example.cz/">', html_text)
            self.assertIn('<meta property="og:url" content="https://mapy.example.cz/">', html_text)
            self.assertIn('<meta property="og:image" content="https://mapy.example.cz/og-image.png">', html_text)
            self.assertIn('<meta property="og:image:secure_url" content="https://mapy.example.cz/og-image.png">', html_text)
            self.assertIn('<meta property="og:image:width" content="1200">', html_text)
            self.assertIn('<meta property="og:image:height" content="630">', html_text)
            self.assertIn('<meta name="twitter:card" content="summary_large_image">', html_text)
            self.assertIn('<meta name="twitter:image" content="https://mapy.example.cz/og-image.png">', html_text)

            og_img = out_dir / "og-image.png"
            self.assertTrue(og_img.is_file())
            png_bytes = og_img.read_bytes()
            self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
            import struct
            w, h = struct.unpack(">II", png_bytes[16:24])
            self.assertEqual((w, h), (1200, 630))

            start = html_text.index('<script type="application/ld+json">') + len('<script type="application/ld+json">')
            end = html_text.index("</script>", start)
            ld = json.loads(html_text[start:end].replace("<\\/", "</"))
            self.assertEqual(ld["@type"], "DataCatalog")
            self.assertEqual(ld["url"], "https://mapy.example.cz/")
            self.assertEqual(ld["isPartOf"]["@type"], "WebSite")
            self.assertEqual(ld["creator"]["@type"], "Organization")
            self.assertEqual(ld["creator"]["name"], "Garmin Cyklo")
            self.assertEqual(ld["creator"]["url"], "https://mapy.example.cz/")
            self.assertEqual(len(ld["dataset"]), 1)
            self.assertTrue(ld["dataset"][0]["isAccessibleForFree"])
            self.assertEqual(ld["dataset"][0]["creator"], ld["creator"])
            self.assertEqual(ld["dataset"][0]["url"], "https://mapy.example.cz/#region-cz")
            self.assertEqual(ld["dataset"][0]["spatialCoverage"], [{"@type": "Place", "name": "Česko"}])
            self.assertEqual(ld["dataset"][0]["distribution"][0]["contentUrl"], "https://mapy.example.cz/cz_gravel.img")

            robots = (out_dir / "robots.txt").read_text(encoding="utf-8")
            self.assertIn("Sitemap: https://mapy.example.cz/sitemap.xml", robots)
            sitemap = (out_dir / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn("<loc>https://mapy.example.cz/</loc>", sitemap)
            self.assertIn("<lastmod>2023-11-14</lastmod>", sitemap)
            self.assertIn("<changefreq>daily</changefreq>", sitemap)


if __name__ == "__main__":
    unittest.main()
