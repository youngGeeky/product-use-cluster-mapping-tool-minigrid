"""
app/services/cluster_service.py
Tasks 4.4, 4.5, 4.6 applied:
  - get_clusters() filters by country when provided
  - get_top_clusters() accepts country param
  - All cache keys include country to prevent cross-country bleed
Community-level support added:
  - get_clusters() filters by level and parent_state
  - get_top_clusters() accepts level and state params
  - get_states_with_community_data() returns states that have community data
  - All cache keys include level and state to prevent cache contamination
"""
from __future__ import annotations
import json
import uuid
from typing import Any, Dict, List, Optional

import pandas as pd
from geoalchemy2.functions import ST_AsGeoJSON, ST_X, ST_Y
from loguru import logger
from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache_get, cache_set
from app.core.config import settings, AFRICA_COUNTRIES
from app.models.cluster import Cluster
from app.schemas.cluster import ClusterFilterParams


def _row_to_geojson_feature(row) -> Dict[str, Any]:
    geom = None
    if row.geometry_json:
        try:
            geom = json.loads(row.geometry_json)
        except Exception:
            pass
    return {
        "type": "Feature",
        "geometry": geom,
        "properties": {
            "id":                   str(row.id),
            "name":                 row.name,
            "region":               row.region,
            "state":                getattr(row, "state", None),
            "country":              row.country,
            "final_score":          round(row.final_score or 0.0, 2),
            "score_tier":           row.score_tier,
            "population_raw":       row.population_raw,
            "nightlight_raw":       row.nightlight_raw,
            "grid_distance_km_raw": row.grid_distance_km_raw,
            "sme_count_raw":        row.sme_count_raw,
            "solar_irradiance_raw": row.solar_irradiance_raw,
            "score_breakdown":      row.score_breakdown or {},
            "data_quality":         row.data_quality or {},
            "area_km2":             row.area_km2,
            "description":          row.description,
            "last_scored_at":       row.last_scored_at.isoformat() if row.last_scored_at else None,
        },
    }


def features_to_geojson_bytes(features: List[Dict[str, Any]]) -> bytes:
    payload = {"type": "FeatureCollection", "features": features, "total": len(features)}
    return json.dumps(payload).encode("utf-8")


def features_to_csv_bytes(features: List[Dict[str, Any]]) -> bytes:
    # Tabular export is properties-only (no polygon geometry column) — buyers
    # wanting the shapes should use format=geojson instead.
    rows = []
    for f in features:
        props = dict(f.get("properties") or {})
        # pandas renders raw dict cells as invalid-JSON Python repr() —
        # encode them as JSON strings first so the CSV cells stay valid JSON.
        for key in ("score_breakdown", "data_quality"):
            if key in props:
                props[key] = json.dumps(props[key] or {})
        rows.append(props)
    df = pd.DataFrame(rows)
    return df.to_csv(index=False).encode("utf-8")


def detail_to_csv_bytes(detail: Dict[str, Any]) -> bytes:
    row = dict(detail)
    for key in ("score_breakdown", "data_quality"):
        if key in row:
            row[key] = json.dumps(row[key] or {})
    df = pd.DataFrame([row])
    return df.to_csv(index=False).encode("utf-8")


def detail_to_geojson_bytes(detail: Dict[str, Any]) -> bytes:
    props = {k: v for k, v in detail.items() if k not in ("longitude", "latitude")}
    lon, lat = detail.get("longitude"), detail.get("latitude")
    geometry = {"type": "Point", "coordinates": [lon, lat]} if lon is not None and lat is not None else None
    feature = {"type": "Feature", "geometry": geometry, "properties": props}
    return json.dumps(feature).encode("utf-8")


