import os
import numpy as np
import pandas as pd
import geopandas as gpd
from loguru import logger
import rasterio


def extract_population_from_raster(tiff_path, clusters_gdf):
    if not os.path.exists(tiff_path):
        logger.warning("Population TIFF not found — using mock values")
        return _mock_population(clusters_gdf)
    try:
        with rasterio.open(tiff_path) as src:
            nodata_val = src.nodata
        from rasterstats import zonal_stats
        stats = zonal_stats(vectors=clusters_gdf.geometry, raster=tiff_path, stats=["sum","mean"], nodata=nodata_val, all_touched=True)
        population_result = pd.DataFrame({"cluster_id": clusters_gdf.index, "population_sum": [int(s.get("sum") or 0) for s in stats], "population_mean_density": [s.get("mean") or 0 for s in stats]})
        population_result['population_sum'] = population_result['population_sum'].clip(lower=0)
        population_result.attrs["quality"] = "real"
        return population_result
    except Exception as e:
        logger.warning("Population extraction failed: {} — using mock", e)
        return _mock_population(clusters_gdf)

def _mock_population(clusters_gdf):
    np.random.seed(42)
    n = len(clusters_gdf)
    pops = np.clip(np.random.lognormal(mean=8.5, sigma=1.2, size=n).astype(int), 500, 500_000)
    df = pd.DataFrame({"cluster_id": clusters_gdf.index, "population_sum": pops, "population_mean_density": pops/10})
    df.attrs["quality"] = "mock"
    return df

def generate_mock_sme_data(n_clusters, seed=42):
    np.random.seed(seed)
    df = pd.DataFrame({
        "cluster_idx":    range(n_clusters),
        "markets":        np.random.poisson(lam=3,  size=n_clusters),
        "agri_shops":     np.random.poisson(lam=5,  size=n_clusters),
        "repair_shops":   np.random.poisson(lam=2,  size=n_clusters),
        "banks_mfi":      np.random.poisson(lam=1,  size=n_clusters),
        "transport_hubs": np.random.poisson(lam=2,  size=n_clusters),
    })
    df["sme_total"] = df[["markets","agri_shops","repair_shops","banks_mfi","transport_hubs"]].sum(axis=1)
    df["market_activity_score"] = df["markets"]*0.35 + df["agri_shops"]*0.25 + df["repair_shops"]*0.15 + df["banks_mfi"]*0.15 + df["transport_hubs"]*0.10
    return df
