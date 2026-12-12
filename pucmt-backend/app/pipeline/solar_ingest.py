"""
app/pipeline/solar_ingest.py
Solar irradiance ingestion via NASA POWER's public climatology API
(no API key, no documented rate limit). Returns the 20-year (2001-2020)
annual average Global Horizontal Irradiance in kWh/m^2/day per cluster.

Point endpoint only — the regional/bbox endpoint caps at 10 degrees per
axis, which is narrower than several countries' bounding boxes. Instead,
lookups are cached in-process keyed on each centroid rounded to the
nearest 0.5 degree, matching NASA POWER's own native grid resolution —
this collapses many clusters (especially community-level, where a single
state can have 400+ polygons) down to a handful of real API calls.
"""
from typing import Optional

import numpy as np
import pandas as pd
import geopandas as gpd
import requests
from loguru import logger

NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"
GRID_RESOLUTION_DEG = 0.5
REQUEST_TIMEOUT_S = 15

# Sane fallback range for Africa (equatorial rainforest .. Sahel), used only
# when a lookup fails. Never falls back to 0.0 — 0 kWh/m^2/day never occurs
# on Earth, and would otherwise become an artificial floor that distorts
# min-max normalization for every other cluster.
MOCK_MEAN, MOCK_STD = 5.0, 0.8
MOCK_MIN, MOCK_MAX = 2.5, 7.5


def _round_to_grid(v: float, res: float = GRID_RESOLUTION_DEG) -> float:
    return round(v / res) * res


def _mock_solar_value() -> float:
    return float(np.clip(np.random.normal(MOCK_MEAN, MOCK_STD), MOCK_MIN, MOCK_MAX))


def _fetch_point_irradiance(lat: float, lon: float) -> Optional[float]:
    try:
        resp = requests.get(
            NASA_POWER_URL,
            params={
                "parameters": "ALLSKY_SFC_SW_DWN",
                "community": "RE",
                "longitude": lon,
                "latitude": lat,
                "format": "JSON",
            },
            timeout=REQUEST_TIMEOUT_S,
        )
        resp.raise_for_status()
        return float(resp.json()["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]["ANN"])
    except Exception as e:
        logger.warning("NASA POWER lookup failed for ({:.2f},{:.2f}): {}", lat, lon, e)
        return None


def extract_solar_irradiance_by_clusters(clusters_gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    if clusters_gdf.crs and clusters_gdf.crs.to_epsg() != 4326:
        clusters_gdf = clusters_gdf.to_crs("EPSG:4326")
    centroids = clusters_gdf.geometry.centroid

    grid_cache: dict = {}
    values = []
    for pt in centroids:
        key = (_round_to_grid(pt.y), _round_to_grid(pt.x))
        if key not in grid_cache:
            grid_cache[key] = _fetch_point_irradiance(*key)
        values.append(grid_cache[key])

    n_unique = len(grid_cache)
    n_failed = sum(1 for v in grid_cache.values() if v is None)
    logger.info(
        "Solar irradiance: {} clusters -> {} unique 0.5deg cells ({} API calls saved) | {}/{} cells failed",
        len(clusters_gdf), n_unique, len(clusters_gdf) - n_unique, n_failed, n_unique,
    )

    filled = [v if v is not None else _mock_solar_value() for v in values]
    result_df = pd.DataFrame({
        "cluster_id": clusters_gdf.index,
        "solar_irradiance_kwh_m2_day": filled,
    })
    result_df.attrs["quality"] = "real" if n_failed == 0 else "mock"
    return result_df
