"""
app/pipeline/cluster_builder.py
Tasks 2.1, 2.2, 2.3 applied:
  - Removed hardcoded Nigeria bbox/country defaults
  - All paths resolved from settings using active_country
  - build_cluster_dataframe() accepts optional country_key param
  - generate_grid_cells() reads bbox/country from AFRICA_COUNTRIES
"""
import os
import uuid
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import box
from loguru import logger
from typing import Optional

from app.core.config import settings, AFRICA_COUNTRIES
from app.pipeline.nightlight_ingest import extract_nightlight_by_clusters
from app.pipeline.population_ingest import (
    extract_population_from_raster,
    generate_mock_sme_data,
)
from app.pipeline.grid_distance import compute_grid_distances_vector
from app.pipeline.solar_ingest import extract_solar_irradiance_by_clusters


def load_admin_boundaries(path: str) -> Optional[gpd.GeoDataFrame]:
    """Task 2.2: Load admin boundaries — path now comes from country-aware settings."""
    if not os.path.exists(path):
        logger.warning("Admin boundaries not found at {}", path)
        return None
    gdf = gpd.read_file(path)
    if gdf.crs and gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")
    logger.info("Loaded {} admin boundaries", len(gdf))
    return gdf


def load_community_boundaries(
    path: str,
    country_key: str,
    state_name: str,
) -> Optional[gpd.GeoDataFrame]:
    """
    Load a community-level GeoJSON file (produced by download_community_boundaries)
    and standardise its columns so the community pipeline can consume it directly.

    Returns a GeoDataFrame with at minimum [name, region, country, geometry]
    columns, or None if the file does not exist.
    """
    if not os.path.exists(path):
        logger.warning("Community boundaries file not found at {}", path)
        return None

    gdf = gpd.read_file(path)
    if gdf.crs and gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")
    gdf = gdf.reset_index(drop=True)

    meta         = AFRICA_COUNTRIES.get(country_key.lower(), {})
    country_name = meta.get("name", country_key)

    # ── Standardise name column ───────────────────────────────────────────
    name_col = next(
        (c for c in ["name", "Name", "NAME", "NAME_2"] if c in gdf.columns), None
    )
    if name_col and name_col != "name":
        gdf["name"] = gdf[name_col]
    if "name" not in gdf.columns:
        gdf["name"] = [f"Community_{i:03d}" for i in range(len(gdf))]

    gdf["name"] = gdf["name"].astype(str).str.strip()
    gdf = gdf[~gdf["name"].isin(["", "nan", "None", "null"])].reset_index(drop=True)

    # ── Standardise region column ─────────────────────────────────────────
    region_col = next(
        (c for c in ["region", "NAME_1", "VARNAME_1"] if c in gdf.columns), None
    )
    if region_col and region_col != "region":
        gdf["region"] = gdf[region_col].astype(str).str.strip()
    elif "region" not in gdf.columns:
        gdf["region"] = state_name

    # ── Stamp country ─────────────────────────────────────────────────────
    gdf["country"] = country_name

    logger.info(
        "Loaded {} community boundaries for {} state={}",
        len(gdf), country_key, state_name,
    )
    return gdf


def generate_grid_cells(country_key: str = None) -> gpd.GeoDataFrame:
    """
    Task 2.1: Generate grid cells using bbox from AFRICA_COUNTRIES.
    Replaces hardcoded Nigeria bbox with dynamic lookup.
    """
    # Resolve country key
    key = (country_key or settings.active_country).lower()
    meta = AFRICA_COUNTRIES.get(key)

    if not meta:
        logger.warning("Unknown country key '{}' — falling back to Nigeria", key)
        key = "nigeria"
        meta = AFRICA_COUNTRIES["nigeria"]

    minx, miny, maxx, maxy = meta["bbox"]
    country_name = meta["name"]
    grid_size_deg = 0.5  # ~55km cells

    xs = np.arange(minx, maxx, grid_size_deg)
    ys = np.arange(miny, maxy, grid_size_deg)

    cells = []
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            cell_box = box(x, y, x + grid_size_deg, y + grid_size_deg)
            cells.append({
                "id":      str(uuid.uuid4()),
                "name":    f"Cluster_{i:02d}_{j:02d}",
                "region":  meta.get("region", "Unknown"),
                "state":   None,
                "country": country_name,
                "geometry": cell_box,
            })

    gdf = gpd.GeoDataFrame(cells, crs="EPSG:4326")
    logger.info(
        "Generated {} grid cells for {} (bbox={})",
        len(gdf), country_name, meta["bbox"],
    )
    return gdf


