"""
scripts/download_data.py
Download raw data for a given African country into data/raw/{country}/.

This script automates:
- WorldPop population TIFF
- GADM admin boundary JSON/GeoJSON
- OSM transmission line PBF + GeoJSON conversion
- NASA nightlight download when a valid URL and credentials are provided

The project pipeline will automatically use these files if present.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional

import requests
import h5py
import numpy as np
import rasterio
from rasterio.transform import from_bounds
import pandas as pd
import geopandas as gpd
from loguru import logger
from scipy.spatial import Voronoi as ScipyVoronoi
from shapely.ops import unary_union, polygonize
from shapely.geometry import LineString, GeometryCollection

BASE_URL = "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200"
NASA_DATASET = "VNP46A4"

sys.path.insert(0, ".")

from app.core.config import settings, AFRICA_COUNTRIES

GEOFABRIK_SLUG_OVERRIDES = {
    "drc": "democratic-republic-of-the-congo",
    "ivory_coast": "cote-d-ivoire",
    "republic_of_congo": "republic-of-congo",
    "south_africa": "south-africa",
    "south_sudan": "south-sudan",
    "central_african_republic": "central-african-republic",
    "sao_tome_and_principe": "sao-tome-and-principe",
    "cape_verde": "cape-verde",
}

COUNTRY_TILES = {
    # ── West Africa ──────────────────────────────────────────
    "nigeria":           ["h18v07", "h18v08", "h19v07", "h19v08"],
    "ghana":             ["h17v07", "h17v08", "h18v07", "h18v08"],
    "senegal":           ["h16v07"],
    "ivory_coast":       ["h17v07", "h17v08"],
    "cameroon":          ["h18v07", "h18v08", "h19v07", "h19v08"],
    "mali":              ["h17v06", "h17v07", "h18v06", "h18v07"],
    "burkina_faso":      ["h17v07", "h17v08", "h18v07", "h18v08"],
    "niger":             ["h18v06", "h18v07", "h19v06", "h19v07"],
    "guinea":            ["h16v07", "h16v08", "h17v07", "h17v08"],
    "guinea_bissau":     ["h16v07"],
    "sierra_leone":      ["h16v08"],
    "liberia":           ["h16v08", "h17v08"],
    "togo":              ["h17v07", "h17v08", "h18v07", "h18v08"],
    "benin":             ["h18v07", "h18v08"],
    "mauritania":        ["h16v06", "h16v07", "h17v06", "h17v07"],
    "cape_verde":        ["h15v07"],
    "gambia":            ["h16v07"],

    # ── East Africa ──────────────────────────────────────────
    "kenya":             ["h21v08", "h21v09", "h22v08", "h22v09"],
    "ethiopia":          ["h21v07", "h21v08", "h22v07", "h22v08"],
    "tanzania":          ["h20v09", "h20v10", "h21v09", "h21v10", "h22v09", "h22v10"],
    "uganda":            ["h20v08", "h20v09", "h21v08", "h21v09"],
    "rwanda":            ["h20v09", "h21v09"],
    "burundi":           ["h20v09", "h21v09"],
    "somalia":           ["h22v07", "h22v08", "h22v09", "h23v07", "h23v08", "h23v09"],
    "djibouti":          ["h22v07"],
    "eritrea":           ["h21v07", "h22v07"],

    # ── Central Africa ───────────────────────────────────────
    "drc":               ["h19v08", "h19v09", "h19v10", "h20v08", "h20v09",
                          "h20v10", "h21v08", "h21v09", "h21v10"],
    "central_african_republic": ["h19v07", "h19v08", "h20v07", "h20v08"],
    "chad":              ["h19v06", "h19v07", "h19v08", "h20v06", "h20v07", "h20v08"],
    "republic_of_congo": ["h19v08", "h19v09"],
    "gabon":             ["h18v08", "h18v09", "h19v08", "h19v09"],
    "equatorial_guinea": ["h18v08", "h19v08"],
    "sao_tome_and_principe": ["h18v08"],

    # ── Southern Africa ──────────────────────────────────────
    "south_africa":      ["h19v11", "h19v12", "h20v11", "h20v12", "h21v11", "h21v12"],
    "mozambique":        ["h21v10", "h21v11", "h22v10", "h22v11"],
    "zambia":            ["h20v09", "h20v10", "h21v09", "h21v10"],
    "zimbabwe":          ["h20v10", "h20v11", "h21v10", "h21v11"],
    "malawi":            ["h21v09", "h21v10"],
    "botswana":          ["h19v10", "h19v11", "h20v10", "h20v11"],
    "namibia":           ["h19v10", "h19v11", "h20v10", "h20v11"],
    "angola":            ["h19v09", "h19v10", "h20v09", "h20v10"],
    "madagascar":        ["h22v10", "h22v11", "h23v10", "h23v11"],
    "lesotho":           ["h20v11", "h20v12"],
    "eswatini":          ["h21v11"],
    "comoros":           ["h22v10"],
    "mauritius":         ["h23v10", "h23v11"],

    # ── North Africa ─────────────────────────────────────────
    "egypt":             ["h20v05", "h20v06", "h21v05", "h21v06"],
    "sudan":             ["h20v06", "h20v07", "h20v08", "h21v06", "h21v07", "h21v08"],
    "south_sudan":       ["h20v07", "h20v08", "h21v07", "h21v08"],
    "libya":             ["h18v05", "h18v06", "h18v07", "h19v05", "h19v06",
                          "h19v07", "h20v05", "h20v06", "h20v07"],
    "tunisia":           ["h18v05", "h19v05"],
    "algeria":           ["h17v05", "h17v06", "h17v07", "h18v05", "h18v06",
                          "h18v07", "h19v05", "h19v06", "h19v07"],
    "morocco":           ["h16v05", "h16v06", "h17v05", "h17v06"],

    # ── Europe (for testing) ──────────────────────────────────────
    "spain":   ["h17v04", "h18v04", "h17v05", "h18v05"],
    "england": ["h17v03", "h18v03"],
}

OSM_SLUGS = {
    "nigeria":                  "nigeria",
    "ghana":                    "ghana",
    "kenya":                    "kenya",
    "ethiopia":                 "ethiopia",
    "tanzania":                 "tanzania",
    "south_africa":             "south-africa",
    "drc":                      "congo-democratic-republic",
    "mozambique":               "mozambique",
    "zambia":                   "zambia",
    "senegal":                  "senegal-and-gambia",
    "cameroon":                 "cameroon",
    "angola":                   "angola",
    "mali":                     "mali",
    "niger":                    "niger",
    "chad":                     "chad",
    "madagascar":               "madagascar",
    "zimbabwe":                 "zimbabwe",
    "malawi":                   "malawi",
    "rwanda":                   "rwanda",
    "burundi":                  "burundi",
    "uganda":                   "uganda",
    "togo":                     "togo",
    "benin":                    "benin",
    "burkina_faso":             "burkina-faso",
    "guinea":                   "guinea",
    "ivory_coast":              "ivory-coast",
    "sierra_leone":             "sierra-leone",
    "liberia":                  "liberia",
    "botswana":                 "botswana",
    "namibia":                  "namibia",
    "gabon":                    "gabon",
    "eritrea":                  "eritrea",
    "south_sudan":              "south-sudan",
    "central_african_republic": "central-african-republic",
    "republic_of_congo":        "congo",
    "egypt":                    "egypt",
    "algeria":                  "algeria",
    "libya":                    "libya",
    "morocco":                  "morocco",
    "sudan":                    "sudan",
    "somalia":                  "somalia",
    "ethiopia":                 "ethiopia",
    "tunisia":                  "tunisia",
    "gambia":                   "senegal-and-gambia",
    "guinea_bissau":            "guinea-bissau",
    "mauritania":               "mauritania",
    "cape_verde":               "cape-verde",
    "lesotho":                  "lesotho",
    "eswatini":                 "swaziland",
    "comoros":                  "comoros",
    "spain":   "spain",      
    "england": "great-britain",
}

# ---------------------------------------------------------------------------
# VNP46A4 dataset candidates in priority order.
# The product uses grid "VIIRS_Grid_DNB_2d" (not "VNP_Grid_DNB" / "VIIRS_Grid_DNB")
# and stores the primary composite as "AllAngle_Composite_Snow_Free".
# h5py paths must NOT start with "/" — the leading slash is optional in the
# HDF-EOS spec but h5py resolves it without one.
# ---------------------------------------------------------------------------
NTL_DATASET_CANDIDATES = [
    "HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/AllAngle_Composite_Snow_Free",
    "HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/NearNadir_Composite_Snow_Free",
    "HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/OffNadir_Composite_Snow_Free",
    # Legacy / VNP46A1-style paths kept as fallback
    "HDFEOS/GRIDS/VNP_Grid_DNB/Data Fields/DNB_BRDF-Corrected_NTL",
    "HDFEOS/GRIDS/VIIRS_Grid_DNB/Data Fields/DNB_BRDF-Corrected_NTL",
    "DNB_BRDF-Corrected_NTL",
]

# VNP46A4 fill / special values (float32 radiance in nW/cm²/sr)
NTL_FILL_VALUE = 65535.0   # fill / missing
NTL_MAX_VALID  = 6553.4    # documented maximum valid radiance


def ensure_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def download_file(url: str, dest_path: Path, auth=None, headers=None, force: bool = False) -> bool:
    if dest_path.exists() and not force:
        print(f"Skipping existing file: {dest_path}")
        return True

    ensure_dir(dest_path)
    print(f"Downloading {url} -> {dest_path}")
    try:
        with requests.get(url, stream=True, auth=auth, headers=headers, timeout=60) as response:
            if response.status_code != 200:
                print(f"ERROR: HTTP {response.status_code} downloading {url}")
                return False
            with open(dest_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
        return True
    except Exception as exc:
        print(f"ERROR: Failed to download {url}: {exc}")
        return False


def get_country_key(country_arg: str | None) -> str:
    key = (country_arg or settings.active_country or "").lower().strip()
    if key not in AFRICA_COUNTRIES:
        raise ValueError(f"Unknown country key '{key}'. Valid keys: {', '.join(sorted(AFRICA_COUNTRIES.keys()))}")
    return key


def worldpop_url(country_key: str, year: int = 2020) -> str:
    year = min(year, 2020)  # Cap at 2020 as that's the latest available
    iso3 = AFRICA_COUNTRIES[country_key]["iso3"]
    iso3_dir = iso3.upper()
    iso3_file = iso3.lower()
    return (
        f"https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/{year}/"
        f"{iso3_dir}/{iso3_file}_ppp_{year}_1km_Aggregated_UNadj.tif"
    )


def download_worldpop(country_key: str, output_dir: Path, year: int = 2020, force: bool = False) -> bool:
    dest = output_dir / "population.tif"
    url = worldpop_url(country_key, year=year)
    return download_file(url, dest, force=force)


def download_admin_boundaries(country_key: str, output_dir: Path, force: bool = False) -> bool:
    iso3 = AFRICA_COUNTRIES[country_key]["iso3"].upper()
    url = f"https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_{iso3}_1.json"
    dest = output_dir / "admin_boundaries.geojson"
    return download_file(url, dest, force=force)


def get_geofabrik_slug(country_key: str) -> str:
    if country_key in GEOFABRIK_SLUG_OVERRIDES:
        return GEOFABRIK_SLUG_OVERRIDES[country_key]
    return country_key.replace("_", "-")


def download_osm_transmission_lines(country_key: str, output_dir: Path, force: bool = False) -> bool:
    print(f"Preparing to download OSM transmission lines for {country_key}...")
    EUROPE = ["spain", "england", "france", "germany"]
    ASIA   = ["india", "bangladesh"]
    slug = get_geofabrik_slug(country_key)
    if country_key in EUROPE:
        url = f"https://download.geofabrik.de/europe/{slug}-latest.osm.pbf"
    elif country_key in ASIA:
        url = f"https://download.geofabrik.de/asia/{slug}-latest.osm.pbf"
    else:
        url = f"https://download.geofabrik.de/africa/{slug}-latest.osm.pbf"
    tmp_pbf = Path("/tmp") / f"{slug}-latest.osm.pbf"
    dest = output_dir / "transmission_lines.geojson"

    ok = download_file(url, tmp_pbf, force=force)
    if not ok:
        return False

    print(f"Converting OSM power lines to GeoJSON: {tmp_pbf} -> {dest}")
    ensure_dir(dest)

    # ── Try osmium first (handles .pbf natively, faster and reliable) ──
    osmium_available = shutil.which("osmium") is not None
    if osmium_available:
        filtered_pbf = Path("/tmp") / f"{slug}-power.osm.pbf"
        try:
            # Step 1: filter to power lines only
            subprocess.run([
                "osmium", "tags-filter",
                str(tmp_pbf),
                "w/power=line", "w/power=cable", "w/power=minor_line",
                "-o", str(filtered_pbf),
                "--overwrite",
            ], capture_output=True, check=True)

            # Step 2: convert filtered pbf to GeoJSON
            subprocess.run([
                "osmium", "export",
                str(filtered_pbf),
                "-o", str(dest),
                "--geometry-types=linestring",
                "--overwrite",
            ], check=True, capture_output=True)

            filtered_pbf.unlink(missing_ok=True)
            print(f"Extracted transmission lines using osmium -> {dest}")
            return True
        except subprocess.CalledProcessError as exc:
            print(f"osmium failed: {exc.stderr.decode() if exc.stderr else exc} — falling back to ogr2ogr")
            filtered_pbf.unlink(missing_ok=True)

    # ── Fallback: ogr2ogr with other_tags filter (works without OSM driver) ──
    sql = (
        "SELECT * FROM lines "
        "WHERE other_tags LIKE '%power%line%' "
        "OR other_tags LIKE '%power%cable%'"
    )
    cmd = [
        "ogr2ogr",
        "-overwrite",
        "-f", "GeoJSON",
        str(dest),
        str(tmp_pbf),
        "-sql", sql,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"ERROR: ogr2ogr failed: {result.stderr}")
            return False
        return True
    except Exception as exc:
        print(f"ERROR: ogr2ogr failed: {exc}")
        return False


def check_file_exists(token: str, tile: str, year: int) -> Optional[tuple[str, str]]:
    """
    Check if nightlight files exist in NASA's LAADS DAAC for a given tile and year,
    and return the download URL and filename for the latest available version.
    """
    if not token:
        raise ValueError("NASA Earthdata token is required")

    base_url_yearly = f"{BASE_URL}/{NASA_DATASET}/{year}/001"
    check_url = f"{base_url_yearly}.json"
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = requests.get(check_url, headers=headers, timeout=30)
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Failed to connect to NASA API: {e}")

    if resp.status_code == 401:
        raise ValueError("Invalid NASA Earthdata token")
    elif resp.status_code == 403:
        raise ValueError("Access forbidden - check token permissions")
    elif resp.status_code != 200:
        raise Exception(f"NASA API error: HTTP {resp.status_code} - {resp.text}")

    try:
        data = resp.json()
        all_files = data.get('content', [])
    except ValueError as e:
        raise Exception(f"Invalid JSON response from NASA API: {e}")

    if not all_files:
        print(f"Warning: No files found in NASA directory {base_url_yearly}")
        return None

    pattern = f"VNP46A4.A{year}001.{tile}."
    matching_files = [
        f for f in all_files
        if f.get("name", "").startswith(pattern) and f.get("name", "").endswith(".h5")
    ]

    if not matching_files:
        print(f"Warning: No files match pattern '{pattern}*.h5' in NASA directory")
        return None

    matching_files.sort(key=lambda x: x.get("name", ""), reverse=True)
    latest_file = matching_files[0]
    download_url = latest_file.get("downloadsLink")
    filename = latest_file.get("name")

    if not download_url or not filename:
        print(f"Warning: No download link or filename found for file {latest_file}")
        return None

    print(f"Found file: {filename}")
    return str(download_url), str(filename)


def download_nightlight(token: str, country: str, output_dir: Path, year: int, force: bool = False) -> bool:
    if not token:
        print("ERROR: NASA Earthdata token is required")
        return False

    country_lower = country.lower()
    if country_lower not in COUNTRY_TILES:
        print(f"ERROR: Unknown country '{country}'. Available: {list(COUNTRY_TILES.keys())}")
        return False

    tiles = COUNTRY_TILES[country_lower]
    output_dir.mkdir(parents=True, exist_ok=True)

    success_count = 0
    total_tiles = len(tiles)

    for i, tile in enumerate(tiles, 1):
        print(f"[{i}/{total_tiles}] Checking availability for tile {tile}...")
        result = check_file_exists(token, tile, year)
        if not result:
            print(f"[{i}/{total_tiles}] No file available for tile {tile} — skipping")
            continue

        url, file_name = result
        h5_path = output_dir / file_name

        if h5_path.exists() and not force:
            print(f"[{i}/{total_tiles}] Skipping existing file: {h5_path}")
            success_count += 1
            continue

        try:
            print(f"[{i}/{total_tiles}] Downloading {file_name}...")
            headers = {"Authorization": f"Bearer {token}"}

            with requests.get(url, headers=headers, stream=True, timeout=300) as resp:
                resp.raise_for_status()
                total_size = int(resp.headers.get('content-length', 0))

                with open(h5_path, 'wb') as f:
                    downloaded = 0
                    for chunk in resp.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total_size > 0:
                                progress = int(50 * downloaded / total_size)
                                print(f"\r[{i}/{total_tiles}] [{'#' * progress}{'.' * (50-progress)}] {downloaded}/{total_size} bytes", end='', flush=True)

                print(f"\n[{i}/{total_tiles}] Downloaded: {h5_path}")

            success_count += 1

        except ValueError as e:
            print(f"[{i}/{total_tiles}] Authentication error: {e}")
            return False
        except ConnectionError as e:
            print(f"[{i}/{total_tiles}] Connection error: {e}")
            return False
        except requests.exceptions.RequestException as e:
            print(f"[{i}/{total_tiles}] Download failed for {file_name}: {e}")
            continue
        except Exception as e:
            print(f"[{i}/{total_tiles}] Unexpected error downloading {file_name}: {e}")
            continue

    print(f"Downloaded {success_count}/{total_tiles} nightlight tiles for {country}")
    return success_count > 0


def convert_h5_to_tiff(h5_path: Path, tiff_path: Path) -> bool:
    """
    Convert a NASA VNP46A4 nightlight H5 file to a float32 GeoTIFF.

    VNP46A4 stores monthly composites in:
      HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/AllAngle_Composite_Snow_Free
    Values are float32 radiance in nW/cm²/sr; fill value is 65535.0.
    Tile size is 2400 × 2400 pixels at ~15 arc-second resolution.
    """
    try:
        with h5py.File(h5_path, 'r') as h5_file:

            # --- FIX 1: search correct dataset paths for VNP46A4 ---
            data = None
            found_path = None
            for candidate in NTL_DATASET_CANDIDATES:
                if candidate in h5_file:
                    data = h5_file[candidate][:]
                    found_path = candidate
                    break

            if data is None:
                print(f"ERROR: Could not find nightlight data in {h5_path}")
                print("Available datasets:")
                def _print_ds(name, obj):
                    if isinstance(obj, h5py.Dataset):
                        print(f"  Dataset: {name} - shape: {obj.shape} - dtype: {obj.dtype}")
                h5_file.visititems(_print_ds)
                return False

            print(f"Using dataset: {found_path}")

            # --- FIX 2: mask fill values before any scaling ---
            data = data.astype(np.float32)
            data[data >= NTL_FILL_VALUE] = np.nan   # fill / missing → NaN
            data[data > NTL_MAX_VALID]   = np.nan   # above-range artefacts → NaN

            height, width = data.shape

            # --- FIX 3: VNP46A4 tiles are 2400×2400, not 1200×1200 ---
            if height != 2400 or width != 2400:
                print(f"Warning: Unexpected data dimensions {height}×{width}, expected 2400×2400")

            # Parse tile coordinates from filename
            # e.g. VNP46A4.A2025001.h20v05.002.2026076195129.h5
            filename = h5_path.name
            parts = filename.split('.')
            transform = from_bounds(-180, -90, 180, 90, width, height)  # safe fallback

            if len(parts) >= 3:
                tile_str = parts[2]  # "h20v05"
                if tile_str.startswith('h') and 'v' in tile_str:
                    try:
                        h_tile = int(tile_str[1:tile_str.index('v')])
                        v_tile = int(tile_str[tile_str.index('v') + 1:])
                        # VIIRS sinusoidal tiles are 10° × 10°
                        ul_lon = h_tile * 10 - 180
                        ul_lat = 90 - v_tile * 10
                        transform = from_bounds(ul_lon, ul_lat - 10, ul_lon + 10, ul_lat, width, height)
                        print(f"Tile {tile_str}: bounds=({ul_lon}, {ul_lat - 10}, {ul_lon + 10}, {ul_lat})")
                    except (ValueError, IndexError) as e:
                        print(f"Warning: Could not parse tile coordinates from {filename}: {e}")
                else:
                    print(f"Warning: Unrecognised tile string '{tile_str}' in {filename}")

            # Write as float32 GeoTIFF; NaN cells become nodata
            with rasterio.open(
                tiff_path,
                'w',
                driver='GTiff',
                height=height,
                width=width,
                count=1,
                dtype=rasterio.float32,
                crs='EPSG:4326',
                transform=transform,
                nodata=np.nan,
                compress='lzw',
            ) as dst:
                dst.write(data, 1)

            print(f"Converted {h5_path} -> {tiff_path}")
            return True

    except Exception as e:
        print(f"ERROR: Failed to convert {h5_path} to TIFF: {e}")
        import traceback
        traceback.print_exc()
        return False


def merge_nightlight_tiles(tiff_files: list[Path], output_path: Path) -> bool:
    """
    Merge multiple VIIRS nightlight TIFF tiles into a single mosaic.
    """
    if not tiff_files:
        print("ERROR: No TIFF files to merge")
        return False

    try:
        import rasterio.merge

        sources = [rasterio.open(str(f)) for f in tiff_files]
        try:
            merged, transform = rasterio.merge.merge(sources, nodata=np.nan)
        finally:
            for src in sources:
                src.close()

        with rasterio.open(str(tiff_files[0])) as first:
            meta = first.meta

        meta.update({
            'height':    merged.shape[1],
            'width':     merged.shape[2],
            'count':     merged.shape[0],
            'transform': transform,
            'dtype':     merged.dtype,
            'nodata':    np.nan,
            'compress':  'lzw',
        })

        with rasterio.open(str(output_path), 'w', **meta) as dst:
            dst.write(merged)

        print(f"Merged {len(tiff_files)} tiles -> {output_path}")
        return True

    except Exception as e:
        print(f"ERROR: Failed to merge TIFF tiles: {e}")
        import traceback
        traceback.print_exc()
        return False


def process_nightlight_tiles(country: str, input_dir: Path, output_dir: Path, year: int, force: bool = False) -> bool:
    """
    Convert all H5 nightlight tiles for a country to a single merged GeoTIFF.
    Missing tiles are skipped with a warning; processing continues with whatever
    tiles ARE available so that a partial-coverage result is still produced.
    """
    country_lower = country.lower()
    if country_lower not in COUNTRY_TILES:
        print(f"ERROR: Unknown country '{country}'")
        return False

    tiles = COUNTRY_TILES[country_lower]
    output_dir.mkdir(parents=True, exist_ok=True)

    merged_output = output_dir / "nightlight.tif"
    temp_tiff_dir = output_dir / ".tiff_temp"
    temp_tiff_dir.mkdir(parents=True, exist_ok=True)

    tiff_files = []
    converted = 0
    skipped  = 0

    for tile in tiles:
        # Support both dot-separated (NASA original) and underscore-separated filenames
        h5_files = (
            list(input_dir.glob(f"VNP46A4.A{year}001.{tile}.*.h5")) +
            list(input_dir.glob(f"VNP46A4_A{year}001_{tile}_*.h5"))
        )

        if not h5_files:
            print(f"Warning: No H5 file found for tile {tile} — skipping (tile may have no data for this period)")
            skipped += 1
            continue

        h5_path = h5_files[0]
        temp_tiff_path = temp_tiff_dir / f"nightlight_{tile}.tif"

        if temp_tiff_path.exists() and not force:
            print(f"Skipping existing TIFF: {temp_tiff_path}")
            tiff_files.append(temp_tiff_path)
            converted += 1
            continue

        if convert_h5_to_tiff(h5_path, temp_tiff_path):
            tiff_files.append(temp_tiff_path)
            converted += 1
        else:
            print(f"Warning: Failed to convert H5 to TIFF for tile {tile}")
            skipped += 1

    # Fail only if every single tile failed — partial coverage is acceptable
    if not tiff_files:
        print(f"ERROR: No TIFF files were created ({skipped}/{len(tiles)} tiles failed or missing)")
        return False

    if skipped:
        print(f"Note: {skipped}/{len(tiles)} tile(s) unavailable — nightlight.tif will have partial coverage")

    print(f"Converted {converted}/{len(tiles)} H5 tiles to TIFF")

    if len(tiff_files) == 1:
        shutil.copy(tiff_files[0], merged_output)
        print(f"Single tile — copied to {merged_output}")
    else:
        if not merge_nightlight_tiles(tiff_files, merged_output):
            print("ERROR: Failed to merge TIFF tiles")
            return False

    if not merged_output.exists():
        print(f"ERROR: Merged output file not created: {merged_output}")
        return False

    print(f"Nightlight processing complete: {merged_output} ({merged_output.stat().st_size} bytes)")

    try:
        shutil.rmtree(temp_tiff_dir)
    except Exception as e:
        print(f"Warning: Could not clean up temporary TIFF directory: {e}")

    return True


# ─────────────────────────────────────────────────────────────────────────
# SME Data Functions — OSM and Overture Maps
# ─────────────────────────────────────────────────────────────────────────

def _extract_osm_tags(row: pd.Series) -> dict:
    """Extract OSM tags from a row (either direct columns or from other_tags)."""
    tags = {}
    
    # Try to get directly from columns first (if ogr2ogr flattened them)
    for field in ["shop", "amenity", "craft", "name"]:
        if field in row and pd.notna(row[field]) and row[field]:
            tags[field] = str(row[field])
    
    # Also try to parse other_tags if it exists (OSM hstore format)
    if "other_tags" in row and pd.notna(row["other_tags"]):
        try:
            other_tags_str = str(row["other_tags"])
            # Parse hstore format: "key1"=>"value1", "key2"=>"value2"
            import re
            matches = re.findall(r'"([^"]+)"=>"([^"]*)"', other_tags_str)
            for key, value in matches:
                tags[key.lower()] = value.lower() if value else ""
        except Exception:
            pass  # If parsing fails, just skip
    
    return tags


def _classify_osm_business(row: pd.Series) -> str:
    """Classify OSM business point into one of 5 SME categories based on tags."""
    tags = _extract_osm_tags(row)
    if not tags:
        return None
    
    shop = tags.get("shop", "").lower()
    amenity = tags.get("amenity", "").lower()
    craft = tags.get("craft", "").lower()
    
    # Markets
    if amenity == "marketplace" or shop == "marketplace":
        return "markets"
    
    # Agricultural shops
    if any(x in shop for x in ["agricultural", "farm", "seed", "agronomic", "fertilizer", "garden_centre"]):
        return "agri_shops"
    if any(x in amenity for x in ["farm", "agricultural"]):
        return "agri_shops"
    
    # Repair shops
    if "repair" in shop or amenity == "repair_shop":
        return "repair_shops"
    if "repair" in craft:
        return "repair_shops"
    
    # Banks/MFI
    if amenity in ["bank", "atm", "bureau_de_change"]:
        return "banks_mfi"
    if any(x in shop for x in ["bank", "microfinance"]):
        return "banks_mfi"
    
    # Transport hubs
    if amenity in ["fuel", "bus_station", "taxi", "parking", "car_rental", "car_wash"]:
        return "transport_hubs"
    if shop in ["fuel", "car"]:
        return "transport_hubs"
    
    return None


def _extract_overture_category(row: pd.Series) -> str:
    """Extract primary category from Overture Place data."""
    # Try direct column first
    if "categories" in row and pd.notna(row["categories"]):
        try:
            import json
            if isinstance(row["categories"], str):
                cats = json.loads(row["categories"])
            else:
                cats = row["categories"]
            
            if isinstance(cats, dict) and "primary" in cats:
                return cats["primary"]
            elif isinstance(cats, list) and len(cats) > 0:
                return cats[0]
        except Exception:
            pass
    
    # Try category_primary column
    if "category_primary" in row and pd.notna(row["category_primary"]):
        return str(row["category_primary"])
    
    # Try generic name or type columns
    for col in ["name", "type", "category", "categories"]:
        if col in row and pd.notna(row[col]):
            val = str(row[col])
            if val and val != "nan":
                return val
    
    return None


def _classify_overture_place(row: pd.Series) -> str:
    """Classify Overture place into one of 5 SME categories based on primary category."""
    category_primary = _extract_overture_category(row)
    if not category_primary:
        return None
    
    cat = category_primary.lower()
    
    if any(x in cat for x in ["market", "shopping", "retail"]):
        return "markets"
    if any(x in cat for x in ["agricultural", "farm", "garden", "nursery"]):
        return "agri_shops"
    if any(x in cat for x in ["repair", "maintenance", "service"]):
        return "repair_shops"
    if any(x in cat for x in ["bank", "financial", "money", "credit"]):
        return "banks_mfi"
    if any(x in cat for x in ["gas", "fuel", "transport", "parking", "taxi", "bus", "station"]):
        return "transport_hubs"
    
    return None


def _calculate_market_activity_score(markets: int, agri_shops: int, repair_shops: int, 
                                     banks_mfi: int, transport_hubs: int) -> float:
    """Calculate market activity score based on business counts and weights."""
    score = (
        markets * 0.35 +
        agri_shops * 0.25 +
        repair_shops * 0.15 +
        banks_mfi * 0.15 +
        transport_hubs * 0.10
    )
    return round(score, 2)


def download_osm_sme_data(country_key: str) -> bool:
    """
    Download OSM data from Geofabrik, extract SME points by business type,
    aggregate by admin region, and save as CSV.
    
    Args:
        country_key: Country identifier (e.g., 'nigeria', 'kenya')
    
    Returns:
        True on success, False on failure
    """
    try:
        key = country_key.lower().strip()
        if key not in AFRICA_COUNTRIES:
            logger.error("Unknown country key: '{}'", key)
            return False
        
        country_name = AFRICA_COUNTRIES[key]["name"]
        output_csv = Path(f"data/raw/{key}/sme_data.csv")
        
        # Skip if already exists
        if output_csv.exists():
            logger.info("SME CSV already exists for {}, skipping OSM download", country_name)
            return True
        
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        
        # Get OSM slug and build URLs
        osm_slug = OSM_SLUGS.get(key, key.replace("_", "-"))
        EUROPE_KEYS = ["spain", "england", "france", "germany"]
        ASIA_KEYS   = ["india", "bangladesh"]

        if country_key in EUROPE_KEYS:
            osm_url = f"https://download.geofabrik.de/europe/{osm_slug}-latest.osm.pbf"
        elif country_key in ASIA_KEYS:
            osm_url = f"https://download.geofabrik.de/asia/{osm_slug}-latest.osm.pbf"
        else:
            osm_url = f"https://download.geofabrik.de/africa/{osm_slug}-latest.osm.pbf"
        osm_file = output_csv.parent / f"{osm_slug}-latest.osm.pbf"
        geojson_file = output_csv.parent / "osm_businesses_temp.geojson"
        
        logger.info("Downloading OSM data for {} from {}", country_name, osm_url)
        
        # Download OSM file
        if not download_file(osm_url, osm_file, force=False):
            logger.error("Failed to download OSM file for {}", country_name)
            return False
        
        logger.info("Extracting SME points from OSM using osmium/ogr2ogr...")

        # ── Try osmium first (reliable .pbf support) ──────────────────
        osmium_available = shutil.which("osmium") is not None
        extraction_ok = False

        if osmium_available:
            filtered_pbf = output_csv.parent / f"{osm_slug}-sme.osm.pbf"
            try:
                # Filter OSM to only nodes with shop/amenity/craft tags
                subprocess.run([
                    "osmium", "tags-filter",
                    str(osm_file),
                    "n/shop", "n/amenity", "n/craft",
                    "-o", str(filtered_pbf),
                    "--overwrite",
                ], check=True, capture_output=True, text=True)

                # Export filtered nodes as GeoJSON
                subprocess.run([
                    "osmium", "export",
                    str(filtered_pbf),
                    "-o", str(geojson_file),
                    "--geometry-types=point",
                    "--overwrite",
                ], check=True, capture_output=True, text=True)

                filtered_pbf.unlink(missing_ok=True)
                extraction_ok = True
                logger.info("Extracted OSM SME points using osmium -> {}", geojson_file)

            except subprocess.CalledProcessError as exc:
                logger.warning("osmium failed: {} — falling back to ogr2ogr", exc)
                filtered_pbf.unlink(missing_ok=True)

        # ── Fallback: ogr2ogr with other_tags filter ──────────────────
        if not extraction_ok:
            sql_filter = (
                "SELECT * FROM points WHERE "
                "other_tags LIKE '%shop%' OR "
                "other_tags LIKE '%amenity%' OR "
                "other_tags LIKE '%craft%repair%'"
            )
            ogr_cmd = [
                "ogr2ogr", "-f", "GeoJSON",
                "-sql", sql_filter,
                str(geojson_file),
                str(osm_file),
            ]
            result = subprocess.run(ogr_cmd, capture_output=True, text=True)
            if result.returncode != 0:
                logger.error("ogr2ogr extraction failed: {}", result.stderr)
                osm_file.unlink(missing_ok=True)
                return False
            extraction_ok = True
            logger.info("Extracted OSM points to {}", geojson_file)
        
        # Load admin boundaries — auto-download if missing
        admin_path = output_csv.parent / "admin_boundaries.geojson"
        if not admin_path.exists():
            logger.warning(
                "Admin boundaries not found at {} — attempting auto-download...",
                admin_path
            )
            admin_ok = download_admin_boundaries(key, output_csv.parent, force=False)
            if not admin_ok or not admin_path.exists():
                logger.error(
                    "Cannot aggregate SME data without admin boundaries for {}. "
                    "Run: python scripts/download_data.py --country {} --skip-osm --skip-population --skip-nightlight",
                    country_name, key
                )
                osm_file.unlink(missing_ok=True)
                geojson_file.unlink(missing_ok=True)
                return False
            logger.info("Admin boundaries downloaded successfully for {}", country_name)
        
        logger.info("Loading admin boundaries...")
        admin_gdf = gpd.read_file(admin_path)
        if admin_gdf.crs and admin_gdf.crs.to_epsg() != 4326:
            admin_gdf = admin_gdf.to_crs("EPSG:4326")
        
        # Load extracted business points
        logger.info("Loading extracted business points...")
        try:
            businesses_gdf = gpd.read_file(geojson_file)
        except Exception as e:
            logger.warning("No valid business points extracted: {}", str(e))
            osm_file.unlink(missing_ok=True)
            geojson_file.unlink(missing_ok=True)
            return False
        
        if businesses_gdf.crs and businesses_gdf.crs.to_epsg() != 4326:
            businesses_gdf = businesses_gdf.to_crs("EPSG:4326")
        
        # Classify each business based on properties
        logger.info("Classifying {} businesses...", len(businesses_gdf))
        businesses_gdf["sme_category"] = businesses_gdf.apply(
            lambda row: _classify_osm_business(row),
            axis=1
        )
        
        # Remove unclassified points
        businesses_gdf = businesses_gdf[businesses_gdf["sme_category"].notna()].copy()
        logger.info("Classified {} businesses into SME categories", len(businesses_gdf))
        
        if len(businesses_gdf) == 0:
            logger.warning("No SME businesses found in OSM for {}", country_name)
            osm_file.unlink(missing_ok=True)
            geojson_file.unlink(missing_ok=True)
            return False
        
        # Spatial join: businesses to admin regions
        logger.info("Performing spatial join with admin boundaries...")
        joined = gpd.sjoin(businesses_gdf, admin_gdf, how="left", predicate="within")
        
        # Find region column (NAME_2, NAME_1, name, region, etc.)
        region_col = None
        for col in admin_gdf.columns:
            if col.upper() in ["NAME_2", "NAME_1", "NAME", "REGION", "DISTRICT", "ADM1_NAME", "ADM2_NAME"]:
                region_col = col
                break
        
        if not region_col:
            logger.error("Could not identify region/admin column in admin boundaries")
            osm_file.unlink(missing_ok=True)
            geojson_file.unlink(missing_ok=True)
            return False
        
        # Aggregate counts by region and category
        agg_data = []
        for region_name in joined[region_col].dropna().unique():
            region_data = joined[joined[region_col] == region_name]
            counts = region_data["sme_category"].value_counts()
            
            markets = int(counts.get("markets", 0))
            agri_shops = int(counts.get("agri_shops", 0))
            repair_shops = int(counts.get("repair_shops", 0))
            banks_mfi = int(counts.get("banks_mfi", 0))
            transport_hubs = int(counts.get("transport_hubs", 0))
            
            sme_total = markets + agri_shops + repair_shops + banks_mfi + transport_hubs
            market_activity_score = _calculate_market_activity_score(
                markets, agri_shops, repair_shops, banks_mfi, transport_hubs
            )
            
            agg_data.append({
                "cluster_name": f"{region_name} — SME Hub",
                "state": region_name,
                "region": region_name,
                "markets": markets,
                "agri_shops": agri_shops,
                "repair_shops": repair_shops,
                "banks_mfi": banks_mfi,
                "transport_hubs": transport_hubs,
                "sme_total": sme_total,
                "market_activity_score": market_activity_score,
            })
        
        if not agg_data:
            logger.warning("No regional SME aggregates created for {}", country_name)
            osm_file.unlink(missing_ok=True)
            geojson_file.unlink(missing_ok=True)
            return False
        
        # Save to CSV
        df = pd.DataFrame(agg_data)
        df.to_csv(output_csv, index=False)
        logger.info("Saved OSM SME data to {} | {} regions", output_csv, len(df))
        
        # Cleanup
        osm_file.unlink(missing_ok=True)
        geojson_file.unlink(missing_ok=True)
        
        return True
        
    except Exception as e:
        logger.error("Error downloading OSM SME data for {}: {}", country_key, str(e))
        return False


def download_overture_sme_data(country_key: str) -> bool:
    """
    Download SME data from Overture Maps using CLI, classify by category,
    aggregate by admin region, and optionally merge with existing OSM data.
    
    Args:
        country_key: Country identifier (e.g., 'nigeria', 'kenya')
    
    Returns:
        True on success, False on failure
    """
    try:
        key = country_key.lower().strip()
        if key not in AFRICA_COUNTRIES:
            logger.error("Unknown country key: '{}'", key)
            return False
        
        country_name = AFRICA_COUNTRIES[key]["name"]
        country_meta = AFRICA_COUNTRIES[key]
        output_csv = Path(f"data/raw/{key}/sme_data.csv")
        
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        temp_geojson = output_csv.parent / "overture_places_temp.geojson"
        
        # Ensure overturemaps package is installed
        try:
            import overturemaps  # noqa
        except ImportError:
            logger.info("Installing overturemaps package...")
            result = subprocess.run(
                [sys.executable, "-m", "pip", "install", "overturemaps", "-q"],
                capture_output=True,
                text=True
            )
            if result.returncode != 0:
                logger.error("Failed to install overturemaps: {}", result.stderr)
                return False
            logger.info("overturemaps package installed successfully")
        
        # Get country bounding box (minx, miny, maxx, maxy)
        minx, miny, maxx, maxy = country_meta["bbox"]
        bbox_str = f"{minx},{miny},{maxx},{maxy}"
        
        logger.info("Downloading Overture Places data for {} | bbox={}", country_name, bbox_str)
        
        # Run Overture CLI command
        cmd = [
            "overturemaps", "download",
            f"--bbox={bbox_str}",
            "-f", "geojson",
            "--type=place",
            "-o", str(temp_geojson)
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if result.returncode != 0:
                logger.warning("Overture download failed with exit code {}: {}", result.returncode, result.stderr)
                if result.stdout:
                    logger.warning("Overture stdout: {}", result.stdout)
                return False
        except subprocess.TimeoutExpired:
            logger.warning("Overture download timed out for {}", country_name)
            return False
        except FileNotFoundError:
            logger.error("overturemaps CLI not found. Install with: pip install overturemaps")
            return False
        except Exception as e:
            logger.error("Unexpected error running overturemaps: {}", str(e))
            return False
        
        if not temp_geojson.exists() or temp_geojson.stat().st_size == 0:
            logger.warning("Overture did not produce output for {}", country_name)
            temp_geojson.unlink(missing_ok=True)
            return False
        
        logger.info("Downloaded Overture Places to {}", temp_geojson)
        
        # Load admin boundaries for spatial join — auto-download if missing
        admin_path = output_csv.parent / "admin_boundaries.geojson"
        if not admin_path.exists():
            logger.warning(
                "Admin boundaries not found — attempting auto-download for {}...",
                country_name
            )
            admin_ok = download_admin_boundaries(key, output_csv.parent, force=False)
            if not admin_ok or not admin_path.exists():
                logger.error(
                    "Cannot aggregate Overture SME data without admin boundaries for {}",
                    country_name
                )
                temp_geojson.unlink(missing_ok=True)
                return False
            logger.info("Admin boundaries downloaded for {}", country_name)
        
        logger.info("Loading admin boundaries...")
        admin_gdf = gpd.read_file(admin_path)
        if admin_gdf.crs and admin_gdf.crs.to_epsg() != 4326:
            admin_gdf = admin_gdf.to_crs("EPSG:4326")
        
        # Load Overture places
        logger.info("Loading Overture Places...")
        try:
            places_gdf = gpd.read_file(temp_geojson)
            places_gdf = places_gdf.cx[minx:maxx, miny:maxy]
            places_gdf = places_gdf[places_gdf.geometry.is_valid & ~places_gdf.geometry.is_empty]
            logger.info("Overture points after bbox filter: {}", len(places_gdf))
        except Exception as e:
            logger.warning("Failed to read Overture GeoJSON: {}", str(e))
            temp_geojson.unlink(missing_ok=True)
            return False
        
        if places_gdf.crs and places_gdf.crs.to_epsg() != 4326:
            places_gdf = places_gdf.to_crs("EPSG:4326")
        
        # Classify places by primary category
        logger.info("Classifying {} Overture places...", len(places_gdf))
        places_gdf["sme_category"] = places_gdf.apply(
            lambda row: _classify_overture_place(row),
            axis=1
        )
        
        # Remove unclassified places
        places_gdf = places_gdf[places_gdf["sme_category"].notna()].copy()
        logger.info("Classified {} Overture places into SME categories", len(places_gdf))
        
        if len(places_gdf) == 0:
            logger.warning("No Overture SME places found for {}", country_name)
            temp_geojson.unlink(missing_ok=True)
            return False
        
        # Spatial join: places to admin regions
        logger.info("Performing spatial join with admin boundaries...")
        joined = gpd.sjoin(places_gdf, admin_gdf, how="left", predicate="within")
        
        # Find region column
        region_col = None
        for col in admin_gdf.columns:
            if col.upper() in ["NAME_2", "NAME_1", "NAME", "REGION", "DISTRICT", "ADM1_NAME", "ADM2_NAME"]:
                region_col = col
                break
        
        if not region_col:
            logger.error("Could not identify region/admin column in admin boundaries")
            temp_geojson.unlink(missing_ok=True)
            return False
        
        # Aggregate by region
        agg_data = []
        for region_name in joined[region_col].dropna().unique():
            region_data = joined[joined[region_col] == region_name]
            counts = region_data["sme_category"].value_counts()
            
            markets = int(counts.get("markets", 0))
            agri_shops = int(counts.get("agri_shops", 0))
            repair_shops = int(counts.get("repair_shops", 0))
            banks_mfi = int(counts.get("banks_mfi", 0))
            transport_hubs = int(counts.get("transport_hubs", 0))
            
            sme_total = markets + agri_shops + repair_shops + banks_mfi + transport_hubs
            market_activity_score = _calculate_market_activity_score(
                markets, agri_shops, repair_shops, banks_mfi, transport_hubs
            )
            
            agg_data.append({
                "cluster_name": f"{region_name} — SME Hub",
                "state": region_name,
                "region": region_name,
                "markets": markets,
                "agri_shops": agri_shops,
                "repair_shops": repair_shops,
                "banks_mfi": banks_mfi,
                "transport_hubs": transport_hubs,
                "sme_total": sme_total,
                "market_activity_score": market_activity_score,
            })
        
        if not agg_data:
            logger.warning("No regional SME aggregates created for Overture in {}", country_name)
            temp_geojson.unlink(missing_ok=True)
            return False
        
        
        df_overture = pd.DataFrame(agg_data)
        logger.info("columns: {}", df_overture.columns.tolist())
        if "cluster_name" not in df_overture.columns:
            df_overture["cluster_name"] = df_overture["state"] + " — SME Hub"
        logger.info("Aggregated Overture data into {} regions", len(df_overture))
        
        
        # Check if OSM data already exists and merge
        if output_csv.exists():
            logger.info("Merging Overture data with existing OSM SME data...")
            df_osm = pd.read_csv(output_csv)
            
            # Merge on region + state
            df_merged = df_osm.merge(
                df_overture,
                on=["region", "state"],
                how="outer",
                suffixes=("_osm", "_overture")
            )
            logger.info("Merged Overture with OSM data | {} total rows before combining counts", len(df_merged))
            
            # Combine counts from both sources
            for col in ["markets", "agri_shops", "repair_shops", "banks_mfi", "transport_hubs"]:
                col_osm = col + "_osm"
                col_overture = col + "_overture"
                if col_osm in df_merged.columns and col_overture in df_merged.columns:
                    df_merged[col] = (
                        df_merged[col_osm].fillna(0).astype(int) +
                        df_merged[col_overture].fillna(0).astype(int)
                    )
                elif col_osm in df_merged.columns:
                    df_merged[col] = df_merged[col_osm].fillna(0).astype(int)
                elif col_overture in df_merged.columns:
                    df_merged[col] = df_merged[col_overture].fillna(0).astype(int)
                else:
                    df_merged[col] = 0
            
            # Recalculate totals and score
            df_merged["sme_total"] = (
                df_merged["markets"] + df_merged["agri_shops"] +
                df_merged["repair_shops"] + df_merged["banks_mfi"] +
                df_merged["transport_hubs"]
            )
            df_merged["market_activity_score"] = df_merged.apply(
                lambda r: _calculate_market_activity_score(
                    int(r["markets"]), int(r["agri_shops"]), int(r["repair_shops"]),
                    int(r["banks_mfi"]), int(r["transport_hubs"])
                ),
                axis=1
            )

            logger.info("Recalculated totals and market activity score after merging")
            logger.info("Merged columns: {}", df_merged.columns.tolist())
            # Keep only final columns
            df_merged['cluster_name'] = df_merged['cluster_name_osm'].combine_first(df_merged['cluster_name_overture'])
            df_final = df_merged[[
                "cluster_name", "state", "region", "markets", "agri_shops",
                "repair_shops", "banks_mfi", "transport_hubs", "sme_total",
                "market_activity_score"
            ]].drop_duplicates(subset=["state", "region"]).reset_index(drop=True)
            logger.info("Final merged columns: {}", df_final.columns.tolist())
            logger.info("Merged Overture with OSM data | {} regions total", len(df_final))
        else:
            df_final = df_overture
        
        # Save merged/Overture result
        df_final.to_csv(output_csv, index=False)
        logger.info("Saved SME data (merged OSM + Overture) to {} | {} regions", output_csv, len(df_final))
        
        # Cleanup
        temp_geojson.unlink(missing_ok=True)
        
        return True
        
    except Exception as e:
        logger.error("Error downloading Overture SME data for {}: {}", country_key, str(e))
        return False


_OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]

_OVERPASS_HEADERS = {
    "User-Agent": "PUCMT/1.0 (Productive Use Cluster Mapping Tool)",
    "Content-Type": "application/x-www-form-urlencoded",
}


def _overpass_request(query: str, timeout: int = 120) -> Optional[dict]:
    """POST a query to Overpass, trying multiple public endpoints on failure."""
    for endpoint in _OVERPASS_ENDPOINTS:
        try:
            response = requests.post(
                endpoint,
                data={"data": query},
                headers=_OVERPASS_HEADERS,
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as exc:
            logger.warning("Overpass endpoint {} failed: {} — trying next", endpoint, exc)
        except ValueError as exc:
            logger.warning("Invalid JSON from {}: {} — trying next", endpoint, exc)
    logger.error("All Overpass endpoints failed for this query")
    return None


def _elements_to_records(elements: list, country_name: str, state_name: str) -> list:
    """Convert Overpass JSON elements to geometry records. Handles ways and relations."""
    from shapely.geometry import Polygon, MultiPolygon, Point

    records = []
    for el in elements:
        el_type = el.get("type")
        tags = el.get("tags", {})
        name = tags.get("name", "")
        place_type = tags.get("place", "") or tags.get("boundary", "") or tags.get("admin_level", "")
        geom = None

        if el_type == "way":
            coords = el.get("geometry", [])
            if len(coords) >= 3:
                try:
                    pts = [(c["lon"], c["lat"]) for c in coords]
                    geom = Polygon(pts)
                    if not geom.is_valid:
                        geom = geom.buffer(0)
                except Exception as exc:
                    logger.warning("Skipping way {}: {}", el.get("id"), exc)
                    continue

        elif el_type == "relation":
            outer_rings = []
            for member in el.get("members", []):
                if member.get("role") == "outer":
                    coords = member.get("geometry", [])
                    if len(coords) >= 3:
                        try:
                            pts = [(c["lon"], c["lat"]) for c in coords]
                            outer_rings.append(Polygon(pts))
                        except Exception as exc:
                            logger.warning("Skipping outer member of relation {}: {}", el.get("id"), exc)
            if not outer_rings:
                continue
            geom = outer_rings[0] if len(outer_rings) == 1 else MultiPolygon(outer_rings)
            if not geom.is_valid:
                geom = geom.buffer(0)

        elif el_type == "node":
            lat = el.get("lat")
            lon = el.get("lon")
            if lat is not None and lon is not None:
                # Buffer node points to small polygons (~500m radius)
                geom = Point(lon, lat).buffer(0.005)

        if geom is None or geom.is_empty:
            continue

        records.append({
            "name":         name,
            "place_type":   place_type,
            "geometry":     geom,
            "country":      country_name,
            "parent_state": state_name,
        })
    return records


def _get_state_bbox(key: str, state_name: str) -> Optional[tuple]:
    """
    Return (minx, miny, maxx, maxy) for a state by searching the country's
    already-downloaded admin_boundaries.geojson. Returns None if the file is
    missing or the state cannot be matched.
    """
    admin_path = Path(f"data/raw/{key}/admin_boundaries.geojson")
    if not admin_path.exists():
        return None
    try:
        adm = gpd.read_file(str(admin_path))
        if adm.crs and adm.crs.to_epsg() != 4326:
            adm = adm.to_crs("EPSG:4326")
        for col in ["NAME_1", "NAME_2", "name", "NAME", "shapeName", "VARNAME_1"]:
            if col not in adm.columns:
                continue
            match = adm[adm[col].str.lower() == state_name.lower()]
            if match.empty:
                match = adm[adm[col].str.lower().str.contains(state_name.lower(), na=False)]
            if not match.empty:
                bounds = match.total_bounds  # (minx, miny, maxx, maxy)
                logger.info(
                    "Found state bbox for {} from column '{}': {}",
                    state_name, col, bounds,
                )
                return tuple(bounds)
    except Exception as exc:
        logger.warning("Could not read state bbox from admin boundaries: {}", exc)
    return None


def _download_gadm_l2(country_key: str) -> Optional[Path]:
    """
    Ensure GADM Level 2 boundaries exist locally for country_key.
    Downloads from GADM 4.1 if not present.
    Returns the local path on success, None on failure.
    """
    key = country_key.lower().strip()
    l2_path = Path(f"data/raw/{key}/admin_boundaries_l2.geojson")
    if l2_path.exists():
        return l2_path

    iso3 = AFRICA_COUNTRIES[key]["iso3"].upper()
    url  = f"https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_{iso3}_2.json"
    logger.info("Downloading GADM Level 2 for {} from {}", key, url)
    ok = download_file(url, l2_path, force=False)
    if not ok or not l2_path.exists():
        logger.error("Failed to download GADM Level 2 for {}", key)
        return None
    return l2_path


def _load_gadm_l2_for_state(
    l2_path: Path,
    state_name: str,
    country_name: str,
) -> Optional[gpd.GeoDataFrame]:
    """
    Load GADM Level 2 GeoDataFrame filtered to state_name.
    Returns a GeoDataFrame with columns [name, region, geometry, country,
    parent_state] or None if nothing matched.
    """
    try:
        gdf = gpd.read_file(str(l2_path))
        if gdf.crs and gdf.crs.to_epsg() != 4326:
            gdf = gdf.to_crs("EPSG:4326")
    except Exception as exc:
        logger.error("Failed to read GADM L2 file {}: {}", l2_path, exc)
        return None

    # Find the NAME_1 column (state names live here in GADM L2)
    name1_col = next(
        (c for c in ["NAME_1", "VARNAME_1", "ENGTYPE_1"] if c in gdf.columns), None
    )
    if name1_col is None:
        logger.error("No NAME_1/VARNAME_1 column found in GADM L2 file")
        return None

    # Exact match first, then partial
    mask = gdf[name1_col].str.lower() == state_name.lower()
    gdf_state = gdf[mask]
    if gdf_state.empty:
        mask = gdf[name1_col].str.lower().str.contains(state_name.lower(), na=False)
        gdf_state = gdf[mask]
    if gdf_state.empty:
        logger.warning("State '{}' not found in GADM L2 column '{}'", state_name, name1_col)
        return None

    logger.info(
        "GADM L2: {} LGAs matched for state '{}' via column '{}'",
        len(gdf_state), state_name, name1_col,
    )

    # Use NAME_2 (LGA name) as the community name
    name2_col = next((c for c in ["NAME_2", "VARNAME_2"] if c in gdf_state.columns), None)
    if name2_col is None:
        logger.warning("No NAME_2/VARNAME_2 column in GADM L2 — skipping GADM source")
        return None

    out = gpd.GeoDataFrame(
        {
            "name":         gdf_state[name2_col].astype(str).str.strip().values,
            "region":       gdf_state[name1_col].astype(str).str.strip().values,
            "geometry":     gdf_state.geometry.values,
            "country":      country_name,
            "parent_state": state_name,
        },
        crs="EPSG:4326",
    )
    return out


def _osm_place_points_for_state(
    minx: float, miny: float, maxx: float, maxy: float,
    existing_names: set,
    country_name: str,
    state_name: str,
) -> gpd.GeoDataFrame:
    """
    Query Overpass for named place nodes within the bbox, convert each to a
    0.02-degree circular buffer, and return only names not in existing_names.
    Returns an empty GeoDataFrame if the query fails or yields nothing new.
    """
    from shapely.geometry import Point

    overpass_query = f"""
