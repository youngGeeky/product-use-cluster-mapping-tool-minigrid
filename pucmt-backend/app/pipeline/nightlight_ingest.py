import os
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling
from loguru import logger
from typing import Optional


def _reproject_to_wgs84(src_path: str, dst_path: str) -> str:
    """
    Reproject raster to EPSG:4326 (WGS84) if it is not already.
    Returns the path to use for extraction — either the original
    (if already WGS84) or the reprojected copy.
    """
    with rasterio.open(src_path) as src:
        # If already WGS84, nothing to do
        if src.crs and src.crs.to_epsg() == 4326:
            logger.info("Nightlight TIFF already in WGS84 — no reprojection needed")
            return src_path

        logger.info(
            "Reprojecting nightlight from {} to WGS84...", src.crs
        )
        transform, width, height = calculate_default_transform(
            src.crs, "EPSG:4326", src.width, src.height, *src.bounds
        )
        kwargs = src.meta.copy()
        kwargs.update({
            "crs":       "EPSG:4326",
            "transform": transform,
            "width":     width,
            "height":    height,
        })

        with rasterio.open(dst_path, "w", **kwargs) as dst:
            for i in range(1, src.count + 1):
                reproject(
                    source=rasterio.band(src, i),
                    destination=rasterio.band(dst, i),
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=transform,
                    dst_crs="EPSG:4326",
                    resampling=Resampling.bilinear,
                )

    logger.info("Reprojected nightlight saved to {}", dst_path)
    return dst_path


def extract_nightlight_by_clusters(
    tiff_path: str,
    clusters_gdf: gpd.GeoDataFrame,
    band: int = 1,
    stat: str = "mean",
) -> pd.DataFrame:
    """
    Extract zonal nightlight statistics for each cluster polygon.
    Automatically reprojects the TIFF to WGS84 before extraction.
    """
    if not os.path.exists(tiff_path):
        logger.warning("Nightlight TIFF not found at {} — returning zeros", tiff_path)
        df = pd.DataFrame({
            "cluster_id":          clusters_gdf.index,
            f"nightlight_{stat}":  0.0,
        })
        df.attrs["quality"] = "missing"
        return df

    # ── Step 1: Ensure clusters are in WGS84 ────────────────
    if clusters_gdf.crs and clusters_gdf.crs.to_epsg() != 4326:
        logger.info("Reprojecting cluster geometries to WGS84")
        clusters_gdf = clusters_gdf.to_crs("EPSG:4326")

    # ── Step 2: Reproject TIFF to WGS84 if needed ───────────
    # Always use a fresh reprojected file — delete stale one first
    tmp_path = tiff_path.replace(".tif", "_wgs84.tif")

    if os.path.exists(tmp_path):
        os.remove(tmp_path)
        logger.info("Deleted stale reprojected TIFF — will recreate")

    try:
        tiff_path = _reproject_to_wgs84(tiff_path, tmp_path)
    except Exception as e:
        logger.error("Reprojection failed: {} — returning zeros", e)
        df = pd.DataFrame({
            "cluster_id":          clusters_gdf.index,
            f"nightlight_{stat}":  0.0,
        })
        df.attrs["quality"] = "missing"
        return df

    # ── Step 3: Verify TIFF and clusters overlap ─────────────
    try:
        with rasterio.open(tiff_path) as src:
            raster_bounds = src.bounds
            logger.info(
                "Raster bounds: {:.2f},{:.2f} → {:.2f},{:.2f}",
                raster_bounds.left, raster_bounds.bottom,
                raster_bounds.right, raster_bounds.top,
            )
            cluster_bounds = clusters_gdf.total_bounds
            logger.info(
                "Cluster bounds: {:.2f},{:.2f} → {:.2f},{:.2f}",
                cluster_bounds[0], cluster_bounds[1],
                cluster_bounds[2], cluster_bounds[3],
            )
    except Exception as e:
        logger.warning("Could not verify bounds: {}", e)

    # ── Step 4: Run zonal statistics ─────────────────────────
    try:
        from rasterstats import zonal_stats

        logger.info(
            "Extracting nightlight {} for {} clusters...",
            stat, len(clusters_gdf),
        )
        stats = zonal_stats(
            vectors=clusters_gdf.geometry,
            raster=tiff_path,
            stats=[stat],
            band=band,
            nodata=-9999,
            all_touched=True,
        )

        values = [s.get(stat, 0.0) or 0.0 for s in stats]

        non_zero = sum(1 for v in values if v > 0)
        logger.info(
            "Nightlight extraction done | non-zero clusters: {}/{} | "
            "mean={:.3f} | max={:.3f}",
            non_zero, len(values),
            float(np.mean(values)),
            float(np.max(values)) if values else 0,
        )

        # ── Warn if everything is still zero ─────────────────
        if non_zero == 0:
            logger.error(
                "ALL nightlight values are zero. "
                "This means the TIFF and cluster polygons do not overlap "
                "even after reprojection. Check your TIFF covers this country."
            )

        result_df = pd.DataFrame({
            "cluster_id":          clusters_gdf.index,
            f"nightlight_{stat}":  values,
        })
        result_df.attrs["quality"] = "real"
        return result_df

    except Exception as e:
        logger.error("Nightlight extraction failed: {} — using zeros", e)
        values = [0.0] * len(clusters_gdf)
        result_df = pd.DataFrame({
            "cluster_id":          clusters_gdf.index,
            f"nightlight_{stat}":  values,
        })
        result_df.attrs["quality"] = "missing"
        return result_df