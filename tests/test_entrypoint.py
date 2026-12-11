"""Unit tests for scripts/entrypoint.py."""

from __future__ import annotations

import argparse
import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.helpers import CONFIG_PATH, STYLES_DIR, import_with_geo_stubs

entrypoint = import_with_geo_stubs("entrypoint")


SAMPLE_REGION_CFG = {
    "name": "Cesko",
    "display_name": "Cesko Cyklo",
    "geofabrik": "europe/czech-republic",
    "neighbors": ["europe/slovakia", "europe/poland"],
    "default_buffer_km": 50,
    "family_id_base": 6310,
    "map_id_base": 63100000,
    "coastal": False,
}

SAMPLE_MULTI_CFG = {
    "name": "Cesko + Slovensko",
    "display_name": "CZSK Cyklo",
    "geofabrik": "europe/czech-republic",
    "geofabrik_sources": ["europe/czech-republic", "europe/slovakia"],
    "neighbors": ["europe/poland"],
    "default_buffer_km": 50,
    "family_id_base": 6400,
    "map_id_base": 64000000,
    "coastal": False,
}


class TestEntrypointHelpers(unittest.TestCase):
    def test_slugify_pbf(self) -> None:
        self.assertEqual(entrypoint.slugify_pbf("europe/czech-republic"), "europe_czech-republic")
        self.assertEqual(entrypoint.slugify_pbf("europe/germany/bayern"), "europe_germany_bayern")

    def test_load_regions_reads_project_config(self) -> None:
        with patch.object(entrypoint, "CONFIG_PATH", CONFIG_PATH):
            regions = entrypoint.load_regions()
        self.assertIn("cz", regions)
        self.assertIn("czsk", regions)
        self.assertIn("ce", regions)

    def test_resolve_variants(self) -> None:
        self.assertEqual(entrypoint.resolve_variants("both"), ["mtb", "road"])
        self.assertEqual(entrypoint.resolve_variants("lite"), ["mtb_lite", "road_lite", "gravel_lite"])
        self.assertEqual(
            entrypoint.resolve_variants("all"),
            ["mtb", "road", "gravel", "gravel_lite", "mtb_lite", "road_lite"],
        )
        self.assertEqual(entrypoint.resolve_variants("gravel, mtb_lite, gravel"), ["gravel", "mtb_lite"])
        with self.assertRaises(ValueError):
            entrypoint.resolve_variants("unknown")
        with self.assertRaises(ValueError):
            entrypoint.resolve_variants(" , ")


