"""
scripts/run_pipeline.py
Tasks 2.9 & 2.10 applied:
  - --country CLI argument added
  - All paths resolved using country-aware folder structure
  - country_key passed through the full pipeline
Community-level support added:
  - run_community_pipeline() loads OSM community boundaries for a state,
    crops rasters, runs scoring, and writes level='community' clusters to DB
  - --state CLI argument routes to run_community_pipeline
"""
import asyncio
import sys
import uuid
import argparse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import rasterio.windows
from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from geoalchemy2.shape import from_shape
import geopandas as gpd

sys.path.insert(0, ".")

from app.core.config import settings, AFRICA_COUNTRIES
from app.db.session import Base
from app.models.cluster import Cluster
from app.pipeline.cluster_builder import build_cluster_dataframe, load_community_boundaries
from app.pipeline.nightlight_ingest import extract_nightlight_by_clusters
from app.pipeline.population_ingest import (
    extract_population_from_raster,
    generate_mock_sme_data,
)
from app.pipeline.grid_distance import compute_grid_distances_vector
from app.pipeline.solar_ingest import extract_solar_irradiance_by_clusters
from app.pipeline.scoring import compute_investability_scores
from app.core.cache import cache_clear_pattern
from scripts.download_data import download_community_boundaries


def run_full_pipeline(country_key: str = None, mock: bool = False) -> bool:
    """Task 2.10: Runs pipeline for specified country using country-aware paths."""
    key = (country_key or settings.active_country).lower()
    if key not in AFRICA_COUNTRIES:
        message = f"Unknown country '{key}'. Check your ACTIVE_COUNTRY or --country arg."
        logger.error(message)
        raise ValueError(message)

    country_name = AFRICA_COUNTRIES[key]["name"]
    start = datetime.now()
    logger.info("=== PUCMT Pipeline START | country={} ===", country_name)

    base = f"data/raw/{key}"
    nightlight_path   = None if mock else f"{base}/nightlight.tif"
    population_path   = None if mock else f"{base}/population.tif"
    transmission_path = None if mock else f"{base}/transmission_lines.geojson"
    admin_path        = None if mock else f"{base}/admin_boundaries.geojson"
    sme_csv_path      = None if mock else f"{base}/sme_data.csv"

    logger.info("Step 1/3: Building cluster GeoDataFrame for {}...", country_name)
    gdf = build_cluster_dataframe(
        country_key=key,
        admin_path=admin_path,
        nightlight_path=nightlight_path,
        population_path=population_path,
        transmission_path=transmission_path,
        sme_csv_path=sme_csv_path,
    )
    logger.info("  → {} clusters loaded for {}", len(gdf), country_name)

    logger.info("Step 2/3: Computing investability scores...")
    gdf_scored = compute_investability_scores(gdf)

    logger.info("Step 3/3: Writing to database...")
    engine = create_engine(settings.database_url_sync, echo=False)
    Base.metadata.create_all(engine)

    written = 0
    with Session(engine) as session:
        for _, row in gdf_scored.iterrows():
            geom     = from_shape(row["geometry"],          srid=4326)
            centroid = from_shape(row["geometry"].centroid, srid=4326)

            existing = session.query(Cluster).filter(Cluster.name == row["name"]).first()
            data = dict(
                geometry=geom, centroid=centroid,
                region=row.get("region"),
                state=row.get("state"),
                country=row.get("country", country_name),
                nightlight_raw=float(row.get("nightlight_raw", 0)),
                population_raw=int(row.get("population_raw", 0)),
                sme_count_raw=int(row.get("sme_count_raw", 0)),
                grid_distance_km_raw=float(row.get("grid_distance_km_raw", 0)),
                market_score_raw=float(row.get("market_score_raw", 0)),
                solar_irradiance_raw=float(row.get("solar_irradiance_raw", 0)),
                nightlight_score=float(row["nightlight_score"]),
                population_score=float(row["population_score"]),
                sme_score=float(row["sme_score"]),
                grid_distance_score=float(row["grid_distance_score"]),
                market_activity_score=float(row["market_activity_score"]),
                solar_irradiance_score=float(row["solar_irradiance_score"]),
                final_score=float(row["final_score"]),
                score_tier=row["score_tier"],
                score_breakdown=row["score_breakdown"],
                area_km2=float(row.get("area_km2", 0)),
                data_source="pipeline",
                data_quality=row.get("data_quality", {}),
                last_scored_at=datetime.now(timezone.utc),
            )

            if existing:
                for k, v in data.items():
                    setattr(existing, k, v)
            else:
                session.add(Cluster(id=uuid.uuid4(), name=row["name"], **data))

            written += 1
        session.commit()

    try:
        asyncio.run(cache_clear_pattern(f"clusters:*{key}*"))
    except Exception as e:
        logger.warning("Cache invalidation failed (non-fatal): {}", e)

    elapsed = (datetime.now() - start).total_seconds()
    logger.info(
        "=== PUCMT Pipeline COMPLETE | country={} | clusters={} | {:.1f}s ===",
        country_name, written, elapsed,
    )


