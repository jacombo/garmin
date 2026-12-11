#!/usr/bin/env python3
"""Main Docker build pipeline for Cyklo Garmin cycling maps."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from geo_utils import (
    buffer_polygon_km,
    download_file,
    ensure_hgt_files,
    get_hgt_tiles_for_polygon,
    parse_poly,
    union_polygons,
    write_poly,
)
from generate_typ import write_typ_file
from generate_web import write_sharing_page

CONFIG_PATH = Path("/app/config/regions.json")
STYLES_DIR = Path("/app/styles")
DATA_DIR = Path("/data")
OUTPUT_DIR = Path("/output")
WORK_DIR = Path("/work")
GEOFABRIK_BASE = "https://download.geofabrik.de"
THKUKUK_SEA_URL = "https://www.thkukuk.de/osm/data/sea-latest.zip"
THKUKUK_BOUNDS_URL = "https://www.thkukuk.de/osm/data/bounds-latest.zip"

VARIANT_SPECS = {
    "mtb": {"offset": 1, "style": "mtb", "label": "MTB", "short": "mtb", "allow_dem": True},
    "road": {"offset": 2, "style": "road", "label": "ROAD", "short": "road", "allow_dem": True},
    "gravel": {"offset": 3, "style": "gravel", "label": "GRAVEL", "short": "grv", "allow_dem": True},
    "gravel_lite": {"offset": 4, "style": "gravel", "label": "GRAVEL Lite", "short": "grvl", "allow_dem": False},
    "mtb_lite": {"offset": 5, "style": "mtb", "label": "MTB Lite", "short": "mtbl", "allow_dem": False},
    "road_lite": {"offset": 6, "style": "road", "label": "ROAD Lite", "short": "rdl", "allow_dem": False},
}


def resolve_variants(variant_arg: str) -> list[str]:
    raw = variant_arg.strip().lower()
    if raw == "both":
        return ["mtb", "road"]
    if raw == "lite":
        return ["mtb_lite", "road_lite", "gravel_lite"]
    if raw == "all":
        return list(VARIANT_SPECS.keys())
    selected: list[str] = []
    for item in raw.split(","):
        v = item.strip()
        if not v:
            continue
        if v not in VARIANT_SPECS:
            raise ValueError(
                f"Unknown variant '{v}'. Available: {', '.join(VARIANT_SPECS.keys())}, both, lite, all"
            )
        if v not in selected:
            selected.append(v)
    if not selected:
        raise ValueError("No map variants specified")
    return selected


def run(cmd: list[str], cwd: Path | None = None) -> None:
    """Execute a subprocess and echo the command."""
    print(f"[exec] {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True)


def load_regions() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def slugify_pbf(geofabrik_path: str) -> str:
    return geofabrik_path.replace("/", "_")


def prepare_osm_and_poly(
    region_key: str,
    region_cfg: dict,
    buffer_km: int,
    refresh: bool,
    work_region: Path,
    low_disk: bool = False,
) -> tuple[Path, Path]:
    """Download OSM PBFs, build buffered/unioned polygon, clip neighbors, and merge if needed."""
    osm_dir = DATA_DIR / "osm"
    osm_dir.mkdir(parents=True, exist_ok=True)
    work_region.mkdir(parents=True, exist_ok=True)

    sources = region_cfg.get("geofabrik_sources") or [region_cfg["geofabrik"]]
    source_polys: list[Path] = []
    source_pbfs: list[Path] = []
    for src_geo in sources:
        poly_cache = osm_dir / f"{slugify_pbf(src_geo)}.poly"
        pbf_cache = osm_dir / f"{slugify_pbf(src_geo)}-latest.osm.pbf"
        download_file(f"{GEOFABRIK_BASE}/{src_geo}.poly", poly_cache, refresh=refresh)
        download_file(f"{GEOFABRIK_BASE}/{src_geo}-latest.osm.pbf", pbf_cache, refresh=refresh)
        source_polys.append(poly_cache)
        source_pbfs.append(pbf_cache)

    buffered_poly_path = work_region / "buffered.poly"
    neighbors = region_cfg.get("neighbors") or []

    if len(sources) == 1 and not (buffer_km > 0 and neighbors):
        if buffer_km > 0:
            print(f"[geo] Note: region '{region_key}' has no configured neighbors; using exact country polygon.")
        shutil.copy2(source_polys[0], buffered_poly_path)
        return source_pbfs[0], buffered_poly_path

    base_geom = union_polygons([parse_poly(p) for p in source_polys])
    if buffer_km > 0 and neighbors:
        print(f"[geo] Buffering {region_key} polygon by {buffer_km} km...")
        target_geom = buffer_polygon_km(base_geom, buffer_km)
        poly_name = f"{region_key}_buf{buffer_km}"
    else:
        target_geom = base_geom
        poly_name = region_key
    write_poly(target_geom, buffered_poly_path, name=poly_name)

    merge_inputs = [str(p) for p in source_pbfs]
    if buffer_km > 0 and neighbors:
        for idx, neighbor_geo in enumerate(neighbors, start=1):
            n_pbf = osm_dir / f"{slugify_pbf(neighbor_geo)}-latest.osm.pbf"
            download_file(f"{GEOFABRIK_BASE}/{neighbor_geo}-latest.osm.pbf", n_pbf, refresh=refresh)

            clipped = work_region / f"neighbor_{idx}_{slugify_pbf(neighbor_geo)}.osm.pbf"
            run([
                "osmium", "extract",
                "--strategy=complete_ways",
                "--polygon", str(buffered_poly_path),
                "--overwrite",
                "-o", str(clipped),
                str(n_pbf),
            ])
            if low_disk:
                n_pbf.unlink(missing_ok=True)
            merge_inputs.append(str(clipped))

    merged_osm = work_region / "osm_merged.osm.pbf"
    run(["osmium", "merge", "--overwrite", "-o", str(merged_osm), *merge_inputs])

    for p in work_region.glob("neighbor_*.osm.pbf"):
        p.unlink()
    if low_disk:
        for p in source_pbfs:
            p.unlink(missing_ok=True)
    return merged_osm, buffered_poly_path


def prepare_contours(
    region_key: str,
    buffer_km: int,
    contour_step: int,
    hgt_files: list[Path],
    poly_path: Path,
    jobs: int,
    refresh: bool,
    work_region: Path,
    keep_work: bool = False,
) -> Path | None:
    """Generate and cache elevation contours PBF from local/Copernicus HGT files."""
    if contour_step <= 0 or not hgt_files:
        return None

    contours_dir = DATA_DIR / "contours"
    contours_dir.mkdir(parents=True, exist_ok=True)
    cached_contours = contours_dir / f"{region_key}_buf{buffer_km}_step{contour_step}.osm.pbf"

    if cached_contours.exists() and cached_contours.stat().st_size > 0 and not refresh:
        print(f"[contours] Using cached contours: {cached_contours.name}")
        return cached_contours

    tmp_dir = work_region / "contours_tmp"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    prefix = tmp_dir / "ctr"

    major = contour_step * 10
    medium = contour_step * 5
    cmd = [
        "pyhgtmap",
        f"--polygon={poly_path}",
        f"--step={contour_step}",
        f"--line-cat={major},{medium}",
        "--no-zero-contour",
        "--pbf",
        f"--output-prefix={prefix}",
        "--start-node-id=500000000000",
        "--start-way-id=500000000000",
        "--max-nodes-per-tile=0",
        "--simplifyContoursEpsilon=0.00002",
        f"--jobs={jobs}",
        *[str(p) for p in hgt_files],
    ]
    try:
        run(cmd)

        generated = sorted(tmp_dir.glob("ctr*.osm.pbf"))
        if not generated:
            print("[contours] Warning: pyhgtmap produced no contour files, continuing without contours")
            return None

        if len(generated) == 1:
            shutil.move(str(generated[0]), str(cached_contours))
        else:
            run(["osmium", "merge", "--overwrite", "-o", str(cached_contours), *[str(g) for g in generated]])
    finally:
        if not keep_work:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    return cached_contours


def build_variant(
    region_key: str,
    region_cfg: dict,
    variant: str,
    combined_pbf: Path,
    poly_path: Path,
    has_dem: bool,
    sea_zip: Path | None,
    bounds_zip: Path | None,
    basecamp: bool,
    use_unicode: bool,
    jobs: int,
    java_xmx: str,
    work_region: Path,
    keep_work: bool = False,
) -> None:
    """Split PBF, generate TYP, compile Garmin IMG (+ optional BaseCamp .gmap) for one variant."""
    spec = VARIANT_SPECS[variant]
    variant_upper = spec["label"]
    variant_offset = int(spec["offset"])
    style_name = str(spec["style"])
    effective_has_dem = has_dem and bool(spec["allow_dem"])
    family_id = int(region_cfg["family_id_base"]) + variant_offset
    map_id = int(region_cfg["map_id_base"]) + variant_offset * 10000 + 1
    overview_name = f"{region_key}_{spec['short']}"
    if len(overview_name) > 8:
        overview_name = f"{region_key[:3]}_{spec['short']}"[:8]

    split_dir = work_region / f"split_{variant}"
    out_dir = work_region / f"mkgmap_{variant}"
    typ_txt = work_region / f"{variant}.txt"
    shutil.rmtree(split_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    split_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        print(f"\n=== [{region_key.upper()} / {variant_upper}] Splitting map tiles ===")
        run([
            "java", f"-Xmx{java_xmx}",
            "-jar", "/opt/splitter/splitter.jar",
            "--max-nodes=1400000",
            f"--mapid={map_id}",
            f"--description={region_cfg['name']} {variant_upper}",
            f"--output-dir={split_dir}",
            "--output=pbf",
            str(combined_pbf),
        ])

        code_page = 65001 if use_unicode else 1252
        write_typ_file(typ_txt, variant=variant, family_id=family_id, product_id=1, code_page=code_page)

        display_name = f"{region_cfg['display_name']} {variant_upper}"
        charset_flag = "--unicode" if use_unicode else "--latin1"
        mkgmap_cmd = [
            "java", f"-Xmx{java_xmx}",
            "-jar", "/opt/mkgmap/mkgmap.jar",
            f"--max-jobs={jobs}",
            f"--style-file={STYLES_DIR / style_name}",
            f"--family-id={family_id}",
            "--product-id=1",
            f"--family-name={display_name}",
            f"--series-name={display_name}",
            f"--area-name={region_cfg['name']}",
            f"--description={region_cfg['name']} Cyklo {variant_upper}",
            f"--overview-mapname={overview_name}",
            f"--overview-mapnumber={int(region_cfg['map_id_base']) + variant_offset * 10000}",
            "--name-tag-list=name:cs,name,int_name",
            charset_flag,
            "--route",
            "--drive-on=detect,right",
            "--fix-roundabout-direction",
            "--make-opposite-cycleways",
            "--add-pois-to-areas",
            "--pois-to-areas-placement=entrance=main;entrance=yes;building=entrance",
            "--link-pois-to-ways",
            "--process-destination",
            "--process-exits",
            "--housenumbers",
            "--preserve-element-order",
            "--index",
            "--gmapsupp",
            f"--output-dir={out_dir}",
        ]

        if basecamp:
            mkgmap_cmd.append("--gmapi")

        if effective_has_dem:
            mkgmap_cmd.extend([
                f"--dem={DATA_DIR / 'hgt'}",
                "--dem-dists=9942,9942,9942,13248,44176",
                "--overview-dem-dist=88368",
                f"--dem-poly={poly_path}",
            ])

        if sea_zip and sea_zip.exists():
            mkgmap_cmd.append(f"--precomp-sea={sea_zip}")
        elif region_cfg.get("coastal"):
            mkgmap_cmd.append("--generate-sea=extend-sea-sectors,close-gaps=6000,floodblocker")

        if bounds_zip and bounds_zip.exists():
            mkgmap_cmd.append(f"--bounds={bounds_zip}")

        mkgmap_cmd.extend(["-c", str(split_dir / "template.args"), str(typ_txt)])

        print(f"=== [{region_key.upper()} / {variant_upper}] Compiling Garmin map with mkgmap ===")
        run(mkgmap_cmd)

        if not keep_work:
            shutil.rmtree(split_dir, ignore_errors=True)

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        gmapsupp = out_dir / "gmapsupp.img"
        if not gmapsupp.exists():
            raise FileNotFoundError(f"Expected {gmapsupp} was not generated by mkgmap")

        final_img = OUTPUT_DIR / f"{region_key}_{variant}.img"
        tmp_img = OUTPUT_DIR / f".{region_key}_{variant}.img.tmp"
        try:
            shutil.move(str(gmapsupp), str(tmp_img))
            tmp_img.replace(final_img)
        except BaseException:
            tmp_img.unlink(missing_ok=True)
            raise
        print(f"[output] Created {final_img} ({final_img.stat().st_size // (1024 * 1024)} MB)")

        if basecamp:
            gmap_dirs = list(out_dir.glob("*.gmap"))
            if gmap_dirs:
                gmap_dir = gmap_dirs[0]
                zip_path = OUTPUT_DIR / f"{region_key}_{variant}_basecamp.zip"
                tmp_zip = OUTPUT_DIR / f".{region_key}_{variant}_basecamp.zip.tmp"
                try:
                    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        for file_path in sorted(gmap_dir.rglob("*")):
                            if file_path.is_file():
                                zf.write(file_path, arcname=file_path.relative_to(out_dir))
                    tmp_zip.replace(zip_path)
                except BaseException:
                    tmp_zip.unlink(missing_ok=True)
                    raise
                print(f"[output] Created BaseCamp archive {zip_path}")
    finally:
        if not keep_work:
            shutil.rmtree(split_dir, ignore_errors=True)
            shutil.rmtree(out_dir, ignore_errors=True)
            typ_txt.unlink(missing_ok=True)


def build_region(args: argparse.Namespace, region_key: str, region_cfg: dict) -> None:
    buffer_km = region_cfg["default_buffer_km"] if args.buffer_km is None else args.buffer_km
    low_disk = bool(getattr(args, "low_disk", False))
    refresh_common = bool(getattr(args, "refresh_common", False))
    work_region = WORK_DIR / region_key
    shutil.rmtree(work_region, ignore_errors=True)
    work_region.mkdir(parents=True, exist_ok=True)

    osm_pbf: Path | None = None
    try:
        osm_pbf, poly_path = prepare_osm_and_poly(
            region_key=region_key,
            region_cfg=region_cfg,
            buffer_km=buffer_km,
            refresh=args.refresh,
            work_region=work_region,
            low_disk=low_disk,
        )

        has_dem = False
        hgt_files: list[Path] = []
        if not args.no_dem or args.contour_step > 0:
            geom = parse_poly(poly_path)
            tiles = get_hgt_tiles_for_polygon(geom)
            hgt_files = ensure_hgt_files(tiles, DATA_DIR / "hgt", dem_res=args.dem_res)
            has_dem = (not args.no_dem) and len(hgt_files) > 0

        contours_pbf = prepare_contours(
            region_key=region_key,
            buffer_km=buffer_km,
            contour_step=args.contour_step,
            hgt_files=hgt_files,
            poly_path=poly_path,
            jobs=args.jobs,
            refresh=args.refresh_contours,
            work_region=work_region,
            keep_work=args.keep_work,
        )

        combined_pbf = osm_pbf
        if contours_pbf is not None:
            combined_pbf = work_region / "combined.osm.pbf"
            run(["osmium", "merge", "--overwrite", "-o", str(combined_pbf), str(osm_pbf), str(contours_pbf)])
            if not args.keep_work and (osm_pbf.parent == work_region or low_disk):
                osm_pbf.unlink(missing_ok=True)

        sea_zip: Path | None = None
        if region_cfg.get("coastal"):
            sea_zip = DATA_DIR / "common" / "sea-latest.zip"
            download_file(THKUKUK_SEA_URL, sea_zip, refresh=refresh_common, max_age_hours=168.0)

        bounds_zip: Path | None = None
        if args.with_bounds:
            bounds_zip = DATA_DIR / "common" / "bounds-latest.zip"
            download_file(THKUKUK_BOUNDS_URL, bounds_zip, refresh=refresh_common, max_age_hours=168.0)

        variants = resolve_variants(args.variant)
        print(f"[build] Region '{region_key}' variants: {', '.join(variants)}")
        for variant in variants:
            build_variant(
                region_key=region_key,
                region_cfg=region_cfg,
                variant=variant,
                combined_pbf=combined_pbf,
                poly_path=poly_path,
                has_dem=has_dem,
                sea_zip=sea_zip,
                bounds_zip=bounds_zip,
                basecamp=args.basecamp,
                use_unicode=args.unicode,
                jobs=args.jobs,
                java_xmx=args.java_xmx,
                work_region=work_region,
                keep_work=args.keep_work,
            )
            write_sharing_page(CONFIG_PATH, OUTPUT_DIR)
    finally:
        if not args.keep_work:
            shutil.rmtree(work_region, ignore_errors=True)
            if low_disk and osm_pbf is not None and osm_pbf.parent == DATA_DIR / "osm":
                osm_pbf.unlink(missing_ok=True)


def parse_args() -> argparse.Namespace:
    regions = load_regions()
    parser = argparse.ArgumentParser(
        description="Build Cyklo Garmin cycling maps (MTB, ROAD, GRAVEL & Lite) with contours, DEM, routes, and surface turn hints."
    )
    parser.add_argument(
        "--region",
        default="cz",
        help=f"Region key ({', '.join(regions.keys())}, or 'all'). Default: cz",
    )
    parser.add_argument(
        "--variant",
        default="both",
        help="Map variant(s): mtb, road, gravel, mtb_lite, road_lite, gravel_lite, both (mtb+road), lite, all, or comma-separated list. Default: both",
    )
    parser.add_argument(
        "--buffer-km",
        type=int,
        default=None,
        help="Cross-border buffer in km (default: 50 for cz/sk, 0 for others)",
    )
    parser.add_argument(
        "--contour-step",
        type=int,
        default=20,
        help="Elevation contour interval in meters (0 to disable). Default: 20",
    )
    parser.add_argument(
        "--dem-res",
        type=int,
        choices=[1, 3],
        default=1,
        help="DEM resolution in arc-seconds when auto-downloading Copernicus GLO-30 (1 or 3). Default: 1",
    )
    parser.add_argument(
        "--no-dem",
        action="store_true",
        help="Disable embedding DEM hillshading into the Garmin IMG",
    )
    parser.add_argument(
        "--basecamp",
        action="store_true",
        help="Also generate BaseCamp .gmap.zip archives",
    )
    parser.add_argument(
        "--unicode",
        action="store_true",
        help="Use UTF-8 (code page 65001) instead of ASCII/Latin1 transliteration",
    )
    parser.add_argument(
        "--with-bounds",
        action="store_true",
        help="Download bounds-latest.zip (~2.5 GB) for full administrative address indexing",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Force re-download of cached OSM PBFs",
    )
    parser.add_argument(
        "--refresh-common",
        action="store_true",
        help="Force re-download of cached sea-latest.zip and bounds-latest.zip",
    )
    parser.add_argument(
        "--refresh-contours",
        action="store_true",
        help="Force regeneration of cached elevation contour PBFs",
    )
    parser.add_argument(
        "--low-disk",
        action=argparse.BooleanOptionalAction,
        default=os.environ.get("LOW_DISK", "false").lower() in ("1", "true", "yes", "on"),
        help="Delete downloaded OSM PBF caches after use to minimize disk usage (default: $LOW_DISK or false)",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Continue building remaining regions if one region fails",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=os.cpu_count() or 4,
        help="Number of parallel worker threads",
    )
    parser.add_argument(
        "--java-xmx",
        default=os.environ.get("JAVA_XMX", "4G"),
        help="Java max heap size (e.g. 4G, 8G). Default: $JAVA_XMX or 4G",
    )
    parser.add_argument(
        "--keep-work",
        action="store_true",
        help="Keep intermediate /work files after completion",
    )
    parser.add_argument(
        "--list-regions",
        action="store_true",
        help="List all configured regions and exit",
    )
    parser.add_argument(
        "--web-only",
        action="store_true",
        help="Only regenerate /output/index.html from existing output files",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    regions = load_regions()

    if args.list_regions:
        for key, cfg in regions.items():
            print(f"{key:4s} - {cfg['display_name']} (buffer={cfg['default_buffer_km']}km, source={cfg['geofabrik']})")
        return 0

    if args.web_only:
        write_sharing_page(CONFIG_PATH, OUTPUT_DIR)
        return 0

    targets = list(regions.keys()) if args.region == "all" else [r.strip().lower() for r in args.region.split(",")]
    for target in targets:
        if target not in regions:
            print(f"Unknown region '{target}'. Available: {', '.join(regions.keys())}", file=sys.stderr)
            return 2

    try:
        resolve_variants(args.variant)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    failures: list[str] = []
    for target in targets:
        print(f"\n############################################################")
        print(f"# Building region: {target} ({regions[target]['display_name']})")
        print(f"############################################################")
        try:
            build_region(args, target, regions[target])
            write_sharing_page(CONFIG_PATH, OUTPUT_DIR)
        except Exception as exc:
            if not args.continue_on_error:
                raise
            print(f"[error] Region '{target}' failed: {exc}", file=sys.stderr)
            failures.append(target)

    if failures:
        print(f"\nFinished with failures in regions: {', '.join(failures)}", file=sys.stderr)
        return 1

    print("\nAll requested builds finished successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