class TestPrepareOsmAndContours(unittest.TestCase):
    def test_prepare_osm_and_poly_without_buffer_copies_poly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            work_region = tmp_path / "work" / "at"

            def fake_download(url: str, dest: Path, refresh: bool = False, max_age_hours: float = 24.0) -> Path:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text("poly-or-pbf", encoding="utf-8")
                return dest

            cfg = {**SAMPLE_REGION_CFG, "neighbors": [], "default_buffer_km": 0}
            with patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.download_file", side_effect=fake_download), \
                 patch("entrypoint.parse_poly", return_value="geom"), \
                 patch("entrypoint.run") as run_mock:
                osm_pbf, poly_path = entrypoint.prepare_osm_and_poly("at", cfg, buffer_km=0, refresh=False, work_region=work_region)

            run_mock.assert_not_called()
            self.assertEqual(osm_pbf, data_dir / "osm" / "europe_czech-republic-latest.osm.pbf")
            self.assertTrue(poly_path.is_file())

    def test_prepare_osm_and_poly_with_buffer_clips_and_merges_neighbors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            work_region = tmp_path / "work" / "cz"

            def fake_download(url: str, dest: Path, refresh: bool = False, max_age_hours: float = 24.0) -> Path:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"pbf")
                return dest

            def fake_write_poly(_geom, poly_path: Path, name: str = "region") -> Path:
                poly_path.parent.mkdir(parents=True, exist_ok=True)
                poly_path.write_text(f"{name}\n1\n0 0\nEND\nEND\n", encoding="utf-8")
                return poly_path

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                cmds.append(cmd)
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(b"clipped-or-merged")

            with patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.download_file", side_effect=fake_download), \
                 patch("entrypoint.parse_poly", return_value="geom"), \
                 patch("entrypoint.union_polygons", return_value="geom"), \
                 patch("entrypoint.buffer_polygon_km", return_value="buf_geom") as buf_mock, \
                 patch("entrypoint.write_poly", side_effect=fake_write_poly), \
                 patch("entrypoint.run", side_effect=fake_run):
                merged, poly_path = entrypoint.prepare_osm_and_poly("cz", SAMPLE_REGION_CFG, buffer_km=50, refresh=False, work_region=work_region)

            buf_mock.assert_called_once_with("geom", 50)
            self.assertEqual(merged, work_region / "osm_merged.osm.pbf")
            self.assertTrue(merged.is_file())
            self.assertTrue(poly_path.is_file())
            self.assertEqual(len(cmds), 3)
            self.assertEqual(cmds[0][:2], ["osmium", "extract"])
            self.assertEqual(cmds[1][:2], ["osmium", "extract"])
            self.assertEqual(cmds[2][:2], ["osmium", "merge"])
            self.assertEqual(list(work_region.glob("neighbor_*.osm.pbf")), [])

    def test_prepare_osm_and_poly_low_disk_deletes_cached_pbfs_immediately(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            work_region = tmp_path / "work" / "cz"

            def fake_download(url: str, dest: Path, refresh: bool = False, max_age_hours: float = 24.0) -> Path:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"pbf")
                return dest

            def fake_write_poly(_geom, poly_path: Path, name: str = "region") -> Path:
                poly_path.parent.mkdir(parents=True, exist_ok=True)
                poly_path.write_text(f"{name}\n1\n0 0\nEND\nEND\n", encoding="utf-8")
                return poly_path

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(b"pbf")

            with patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.download_file", side_effect=fake_download), \
                 patch("entrypoint.parse_poly", return_value="geom"), \
                 patch("entrypoint.union_polygons", return_value="geom"), \
                 patch("entrypoint.buffer_polygon_km", return_value="buf_geom"), \
                 patch("entrypoint.write_poly", side_effect=fake_write_poly), \
                 patch("entrypoint.run", side_effect=fake_run):
                merged, _ = entrypoint.prepare_osm_and_poly(
                    "cz", SAMPLE_REGION_CFG, buffer_km=50, refresh=False, work_region=work_region, low_disk=True
                )

            self.assertTrue(merged.is_file())
            self.assertEqual(list((data_dir / "osm").glob("*.osm.pbf")), [])

    def test_prepare_osm_and_poly_multi_source_merges_sources_and_unions_polys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            work_region = tmp_path / "work" / "czsk"

            def fake_download(url: str, dest: Path, refresh: bool = False, max_age_hours: float = 24.0) -> Path:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"pbf")
                return dest

            def fake_write_poly(_geom, poly_path: Path, name: str = "region") -> Path:
                poly_path.parent.mkdir(parents=True, exist_ok=True)
                poly_path.write_text(f"{name}\n1\n0 0\nEND\nEND\n", encoding="utf-8")
                return poly_path

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                cmds.append(cmd)
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(b"merged")

            with patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.download_file", side_effect=fake_download), \
                 patch("entrypoint.parse_poly", side_effect=["geom_cz", "geom_sk"]), \
                 patch("entrypoint.union_polygons", return_value="union_geom") as union_mock, \
                 patch("entrypoint.buffer_polygon_km", return_value="buf_union"), \
                 patch("entrypoint.write_poly", side_effect=fake_write_poly), \
                 patch("entrypoint.run", side_effect=fake_run):
                merged, _ = entrypoint.prepare_osm_and_poly("czsk", SAMPLE_MULTI_CFG, buffer_km=50, refresh=False, work_region=work_region)

            union_mock.assert_called_once_with(["geom_cz", "geom_sk"])
            self.assertEqual(merged, work_region / "osm_merged.osm.pbf")
            # 1 neighbor extract + 1 osmium merge of 2 sources + 1 clipped neighbor
            self.assertEqual(cmds[0][:2], ["osmium", "extract"])
            self.assertEqual(cmds[1][:2], ["osmium", "merge"])
            self.assertEqual(len(cmds[1]), 8)  # osmium merge --overwrite -o out cz sk neighbor1

    def test_prepare_contours_disabled_cached_single_and_merged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            work_region = tmp_path / "work" / "cz"
            poly = tmp_path / "buffered.poly"
            poly.write_text("poly", encoding="utf-8")
            hgt = [tmp_path / "N50E014.hgt"]

            with patch.object(entrypoint, "DATA_DIR", data_dir):
                self.assertIsNone(entrypoint.prepare_contours("cz", 50, 0, hgt, poly, 2, False, work_region))
                self.assertIsNone(entrypoint.prepare_contours("cz", 50, 20, [], poly, 2, False, work_region))

                def fake_run_single(cmd: list[str], cwd: Path | None = None) -> None:
                    self.assertEqual(cmd[0], "pyhgtmap")
                    self.assertIn("--line-cat=200,100", cmd)
                    (work_region / "contours_tmp" / "ctr_1.osm.pbf").write_bytes(b"ctr")

                with patch("entrypoint.run", side_effect=fake_run_single):
                    res = entrypoint.prepare_contours("cz", 50, 20, hgt, poly, 2, False, work_region)
                self.assertIsNotNone(res)
                assert res is not None
                self.assertTrue(res.is_file())

                with patch("entrypoint.run") as run_mock:
                    res2 = entrypoint.prepare_contours("cz", 50, 20, hgt, poly, 2, False, work_region)
                run_mock.assert_not_called()
                self.assertEqual(res2, res)

                merge_cmds: list[list[str]] = []

                def fake_run_multi(cmd: list[str], cwd: Path | None = None) -> None:
                    merge_cmds.append(cmd)
                    if cmd[0] == "pyhgtmap":
                        (work_region / "contours_tmp" / "ctr_a.osm.pbf").write_bytes(b"a")
                        (work_region / "contours_tmp" / "ctr_b.osm.pbf").write_bytes(b"b")
                    elif cmd[0] == "osmium":
                        out_idx = cmd.index("-o") + 1
                        Path(cmd[out_idx]).write_bytes(b"merged-ctr")

                with patch("entrypoint.run", side_effect=fake_run_multi):
                    res3 = entrypoint.prepare_contours("cz", 50, 20, hgt, poly, 2, True, work_region)
                self.assertEqual(len(merge_cmds), 2)
                self.assertEqual(merge_cmds[1][:2], ["osmium", "merge"])
                self.assertEqual(res3.read_bytes(), b"merged-ctr")


