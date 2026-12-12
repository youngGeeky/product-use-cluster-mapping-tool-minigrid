import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import JSONResponse

from app.core.cache import cache_clear_pattern
from app.core.config import AFRICA_COUNTRIES
from scripts.download_data import download_country_data, get_country_keys
from scripts.run_pipeline import run_full_pipeline

router = APIRouter(tags=["download"])


@router.post(
    "/download-data",
    summary="Download raw data for a country or all countries",
    response_class=JSONResponse,
)
async def download_data(
    country: Optional[str] = Query(
        None,
        description="Country key (e.g. kenya, ghana) or 'all' to download every supported country",
    ),
    year: int = Query(2020, ge=2000, le=2030, description="WorldPop and nightlight year"),
    force: bool = Query(False, description="Re-download files even if they already exist"),
    skip_population: bool = Query(False, description="Skip WorldPop download"),
    skip_admin: bool = Query(False, description="Skip GADM admin boundary download"),
    skip_osm: bool = Query(False, description="Skip OSM transmission line download"),
    skip_nightlight: bool = Query(False, description="Skip NASA nightlight download"),
    rebuild: bool = Query(False, description="Run the data pipeline after download to refresh the database"),
):
    try:
        countries = get_country_keys(country)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    success = await asyncio.to_thread(
        download_country_data,
        country,
        year,
        force,
        skip_population,
        skip_admin,
        skip_osm,
        skip_nightlight,
    )

    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Download completed with errors for {country or 'active country'}.",
        )

    message = "Raw download completed successfully."
    if rebuild:
        try:
            await asyncio.to_thread(run_full_pipeline, country, False)
            await cache_clear_pattern("clusters:*")
            message = "Raw download completed and pipeline rebuilt. API data refreshed."
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Pipeline rebuild failed: {exc}",
            )

    return JSONResponse(
        content={
            "status": "ok",
            "countries": countries,
            "message": message,
        }
    )
