# PUCMT Backend — Productive Use Cluster Mapping Tool

FastAPI backend that ingests geospatial + economic data, computes investability
scores for rural clusters across all 54 African countries, and serves GeoJSON
APIs to the React frontend.

---

## Quick Start

### Option A — Docker (recommended, no setup required)

```bash
cp .env.example .env
docker compose up -d
docker compose exec api python scripts/seed_data.py --country nigeria
# API live at http://localhost:8000
# Docs at    http://localhost:8000/docs
```

### Option B — Local Python (Mac)

```bash
# System dependencies
brew install postgresql@15 postgis gdal proj spatialindex redis
brew services start postgresql@15
brew services start redis

# Python environment
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Database
psql postgres -c "CREATE USER pucmt WITH PASSWORD 'pucmt_pass';"
psql postgres -c "CREATE DATABASE pucmt_db OWNER pucmt;"
psql -U pucmt -d pucmt_db -c "CREATE EXTENSION postgis;"
psql -U pucmt -d pucmt_db -f sql/schema.sql

# Configure and run
cp .env.example .env
python scripts/seed_data.py --country nigeria
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

---

## Supported Countries

All 54 African countries are supported. Switch country with one `.env` change:

```bash
ACTIVE_COUNTRY=kenya   # or ghana, ethiopia, tanzania, drc, etc.
```

Seed any country:
```bash
python scripts/seed_data.py --country kenya --count 120
python scripts/seed_data.py --country ghana --count 120
```

Download raw source data for a country (WorldPop, GADM, OSM, and optional NASA nightlight):
```bash
python scripts/download_data.py --country kenya
python3 scripts/download_data.py --country kenya --nightlight-url "<NASA_DOWNLOAD_URL>"
```

Download the same raw data via the API:
```bash
curl -X POST "http://localhost:8000/download-data?country=kenya"
```

Download all supported countries via the API:
```bash
curl -X POST "http://localhost:8000/download-data?country=all"
```

Run the full pipeline for any country:
```bash
python scripts/run_pipeline.py --country nigeria
python scripts/run_pipeline.py --country kenya --mock
```

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/countries` | All 54 African countries with metadata |
| GET | `/clusters` | GeoJSON FeatureCollection (filtered, paginated) |
| GET | `/clusters/top` | Top-ranked clusters |
| GET | `/clusters/{id}` | Full cluster detail |
| GET | `/heatmap` | Heatmap point array |
| GET | `/health` | Health check |

All endpoints accept `?country={key}` to filter by country.

---

## Scoring Algorithm

```
score = 100 × (
    0.25 × normalised_nightlight       +
    0.20 × normalised_population       +
    0.15 × normalised_sme_density      +
    0.15 × normalised_grid_proximity   +   ← inverted: farther = higher
    0.10 × normalised_market_activity  +
    0.15 × normalised_solar_irradiance     ← NASA POWER climatology (GHI, kWh/m²/day)
)
```

Weights are configurable in `.env`. Tiers: HIGH ≥70, MED 40–69, LOW <40.

---

## Project Structure

```
pucmt-backend/
├── app/
│   ├── main.py                    # FastAPI app factory
│   ├── api/
│   │   ├── router.py
│   │   └── routes/
│   │       ├── clusters.py        # /clusters + /countries endpoints
│   │       ├── heatmap.py         # /heatmap endpoint
│   │       └── health.py          # /health endpoint
│   ├── core/
│   │   ├── config.py              # Settings + AFRICA_COUNTRIES (54 countries)
│   │   ├── cache.py               # Redis async cache
│   │   └── logging.py             # Loguru configuration
│   ├── db/session.py              # Async SQLAlchemy engine
│   ├── models/cluster.py          # SQLAlchemy ORM model
│   ├── schemas/cluster.py         # Pydantic schemas
│   ├── services/cluster_service.py# Business logic + GeoJSON serialisation
│   └── pipeline/
│       ├── config.py              # AFRICA_COUNTRIES + ACTIVE_COUNTRY
│       ├── nightlight_ingest.py   # Rasterio TIFF extraction
│       ├── population_ingest.py   # WorldPop + mock fallback
│       ├── grid_distance.py       # GRID_NODES for all 54 countries
│       ├── cluster_builder.py     # Full feature assembly
│       └── scoring.py             # Investability scoring engine
├── scripts/
│   ├── seed_data.py               # Mock data seeder (--country flag)
│   └── run_pipeline.py            # Full pipeline (--country flag)
├── sql/schema.sql                 # PostgreSQL + PostGIS DDL
├── tests/test_clusters.py         # API + unit tests
├── alembic/                       # DB migrations
├── data/raw/                      # Per-country data files (see README.txt)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── dependencies.txt               # Full third-party package guide
└── .env.example
```

---

## Data Files

Data files are organised per country under `data/raw/{country}/`.
The pipeline works with zero data files (uses mock data automatically).
See `data/raw/README.txt` for download instructions.

---

## Running Tests

```bash
pytest tests/ -v
```