class TestBuildVariant(unittest.TestCase):
    def test_build_variant_creates_img_and_basecamp_zip_with_expected_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            output_dir = tmp_path / "output"
            work_region = tmp_path / "work" / "cz"
            work_region.mkdir(parents=True)
            combined_pbf = work_region / "combined.osm.pbf"
            combined_pbf.write_bytes(b"osm")
            poly_path = work_region / "buffered.poly"
            poly_path.write_text("poly", encoding="utf-8")
            sea_zip = data_dir / "common" / "sea-latest.zip"
            sea_zip.parent.mkdir(parents=True)
            sea_zip.write_bytes(b"sea")
            bounds_zip = data_dir / "common" / "bounds-latest.zip"
            bounds_zip.write_bytes(b"bounds")

            cmds: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                cmds.append(cmd)
                if "/opt/splitter/splitter.jar" in cmd:
                    (work_region / "split_mtb" / "template.args").write_text("# args", encoding="utf-8")
                elif "/opt/mkgmap/mkgmap.jar" in cmd:
                    out_dir = work_region / "mkgmap_mtb"
                    (out_dir / "gmapsupp.img").write_bytes(b"IMGDATA")
                    gmap = out_dir / "Cesko.gmap"
                    (gmap / "Product1").mkdir(parents=True)
                    (gmap / "Product1" / "tile.img").write_bytes(b"TILE")

            with patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch.object(entrypoint, "OUTPUT_DIR", output_dir), \
                 patch.object(entrypoint, "STYLES_DIR", STYLES_DIR), \
                 patch("entrypoint.run", side_effect=fake_run):
                entrypoint.build_variant(
                    region_key="cz",
                    region_cfg=SAMPLE_REGION_CFG,
                    variant="mtb",
                    combined_pbf=combined_pbf,
                    poly_path=poly_path,
                    has_dem=True,
                    sea_zip=sea_zip,
                    bounds_zip=bounds_zip,
                    basecamp=True,
                    use_unicode=True,
                    jobs=4,
                    java_xmx="6G",
                    work_region=work_region,
                )

            splitter_cmd, mkgmap_cmd = cmds
            self.assertIn("-Xmx6G", splitter_cmd)
            self.assertIn("--mapid=63110001", splitter_cmd)

            self.assertIn("--family-id=6311", mkgmap_cmd)
            self.assertIn("--overview-mapnumber=63110000", mkgmap_cmd)
            self.assertIn("--overview-mapname=cz_mtb", mkgmap_cmd)
            self.assertIn("--name-tag-list=name:cs,name,int_name", mkgmap_cmd)
            self.assertIn("--unicode", mkgmap_cmd)
            self.assertIn("--gmapi", mkgmap_cmd)
            self.assertIn(f"--dem={data_dir / 'hgt'}", mkgmap_cmd)
            self.assertIn(f"--precomp-sea={sea_zip}", mkgmap_cmd)
            self.assertIn(f"--bounds={bounds_zip}", mkgmap_cmd)

            final_img = output_dir / "cz_mtb.img"
            self.assertTrue(final_img.is_file())
            self.assertEqual(final_img.read_bytes(), b"IMGDATA")

            bc_zip = output_dir / "cz_mtb_basecamp.zip"
            self.assertTrue(bc_zip.is_file())
            with zipfile.ZipFile(bc_zip) as zf:
                self.assertEqual(zf.namelist(), ["Cesko.gmap/Product1/tile.img"])

            # Per-variant intermediates must be cleaned immediately after build_variant finishes
            self.assertFalse((work_region / "split_mtb").exists())
            self.assertFalse((work_region / "mkgmap_mtb").exists())
            self.assertFalse((work_region / "mtb.txt").exists())

    def test_build_variant_lite_variants_omit_dem_and_keep_parent_styles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            output_dir = tmp_path / "output"
            work_region = tmp_path / "work" / "czsk"
            work_region.mkdir(parents=True)
            combined_pbf = work_region / "combined.osm.pbf"
            combined_pbf.write_bytes(b"osm")
            poly_path = work_region / "buffered.poly"
            poly_path.write_text("poly", encoding="utf-8")

            mkgmap_cmds: dict[str, list[str]] = {}

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                if "/opt/mkgmap/mkgmap.jar" in cmd:
                    for v in ("gravel", "gravel_lite", "mtb_lite", "road_lite"):
                        out_dir = work_region / f"mkgmap_{v}"
                        if f"--output-dir={out_dir}" in cmd:
                            mkgmap_cmds[v] = cmd
                            (out_dir / "gmapsupp.img").write_bytes(b"IMG")

            with patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch.object(entrypoint, "OUTPUT_DIR", output_dir), \
                 patch.object(entrypoint, "STYLES_DIR", STYLES_DIR), \
                 patch("entrypoint.run", side_effect=fake_run):
                for variant in ("gravel", "gravel_lite", "mtb_lite", "road_lite"):
                    entrypoint.build_variant(
                        region_key="czsk",
                        region_cfg=SAMPLE_MULTI_CFG,
                        variant=variant,
                        combined_pbf=combined_pbf,
                        poly_path=poly_path,
                        has_dem=True,
                        sea_zip=None,
                        bounds_zip=None,
                        basecamp=False,
                        use_unicode=False,
                        jobs=2,
                        java_xmx="4G",
                        work_region=work_region,
                    )

            gravel_cmd = mkgmap_cmds["gravel"]
            lite_cmd = mkgmap_cmds["gravel_lite"]
            mtb_lite_cmd = mkgmap_cmds["mtb_lite"]
            road_lite_cmd = mkgmap_cmds["road_lite"]

            self.assertIn(f"--style-file={STYLES_DIR / 'gravel'}", gravel_cmd)
            self.assertIn(f"--style-file={STYLES_DIR / 'gravel'}", lite_cmd)
            self.assertIn(f"--style-file={STYLES_DIR / 'mtb'}", mtb_lite_cmd)
            self.assertIn(f"--style-file={STYLES_DIR / 'road'}", road_lite_cmd)

            self.assertIn("--family-id=6403", gravel_cmd)
            self.assertIn("--family-id=6404", lite_cmd)
            self.assertIn("--family-id=6405", mtb_lite_cmd)
            self.assertIn("--family-id=6406", road_lite_cmd)

            self.assertIn(f"--dem={data_dir / 'hgt'}", gravel_cmd)
            self.assertNotIn(f"--dem={data_dir / 'hgt'}", lite_cmd)
            self.assertNotIn(f"--dem={data_dir / 'hgt'}", mtb_lite_cmd)
            self.assertNotIn(f"--dem={data_dir / 'hgt'}", road_lite_cmd)

            self.assertIn("--overview-mapname=czsk_grv", gravel_cmd)
            self.assertIn("--overview-mapname=czs_grvl", lite_cmd)
            self.assertIn("--overview-mapname=czs_mtbl", mtb_lite_cmd)
            self.assertIn("--overview-mapname=czsk_rdl", road_lite_cmd)

    def test_build_variant_raises_if_gmapsupp_missing_and_uses_coastal_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work_region = tmp_path / "work" / "de"
            work_region.mkdir(parents=True)
            combined_pbf = work_region / "combined.osm.pbf"
            combined_pbf.write_bytes(b"osm")
            poly_path = work_region / "buffered.poly"
            poly_path.write_text("poly", encoding="utf-8")

            coastal_cfg = {**SAMPLE_REGION_CFG, "coastal": True}
            mkgmap_cmds: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                if "/opt/mkgmap/mkgmap.jar" in cmd:
                    mkgmap_cmds.append(cmd)

            with patch.object(entrypoint, "OUTPUT_DIR", tmp_path / "output"), \
                 patch.object(entrypoint, "STYLES_DIR", STYLES_DIR), \
                 patch("entrypoint.run", side_effect=fake_run):
                with self.assertRaises(FileNotFoundError):
                    entrypoint.build_variant(
                        region_key="de",
                        region_cfg=coastal_cfg,
                        variant="road",
                        combined_pbf=combined_pbf,
                        poly_path=poly_path,
                        has_dem=False,
                        sea_zip=None,
                        bounds_zip=None,
                        basecamp=False,
                        use_unicode=False,
                        jobs=2,
                        java_xmx="4G",
                        work_region=work_region,
                    )

            self.assertIn("--latin1", mkgmap_cmds[0])
            self.assertIn("--family-id=6312", mkgmap_cmds[0])
            self.assertIn("--generate-sea=extend-sea-sectors,close-gaps=6000,floodblocker", mkgmap_cmds[0])


