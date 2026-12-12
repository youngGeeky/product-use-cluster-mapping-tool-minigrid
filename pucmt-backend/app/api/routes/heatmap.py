from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from typing import Optional
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.services.cluster_service import cluster_service
from app.core.config import AFRICA_COUNTRIES

router = APIRouter(prefix="/heatmap", tags=["heatmap"])

@router.get("", response_class=JSONResponse, summary="Heatmap data")
async def get_heatmap(
    country: Optional[str] = Query(default=None, description="African country key"),
    db: AsyncSession = Depends(get_db)
):
    if country and country.lower() not in AFRICA_COUNTRIES:
        raise HTTPException(status_code=400, detail=f"Unknown country key '{country}'.")
    try:
        points = await cluster_service.get_heatmap_data(db, country=country)
        return JSONResponse(content={"points": points, "total": len(points)})
    except Exception as exc:
        logger.exception("Error in get_heatmap: {}", exc)
        raise HTTPException(status_code=500, detail="Failed to retrieve heatmap data")
