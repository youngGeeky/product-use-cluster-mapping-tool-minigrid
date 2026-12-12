"""
app/api/routes/clusters.py
Tasks 4.1, 4.2, 4.3 applied:
  - country query param added to GET /clusters
  - country query param added to GET /clusters/top
  - New GET /countries endpoint returning all 54 African countries
Community-level support added:
  - level and state query params on GET /clusters and GET /clusters/top
  - New GET /states endpoint returning states with community data
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, Response
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.cluster import ClusterFilterParams
from app.services.cluster_service import (
    cluster_service,
    detail_to_csv_bytes,
    detail_to_geojson_bytes,
    features_to_csv_bytes,
    features_to_geojson_bytes,
)
from app.core.config import settings, AFRICA_COUNTRIES

router = APIRouter(prefix="/clusters", tags=["clusters"])


# ── GET /countries ────────────────────────────────────────────
# Separate router for the /countries endpoint (no /clusters prefix)
countries_router = APIRouter(tags=["countries"])


@countries_router.get(
    "/countries",
    summary="List all supported African countries",
    description="Returns metadata for all 54 African countries supported by PUCMT.",
    response_class=JSONResponse,
)
async def list_countries():
    """Returns all 54 African countries with key, name, iso, center, bbox."""
    countries = [
        {
            "key":    key,
            "name":   meta["name"],
            "iso":    meta["iso"],
            "region": meta["region"],
            "center": list(meta["center"]),
            "bbox":   list(meta["bbox"]),
        }
        for key, meta in AFRICA_COUNTRIES.items()
    ]
    countries.sort(key=lambda c: (c["region"], c["name"]))
    return JSONResponse(content={
        "countries":      countries,
        "total":          len(countries),
        "active_country": settings.active_country,
    })


# ── GET /states ───────────────────────────────────────────────
# Separate router for the /states endpoint (no /clusters prefix)
states_router = APIRouter(tags=["states"])


@states_router.get(
    "/states",
    summary="List states with community-level cluster data",
    description="Returns states that have community polygons loaded for the given country.",
    response_class=JSONResponse,
)
async def list_states_with_communities(
    country: str = Query(..., description="African country key (e.g. nigeria, ghana)"),
    db: AsyncSession = Depends(get_db),
):
    if country.lower() not in AFRICA_COUNTRIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown country key '{country}'. Use GET /countries for valid keys.",
        )
    try:
        states = await cluster_service.get_states_with_community_data(db, country)
        return JSONResponse(content={
            "states":  states,
            "total":   len(states),
            "country": country.lower(),
        })
    except Exception as exc:
        logger.exception("Error in list_states_with_communities: {}", exc)
        raise HTTPException(status_code=500, detail="Failed to retrieve states")


# ── GET /clusters ─────────────────────────────────────────────
@router.get(
    "",
    summary="List all clusters",
    response_class=JSONResponse,
)
async def list_clusters(
    min_score:      float         = Query(default=0.0,   ge=0, le=100),
    max_score:      float         = Query(default=100.0, ge=0, le=100),
    country:        Optional[str] = Query(default=None,  description="African country key (e.g. kenya, ghana)"),
    region:         Optional[str] = Query(default=None),
    min_population: Optional[int] = Query(default=None,  ge=0),
    tier:           Optional[str] = Query(default=None,  pattern="^(HIGH|MED|LOW)$"),
    page:           int           = Query(default=1,     ge=1),
    page_size:      int           = Query(default=50,    ge=1, le=2000),
    level:          str           = Query(default="state", description="Cluster level: 'state' or 'community'"),
    state:          Optional[str] = Query(default=None,  description="Filter by parent state name e.g. Lagos"),
    db: AsyncSession = Depends(get_db),
):
    if country and country.lower() not in AFRICA_COUNTRIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown country key '{country}'. Use GET /countries for valid keys.",
        )

    # Adjust pagination defaults based on level
    if level == "community":
        # Community level — many more clusters per state (400+ for Lagos)
        if page_size == 50:  # only override if user accepted default
            page_size = 1000

    filters = ClusterFilterParams(
        min_score=min_score, max_score=max_score,
        country=country, region=region,
        min_population=min_population, tier=tier,
        page=page, page_size=page_size,
        level=level, state=state,
    )
    try:
        data = await cluster_service.get_clusters(db, filters)
        return JSONResponse(content=data)
    except Exception as exc:
        logger.exception("Error in list_clusters: {}", exc)
        raise HTTPException(status_code=500, detail="Failed to retrieve clusters")


# ── GET /clusters/top ─────────────────────────────────────────
@router.get("/top", summary="Get top-ranked clusters", response_class=JSONResponse)
async def top_clusters(
    limit:   int          = Query(default=settings.top_clusters_limit, ge=1, le=500),
    country: Optional[str] = Query(default=None, description="African country key"),
    level:   str           = Query(default="state", description="Cluster level: 'state' or 'community'"),
    state:   Optional[str] = Query(default=None, description="Filter by parent state name e.g. Lagos"),
    db: AsyncSession = Depends(get_db),
):
    if country and country.lower() not in AFRICA_COUNTRIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown country key '{country}'.",
        )
    try:
        data = await cluster_service.get_top_clusters(
            db, limit=limit, country=country, level=level, state=state
        )
        return JSONResponse(content={
            "type": "FeatureCollection", "features": data, "total": len(data)
        })
    except Exception as exc:
        logger.exception("Error in top_clusters: {}", exc)
        raise HTTPException(status_code=500, detail="Failed to retrieve top clusters")


# ── GET /clusters/export ────────────────────────────────────────
# NOTE: must be registered before /{cluster_id} — that route is a single-
# segment catch-all and would otherwise swallow "/clusters/export" with
# cluster_id="export" (same trap /top already avoids by being registered first).
@router.get("/export", summary="Export clusters as CSV or GeoJSON")
async def export_clusters(
    format:         str           = Query(default="csv", pattern="^(csv|geojson)$"),
    min_score:      float         = Query(default=0.0,   ge=0, le=100),
    max_score:      float         = Query(default=100.0, ge=0, le=100),
    country:        Optional[str] = Query(default=None),
    region:         Optional[str] = Query(default=None),
    min_population: Optional[int] = Query(default=None, ge=0),
    tier:           Optional[str] = Query(default=None, pattern="^(HIGH|MED|LOW)$"),
    level:          str           = Query(default="state"),
    state:          Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    if country and country.lower() not in AFRICA_COUNTRIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown country key '{country}'. Use GET /countries for valid keys.",
        )

    try:
        # page/page_size are unused by get_clusters_for_export (it applies
        # settings.export_max_rows directly), so leave them at schema defaults
        # rather than passing export_max_rows through a field capped at 2000.
        filters = ClusterFilterParams(
            min_score=min_score, max_score=max_score,
            country=country, region=region,
            min_population=min_population, tier=tier,
            level=level, state=state,
        )
        features = await cluster_service.get_clusters_for_export(db, filters)
    except Exception as exc:
        logger.exception("Error in export_clusters: {}", exc)
        raise HTTPException(status_code=500, detail="Failed to export clusters")

    if format == "geojson":
        content = features_to_geojson_bytes(features)
        media_type = "application/geo+json"
        filename = "pucmt_clusters_export.geojson"
    else:
        content = features_to_csv_bytes(features)
        media_type = "text/csv"
        filename = "pucmt_clusters_export.csv"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── GET /clusters/{id} ────────────────────────────────────────
@router.get("/{cluster_id}", summary="Get cluster detail", response_class=JSONResponse)
async def get_cluster(cluster_id: str, db: AsyncSession = Depends(get_db)):
    try:
        detail = await cluster_service.get_cluster_by_id(db, cluster_id)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid cluster ID: {cluster_id}")
    except Exception as exc:
        logger.exception("Error in get_cluster({}): {}", cluster_id, exc)
        raise HTTPException(status_code=500, detail="Failed to retrieve cluster detail")

    if detail is None:
        raise HTTPException(status_code=404, detail=f"Cluster {cluster_id} not found")
    return JSONResponse(content=detail)


# ── GET /clusters/{id}/export ─────────────────────────────────
@router.get("/{cluster_id}/export", summary="Export a single cluster as CSV or GeoJSON")
async def export_cluster(
    cluster_id: str,
    format: str = Query(default="csv", pattern="^(csv|geojson)$"),
    db: AsyncSession = Depends(get_db),
):
    try:
        detail = await cluster_service.get_cluster_by_id(db, cluster_id)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid cluster ID: {cluster_id}")
    except Exception as exc:
        logger.exception("Error in export_cluster({}): {}", cluster_id, exc)
        raise HTTPException(status_code=500, detail="Failed to export cluster")

    if detail is None:
        raise HTTPException(status_code=404, detail=f"Cluster {cluster_id} not found")

    if format == "geojson":
        content = detail_to_geojson_bytes(detail)
        media_type = "application/geo+json"
        filename = f"pucmt_cluster_{cluster_id}.geojson"
    else:
        content = detail_to_csv_bytes(detail)
        media_type = "text/csv"
        filename = f"pucmt_cluster_{cluster_id}.csv"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