class TestBuildRegionAndMain(unittest.TestCase):
    def test_build_region_cleans_work_dir_unless_keep_work(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work_dir = tmp_path / "work"
            data_dir = tmp_path / "data"
            osm_pbf = tmp_path / "cz.osm.pbf"
            poly_path = tmp_path / "cz.poly"
            osm_pbf.write_bytes(b"osm")
            poly_path.write_text("poly", encoding="utf-8")

            args = argparse.Namespace(
                buffer_km=None,
                refresh=False,
                no_dem=True,
                contour_step=0,
                dem_res=1,
                jobs=2,
                refresh_contours=False,
                with_bounds=False,
                variant="all",
                basecamp=False,
                unicode=False,
                java_xmx="4G",
                keep_work=False,
            )

            with patch.object(entrypoint, "WORK_DIR", work_dir), \
                 patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.prepare_osm_and_poly", return_value=(osm_pbf, poly_path)), \
                 patch("entrypoint.prepare_contours", return_value=None), \
                 patch("entrypoint.build_variant") as bv_mock, \
                 patch("entrypoint.write_sharing_page") as web_mock:
                entrypoint.build_region(args, "cz", SAMPLE_REGION_CFG)

            self.assertEqual(
                [c.kwargs["variant"] for c in bv_mock.call_args_list],
                ["mtb", "road", "gravel", "gravel_lite", "mtb_lite", "road_lite"],
            )
            self.assertEqual(web_mock.call_count, 6)
            self.assertFalse((work_dir / "cz").exists())

            args.keep_work = True
            args.variant = "road"
            with patch.object(entrypoint, "WORK_DIR", work_dir), \
                 patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.prepare_osm_and_poly", return_value=(osm_pbf, poly_path)), \
                 patch("entrypoint.prepare_contours", return_value=None), \
                 patch("entrypoint.build_variant"), \
                 patch("entrypoint.write_sharing_page"):
                entrypoint.build_region(args, "cz", SAMPLE_REGION_CFG)

            self.assertTrue((work_dir / "cz").exists())

    def test_build_region_deletes_osm_merged_after_combined_and_respects_refresh_common(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work_dir = tmp_path / "work"
            data_dir = tmp_path / "data"
            work_cz = work_dir / "cz"
            work_cz.mkdir(parents=True)
            osm_merged = work_cz / "osm_merged.osm.pbf"
            osm_merged.write_bytes(b"osm-merged")
            poly_path = work_cz / "buffered.poly"
            poly_path.write_text("poly", encoding="utf-8")
            contours_pbf = data_dir / "contours" / "cz.osm.pbf"
            contours_pbf.parent.mkdir(parents=True)
            contours_pbf.write_bytes(b"ctr")

            args = argparse.Namespace(
                buffer_km=None,
                refresh=True,
                refresh_common=False,
                low_disk=True,
                no_dem=True,
                contour_step=20,
                dem_res=1,
                jobs=2,
                refresh_contours=False,
                with_bounds=True,
                variant="road",
                basecamp=False,
                unicode=False,
                java_xmx="4G",
                keep_work=False,
            )

            osm_merged_deleted_before_variant = False

            def fake_run(cmd: list[str], cwd: Path | None = None) -> None:
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(b"combined")

            def fake_build_variant(**_kwargs) -> None:
                nonlocal osm_merged_deleted_before_variant
                osm_merged_deleted_before_variant = not osm_merged.exists()

            def fake_prepare_osm(**_kwargs):
                work_cz.mkdir(parents=True, exist_ok=True)
                osm_merged.write_bytes(b"osm-merged")
                poly_path.write_text("poly", encoding="utf-8")
                return osm_merged, poly_path

            with patch.object(entrypoint, "WORK_DIR", work_dir), \
                 patch.object(entrypoint, "DATA_DIR", data_dir), \
                 patch("entrypoint.prepare_osm_and_poly", side_effect=fake_prepare_osm), \
                 patch("entrypoint.parse_poly", return_value="geom"), \
                 patch("entrypoint.get_hgt_tiles_for_polygon", return_value=[(50, 14, "N50E014")]), \
                 patch("entrypoint.ensure_hgt_files", return_value=[data_dir / "hgt" / "N50E014.hgt"]), \
                 patch("entrypoint.prepare_contours", return_value=contours_pbf), \
                 patch("entrypoint.run", side_effect=fake_run), \
                 patch("entrypoint.download_file") as dl_mock, \
                 patch("entrypoint.build_variant", side_effect=fake_build_variant), \
                 patch("entrypoint.write_sharing_page"):
                entrypoint.build_region(args, "cz", SAMPLE_REGION_CFG)

            self.assertTrue(osm_merged_deleted_before_variant)
            dl_mock.assert_called_once()
            self.assertFalse(dl_mock.call_args.kwargs["refresh"])

    def test_main_cli_modes_and_continue_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_file = tmp_path / "regions.json"
            out_dir = tmp_path / "output"
            cfg_file.write_text(json.dumps({"cz": SAMPLE_REGION_CFG, "sk": SAMPLE_REGION_CFG}), encoding="utf-8")

            with patch.object(entrypoint, "CONFIG_PATH", cfg_file), \
                 patch.object(entrypoint, "OUTPUT_DIR", out_dir):
                buf = io.StringIO()
                with patch.object(sys, "argv", ["entrypoint.py", "--list-regions"]), redirect_stdout(buf):
                    self.assertEqual(entrypoint.main(), 0)
                self.assertIn("cz", buf.getvalue())

                with patch.object(sys, "argv", ["entrypoint.py", "--web-only"]), \
                     patch("entrypoint.write_sharing_page") as web_mock:
                    self.assertEqual(entrypoint.main(), 0)
                web_mock.assert_called_once_with(cfg_file, out_dir)

                with patch.object(sys, "argv", ["entrypoint.py", "--region", "nope"]):
                    self.assertEqual(entrypoint.main(), 2)

                with patch.object(sys, "argv", ["entrypoint.py", "--region", "cz", "--variant", "bogus"]):
                    self.assertEqual(entrypoint.main(), 2)

                def fail_cz(_args, region_key: str, _cfg: dict) -> None:
                    if region_key == "cz":
                        raise RuntimeError("boom")

                with patch.object(sys, "argv", ["entrypoint.py", "--region", "cz,sk", "--continue-on-error"]), \
                     patch("entrypoint.build_region", side_effect=fail_cz) as br_mock, \
                     patch("entrypoint.write_sharing_page") as web_mock:
                    rc = entrypoint.main()
                self.assertEqual(rc, 1)
                self.assertEqual(br_mock.call_count, 2)
                web_mock.assert_called_once_with(cfg_file, out_dir)


if __name__ == "__main__":
    unittest.main()
