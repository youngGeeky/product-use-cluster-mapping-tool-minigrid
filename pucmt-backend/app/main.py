import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from loguru import logger
from app.api.router import api_router
from app.core.cache import close_redis, get_redis
from app.core.config import settings
from app.core.logging import setup_logging
from app.db.session import Base, engine

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    os.makedirs("logs", exist_ok=True)
    logger.info("Starting {} | country={} | env={}", settings.app_name, settings.active_country, settings.app_env)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        r = await get_redis()
        await r.ping()
        logger.info("Redis connected")
    except Exception as exc:
        logger.warning("Redis unavailable: {}", exc)
    logger.info("Ready at http://{}:{}/docs", settings.host, settings.port)
    yield
    await close_redis()
    await engine.dispose()
    logger.info("Shutdown complete")

def create_app():
    app = FastAPI(
        title=settings.app_name, version=settings.app_version,
        description=f"PUCMT — Multi-Country Africa Platform | Active: {settings.active_country}",
        docs_url="/docs", redoc_url="/redoc", lifespan=lifespan,
    )
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list,
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.include_router(api_router)
    return app

app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=settings.debug)
