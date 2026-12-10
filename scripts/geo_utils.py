#!/usr/bin/env python3
"""Geospatial utilities: Osmosis .poly parsing/buffering and Copernicus/Sonny HGT preparation."""

from __future__ import annotations

import math
import os
import subprocess
import time
from pathlib import Path
from typing import Iterable

import pyproj
import requests
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import transform, unary_union

COPERNICUS_URL_TMPL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_{ns}_{lat:02d}_00_{ew}_{lon:03d}_00_DEM/"
    "Copernicus_DSM_COG_10_{ns}_{lat:02d}_00_{ew}_{lon:03d}_00_DEM.tif"
)


def download_file(url: str, dest: Path, refresh: bool = False, max_age_hours: float = 24.0) -> Path:
    """Download URL to dest with atomic rename and age-based caching."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not refresh:
        age_hours = (time.time() - dest.stat().st_mtime) / 3600.0
        if age_hours < max_age_hours:
            print(f"[cache] Using cached {dest.name} ({age_hours:.1f}h old)")
            return dest

    tmp_path = dest.with_suffix(dest.suffix + ".part")
    print(f"[download] {url} -> {dest}")
    try:
        with requests.get(url, stream=True, timeout=120) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0))
            downloaded = 0
            last_pct = -10
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = int(downloaded * 100 / total)
                        if pct >= last_pct + 20:
                            last_pct = pct
                            print(f"  ... {pct}% ({downloaded // (1024 * 1024)} MB)")
        tmp_path.replace(dest)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return dest


def parse_poly(poly_path: Path) -> Polygon | MultiPolygon:
    """Parse an Osmosis .poly file into a Shapely Polygon or MultiPolygon (WGS84)."""
    lines = poly_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if len(lines) < 3:
        raise ValueError(f"Invalid .poly file: {poly_path}")

    exteriors: list[list[tuple[float, float]]] = []
    holes: list[list[tuple[float, float]]] = []

    i = 1  # Skip header name line
    while i < len(lines):
        token = lines[i].strip()
        i += 1
        if not token or token == "END":
            continue
        is_hole = token.startswith("!")
        ring: list[tuple[float, float]] = []
        while i < len(lines):
            coord_line = lines[i].strip()
            i += 1
            if coord_line == "END":
                break
            if not coord_line:
                continue
            parts = coord_line.split()
            if len(parts) >= 2:
                lon, lat = float(parts[0]), float(parts[1])
                ring.append((lon, lat))
        if len(ring) >= 3:
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            if is_hole:
                holes.append(ring)
            else:
                exteriors.append(ring)

    if not exteriors:
        raise ValueError(f"No exterior polygons found in {poly_path}")

    polys = [Polygon(ext) for ext in exteriors]
    geom = unary_union(polys)
    if holes:
        hole_union = unary_union([Polygon(h) for h in holes])
        geom = geom.difference(hole_union)
    return geom


def write_poly(geom: Polygon | MultiPolygon, poly_path: Path, name: str = "region") -> Path:
    """Write a Shapely Polygon/MultiPolygon in Osmosis .poly format."""
    poly_path.parent.mkdir(parents=True, exist_ok=True)
    polygons = [geom] if isinstance(geom, Polygon) else list(geom.geoms)
    out_lines = [name]
    idx = 1
    for poly in polygons:
        out_lines.append(str(idx))
        for x, y in poly.exterior.coords:
            out_lines.append(f"   {x:.6f}   {y:.6f}")
        out_lines.append("END")
        idx += 1
        for interior in poly.interiors:
            out_lines.append(f"!{idx}")
            for x, y in interior.coords:
                out_lines.append(f"   {x:.6f}   {y:.6f}")
            out_lines.append("END")
            idx += 1
    out_lines.append("END")
    poly_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return poly_path


def union_polygons(geoms: Iterable[Polygon | MultiPolygon]) -> Polygon | MultiPolygon:
    """Combine multiple Shapely polygons/multipolygons into one geometry."""
    items = list(geoms)
    if not items:
        raise ValueError("Cannot union empty geometry sequence")
    if len(items) == 1:
        return items[0]
    return unary_union(items)


def buffer_polygon_km(geom: Polygon | MultiPolygon, buffer_km: float) -> Polygon | MultiPolygon:
    """Buffer a WGS84 geometry by buffer_km using a local equal-area LAEA projection."""
    if buffer_km <= 0:
        return geom
    centroid = geom.centroid
    laea = pyproj.CRS.from_proj4(
        f"+proj=laea +lat_0={centroid.y:.6f} +lon_0={centroid.x:.6f} +datum=WGS84 +units=m +no_defs"
    )
    wgs84 = pyproj.CRS("EPSG:4326")
    to_metric = pyproj.Transformer.from_crs(wgs84, laea, always_xy=True).transform
    to_wgs84 = pyproj.Transformer.from_crs(laea, wgs84, always_xy=True).transform

    projected = transform(to_metric, geom)
    buffered = projected.buffer(buffer_km * 1000.0, resolution=8)
    simplified = buffered.simplify(400.0, preserve_topology=True)
    return transform(to_wgs84, simplified)


def tile_name_for_lat_lon(lat: int, lon: int) -> str:
    """Format standard SRTM tile name such as N50E014."""
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{ns}{abs(lat):02d}{ew}{abs(lon):03d}"


def get_hgt_tiles_for_polygon(geom: Polygon | MultiPolygon) -> list[tuple[int, int, str]]:
    """Return all 1x1 degree (lat, lon, tile_name) tiles intersecting the geometry."""
    padded = geom.buffer(0.05)
    minx, miny, maxx, maxy = padded.bounds
    lat_min = math.floor(miny)
    lat_max = math.floor(maxy)
    lon_min = math.floor(minx)
    lon_max = math.floor(maxx)

    tiles: list[tuple[int, int, str]] = []
    for lat in range(lat_min, lat_max + 1):
        for lon in range(lon_min, lon_max + 1):
            cell = Polygon([
                (lon, lat),
                (lon + 1, lat),
                (lon + 1, lat + 1),
                (lon, lat + 1),
            ])
            if padded.intersects(cell):
                tiles.append((lat, lon, tile_name_for_lat_lon(lat, lon)))
    return tiles


def _convert_geotiff_to_hgt(tif_path: Path, hgt_path: Path, lat: int, lon: int, dem_res: int) -> None:
    """Convert Copernicus COG GeoTIFF into exact SRTM1 (3601x3601) or SRTM3 (1201x1201) .hgt."""
    size = 3601 if dem_res == 1 else 1201
    half_px = 1.0 / (2.0 * (size - 1))
    xmin = lon - half_px
    ymin = lat - half_px
    xmax = lon + 1.0 + half_px
    ymax = lat + 1.0 + half_px

    warped_tif = tif_path.with_name(tif_path.stem + "_warped.tif")
    tmp_hgt = hgt_path.with_suffix(".hgt.tmp")

    subprocess.run(
        [
            "gdalwarp",
            "-q",
            "-overwrite",
            "-t_srs", "EPSG:4326",
            "-te", f"{xmin:.10f}", f"{ymin:.10f}", f"{xmax:.10f}", f"{ymax:.10f}",
            "-ts", str(size), str(size),
            "-r", "bilinear",
            "-dstnodata", "-32768",
            "-ot", "Int16",
            str(tif_path),
            str(warped_tif),
        ],
        check=True,
    )

    # GDAL SRTMHGT driver validates the exact [N|S]dd[E|W]ddd.hgt filename pattern
    named_hgt = hgt_path.parent / f".tmp_{hgt_path.name}"
    final_named = hgt_path
    try:
        subprocess.run(
            [
                "gdal_translate",
                "-q",
                "-of", "SRTMHGT",
                str(warped_tif),
                str(tmp_hgt),
            ],
            check=True,
        )
        # gdal_translate may warn if filename doesn't end with .hgt, so ensure target name matches
        tmp_hgt.replace(final_named)
    except subprocess.CalledProcessError:
        # Fallback: write directly to final_named then keep atomically
        subprocess.run(
            [
                "gdal_translate",
                "-q",
                "-of", "SRTMHGT",
                str(warped_tif),
                str(final_named),
            ],
            check=True,
        )
    finally:
        for p in (warped_tif, tif_path, tmp_hgt, named_hgt):
            if p.exists() and p != final_named:
                p.unlink()


def ensure_hgt_files(
    tiles: Iterable[tuple[int, int, str]],
    hgt_dir: Path,
    dem_res: int = 1,
) -> list[Path]:
    """Ensure .hgt files exist in hgt_dir; prefer existing local (e.g. Sonny) files, else fetch Copernicus GLO-30."""
    hgt_dir.mkdir(parents=True, exist_ok=True)
    available: list[Path] = []
    missing: list[tuple[int, int, str]] = []

    for lat, lon, name in tiles:
        hgt_path = hgt_dir / f"{name}.hgt"
        if hgt_path.exists() and hgt_path.stat().st_size > 0:
            available.append(hgt_path)
        else:
            missing.append((lat, lon, name))

    if missing:
        print(f"[dem] {len(available)} local .hgt cached, fetching {len(missing)} tiles from Copernicus GLO-30...")
    else:
        print(f"[dem] Using {len(available)} cached/Sonny .hgt tiles from {hgt_dir}")

    for lat, lon, name in missing:
        ns = "N" if lat >= 0 else "S"
        ew = "E" if lon >= 0 else "W"
        url = COPERNICUS_URL_TMPL.format(ns=ns, lat=abs(lat), ew=ew, lon=abs(lon))
        tif_path = hgt_dir / f"{name}.tif"
        hgt_path = hgt_dir / f"{name}.hgt"
        try:
            resp = requests.get(url, stream=True, timeout=120)
            if resp.status_code == 404:
                print(f"[dem] Tile {name} not present on Copernicus S3 (likely ocean), skipping")
                continue
            resp.raise_for_status()
            with open(tif_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
            _convert_geotiff_to_hgt(tif_path, hgt_path, lat, lon, dem_res)
            # Remove .hgt.aux.xml if created by GDAL
            aux = hgt_dir / f"{name}.hgt.aux.xml"
            if aux.exists():
                aux.unlink()
            available.append(hgt_path)
            print(f"[dem] Prepared {hgt_path.name} ({dem_res}\")")
        except BaseException as exc:
            if tif_path.exists():
                tif_path.unlink()
            if isinstance(exc, Exception):
                print(f"[dem] Warning: failed to fetch/convert {name}: {exc}")
            else:
                raise

    return sorted(available)
