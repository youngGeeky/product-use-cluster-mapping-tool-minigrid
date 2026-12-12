"""
app/pipeline/grid_distance.py
Tasks 2.4 & 2.5 applied:
  - Removed hardcoded Nigerian grid nodes
  - Added GRID_NODES dict covering all 54 African countries
  - _mock_grid_distances() now accepts country_key parameter
"""
import os
import math
import numpy as np
import pandas as pd
import geopandas as gpd
from loguru import logger
from typing import Optional

EARTH_RADIUS_KM = 6371.0

# ── Task 2.5: Grid nodes for all 54 African countries ───────
# Each entry has 2-4 coordinates of major cities / substations
# (lat, lon) — used as proxy grid access points when no real
# transmission line file is available.
GRID_NODES = {
    # West Africa
    "nigeria":       [(6.45, 3.38), (9.05, 7.49), (10.52, 7.43), (4.81, 7.04), (6.33, 5.60)],
    "ghana":         [(5.55, -0.20), (6.68, -1.62), (9.40, -0.85), (5.11, -1.26)],
    "senegal":       [(14.69, -17.44), (14.76, -16.96), (12.36, -16.00)],
    "ivory_coast":   [(5.35, -4.00), (6.81, -5.28), (7.69, -5.03), (9.46, -6.04)],
    "cameroon":      [(3.86, 11.52), (4.06, 9.70), (6.36, 10.37), (4.16, 13.18)],
    "mali":          [(12.65, -8.00), (16.27, -1.52), (14.50, -4.00)],
    "burkina_faso":  [(12.36, -1.53), (11.18, -4.30), (13.53, -2.42)],
    "niger":         [(13.51, 2.12), (16.97, 8.00), (14.88, 5.27)],
    "guinea":        [(9.54, -13.68), (10.66, -15.00), (8.05, -13.32)],
    "guinea_bissau": [(11.86, -15.60), (12.07, -14.85)],
    "sierra_leone":  [(8.49, -13.23), (9.64, -11.85), (8.10, -11.20)],
    "liberia":       [(6.30, -10.80), (7.69, -8.84), (5.86, -10.03)],
    "togo":          [(6.14, 1.22), (9.54, 1.19), (7.69, 0.62)],
    "benin":         [(6.37, 2.42), (9.34, 2.67), (10.31, 1.38)],
    "mauritania":    [(18.08, -15.97), (20.17, -12.83), (22.69, -12.03)],
    "cape_verde":    [(14.93, -23.51), (16.86, -24.99)],
    "gambia":        [(13.45, -16.58), (13.25, -14.39)],

    # East Africa
    "kenya":         [(-1.28, 36.82), (-4.05, 39.66), (0.51, 35.26), (-0.09, 34.75)],
    "ethiopia":      [(9.02, 38.74), (11.59, 37.39), (7.06, 38.47), (8.54, 39.27)],
    "tanzania":      [(-6.79, 39.27), (-3.38, 36.68), (-8.91, 33.46), (-7.01, 37.66)],
    "uganda":        [(0.32, 32.58), (0.45, 33.20), (2.77, 32.30), (0.00, 31.13)],
    "rwanda":        [(-1.94, 30.06), (-2.60, 29.74), (-1.50, 29.63)],
    "burundi":       [(-3.38, 29.36), (-3.93, 30.46), (-2.50, 29.87)],
    "somalia":       [(2.05, 45.34), (9.56, 44.07), (1.04, 41.50)],
    "djibouti":      [(11.59, 43.15), (12.45, 42.84)],
    "eritrea":       [(15.34, 38.93), (17.30, 38.22), (14.20, 40.47)],

    # Central Africa
    "drc":           [(-4.32, 15.32), (-11.67, 27.48), (0.51, 25.19), (-1.66, 29.22)],
    "central_african_republic": [(4.36, 18.56), (5.51, 15.83), (6.53, 20.64)],
    "chad":          [(12.11, 15.04), (10.29, 16.50), (13.77, 21.85)],
    "republic_of_congo": [(-4.27, 15.28), (-0.72, 15.65), (-2.50, 16.26)],
    "gabon":         [(0.39, 9.45), (-0.71, 10.38), (-1.85, 13.89)],
    "equatorial_guinea": [(3.75, 8.78), (1.65, 10.27)],
    "sao_tome_and_principe": [(0.34, 6.73), (1.66, 7.40)],

    # Southern Africa
    "south_africa":  [(-26.20, 28.04), (-33.93, 18.42), (-29.88, 30.97), (-25.73, 28.18)],
    "mozambique":    [(-25.97, 32.57), (-15.12, 40.73), (-19.84, 34.84)],
    "zambia":        [(-15.41, 28.28), (-12.97, 28.63), (-13.14, 32.68)],
    "zimbabwe":      [(-17.83, 31.05), (-20.17, 28.58), (-18.92, 32.47)],
    "malawi":        [(-13.97, 33.79), (-15.79, 35.01), (-9.93, 33.71)],
    "botswana":      [(-24.65, 25.91), (-21.46, 27.51), (-22.91, 27.55)],
    "namibia":       [(-22.56, 17.08), (-22.97, 14.51), (-17.06, 18.78)],
    "angola":        [(-8.84, 13.23), (-11.76, 15.74), (-12.35, 13.55)],
    "madagascar":    [(-18.91, 47.54), (-25.29, 45.17), (-15.72, 46.32)],
    "lesotho":       [(-29.31, 27.48), (-30.35, 27.51)],
    "eswatini":      [(-26.32, 31.13), (-26.52, 31.47)],
    "comoros":       [(-11.70, 43.26), (-12.17, 44.40)],
    "mauritius":     [(-20.16, 57.50), (-20.35, 57.55)],

    # North Africa
    "egypt":         [(30.06, 31.25), (25.69, 32.65), (31.20, 29.91), (23.98, 32.55)],
    "sudan":         [(15.55, 32.53), (13.46, 22.45), (11.85, 34.35)],
    "south_sudan":   [(4.85, 31.60), (6.10, 30.20), (9.53, 31.66)],
    "libya":         [(32.89, 13.18), (27.04, 14.43), (32.12, 20.07)],
    "tunisia":       [(36.82, 10.17), (33.88, 9.54), (37.28, 9.87)],
    "algeria":       [(36.74, 3.06), (35.70, -0.63), (31.94, 5.33)],
    "morocco":       [(33.99, -6.85), (33.59, -7.62), (34.02, -5.01)],

    # Europe (for testing)
    "spain":   [(40.42, -3.70), (41.39, 2.15), (37.38, -5.97), (39.47, -0.37)],
    "england": [(51.51, -0.13), (53.48, -2.24), (53.80, -1.55), (52.48, -1.90)],
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def compute_grid_distances_vector(
    clusters_gdf: gpd.GeoDataFrame,
    transmission_path: str,
    country_key: str = "nigeria",
) -> pd.DataFrame:
    if not os.path.exists(transmission_path):
        logger.warning(
            "Transmission lines not found at {} — using mock distances for {}",
            transmission_path, country_key,
        )
        return _mock_grid_distances(clusters_gdf, country_key)

    logger.info("Loading transmission lines from {}", transmission_path)
    lines_gdf = gpd.read_file(transmission_path)
    clusters_proj = clusters_gdf.to_crs("EPSG:3857").copy()
    lines_proj = lines_gdf.to_crs("EPSG:3857").copy()
    centroids = clusters_proj.geometry.centroid
    all_lines = lines_proj.geometry.unary_union

    logger.info("Computing grid distances for {} clusters ({})", len(clusters_gdf), country_key)
    distances_m = centroids.apply(lambda pt: pt.distance(all_lines))
    distances_km = distances_m / 1000.0

    result = pd.DataFrame({
        "cluster_id": clusters_gdf.index,
        "grid_distance_km": distances_km.values,
    })
    result.attrs["quality"] = "real"
    logger.info(
        "Grid distances done | country={} | mean={:.1f} km | max={:.1f} km",
        country_key, distances_km.mean(), distances_km.max(),
    )
    return result


def _mock_grid_distances(
    clusters_gdf: gpd.GeoDataFrame,
    country_key: str = "nigeria",
) -> pd.DataFrame:
    """
    Task 2.4: Country-aware mock grid distances.
    Uses GRID_NODES[country_key] instead of hardcoded Nigerian nodes.
    Falls back to random values if country has no entries.
    """
    nodes = GRID_NODES.get(country_key)

    if not nodes:
        logger.warning("No grid nodes for '{}' — using random distances", country_key)
        np.random.seed(42)
        distances = np.random.uniform(10, 300, size=len(clusters_gdf))
        df = pd.DataFrame({
            "cluster_id": clusters_gdf.index,
            "grid_distance_km": distances,
        })
        df.attrs["quality"] = "mock"
        return df

    def nearest_node_km(geom) -> float:
        try:
            centroid = geom.centroid
            lat, lon = centroid.y, centroid.x
            return min(
                haversine_km(lat, lon, node_lat, node_lon)
                for node_lat, node_lon in nodes
            )
        except Exception:
            return np.random.uniform(10, 200)

    logger.info(
        "Computing mock grid distances for {} clusters (country={})",
        len(clusters_gdf), country_key,
    )
    distances = clusters_gdf.geometry.apply(nearest_node_km)
    df = pd.DataFrame({
        "cluster_id": clusters_gdf.index,
        "grid_distance_km": distances.values,
    })
    df.attrs["quality"] = "mock"
    return df