class ClusterService:

    async def get_clusters(
        self, db: AsyncSession, filters: ClusterFilterParams
    ) -> Dict[str, Any]:
        country_key = (filters.country or "all").lower()
        level_key   = filters.level or "state"
        state_key   = (filters.state or "none").lower()
        cache_key = (
            f"clusters:v3:{country_key}:score={filters.min_score}-{filters.max_score}"
            f":region={filters.region}:pop={filters.min_population}"
            f":tier={filters.tier}:page={filters.page}:size={filters.page_size}"
            f":level={level_key}:state={state_key}"
        )
        cached = await cache_get(cache_key)
        if cached:
            return cached

        stmt = select(
            Cluster.id, Cluster.name, Cluster.region, Cluster.state,
            Cluster.country, Cluster.final_score, Cluster.score_tier,
            Cluster.population_raw, Cluster.nightlight_raw,
            Cluster.grid_distance_km_raw, Cluster.sme_count_raw,
            Cluster.solar_irradiance_raw,
            Cluster.score_breakdown, Cluster.data_quality, Cluster.area_km2,
            Cluster.description, Cluster.last_scored_at,
            ST_AsGeoJSON(Cluster.geometry).label("geometry_json"),
        ).where(
            and_(
                Cluster.final_score >= filters.min_score,
                Cluster.final_score <= filters.max_score,
            )
        )

        if filters.country:
            country_name = AFRICA_COUNTRIES.get(filters.country.lower(), {}).get("name", filters.country)
            stmt = stmt.where(Cluster.country == country_name)

        if filters.region:
            stmt = stmt.where(Cluster.region == filters.region)
        if filters.min_population:
            stmt = stmt.where(Cluster.population_raw >= filters.min_population)
        if filters.tier:
            stmt = stmt.where(Cluster.score_tier == filters.tier.upper())

        if filters.level:
            stmt = stmt.where(Cluster.level == filters.level)
        if filters.state:
            stmt = stmt.where(Cluster.parent_state == filters.state)

        stmt = stmt.order_by(Cluster.final_score.desc())
        offset = (filters.page - 1) * filters.page_size
        stmt = stmt.offset(offset).limit(filters.page_size)

        result = await db.execute(stmt)
        rows = result.mappings().fetchall()
        features = [_row_to_geojson_feature(r) for r in rows]

        payload = {"type": "FeatureCollection", "features": features, "total": len(features)}
        await cache_set(cache_key, payload, ttl=settings.cache_ttl_seconds)
        return payload

    async def get_clusters_for_export(
        self, db: AsyncSession, filters: ClusterFilterParams
    ) -> List[Dict[str, Any]]:
        """
        Same filters as get_clusters() but no pagination (capped at
        settings.export_max_rows) and no Redis caching — this is a rare,
        bulk operation, not the paginated hot path the cache keys are shaped for.
        """
        stmt = select(
            Cluster.id, Cluster.name, Cluster.region, Cluster.state,
            Cluster.country, Cluster.final_score, Cluster.score_tier,
            Cluster.population_raw, Cluster.nightlight_raw,
            Cluster.grid_distance_km_raw, Cluster.sme_count_raw,
            Cluster.solar_irradiance_raw,
            Cluster.score_breakdown, Cluster.data_quality, Cluster.area_km2,
            Cluster.description, Cluster.last_scored_at,
            ST_AsGeoJSON(Cluster.geometry).label("geometry_json"),
        ).where(
            and_(
                Cluster.final_score >= filters.min_score,
                Cluster.final_score <= filters.max_score,
            )
        )

        if filters.country:
            country_name = AFRICA_COUNTRIES.get(filters.country.lower(), {}).get("name", filters.country)
            stmt = stmt.where(Cluster.country == country_name)

        if filters.region:
            stmt = stmt.where(Cluster.region == filters.region)
        if filters.min_population:
            stmt = stmt.where(Cluster.population_raw >= filters.min_population)
        if filters.tier:
            stmt = stmt.where(Cluster.score_tier == filters.tier.upper())

        if filters.level:
            stmt = stmt.where(Cluster.level == filters.level)
        if filters.state:
            stmt = stmt.where(Cluster.parent_state == filters.state)

        stmt = stmt.order_by(Cluster.final_score.desc()).limit(settings.export_max_rows)

        result = await db.execute(stmt)
        rows = result.mappings().fetchall()
        return [_row_to_geojson_feature(r) for r in rows]

    async def get_cluster_by_id(
        self, db: AsyncSession, cluster_id: str
    ) -> Optional[Dict[str, Any]]:
        cache_key = f"cluster:detail:v3:{cluster_id}"
        cached = await cache_get(cache_key)
        if cached:
            return cached

        stmt = select(
            Cluster,
            ST_X(Cluster.centroid).label("longitude"),
            ST_Y(Cluster.centroid).label("latitude"),
        ).where(Cluster.id == uuid.UUID(cluster_id))

        result = await db.execute(stmt)
        row = result.first()
        if not row:
            return None

        cluster, lon, lat = row
        detail = {
            "id":                    str(cluster.id),
            "name":                  cluster.name,
            "region":                cluster.region,
            "state":                 cluster.state,
            "country":               cluster.country,
            "score":                 round(cluster.final_score or 0.0, 2),
            "score_tier":            cluster.score_tier,
            "population":            cluster.population_raw,
            "nightlight_intensity":  cluster.nightlight_raw,
            "distance_from_grid":    cluster.grid_distance_km_raw,
            "sme_count":             cluster.sme_count_raw,
            "market_score_raw":      cluster.market_score_raw,
            "solar_irradiance":      cluster.solar_irradiance_raw,
            "nightlight_score":      round(cluster.nightlight_score or 0.0, 4),
            "population_score":      round(cluster.population_score or 0.0, 4),
            "sme_score":             round(cluster.sme_score or 0.0, 4),
            "grid_distance_score":   round(cluster.grid_distance_score or 0.0, 4),
            "market_activity_score": round(cluster.market_activity_score or 0.0, 4),
            "solar_irradiance_score": round(cluster.solar_irradiance_score or 0.0, 4),
            "score_breakdown":       cluster.score_breakdown or {},
            "data_quality":          cluster.data_quality or {},
            "area_km2":              cluster.area_km2,
            "description":           cluster.description,
            "longitude":             lon,
            "latitude":              lat,
            "last_scored_at":        cluster.last_scored_at.isoformat() if cluster.last_scored_at else None,
            "created_at":            cluster.created_at.isoformat() if cluster.created_at else None,
        }
        await cache_set(cache_key, detail, ttl=settings.cache_ttl_seconds)
        return detail

    async def get_top_clusters(
        self,
        db: AsyncSession,
        limit: int = settings.top_clusters_limit,
        country: str = None,
        level: str = "state",
        state: str = None,
    ) -> List[Dict[str, Any]]:
        country_key = (country or "all").lower()
        level_key   = level or "state"
        state_key   = (state or "none").lower()
        cache_key = f"clusters:top:v3:{country_key}:{limit}:level={level_key}:state={state_key}"
        cached = await cache_get(cache_key)
        if cached:
            return cached

        stmt = select(
            Cluster.id, Cluster.name, Cluster.region, Cluster.state,
            Cluster.country, Cluster.final_score, Cluster.score_tier,
            Cluster.population_raw, Cluster.nightlight_raw,
            Cluster.grid_distance_km_raw, Cluster.sme_count_raw,
            Cluster.solar_irradiance_raw,
            Cluster.score_breakdown, Cluster.data_quality, Cluster.area_km2,
            Cluster.description, Cluster.last_scored_at,
            ST_AsGeoJSON(Cluster.centroid).label("geometry_json"),
        )

        if country:
            country_name = AFRICA_COUNTRIES.get(country.lower(), {}).get("name", country)
            stmt = stmt.where(Cluster.country == country_name)

        if level:
            stmt = stmt.where(Cluster.level == level)
        if state:
            stmt = stmt.where(Cluster.parent_state == state)

        stmt = stmt.order_by(Cluster.final_score.desc()).limit(limit)
        result = await db.execute(stmt)
        rows = result.mappings().fetchall()
        features = [_row_to_geojson_feature(r) for r in rows]

        await cache_set(cache_key, features, ttl=settings.cache_ttl_seconds)
        return features

    async def get_heatmap_data(
        self, db: AsyncSession, country: str = None
    ) -> List[Dict[str, Any]]:
        country_key = (country or "all").lower()
        cache_key = f"clusters:heatmap:{country_key}"
        cached = await cache_get(cache_key)
        if cached:
            return cached

        stmt = select(
            ST_Y(Cluster.centroid).label("lat"),
            ST_X(Cluster.centroid).label("lng"),
            Cluster.final_score,
        ).where(Cluster.centroid.isnot(None))

        if country:
            country_name = AFRICA_COUNTRIES.get(country.lower(), {}).get("name", country)
            stmt = stmt.where(Cluster.country == country_name)

        result = await db.execute(stmt)
        rows = result.fetchall()
        scores = [r.final_score or 0.0 for r in rows]
        max_score = max(scores) if scores else 100.0

        points = [
            {
                "lat":       float(r.lat),
                "lng":       float(r.lng),
                "intensity": round((r.final_score or 0.0) / max_score, 4),
            }
            for r in rows if r.lat is not None and r.lng is not None
        ]

        await cache_set(cache_key, points, ttl=settings.cache_ttl_seconds)
        return points

    async def get_states_with_community_data(
        self, db: AsyncSession, country: str
    ) -> List[str]:
        country_name = AFRICA_COUNTRIES.get(country.lower(), {}).get("name", country)
        cache_key = f"clusters:states_with_communities:{country.lower()}"
        cached = await cache_get(cache_key)
        if cached:
            return cached

        stmt = (
            select(Cluster.parent_state)
            .where(
                and_(
                    Cluster.country == country_name,
                    Cluster.level == "community",
                    Cluster.parent_state.isnot(None),
                )
            )
            .distinct()
            .order_by(Cluster.parent_state)
        )
        result = await db.execute(stmt)
        rows = result.fetchall()
        states = [r[0] for r in rows]

        await cache_set(cache_key, states, ttl=settings.cache_ttl_seconds)
        return states


cluster_service = ClusterService()
