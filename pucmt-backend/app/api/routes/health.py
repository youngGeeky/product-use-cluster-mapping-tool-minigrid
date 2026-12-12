from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.cache import get_redis
from app.core.config import settings
from app.db.session import get_db

router = APIRouter(tags=["health"])

@router.get("/health", summary="Health check")
async def health_check(db: AsyncSession = Depends(get_db)):
    db_status = "ok"
    try: await db.execute(text("SELECT 1"))
    except Exception as exc: db_status = f"error: {exc}"
    cache_status = "ok"
    try:
        r = await get_redis()
        await r.ping()
    except Exception as exc: cache_status = f"error: {exc}"
    return JSONResponse(content={
        "status": "ok" if db_status == "ok" else "degraded",
        "database": db_status, "cache": cache_status,
        "version": settings.app_version,
        "active_country": settings.active_country,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

@router.get("/", summary="Root")
async def root():
    return {"message": f"{settings.app_name} {settings.app_version} | country={settings.active_country}"}