[out:json][timeout:120];
(
  node["place"~"suburb|neighbourhood|quarter|village|town|hamlet|locality"]["name"](
    {miny},{minx},{maxy},{maxx}
  );
);
out body;
"""
    data = _overpass_request(overpass_query, timeout=180)
    if not data:
        logger.warning("OSM place-point query returned no data for {} / {}", country_name, state_name)
        return gpd.GeoDataFrame(columns=["name", "region", "geometry", "country", "parent_state"],
                                crs="EPSG:4326")

    elements = data.get("elements", [])
    logger.info("OSM place nodes returned: {} elements for {} / {}", len(elements), country_name, state_name)

    records = []
    for el in elements:
        if el.get("type") != "node":
            continue
        name = el.get("tags", {}).get("name", "").strip()
        if not name or name.lower() in existing_names:
            continue
        lat = el.get("lat")
        lon = el.get("lon")
        if lat is None or lon is None:
            continue
        geom = Point(lon, lat).buffer(0.02)
        records.append({
            "name":         name,
            "region":       state_name,
            "geometry":     geom,
            "country":      country_name,
            "parent_state": state_name,
        })

    if not records:
        return gpd.GeoDataFrame(columns=["name", "region", "geometry", "country", "parent_state"],
                                crs="EPSG:4326")

    return gpd.GeoDataFrame(records, crs="EPSG:4326")


def _clean_community_gdf(gdf: gpd.GeoDataFrame, country_name: str, state_name: str) -> gpd.GeoDataFrame:
    """
    Apply all geometry and name validation steps to a community GeoDataFrame.
    Logs counts at each step.
    """
    logger.info("Cleaning community GDF: {} features before cleanup", len(gdf))

    # Remove null / invalid / empty geometries
    gdf = gdf[gdf.geometry.notna()]
    gdf = gdf[gdf.geometry.is_valid]
    gdf = gdf[~gdf.geometry.is_empty]
    logger.info("  → {} features after geometry validation", len(gdf))

    if gdf.empty:
        return gdf

    # Remove ocean-extending polygons (centroid below 3.0°N)
    gdf = gdf[gdf.geometry.centroid.y > 3.0]
    logger.info("  → {} features after latitude filter (>3.0°N)", len(gdf))

    if gdf.empty:
        return gdf

    # Remove admin-region-sized polygons (>500 km²)
    gdf_proj = gdf.to_crs("EPSG:3857")
    gdf = gdf.copy()
    gdf["_area_km2"] = gdf_proj.geometry.area / 1e6
    gdf = gdf[gdf["_area_km2"] < 500].drop(columns=["_area_km2"])
    logger.info("  → {} features after area filter (<500 km²)", len(gdf))

    if gdf.empty:
        return gdf

    # Remove null/blank/generic names
    gdf = gdf[gdf["name"].notna()]
    gdf = gdf[gdf["name"].astype(str).str.strip() != ""]
    gdf = gdf[~gdf["name"].astype(str).str.lower().isin(["nan", "none", "null"])]
    logger.info("  → {} features after name cleanup", len(gdf))

    # Deduplicate by name
    if not gdf.empty:
        gdf = gdf.drop_duplicates(subset=["name"], keep="first").reset_index(drop=True)
        logger.info("  → {} features after deduplication", len(gdf))

    return gdf


def download_community_boundaries(country_key: str, state_name: str) -> bool:
    try:
        key = country_key.lower().strip()
        meta = AFRICA_COUNTRIES.get(key)
        if not meta:
            logger.error("Unknown country key: {}", key)
            return False

        state_lower = state_name.lower().replace(" ", "_")
        output_dir = Path(f"data/raw/{key}/states/{state_lower}")
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "communities.geojson"

        if output_path.exists():
            existing = gpd.read_file(output_path)
            if len(existing) > 5:
                logger.info("Communities already exist: {} features for {}", len(existing), state_name)
                return True
            else:
                logger.warning("Only {} communities found previously — re-downloading", len(existing))
                output_path.unlink()

        # Get state bounding box from existing Level 1 admin boundaries
        admin_l1_path = Path(f"data/raw/{key}/admin_boundaries.geojson")
        state_bbox = None
        if admin_l1_path.exists():
            try:
                admin_gdf = gpd.read_file(admin_l1_path)
                name_col = next((c for c in ["NAME_1", "VARNAME_1", "shapeName", "NAME"] if c in admin_gdf.columns), None)
                if name_col:
                    state_row = admin_gdf[admin_gdf[name_col].str.lower().str.contains(state_name.lower(), na=False)]
                    if len(state_row) > 0:
                        bounds = state_row.total_bounds
                        state_bbox = (bounds[0], bounds[1], bounds[2], bounds[3])
                        logger.info("State bbox from admin boundaries: {}", state_bbox)
            except Exception as e:
                logger.warning("Could not get state bbox from admin file: {}", e)

        if state_bbox is None:
            minx, miny, maxx, maxy = meta["bbox"]
            state_bbox = (minx, miny, maxx, maxy)
            logger.warning("Using country bbox as fallback for {}", state_name)

        minx, miny, maxx, maxy = state_bbox

        real_polygon_gdfs = []   # Sources 1 and 2 — real LGA/ADM2 polygon shapes

        # SOURCE 1: geoBoundaries API for ADM2 boundaries
        logger.info("Trying geoBoundaries API for {} ADM2...", key)
        iso2 = meta.get("iso", "").upper()
        try:
            geo_api_url = f"https://www.geoboundaries.org/api/current/gbOpen/{iso2}/ADM2/"
            resp = requests.get(geo_api_url, timeout=30, headers={"User-Agent": "PUCMT/1.0"})
            if resp.status_code == 200:
                api_data = resp.json()
                download_url = api_data.get("gjDownloadURL") or api_data.get("downloadURL")
                if download_url:
                    logger.info("Downloading geoBoundaries ADM2 from {}", download_url)
                    geojson_resp = requests.get(download_url, timeout=120, headers={"User-Agent": "PUCMT/1.0"})
                    if geojson_resp.status_code == 200:
                        import tempfile
                        with tempfile.NamedTemporaryFile(suffix=".geojson", delete=False, mode="wb") as tmp:
                            tmp.write(geojson_resp.content)
                            tmp_path = tmp.name
                        gdf_adm2 = gpd.read_file(tmp_path)
                        Path(tmp_path).unlink(missing_ok=True)
                        state_col = next((c for c in ["shapeName", "NAME_1", "VARNAME_1"] if c in gdf_adm2.columns), None)
                        name_col_adm2 = next((c for c in ["shapeName", "NAME_2", "VARNAME_2", "localName"] if c in gdf_adm2.columns), None)
                        if state_col and name_col_adm2:
                            state_mask = gdf_adm2[state_col].str.lower().str.contains(state_name.lower(), na=False)
                            gdf_filtered = gdf_adm2[state_mask].copy()
                            if len(gdf_filtered) > 0:
                                gdf_filtered["name"] = gdf_filtered[name_col_adm2].astype(str).str.strip()
                                gdf_filtered["region"] = state_name
                                gdf_filtered["country"] = meta["name"]
                                gdf_filtered = gdf_filtered[["name", "region", "country", "geometry"]]
                                gdf_filtered = gdf_filtered.to_crs("EPSG:4326")
                                real_polygon_gdfs.append(gdf_filtered)
                                logger.info("geoBoundaries ADM2: {} real polygon features for {}", len(gdf_filtered), state_name)
        except Exception as e:
            logger.warning("geoBoundaries ADM2 failed: {}", e)

        # SOURCE 2: Overpass admin boundary relations — real LGA polygon shapes.
        # admin_level 6|7 only (LGAs / FCT area councils) — level 8 is ward/
        # sub-district level in OSM's convention, more granular than LGA.
        logger.info("Querying Overpass admin boundaries for {} bbox...", state_name)
        try:
            overpass_admin_query = f"""