def _crop_raster_to_bbox(src_path: str, dst_path: str, bounds) -> bool:
    """
    Crop a raster to the given bounding box using windowed reading and save
    to dst_path. bounds is a tuple (minx, miny, maxx, maxy) in EPSG:4326.
    Returns True on success, False on failure.
    """
    minx, miny, maxx, maxy = bounds
    try:
        with rasterio.open(src_path) as src:
            window = rasterio.windows.from_bounds(
                minx, miny, maxx, maxy, transform=src.transform
            )
            window = window.intersection(
                rasterio.windows.Window(0, 0, src.width, src.height)
            )
            data = src.read(window=window)
            transform = src.window_transform(window)
            meta = src.meta.copy()
            meta.update({
                "height":    data.shape[1],
                "width":     data.shape[2],
                "transform": transform,
                "compress":  "lzw",
            })

        Path(dst_path).parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(dst_path, "w", **meta) as dst:
            dst.write(data)

        logger.info("Cropped {} → {} (bounds={})", src_path, dst_path, bounds)
        return True
    except Exception as exc:
        logger.error("Failed to crop {} to {}: {}", src_path, dst_path, exc)
        return False


def run_community_pipeline(country_key: str, state_name: str, mock: bool = False, force_download: bool = False) -> bool:
    """
    Run the full scoring pipeline for community-level polygons within a state.

    Steps:
      1. Validate country_key
      2. Load (or download) community boundaries GeoJSON
      3. Crop country-wide nightlight and population rasters to state bbox
      4. Extract nightlight and population stats for each community polygon
      5. Compute grid distances using country transmission lines
      6. Load SME data (state-level CSV or mock)
      7. Score all community clusters
      8. Delete existing community clusters for this state, then insert new ones
    """
    key = country_key.lower().strip()
    if key not in AFRICA_COUNTRIES:
        message = f"Unknown country '{key}'. Valid keys: {', '.join(sorted(AFRICA_COUNTRIES.keys()))}"
        logger.error(message)
        raise ValueError(message)

    country_name = AFRICA_COUNTRIES[key]["name"]
    state_lower  = state_name.lower().replace(" ", "_")
    start        = datetime.now()

    logger.info(
        "=== Community Pipeline START | country={} | state={} ===",
        country_name, state_name,
    )

    # ── Step 1: Load or download community boundaries ────────────────────
    communities_path = Path(f"data/raw/{key}/states/{state_lower}/communities.geojson")

    if force_download and communities_path.exists():
        communities_path.unlink()
        logger.info("Deleted existing communities.geojson for {} / {} (--force-download)", country_name, state_name)

    if not communities_path.exists():
        logger.info(
            "Community boundaries not found at {} — downloading from Overpass...",
            communities_path,
        )
        ok = download_community_boundaries(key, state_name)
        if not ok or not communities_path.exists():
            logger.error(
                "Failed to obtain community boundaries for {} / {}", country_name, state_name
            )
            return False

    logger.info("Loading community boundaries from {}", communities_path)
    gdf = load_community_boundaries(str(communities_path), key, state_name)

    if gdf is None or len(gdf) == 0:
        logger.error(
            "No community boundaries loaded for {} state={}. "
            "Run download_community_boundaries first.",
            key, state_name,
        )
        return False

    if len(gdf) < 5:
        logger.warning(
            "Only {} communities found for {} state={}. "
            "Consider re-downloading community boundaries.",
            len(gdf), key, state_name,
        )

    # Compute state bounding box for raster cropping
    state_bounds = gdf.total_bounds  # (minx, miny, maxx, maxy)

    # ── Step 2: Crop nightlight raster to state bbox ─────────────────────
    country_nightlight = f"data/raw/{key}/nightlight.tif"
    state_nightlight   = f"data/raw/{key}/states/{state_lower}/nightlight.tif"

    if mock or not Path(country_nightlight).exists():
        logger.info("Nightlight source not available — will use zeros for communities")
        state_nightlight_path = None
    else:
        ok = _crop_raster_to_bbox(country_nightlight, state_nightlight, state_bounds)
        state_nightlight_path = state_nightlight if ok else None

    # ── Step 3: Crop population raster to state bbox ──────────────────────
    country_population = f"data/raw/{key}/population.tif"
    state_population   = f"data/raw/{key}/states/{state_lower}/population.tif"

    if mock or not Path(country_population).exists():
        logger.info("Population source not available — will use zeros for communities")
        state_population_path = None
    else:
        ok = _crop_raster_to_bbox(country_population, state_population, state_bounds)
        state_population_path = state_population if ok else None

    # ── Step 4: Extract nightlight stats ─────────────────────────────────
    logger.info("Step 4: Extracting nightlight for {} communities...", len(gdf))
    nl_df = extract_nightlight_by_clusters(
        state_nightlight_path or "", gdf
    )
    gdf["nightlight_raw"] = nl_df.get(
        "nightlight_mean", pd.Series(np.zeros(len(gdf)))
    ).values

    # ── Step 5: Extract population stats ─────────────────────────────────
    logger.info("Step 5: Extracting population for {} communities...", len(gdf))
    pop_df = extract_population_from_raster(state_population_path or "", gdf)
    gdf["population_raw"] = pop_df["population_sum"].values

    # ── Step 6: Grid distances ────────────────────────────────────────────
    logger.info("Step 6: Computing grid distances...")
    transmission_path = f"data/raw/{key}/transmission_lines.geojson"
    dist_df = compute_grid_distances_vector(
        gdf,
        transmission_path if Path(transmission_path).exists() else None,
        country_key=key,
    )
    gdf["grid_distance_km_raw"] = dist_df["grid_distance_km"].values

    # ── Step 7: SME data ──────────────────────────────────────────────────
    logger.info("Step 7: Loading SME data...")
    sme_csv = Path(f"data/raw/{key}/states/{state_lower}/sme_data.csv")
    if not mock and sme_csv.exists():
        sme_df = pd.read_csv(str(sme_csv))
        logger.info("Loaded state-level SME CSV: {} rows", len(sme_df))
    else:
        sme_df = generate_mock_sme_data(n_clusters=len(gdf))
        logger.info("Using mock SME data for {} communities", len(gdf))

    # Align SME data length to GDF
    if len(sme_df) < len(gdf):
        sme_df = pd.concat(
            [sme_df] * (len(gdf) // len(sme_df) + 1), ignore_index=True
        ).iloc[: len(gdf)]
    gdf["sme_count_raw"]    = sme_df["sme_total"].values[: len(gdf)]
    gdf["market_score_raw"] = sme_df["market_activity_score"].values[: len(gdf)]
    sme_quality = "real" if (not mock and sme_csv.exists()) else "mock"

    # ── Step 8: Area ──────────────────────────────────────────────────────
    gdf["area_km2"] = (gdf.to_crs("EPSG:3857").geometry.area / 1e6).round(2)

    # ── Step 8a: Solar irradiance (NASA POWER climatology) ─────────────────
    solar_df = extract_solar_irradiance_by_clusters(gdf)
    gdf["solar_irradiance_raw"] = solar_df["solar_irradiance_kwh_m2_day"].values

    # ── Step 8b: Data quality — per-metric real/mock/missing provenance ────
    data_quality = {
        "nightlight":       nl_df.attrs.get("quality", "unknown"),
        "population":       pop_df.attrs.get("quality", "unknown"),
        "sme":              sme_quality,
        "grid_distance":    dist_df.attrs.get("quality", "unknown"),
        "solar_irradiance": solar_df.attrs.get("quality", "unknown"),
    }
    gdf["data_quality"] = [data_quality] * len(gdf)

    # ── Step 9: Score ─────────────────────────────────────────────────────
    logger.info("Step 9: Computing investability scores...")
    gdf_scored = compute_investability_scores(gdf)

    # ── Step 10: Write to database ────────────────────────────────────────
    logger.info("Step 10: Writing community clusters to database...")
    engine = create_engine(settings.database_url_sync, echo=False)
    Base.metadata.create_all(engine)

    written = 0
    with Session(engine) as session:
        # Delete existing community clusters for this state to avoid duplicates
        deleted = (
            session.query(Cluster)
            .filter(
                Cluster.country == country_name,
                Cluster.level   == "community",
                Cluster.parent_state == state_name,
            )
            .delete(synchronize_session=False)
        )
        logger.info("Deleted {} existing community clusters for {} / {}", deleted, country_name, state_name)

        logger.info(
            "Writing {} community clusters for {} state={} | valid geometries: {}",
            len(gdf_scored),
            country_name,
            state_name,
            gdf_scored[gdf_scored.geometry.is_valid].shape[0],
        )

        for _, row in gdf_scored.iterrows():
            if row["geometry"] is None or not row["geometry"].is_valid or row["geometry"].is_empty:
                logger.warning("Skipping invalid geometry for cluster: {}", row.get("name", "unknown"))
                continue

            geom     = from_shape(row["geometry"],          srid=4326)
            centroid = from_shape(row["geometry"].centroid, srid=4326)

            session.add(Cluster(
                id=uuid.uuid4(),
                name=str(row.get("name", f"Community_{written}")),
                geometry=geom,
                centroid=centroid,
                region=row.get("region"),
                state=state_name,
                country=country_name,
                level="community",
                parent_state=state_name,
                nightlight_raw=float(row.get("nightlight_raw", 0)),
                population_raw=int(row.get("population_raw", 0)),
                sme_count_raw=int(row.get("sme_count_raw", 0)),
                grid_distance_km_raw=float(row.get("grid_distance_km_raw", 0)),
                market_score_raw=float(row.get("market_score_raw", 0)),
                solar_irradiance_raw=float(row.get("solar_irradiance_raw", 0)),
                nightlight_score=float(row["nightlight_score"]),
                population_score=float(row["population_score"]),
                sme_score=float(row["sme_score"]),
                grid_distance_score=float(row["grid_distance_score"]),
                market_activity_score=float(row["market_activity_score"]),
                solar_irradiance_score=float(row["solar_irradiance_score"]),
                final_score=float(row["final_score"]),
                score_tier=row["score_tier"],
                score_breakdown=row["score_breakdown"],
                area_km2=float(row.get("area_km2", 0)),
                data_source="community_pipeline",
                data_quality=row.get("data_quality", {}),
                last_scored_at=datetime.now(timezone.utc),
            ))
            written += 1

        session.commit()

    # Invalidate cached API responses for this country so the frontend's
    # state dropdown and cluster lists reflect this run immediately, instead
    # of serving a stale result for up to cache_ttl_seconds.
    try:
        asyncio.run(cache_clear_pattern(f"clusters:*{key}*"))
    except Exception as e:
        logger.warning("Cache invalidation failed (non-fatal): {}", e)

    elapsed = (datetime.now() - start).total_seconds()
    logger.info(
        "=== Community Pipeline COMPLETE | country={} | state={} | clusters={} | {:.1f}s ===",
        country_name, state_name, written, elapsed,
    )
    return True


def rescore_only(country_key: str = None):
    key = (country_key or settings.active_country).lower()
    country_name = AFRICA_COUNTRIES.get(key, {}).get("name", key)
    logger.info("=== Rescore-only | country={} ===", country_name)

    engine = create_engine(settings.database_url_sync, echo=False)
    with Session(engine) as session:
        clusters = session.query(Cluster).filter(Cluster.country == country_name).all()
        if not clusters:
            logger.warning("No clusters found for {} — run full pipeline first", country_name)
            return

        df = pd.DataFrame([{
            "db_id": c.id,
            "nightlight_raw":       c.nightlight_raw or 0,
            "population_raw":       c.population_raw or 0,
            "sme_count_raw":        c.sme_count_raw or 0,
            "grid_distance_km_raw": c.grid_distance_km_raw or 0,
            "market_score_raw":     c.market_score_raw or 0,
            "solar_irradiance_raw": c.solar_irradiance_raw or 0,
        } for c in clusters])

        df_scored = compute_investability_scores(df)

        for c, (_, row) in zip(clusters, df_scored.iterrows()):
            c.nightlight_score       = float(row["nightlight_score"])
            c.population_score       = float(row["population_score"])
            c.sme_score              = float(row["sme_score"])
            c.grid_distance_score    = float(row["grid_distance_score"])
            c.market_activity_score  = float(row["market_activity_score"])
            c.solar_irradiance_score = float(row["solar_irradiance_score"])
            c.final_score            = float(row["final_score"])
            c.score_tier            = row["score_tier"]
            c.score_breakdown       = row["score_breakdown"]
            c.last_scored_at        = datetime.now(timezone.utc)

        session.commit()
        logger.info("Rescored {} clusters for {}", len(clusters), country_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run PUCMT data pipeline")
    parser.add_argument("--country",      type=str, default=None,
                        help="Country key (e.g. kenya, ghana). Defaults to ACTIVE_COUNTRY in .env")
    parser.add_argument("--state",        type=str, default=None,
                        help="State name to run community pipeline (e.g. Lagos)")
    parser.add_argument("--mock",           action="store_true", help="Force mock data (no real TIFFs needed)")
    parser.add_argument("--rescore-only",   action="store_true", help="Rescore without re-extracting features")
    parser.add_argument("--force-download", action="store_true",
                        help="Force re-download of community boundaries even if file exists")
    args = parser.parse_args()

    if args.rescore_only:
        rescore_only(country_key=args.country)
    elif args.state:
        if not args.country:
            logger.error("--state requires --country to be specified")
            sys.exit(1)
        try:
            success = run_community_pipeline(
                country_key=args.country,
                state_name=args.state,
                mock=args.mock,
                force_download=args.force_download,
            )
        except ValueError as exc:
            logger.error("Community pipeline failed: {}", exc)
            sys.exit(1)
        if not success:
            sys.exit(1)
    else:
        try:
            run_full_pipeline(country_key=args.country, mock=args.mock)
        except ValueError as exc:
            logger.error("Pipeline failed: {}", exc)
            sys.exit(1)
