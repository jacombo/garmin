"""Unit tests for scripts/geo_utils.py."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from tests.helpers import has_real_geo_deps, import_with_geo_stubs

HAS_REAL_GEO = has_real_geo_deps()
geo_utils = import_with_geo_stubs("geo_utils")


class TestTileNaming(unittest.TestCase):
    def test_tile_name_for_lat_lon_all_hemispheres(self) -> None:
        self.assertEqual(geo_utils.tile_name_for_lat_lon(50, 14), "N50E014")
        self.assertEqual(geo_utils.tile_name_for_lat_lon(0, 0), "N00E000")
        self.assertEqual(geo_utils.tile_name_for_lat_lon(5, 3), "N05E003")
        self.assertEqual(geo_utils.tile_name_for_lat_lon(-12, -77), "S12W077")
        self.assertEqual(geo_utils.tile_name_for_lat_lon(-1, 120), "S01E120")
        self.assertEqual(geo_utils.tile_name_for_lat_lon(45, -5), "N45W005")


class TestDownloadFile(unittest.TestCase):
    def _mock_response(self, chunks: list[bytes], status_code: int = 200) -> MagicMock:
        resp = MagicMock()
        resp.status_code = status_code
        resp.headers = {"content-length": str(sum(len(c) for c in chunks))}
        resp.iter_content.return_value = iter(chunks)
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        if status_code >= 400:
            resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status_code}")
        return resp

    def test_uses_fresh_cache_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "cached.poly"
            dest.write_text("cached", encoding="utf-8")

            with patch("geo_utils.requests.get") as get_mock:
                result = geo_utils.download_file("https://example.com/a.poly", dest, refresh=False, max_age_hours=24.0)

            self.assertEqual(result, dest)
            get_mock.assert_not_called()

    def test_downloads_when_stale_or_refresh_and_writes_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "sub" / "data.pbf"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(b"old")
            old_time = time.time() - (48 * 3600)
            os.utime(dest, (old_time, old_time))

            resp = self._mock_response([b"new-", b"data"])
            with patch("geo_utils.requests.get", return_value=resp) as get_mock:
                result = geo_utils.download_file("https://example.com/data.pbf", dest, refresh=False, max_age_hours=24.0)

            self.assertEqual(result, dest)
            get_mock.assert_called_once()
            self.assertEqual(dest.read_bytes(), b"new-data")
            self.assertFalse(dest.with_suffix(".pbf.part").exists())

            resp2 = self._mock_response([b"refreshed"])
            with patch("geo_utils.requests.get", return_value=resp2) as get_mock2:
                geo_utils.download_file("https://example.com/data.pbf", dest, refresh=True, max_age_hours=24.0)
            get_mock2.assert_called_once()
            self.assertEqual(dest.read_bytes(), b"refreshed")

    def test_raises_on_http_error_without_overwriting_existing_dest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "file.pbf"
            dest.write_bytes(b"keep-me")

            resp = self._mock_response([], status_code=404)
            with patch("geo_utils.requests.get", return_value=resp):
                with self.assertRaises(requests.HTTPError):
                    geo_utils.download_file("https://example.com/missing", dest, refresh=True)

            self.assertEqual(dest.read_bytes(), b"keep-me")

    def test_cleans_up_part_file_on_stream_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "file.pbf"
            resp = MagicMock()
            resp.headers = {"content-length": "100"}
            resp.__enter__.return_value = resp
            resp.__exit__.return_value = False

            def broken_iter(chunk_size: int = 1024):
                yield b"partial-bytes"
                raise RuntimeError("network drop")

            resp.iter_content.side_effect = broken_iter
            with patch("geo_utils.requests.get", return_value=resp):
                with self.assertRaises(RuntimeError):
                    geo_utils.download_file("https://example.com/file.pbf", dest, refresh=True)

            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_suffix(".pbf.part").exists())


class TestHgtPreparation(unittest.TestCase):
    def test_convert_geotiff_to_hgt_calls_gdal_and_cleans_intermediates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tif = tmp_path / "N50E014.tif"
            hgt = tmp_path / "N50E014.hgt"
            warped = tmp_path / "N50E014_warped.tif"
            tmp_hgt = tmp_path / "N50E014.hgt.tmp"
            tif.write_bytes(b"tif")

            calls: list[list[str]] = []

            def fake_run(cmd: list[str], check: bool = True) -> None:
                calls.append(cmd)
                if cmd[0] == "gdalwarp":
                    warped.write_bytes(b"warped")
                elif cmd[0] == "gdal_translate":
                    Path(cmd[-1]).write_bytes(b"hgt-bytes")

            with patch("geo_utils.subprocess.run", side_effect=fake_run):
                geo_utils._convert_geotiff_to_hgt(tif, hgt, lat=50, lon=14, dem_res=1)

            self.assertEqual(calls[0][0], "gdalwarp")
            self.assertIn("3601", calls[0])
            self.assertEqual(calls[1][0], "gdal_translate")
            self.assertEqual(hgt.read_bytes(), b"hgt-bytes")
            self.assertFalse(tif.exists())
            self.assertFalse(warped.exists())
            self.assertFalse(tmp_hgt.exists())

    def test_convert_geotiff_to_hgt_fallback_and_dem_res_3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tif = tmp_path / "N49E015.tif"
            hgt = tmp_path / "N49E015.hgt"
            warped = tmp_path / "N49E015_warped.tif"
            tif.write_bytes(b"tif")

            translate_count = 0

            def fake_run(cmd: list[str], check: bool = True) -> None:
                nonlocal translate_count
                if cmd[0] == "gdalwarp":
                    self.assertIn("1201", cmd)
                    warped.write_bytes(b"warped")
                elif cmd[0] == "gdal_translate":
                    translate_count += 1
                    if translate_count == 1:
                        raise subprocess.CalledProcessError(1, cmd)
                    Path(cmd[-1]).write_bytes(b"fallback-hgt")

            with patch("geo_utils.subprocess.run", side_effect=fake_run):
                geo_utils._convert_geotiff_to_hgt(tif, hgt, lat=49, lon=15, dem_res=3)

            self.assertEqual(translate_count, 2)
            self.assertEqual(hgt.read_bytes(), b"fallback-hgt")

    def test_ensure_hgt_files_prefers_local_skips_404_and_converts_downloaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hgt_dir = Path(tmp) / "hgt"
            hgt_dir.mkdir()
            (hgt_dir / "N50E014.hgt").write_bytes(b"sonny")
            (hgt_dir / "N50E015.hgt").write_bytes(b"")

            tiles = [
                (50, 14, "N50E014"),
                (50, 15, "N50E015"),
                (50, 16, "N50E016"),
            ]

            requested_urls: list[str] = []

            def fake_get(url: str, stream: bool = True, timeout: int = 120) -> MagicMock:
                requested_urls.append(url)
                resp = MagicMock()
                if "E016_00_DEM" in url:
                    resp.status_code = 404
                    return resp
                resp.status_code = 200
                resp.iter_content.return_value = iter([b"cog-data"])
                return resp

            def fake_convert(tif_path: Path, hgt_path: Path, lat: int, lon: int, dem_res: int) -> None:
                hgt_path.write_bytes(b"converted-hgt")
                (hgt_dir / f"{hgt_path.stem}.hgt.aux.xml").write_text("<aux/>", encoding="utf-8")

            with patch("geo_utils.requests.get", side_effect=fake_get) as get_mock, \
                 patch("geo_utils._convert_geotiff_to_hgt", side_effect=fake_convert):
                result = geo_utils.ensure_hgt_files(tiles, hgt_dir, dem_res=1)

            self.assertEqual(get_mock.call_count, 2)
            self.assertIn("Copernicus_DSM_COG_10_N50_00_E015_00_DEM.tif", requested_urls[0])
            self.assertEqual([p.name for p in result], ["N50E014.hgt", "N50E015.hgt"])
            self.assertFalse((hgt_dir / "N50E015.hgt.aux.xml").exists())

    def test_ensure_hgt_files_cleans_tif_on_conversion_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hgt_dir = Path(tmp) / "hgt"
            resp = MagicMock()
            resp.status_code = 200
            resp.iter_content.return_value = iter([b"cog-data"])

            with patch("geo_utils.requests.get", return_value=resp), \
                 patch("geo_utils._convert_geotiff_to_hgt", side_effect=RuntimeError("gdal failed")):
                result = geo_utils.ensure_hgt_files([(50, 14, "N50E014")], hgt_dir, dem_res=1)

            self.assertEqual(result, [])
            self.assertFalse((hgt_dir / "N50E014.tif").exists())


class TestUnionPolygons(unittest.TestCase):
    def test_union_polygons_rejects_empty_and_returns_single(self) -> None:
        with self.assertRaises(ValueError):
            geo_utils.union_polygons([])
        self.assertEqual(geo_utils.union_polygons(["only_one"]), "only_one")


@unittest.skipUnless(HAS_REAL_GEO, "shapely and pyproj are required for geometry tests")
class TestPolyAndGeometry(unittest.TestCase):
    def test_parse_and_write_poly_roundtrip_with_hole(self) -> None:
        poly_text = "\n".join([
            "test_region",
            "1",
            "   14.0   50.0",
            "   15.0   50.0",
            "   15.0   51.0",
            "   14.0   51.0",
            "   14.0   50.0",
            "END",
            "!2",
            "   14.2   50.2",
            "   14.8   50.2",
            "   14.8   50.8",
            "   14.2   50.8",
            "   14.2   50.2",
            "END",
            "END",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            poly_path = Path(tmp) / "region.poly"
            poly_path.write_text(poly_text, encoding="utf-8")
            geom = geo_utils.parse_poly(poly_path)
            self.assertAlmostEqual(geom.area, 1.0 - 0.36, places=4)

            out_poly = Path(tmp) / "out.poly"
            geo_utils.write_poly(geom, out_poly, name="roundtrip")
            geom2 = geo_utils.parse_poly(out_poly)
            self.assertAlmostEqual(geom.area, geom2.area, places=4)

    def test_parse_poly_rejects_invalid_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            short = Path(tmp) / "short.poly"
            short.write_text("header\nEND\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                geo_utils.parse_poly(short)

            no_ext = Path(tmp) / "no_ext.poly"
            no_ext.write_text("header\n!1\n 14.0 50.0\n 15.0 50.0\n 15.0 51.0\nEND\nEND\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                geo_utils.parse_poly(no_ext)

    def test_buffer_polygon_km_and_hgt_tiles(self) -> None:
        from shapely.geometry import Polygon

        square = Polygon([(14.2, 50.2), (14.8, 50.2), (14.8, 50.8), (14.2, 50.8)])
        unchanged = geo_utils.buffer_polygon_km(square, 0)
        self.assertEqual(unchanged.area, square.area)

        buffered = geo_utils.buffer_polygon_km(square, 50)
        self.assertGreater(buffered.area, square.area)

        tiles = geo_utils.get_hgt_tiles_for_polygon(square)
        self.assertEqual(tiles, [(50, 14, "N50E014")])


if __name__ == "__main__":
    unittest.main()
