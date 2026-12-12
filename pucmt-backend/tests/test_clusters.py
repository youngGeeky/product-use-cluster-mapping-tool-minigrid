"""
tests/test_clusters.py
API integration tests + scoring unit tests.
Run: pytest tests/ -v
"""
import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    # Protected routes require X-API-Key — reuse whatever key is configured
    # in the test environment's .env so these tests exercise the real auth path.
    headers = {"X-API-Key": settings.api_keys_list[0]} if settings.api_keys_list else {}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers) as ac:
        yield ac


# ── Health ────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_root(client):
    resp = await client.get("/")
    assert resp.status_code == 200


@pytest.mark.anyio
async def test_health(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "status" in body
    assert "active_country" in body


# ── Countries ─────────────────────────────────────────────────

@pytest.mark.anyio
async def test_list_countries(client):
    resp = await client.get("/countries")
    assert resp.status_code == 200
    body = resp.json()
    assert "countries" in body
    assert body["total"] == 54
    keys = [c["key"] for c in body["countries"]]
    assert "nigeria" in keys
    assert "kenya" in keys
    assert "ghana" in keys
    assert "south_africa" in keys


@pytest.mark.anyio
async def test_countries_have_required_fields(client):
    resp = await client.get("/countries")
    for country in resp.json()["countries"]:
        assert "key"    in country
        assert "name"   in country
        assert "iso"    in country
        assert "region" in country
        assert "center" in country
        assert "bbox"   in country
        assert len(country["center"]) == 2
        assert len(country["bbox"])   == 4


# ── Clusters ──────────────────────────────────────────────────

@pytest.mark.anyio
async def test_list_clusters_geojson(client):
    resp = await client.get("/clusters")
    assert resp.status_code == 200
    body = resp.json()
    assert body["type"] == "FeatureCollection"
    assert "features" in body


@pytest.mark.anyio
async def test_list_clusters_country_filter(client):
    resp = await client.get("/clusters?country=kenya")
    assert resp.status_code == 200


@pytest.mark.anyio
async def test_list_clusters_invalid_country(client):
    resp = await client.get("/clusters?country=mars")
    assert resp.status_code == 400


@pytest.mark.anyio
async def test_top_clusters(client):
    resp = await client.get("/clusters/top?limit=5")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["features"]) <= 5


@pytest.mark.anyio
async def test_top_clusters_country_filter(client):
    resp = await client.get("/clusters/top?country=ghana&limit=10")
    assert resp.status_code == 200


@pytest.mark.anyio
async def test_cluster_not_found(client):
    resp = await client.get("/clusters/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404


@pytest.mark.anyio
async def test_cluster_invalid_id(client):
    resp = await client.get("/clusters/not-a-uuid")
    assert resp.status_code == 400


# ── Heatmap ───────────────────────────────────────────────────

@pytest.mark.anyio
async def test_heatmap(client):
    resp = await client.get("/heatmap")
    assert resp.status_code == 200
    body = resp.json()
    assert "points" in body


@pytest.mark.anyio
async def test_heatmap_country_filter(client):
    resp = await client.get("/heatmap?country=nigeria")
    assert resp.status_code == 200


# ── Scoring unit tests ────────────────────────────────────────

def test_scoring_basic():
    import pandas as pd
    from app.pipeline.scoring import compute_investability_scores, assign_tier

    df = pd.DataFrame([
        {"nightlight_raw": 50, "population_raw": 100000, "sme_count_raw": 30,
         "grid_distance_km_raw": 200, "market_score_raw": 8},
        {"nightlight_raw": 5,  "population_raw": 1000,   "sme_count_raw": 2,
         "grid_distance_km_raw": 5,   "market_score_raw": 1},
    ])
    result = compute_investability_scores(df)
    assert len(result) == 2
    assert result["final_score"].between(0, 100).all()
    assert set(result["score_tier"]).issubset({"HIGH", "MED", "LOW"})


def test_assign_tier():
    from app.pipeline.scoring import assign_tier
    assert assign_tier(85) == "HIGH"
    assert assign_tier(70) == "HIGH"
    assert assign_tier(69) == "MED"
    assert assign_tier(40) == "MED"
    assert assign_tier(39) == "LOW"
    assert assign_tier(0)  == "LOW"


def test_all_54_countries_in_config():
    from app.core.config import AFRICA_COUNTRIES
    assert len(AFRICA_COUNTRIES) == 54
    for key, meta in AFRICA_COUNTRIES.items():
        assert "name"   in meta, f"{key} missing name"
        assert "iso"    in meta, f"{key} missing iso"
        assert "bbox"   in meta, f"{key} missing bbox"
        assert "center" in meta, f"{key} missing center"
        assert "region" in meta, f"{key} missing region"
        assert len(meta["bbox"])   == 4, f"{key} bbox must have 4 values"
        assert len(meta["center"]) == 2, f"{key} center must have 2 values"


def test_scoring_weights_sum_to_one():
    from app.core.config import settings
    total = (
        settings.weight_nightlight + settings.weight_population +
        settings.weight_sme + settings.weight_grid_distance +
        settings.weight_market_activity + settings.weight_solar_irradiance
    )
    assert total == pytest.approx(1.0)


def test_grid_nodes_coverage():
    from app.pipeline.grid_distance import GRID_NODES
    from app.core.config import AFRICA_COUNTRIES
    # Every country should have grid nodes defined
    for key in AFRICA_COUNTRIES:
        assert key in GRID_NODES, f"Missing GRID_NODES entry for {key}"
        assert len(GRID_NODES[key]) >= 2, f"{key} needs at least 2 grid nodes"


def test_seed_data_all_countries():
    from scripts.seed_data import generate_cluster_rows
    from app.core.config import AFRICA_COUNTRIES
    # Test a sample of countries generate valid rows
    for key in ["nigeria", "kenya", "ghana", "ethiopia", "south_africa"]:
        rows = generate_cluster_rows(key, n=10)
        assert len(rows) == 10
        for row in rows:
            assert row["country"] == AFRICA_COUNTRIES[key]["name"]
            assert row["geometry"] is not None
