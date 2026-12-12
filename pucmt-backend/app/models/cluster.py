"""
app/models/cluster.py
Task 3.4 applied:
  - Removed default="Nigeria" from country field
  - country is now Optional — set explicitly by pipeline
"""
import uuid
from datetime import datetime
from typing import Optional

from geoalchemy2 import Geometry
from sqlalchemy import Column, DateTime, Float, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Cluster(Base):
    __tablename__ = "clusters"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name:    Mapped[str]           = mapped_column(String(255), nullable=False)
    region:  Mapped[Optional[str]] = mapped_column(String(100))
    state:   Mapped[Optional[str]] = mapped_column(String(100))

    # Task 3.4: No default — country set by pipeline per run
    country: Mapped[Optional[str]] = mapped_column(String(100))

    level:        Mapped[str]           = mapped_column(String(20), default="state")
    parent_state: Mapped[Optional[str]] = mapped_column(String(100))

    geometry = Column(Geometry("GEOMETRY", srid=4326), nullable=False)
    centroid = Column(Geometry("POINT",    srid=4326))

    nightlight_raw:        Mapped[Optional[float]] = mapped_column(Float)
    population_raw:        Mapped[Optional[int]]   = mapped_column(Integer)
    sme_count_raw:         Mapped[Optional[int]]   = mapped_column(Integer)
    grid_distance_km_raw:  Mapped[Optional[float]] = mapped_column(Float)
    market_score_raw:      Mapped[Optional[float]] = mapped_column(Float)
    solar_irradiance_raw:  Mapped[Optional[float]] = mapped_column(Float)

    nightlight_score:       Mapped[float] = mapped_column(Float, default=0.0)
    population_score:       Mapped[float] = mapped_column(Float, default=0.0)
    sme_score:              Mapped[float] = mapped_column(Float, default=0.0)
    grid_distance_score:    Mapped[float] = mapped_column(Float, default=0.0)
    market_activity_score:  Mapped[float] = mapped_column(Float, default=0.0)
    solar_irradiance_score: Mapped[float] = mapped_column(Float, default=0.0)

    final_score:     Mapped[float]            = mapped_column(Float, default=0.0)
    score_tier:      Mapped[str]              = mapped_column(String(10), default="LOW")
    score_breakdown: Mapped[Optional[dict]]   = mapped_column(JSONB, default=dict)

    area_km2:    Mapped[Optional[float]] = mapped_column(Float)
    elevation_m: Mapped[Optional[float]] = mapped_column(Float)
    description: Mapped[Optional[str]]   = mapped_column(Text)
    data_source: Mapped[str]             = mapped_column(String(100), default="pipeline")
    data_quality: Mapped[Optional[dict]] = mapped_column(JSONB, default=dict)
    last_scored_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<Cluster id={self.id} name={self.name!r} country={self.country} score={self.final_score:.1f}>"
