# PUCMT MiniGrid

PUCMT (Productive Use Cluster Mapping Tool) is a full-stack application for
mapping and ranking rural clusters for mini-grid investment. It combines
geospatial, population, economic, grid, nightlight, and solar resource inputs
into an investability score, then presents ranked clusters and a heatmap in an
interactive dashboard.

The repository contains:

- `pucmt-backend/` - FastAPI API, PostgreSQL/PostGIS database integration,
  Redis caching, data pipelines, and cluster scoring.
- `pucmt-frontend/` - React and Leaflet dashboard for countries, maps, filters,
  cluster details, and score visualisation.
- `data/` - Standalone data and nightlight visualisation utilities.

## Features

- Interactive Leaflet map with score-coloured cluster markers
- Ranked cluster sidebar and heatmap view
- Country switching across supported African countries
- Population, region, SME, grid-distance, nightlight, and solar scoring inputs
- Configurable score weights and active country
- CSV and GeoJSON export endpoints
- API key authentication for protected endpoints
- PostgreSQL/PostGIS storage with Redis caching
- Mock data fallback for local development

## Architecture

```text
React dashboard
      |
      | HTTP / JSON
      v
FastAPI backend
      |
      +--> PostgreSQL + PostGIS
      |
      +--> Redis
      |
      +--> Geospatial pipeline and scoring engine
```

## Prerequisites

- Docker and Docker Compose
- Node.js 18 or newer for local frontend development
- Python 3.11 or newer for local backend development

## Quick Start with Docker

From the repository root:

```bash
cd pucmt-backend
cp .env.example .env
docker compose up --build -d
docker compose exec api python scripts/seed_data.py --country nigeria
```

Open:

- Frontend: run the React application separately, as described below
- API: <http://localhost:8000>
- Interactive API docs: <http://localhost:8000/docs>

The Docker services are PostgreSQL/PostGIS on port `5432`, Redis on port
`6379`, and FastAPI on port `8000`.

## Run the Frontend

```bash
cd pucmt-frontend
cp .env.example .env
npm install
npm start
```

The dashboard is available at <http://localhost:3000>.

Set `REACT_APP_API_URL` to the backend URL and use an API key matching
`API_KEYS` in the backend `.env`.

## Run the Backend Locally

```bash
cd pucmt-backend
cp .env.example .env
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/seed_data.py --country nigeria
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

PostgreSQL/PostGIS and Redis must be running locally, or their URLs in `.env`
must point to reachable services.

## Configuration

The backend is configured through `pucmt-backend/.env`. Important values include:

| Variable | Purpose |
|---|---|
| `ACTIVE_COUNTRY` | Country used by the pipeline and API |
| `DATABASE_URL` | Async PostgreSQL/PostGIS connection |
| `DATABASE_URL_SYNC` | Synchronous database connection |
| `REDIS_URL` | Redis cache connection |
| `API_KEYS` | Comma-separated API keys |
| `WEIGHT_NIGHTLIGHT` | Nightlight score weight |
| `WEIGHT_POPULATION` | Population score weight |
| `WEIGHT_SME` | SME density score weight |
| `WEIGHT_GRID_DISTANCE` | Grid-distance score weight |
| `WEIGHT_MARKET_ACTIVITY` | Market activity score weight |
| `WEIGHT_SOLAR_IRRADIANCE` | Solar irradiance score weight |

The frontend is configured through `pucmt-frontend/.env`:

| Variable | Purpose |
|---|---|
| `REACT_APP_API_URL` | FastAPI backend URL |
| `REACT_APP_API_KEY` | API key sent with backend requests |

## Data

Country-specific raw files are stored under:

```text
pucmt-backend/data/raw/<country>/
```

The pipeline supports nightlights, population rasters, administrative
boundaries, transmission lines, SME data, and NASA POWER solar irradiance.
Where source files are unavailable, it can fall back to generated or
mocked values. Generated fallback values should not be treated as observed
field measurements.

The repository includes a Spain nightlights GeoTIFF as a sample raster:
[download `nightlight_spain.tif`](data/Nightlight_data/nightlight_spain.tif)
(about 22 MB). GitHub does not display GeoTIFFs inline; download the file and
open it with GIS software such as QGIS.

## How the Investability Score Works

For each scoring run, the six inputs are min-max normalized across the clusters
being scored. Grid distance is inverted so clusters closer to mapped grid
infrastructure receive a higher score. The configured weights are then combined
and scaled to a score from 0 to 100:

Default weights are:

```text
25% nightlight
20% population
15% SME density
15% grid proximity
10% market activity
15% solar irradiance
```

Weights must sum to `1.0`. Scores are classified as HIGH (70 and above), MED
(40 to below 70), or LOW (below 40). Weights are configurable in the backend
environment. Missing source files may trigger mocked or estimated inputs, so
the score should be interpreted alongside its data quality and limitations.

## Common Backend Commands

```bash
cd pucmt-backend

# Seed a country
python scripts/seed_data.py --country nigeria

# Run the cluster pipeline
python scripts/run_pipeline.py --country nigeria

# Download supported source data
python scripts/download_data.py --country kenya

# Run backend tests
pytest tests/ -v
```

## Repository Structure

```text
pucmt-minigrid/
├── pucmt-backend/
│   ├── app/                 # FastAPI application
│   ├── scripts/             # Download, pipeline, and seed scripts
│   ├── data/raw/            # Country-specific source data
│   ├── sql/                 # PostgreSQL/PostGIS schema
│   ├── tests/               # Backend tests
│   └── docker-compose.yml   # Local infrastructure stack
├── pucmt-frontend/
│   ├── src/                 # React dashboard
│   ├── public/              # Static public assets
│   └── build/               # Production build output
├── data/                    # Nightlight analysis utilities and sample rasters
└── README.md
```

## Limitations

The system is a decision-support prototype. Scores may combine real source data
with mock or estimated fallback values, and grid-distance calculations may use
incomplete OSM or approximated transmission information. Validate the underlying
data, demand, accessibility, electrification status, land conditions, and
regulatory constraints before using a score for investment decisions.

## Further Documentation

- [Backend README](pucmt-backend/README.md)
- [Frontend README](pucmt-frontend/README.md)
- [Backend Project Documentation](pucmt-backend/PROJECT_DOCUMENTATION.txt)
