"""app/api/router.py"""
from fastapi import APIRouter, Depends
from app.api.routes.clusters import router as clusters_router, countries_router, states_router
from app.api.routes.download import router as download_router
from app.api.routes.heatmap  import router as heatmap_router
from app.api.routes.health   import router as health_router
from app.core.security import require_api_key

api_router = APIRouter()
api_router.include_router(health_router)      # public — no auth
api_router.include_router(countries_router, dependencies=[Depends(require_api_key)])   # GET /countries
api_router.include_router(states_router,    dependencies=[Depends(require_api_key)])   # GET /states
api_router.include_router(clusters_router,  dependencies=[Depends(require_api_key)])   # GET /clusters/*
api_router.include_router(download_router,  dependencies=[Depends(require_api_key)])   # POST /download-data
api_router.include_router(heatmap_router,   dependencies=[Depends(require_api_key)])   # GET /heatmap