def build_cluster_dataframe(
    country_key: str = None,
    admin_path: str = None,
    nightlight_path: str = None,
    population_path: str = None,
    transmission_path: str = None,
    sme_csv_path: str = None,
) -> gpd.GeoDataFrame:
    """
    Task 2.3: Full data pipeline with country-aware path resolution.
    country_key defaults to settings.active_country if not provided.
    All paths resolved from country folder structure unless overridden.
    """
    key = (country_key or settings.active_country).lower()
    meta = AFRICA_COUNTRIES.get(key, AFRICA_COUNTRIES["nigeria"])
    country_name = meta["name"]

    # Resolve paths using country folder structure
    resolved_admin        = admin_path        or settings.admin_boundaries_path
    resolved_nightlight   = nightlight_path   or settings.nightlight_tiff_path
    resolved_population   = population_path   or settings.population_tiff_path
    resolved_transmission = transmission_path or settings.transmission_lines_path
    resolved_sme          = sme_csv_path      or settings.sme_csv_path

    logger.info("Building cluster dataframe for country={}", country_name)

    # Step 1: Geometries
    gdf = load_admin_boundaries(resolved_admin)
    if gdf is None:
        logger.info("No admin boundaries — generating synthetic grid for {}", country_name)
        gdf = generate_grid_cells(key)

    gdf = gdf.reset_index(drop=True)

    # Standardise name column — check Overpass-style lowercase "name" first,
    # then GADM-style NAME_2 / NAME_1 variants.
    name_candidates = ["name", "Name", "NAME", "NAME_2", "NAME_1", "VARNAME_2", "VARNAME_1", "shapeName", "local_name", "name:en"]
    name_col = next((c for c in name_candidates if c in gdf.columns), None)

    if name_col:
        gdf["name"] = gdf[name_col].astype(str).str.strip()
        gdf = gdf[gdf["name"].notna()]
        gdf = gdf[gdf["name"] != ""]
        gdf = gdf[~gdf["name"].str.lower().isin(["nan", "none", "null"])]
    else:
        gdf["name"] = [f"Community_{i:03d}" for i in range(len(gdf))]

    # Standardise region column — fall back to "name" / "Name" only if no
    # dedicated region column is present and it is a different column from name.
    region_candidates = ["NAME_1", "VARNAME_1", "region", "REGION", "state", "STATE", "name", "Name"]
    region_col = next((c for c in region_candidates if c in gdf.columns), None)
    if region_col and region_col != name_col:
        gdf["region"] = gdf[region_col].astype(str).str.strip()
    else:
        gdf["region"] = meta.get("region", "Unknown")

    if "id"      not in gdf.columns: gdf["id"]      = [str(uuid.uuid4()) for _ in range(len(gdf))]
    if "country" not in gdf.columns: gdf["country"] = country_name
    else: gdf["country"] = country_name  # always stamp with correct country

    # Step 2: Nightlight
    nl_df = extract_nightlight_by_clusters(resolved_nightlight, gdf)
    gdf["nightlight_raw"] = nl_df.get("nightlight_mean", pd.Series(np.zeros(len(gdf)))).values

    # Step 3: Population
    pop_df = extract_population_from_raster(resolved_population, gdf)
    gdf["population_raw"] = pop_df["population_sum"].values

    # Step 4: SME
    if resolved_sme and os.path.exists(resolved_sme):
        sme_df = pd.read_csv(resolved_sme)
        logger.info("Loaded SME CSV for {}: {} rows", country_name, len(sme_df))
        sme_quality = "real"
    else:
        sme_df = generate_mock_sme_data(n_clusters=len(gdf))
        sme_quality = "mock"

    gdf["sme_count_raw"]    = sme_df["sme_total"].values
    gdf["market_score_raw"] = sme_df["market_activity_score"].values

    # Step 5: Grid distance — pass country_key for correct mock nodes
    dist_df = compute_grid_distances_vector(gdf, resolved_transmission, country_key=key)
    gdf["grid_distance_km_raw"] = dist_df["grid_distance_km"].values

    # Step 6: Area
    gdf["area_km2"] = (gdf.to_crs("EPSG:3857").geometry.area / 1e6).round(2)

    # Step 6b: Solar irradiance (NASA POWER climatology)
    solar_df = extract_solar_irradiance_by_clusters(gdf)
    gdf["solar_irradiance_raw"] = solar_df["solar_irradiance_kwh_m2_day"].values

    # Step 7: Data quality — per-metric real/mock/missing provenance flags
    data_quality = {
        "nightlight":       nl_df.attrs.get("quality", "unknown"),
        "population":       pop_df.attrs.get("quality", "unknown"),
        "sme":              sme_quality,
        "grid_distance":    dist_df.attrs.get("quality", "unknown"),
        "solar_irradiance": solar_df.attrs.get("quality", "unknown"),
    }
    gdf["data_quality"] = [data_quality] * len(gdf)

    logger.info("Cluster dataframe built | country={} | rows={}", country_name, len(gdf))
    return gdf
