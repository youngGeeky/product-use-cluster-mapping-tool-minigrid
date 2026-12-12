"""
app/schemas/cluster.py
Task 4.7 applied:
  - Added country to ClusterFilterParams
"""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class GeoJSONGeometry(BaseModel):
    type: str
    coordinates: Any


class ClusterProperties(BaseModel):
    id: str
    name: str
    region: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    population: Optional[int]   = Field(None, alias="population_raw")
    nightlight_intensity: Optional[float] = Field(None, alias="nightlight_raw")
    distance_from_grid: Optional[float]   = Field(None, alias="grid_distance_km_raw")
    sme_count: Optional[int]    = Field(None, alias="sme_count_raw")
    solar_irradiance_raw: Optional[float] = None
    score: float = Field(..., alias="final_score")
    score_tier: str = "LOW"
    score_breakdown: Dict[str, float] = {}
    data_quality: Dict[str, str] = {}
    area_km2: Optional[float] = None
    description: Optional[str] = None
    last_scored_at: Optional[datetime] = None
    model_config = {"populate_by_name": True}


class ClusterFeature(BaseModel):
    type: str = "Feature"
    geometry: Optional[GeoJSONGeometry] = None
    properties: ClusterProperties


class ClusterFeatureCollection(BaseModel):
    type: str = "FeatureCollection"
    features: List[ClusterFeature]
    total: int = 0


class ClusterDetailResponse(BaseModel):
    id: str
    name: str
    region: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    score: float
    score_tier: str
    population: Optional[int] = None
    nightlight_intensity: Optional[float] = None
    distance_from_grid: Optional[float] = None
    sme_count: Optional[int] = None
    solar_irradiance_raw: Optional[float] = None
    nightlight_score: float = 0.0
    population_score: float = 0.0
    sme_score: float = 0.0
    grid_distance_score: float = 0.0
    market_activity_score: float = 0.0
    solar_irradiance_score: float = 0.0
    score_breakdown: Dict[str, float] = {}
    data_quality: Dict[str, str] = {}
    area_km2: Optional[float] = None
    description: Optional[str] = None
    last_scored_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    longitude: Optional[float] = None
    latitude: Optional[float] = None


class HeatmapPoint(BaseModel):
    lat: float
    lng: float
    intensity: float = Field(ge=0.0, le=1.0)


# Task 4.7: country added to filter params
class ClusterFilterParams(BaseModel):
    min_score: float = Field(default=0.0,   ge=0, le=100)
    max_score: float = Field(default=100.0, ge=0, le=100)
    region:    Optional[str] = None
    country:   Optional[str] = None
    min_population: Optional[int] = Field(default=None, ge=0)
    tier:      Optional[str] = None
    page:      int = Field(default=1,  ge=1)
    page_size: int = Field(default=50, ge=1, le=2000)
    level:     str = Field(default="state")
    state:     Optional[str] = None


# Country metadata response (for /countries endpoint)
class CountryMeta(BaseModel):
    key: str
    name: str
    iso: str
    region: str
    center: List[float]    # [lat, lon]
    bbox: List[float]      # [minLon, minLat, maxLon, maxLat]


class CountriesResponse(BaseModel):
    countries: List[CountryMeta]
    total: int


class StatesResponse(BaseModel):
    states: List[str]
    total: int
    country: str


class HealthResponse(BaseModel):
    status: str
    database: str
    cache: str
    version: str
    active_country: str
    timestamp: datetime
