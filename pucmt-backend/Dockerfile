# ─────────────────────────────────────────────────────────────
# PUCMT Backend — Dockerfile
# Multi-stage build: installs system + Python deps, runs FastAPI
# ─────────────────────────────────────────────────────────────

FROM --platform=linux/arm64 python:3.11-slim AS base

# System dependencies (GDAL, PROJ, PostGIS client, spatial index)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgdal-dev \
    gdal-bin \
    libproj-dev \
    libspatialindex-dev \
    libpq-dev \
    osmium-tool \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Set GDAL env vars for rasterio / fiona
ENV GDAL_CONFIG=/usr/bin/gdal-config
ENV CPLUS_INCLUDE_PATH=/usr/include/gdal
ENV C_INCLUDE_PATH=/usr/include/gdal

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create required directories
RUN mkdir -p logs data/raw data/processed

# Non-root user for security
RUN addgroup --system pucmt && adduser --system --ingroup pucmt pucmt
RUN chown -R pucmt:pucmt /app
USER pucmt

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