[out:json][timeout:180];
(
  relation["admin_level"~"6|7"]["boundary"="administrative"]["name"](
    {miny},{minx},{maxy},{maxx}
  );
);
out geom;
"""
            resp = requests.post(
                "https://overpass-api.de/api/interpreter",
                data={"data": overpass_admin_query},
                timeout=200,
                headers={"User-Agent": "PUCMT/1.0 geospatial-research"}
            )
            if resp.status_code == 200 and resp.text.strip():
                osm_data = resp.json()
                elements = osm_data.get("elements", [])
                logger.info("Overpass admin query returned {} elements", len(elements))
                features = []
                for el in elements:
                    if el.get("type") != "relation":
                        continue
                    tags = el.get("tags", {})
                    name = tags.get("name", "").strip()
                    if not name:
                        continue
                    members = el.get("members", [])
                    # Build one LineString per outer way, then polygonize to assemble
                    # proper rings. A flat coordinate concat (the old approach) produces
                    # self-intersecting geometry for any LGA with more than one outer
                    # way segment — near-universal for real LGA boundaries.
                    outer_lines = []
                    for member in members:
                        if member.get("role") == "outer" and "geometry" in member:
                            coords = [(g["lon"], g["lat"]) for g in member["geometry"] if "lon" in g]
                            if len(coords) >= 2:
                                outer_lines.append(LineString(coords))
                    if not outer_lines:
                        continue
                    try:
                        polys = list(polygonize(unary_union(outer_lines)))
                        if not polys:
                            continue
                        poly = unary_union(polys)
                        if not poly.is_valid:
                            poly = poly.buffer(0)
                        if poly.is_empty:
                            continue
                        features.append({
                            "name": name,
                            "region": state_name,
                            "country": meta["name"],
                            "geometry": poly,
                        })
                    except Exception as poly_exc:
                        logger.debug(
                            "Skipping relation {} ({}): could not assemble outer ways: {}",
                            el.get("id"), name, poly_exc,
                        )
                if features:
                    gdf_admin = gpd.GeoDataFrame(features, crs="EPSG:4326")
                    real_polygon_gdfs.append(gdf_admin)
                    logger.info("Overpass admin boundaries: {} real polygon features", len(gdf_admin))
        except Exception as e:
            logger.warning("Overpass admin boundaries failed: {}", e)

        if not real_polygon_gdfs:
            logger.error("Both data sources failed for {} state={}", country_key, state_name)
            return False

        import pandas as pd
        gdf_combined = pd.concat(real_polygon_gdfs, ignore_index=True)
        gdf_combined = gdf_combined.set_crs("EPSG:4326", allow_override=True)

        # Clean combined result
        gdf_combined = gdf_combined[gdf_combined.geometry.notna()]
        gdf_combined = gdf_combined[gdf_combined.geometry.is_valid]
        gdf_combined = gdf_combined[~gdf_combined.geometry.is_empty]
        gdf_combined = gdf_combined[gdf_combined["name"].notna()]
        gdf_combined = gdf_combined[gdf_combined["name"].str.strip() != ""]
        gdf_combined = gdf_combined[~gdf_combined["name"].str.lower().isin(["nan", "none", "null"])]
        gdf_combined = gdf_combined.drop_duplicates(subset=["name"], keep="first")
        gdf_combined = gdf_combined.reset_index(drop=True)

        # Remove ocean polygons — centroids must be north of 3.0 degrees for Nigeria
        if key == "nigeria":
            centroids_in_wgs84 = gpd.GeoSeries(
                gdf_combined.to_crs("EPSG:3857").geometry.centroid,
                crs="EPSG:3857"
            ).to_crs("EPSG:4326")
            gdf_combined = gdf_combined[centroids_in_wgs84.y > 3.0].reset_index(drop=True)

        # Remove polygons larger than 5000 km2 (state-level mis-captures).
        # Threshold is 5000 km2 because large coastal LGAs like Epe (~1884 km2),
        # Ibeju-Lekki (~1148 km2), and Badagry (~2773 km2) are valid LGAs.
        gdf_proj = gdf_combined.to_crs("EPSG:3857")
        gdf_combined = gdf_combined[gdf_proj.geometry.area / 1e6 < 5000]

        gdf_combined = gdf_combined.reset_index(drop=True)

        # CRITICAL: Filter to actual state polygon, not bbox
        # This removes communities from neighbouring states/countries that the bbox query incorrectly captured
        admin_l1_path = Path(f"data/raw/{key}/admin_boundaries.geojson")
        state_polygon = None
        if admin_l1_path.exists():
            try:
                admin_gdf = gpd.read_file(admin_l1_path)
                if admin_gdf.crs and admin_gdf.crs.to_epsg() != 4326:
                    admin_gdf = admin_gdf.to_crs("EPSG:4326")
                name_col = next((c for c in ["NAME_1", "VARNAME_1", "shapeName", "NAME"] if c in admin_gdf.columns), None)
                if name_col:
                    state_match = admin_gdf[admin_gdf[name_col].str.lower() == state_name.lower()]
                    if len(state_match) == 0:
                        state_match = admin_gdf[admin_gdf[name_col].str.lower().str.contains(state_name.lower(), na=False)]
                    if len(state_match) > 0:
                        state_polygon = state_match.geometry.unary_union
                        logger.info("Loaded state polygon for {} from admin boundaries", state_name)
            except Exception as e:
                logger.warning("Could not load state polygon for filtering: {}", e)

        if state_polygon is not None:
            # Overlap-fraction filter, not centroid-within: coastal LGAs (e.g.
            # Lagos's Epe, Ibeju-Lekki) can have their centroid over open water,
            # outside the state polygon as drawn — a centroid test would wrongly
            # drop them. Keep a feature if a majority (>=50%) of its own area
            # falls inside the state polygon.
            #
            # Threshold is 50%, not a lower value like 10%: empirically, every
            # genuine home-state LGA (including coastal ones) clears >=85%
            # overlap, while a real neighbouring-state LGA that merely borders
            # this state (e.g. Ogun's "Ado Odo/Ota" bordering Lagos) sits
            # around 13% — a 10% threshold let those cross-border LGAs leak in
            # under the wrong state/region label. 50% sits in the wide gap
            # between the two groups with a large safety margin either way.
            before_count = len(gdf_combined)
            gdf_projected = gdf_combined.to_crs("EPSG:3857")
            state_polygon_projected = gpd.GeoSeries(
                [state_polygon], crs="EPSG:4326"
            ).to_crs("EPSG:3857").iloc[0]
            own_area = gdf_projected.geometry.area
            overlap_fraction = gdf_projected.geometry.intersection(state_polygon_projected).area / own_area
            gdf_combined = gdf_combined[(overlap_fraction >= 0.50).values].reset_index(drop=True)
            after_count = len(gdf_combined)
            logger.info(
                "Filtered to state polygon (>=50% overlap): {} → {} ({} removed as outside {} state)",
                before_count, after_count, before_count - after_count, state_name
            )
        else:
            logger.warning(
                "No state polygon available — communities may include neighbouring states. "
                "Re-run download_admin_boundaries for {} to enable proper filtering.",
                key
            )

        gdf_combined.to_file(str(output_path), driver="GeoJSON")
        logger.info(
            "Saved {} communities for {} state={} to {}",
            len(gdf_combined), country_key, state_name, output_path
        )
        return True

    except Exception as e:
        logger.error("download_community_boundaries failed for {} {}: {}", country_key, state_name, e)
        import traceback
        traceback.print_exc()
        return False


def get_country_keys(country_arg: str | None) -> list[str]:
    if country_arg is None:
        return [get_country_key(None)]
    normalized = country_arg.lower().strip()
    if normalized == "all":
        return sorted(AFRICA_COUNTRIES.keys())
    return [get_country_key(normalized)]


def download_country_data(
    country_arg: str | None = None,
    year: int = 2020,
    force: bool = False,
    skip_population: bool = False,
    skip_admin: bool = False,
    skip_osm: bool = False,
    skip_nightlight: bool = False,
    skip_osm_sme: bool = False,
    skip_overture_sme: bool = False,
) -> bool:
    country_keys = get_country_keys(country_arg)
    overall_success = True

    for country_key in country_keys:
        output_dir = Path("data") / "raw" / country_key
        output_dir.mkdir(parents=True, exist_ok=True)
        print(f"Downloading raw data for {country_key} into {output_dir}")
        success = True
        if not skip_population:
            success &= download_worldpop(country_key, output_dir, year=year, force=force)

        # Admin boundaries MUST download before SME — SME needs them for spatial join
        if not skip_admin:
            admin_ok = download_admin_boundaries(country_key, output_dir, force=force)
            success &= admin_ok
        else:
            # Even if skipped, check if file already exists
            admin_ok = (output_dir / "admin_boundaries.geojson").exists()

        if not skip_osm:
            success &= download_osm_transmission_lines(country_key, output_dir, force=force)

        if not skip_nightlight:
            token = os.getenv("NASA_EARTHDATA_TOKEN") or os.getenv("NASA_API_TOKEN")
            if token:
                success &= download_nightlight(token, country_key, output_dir, year=year, force=force)
                success &= process_nightlight_tiles(country_key, output_dir, output_dir, year=year, force=force)
            else:
                print("Skipping nightlight download: NASA token not found")

        # SME downloads require admin boundaries — warn clearly if missing
        if not skip_osm_sme or not skip_overture_sme:
            if not admin_ok:
                logger.warning(
                    "Admin boundaries unavailable for {} — SME downloads skipped. "
                    "Re-run without --skip-admin to download them first.",
                    country_key
                )
            else:
                if not skip_osm_sme:
                    success &= download_osm_sme_data(country_key)
                if not skip_overture_sme:
                    success &= download_overture_sme_data(country_key)

        if success:
            print(f"Download complete for {country_key}.")
        else:
            print(f"Download finished with errors for {country_key}.")
        overall_success &= success

    return overall_success


def main() -> int:
    parser = argparse.ArgumentParser(description="Download PUCMT raw data for a country")
    parser.add_argument("--country", type=str, default=None, help="Country key (e.g. kenya, ghana) or 'all'")
    parser.add_argument("--year", type=int, default=2020, help="WorldPop and nightlight year")
    parser.add_argument("--force", action="store_true", help="Re-download files even if they already exist")
    parser.add_argument("--skip-population", action="store_true", help="Skip WorldPop download")
    parser.add_argument("--skip-admin", action="store_true", help="Skip GADM admin boundary download")
    parser.add_argument("--skip-osm", action="store_true", help="Skip OSM transmission line download")
    parser.add_argument("--skip-nightlight", action="store_true", help="Skip NASA nightlight download")
    parser.add_argument("--skip-osm-sme", action="store_true", help="Skip OSM SME data download")
    parser.add_argument("--skip-overture-sme", action="store_true", help="Skip Overture SME data download")
    parser.add_argument("--state", type=str, default=None, help="State name for community boundary download (e.g. Lagos)")
    parser.add_argument("--only-communities", action="store_true", help="Only download community boundaries for --state, skip all other downloads")
    args = parser.parse_args()

    if args.only_communities:
        if not args.state:
            print("ERROR: --only-communities requires --state to be specified")
            return 1
        try:
            country_key = get_country_key(args.country)
        except ValueError as exc:
            print(exc)
            return 1
        success = download_community_boundaries(country_key, args.state)
        if success:
            print(f"Community boundaries downloaded for {args.state}.")
            return 0
        print(f"Failed to download community boundaries for {args.state}.")
        return 1

    try:
        success = download_country_data(
            args.country,
            year=args.year,
            force=args.force,
            skip_population=args.skip_population,
            skip_admin=args.skip_admin,
            skip_osm=args.skip_osm,
            skip_nightlight=args.skip_nightlight,
            skip_osm_sme=args.skip_osm_sme,
            skip_overture_sme=args.skip_overture_sme,
        )
    except ValueError as exc:
        print(exc)
        return 1

    if success:
        print("Download complete. Check data/raw/.")
        return 0
    print("Download finished with errors. Review output above.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())