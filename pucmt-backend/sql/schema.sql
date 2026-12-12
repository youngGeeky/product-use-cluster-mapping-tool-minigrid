-- =============================================================================
-- PUCMT Database Schema — Africa Multi-Country
-- Tasks 3.1, 3.2, 3.3 applied:
--   3.1: Removed DEFAULT 'Nigeria' from country column
--   3.2: Added idx_clusters_country index
--   3.3: Updated views to include country filtering support
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- =============================================================================
-- TABLE: clusters
-- =============================================================================
CREATE TABLE IF NOT EXISTS clusters (
    id                    UUID         PRIMARY KEY DEFAULT uuid_generate_v4(),
    name                  VARCHAR(255) NOT NULL,
    region                VARCHAR(100),
    state                 VARCHAR(100),

    -- Task 3.1: No DEFAULT — country set explicitly by pipeline per country
    country               VARCHAR(100),

    geometry              GEOMETRY(GEOMETRY, 4326) NOT NULL,
    centroid              GEOMETRY(POINT, 4326),

    nightlight_raw        FLOAT,
    population_raw        INTEGER,
    sme_count_raw         INTEGER,
    grid_distance_km_raw  FLOAT,
    market_score_raw      FLOAT,

    nightlight_score      FLOAT        DEFAULT 0.0,
    population_score      FLOAT        DEFAULT 0.0,
    sme_score             FLOAT        DEFAULT 0.0,
    grid_distance_score   FLOAT        DEFAULT 0.0,
    market_activity_score FLOAT        DEFAULT 0.0,

    final_score           FLOAT        DEFAULT 0.0,
    score_tier            VARCHAR(10)  DEFAULT 'LOW',
    score_breakdown       JSONB        DEFAULT '{}',

    area_km2              FLOAT,
    elevation_m           FLOAT,
    description           TEXT,
    data_source           VARCHAR(100) DEFAULT 'pipeline',
    last_scored_at        TIMESTAMPTZ,
    created_at            TIMESTAMPTZ  DEFAULT NOW(),
    updated_at            TIMESTAMPTZ  DEFAULT NOW()
);

-- =============================================================================
-- TABLE: transmission_lines
-- =============================================================================
CREATE TABLE IF NOT EXISTS transmission_lines (
    id          SERIAL       PRIMARY KEY,
    name        VARCHAR(255),
    voltage_kv  FLOAT,
    country     VARCHAR(100),
    geometry    GEOMETRY(LINESTRING, 4326) NOT NULL,
    source      VARCHAR(100) DEFAULT 'OSM',
    created_at  TIMESTAMPTZ  DEFAULT NOW()
);

-- =============================================================================
-- TABLE: pipeline_runs
-- =============================================================================
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id                 SERIAL       PRIMARY KEY,
    run_type           VARCHAR(50)  NOT NULL,
    country            VARCHAR(100),
    status             VARCHAR(20)  DEFAULT 'running',
    clusters_processed INTEGER      DEFAULT 0,
    error_message      TEXT,
    started_at         TIMESTAMPTZ  DEFAULT NOW(),
    finished_at        TIMESTAMPTZ
);

-- =============================================================================
-- INDEXES
-- =============================================================================

CREATE INDEX IF NOT EXISTS idx_clusters_geometry
    ON clusters USING GIST (geometry);

CREATE INDEX IF NOT EXISTS idx_clusters_centroid
    ON clusters USING GIST (centroid);

CREATE INDEX IF NOT EXISTS idx_clusters_final_score
    ON clusters (final_score DESC);

CREATE INDEX IF NOT EXISTS idx_clusters_score_tier
    ON clusters (score_tier);

CREATE INDEX IF NOT EXISTS idx_clusters_region
    ON clusters (region);

-- Task 3.2: Country index for per-country API filtering
CREATE INDEX IF NOT EXISTS idx_clusters_country
    ON clusters (country);

-- Composite index: country + score (most common query pattern)
CREATE INDEX IF NOT EXISTS idx_clusters_country_score
    ON clusters (country, final_score DESC);

ALTER TABLE clusters ADD COLUMN IF NOT EXISTS level VARCHAR(20) DEFAULT 'state';
ALTER TABLE clusters ADD COLUMN IF NOT EXISTS parent_state VARCHAR(100);
CREATE INDEX IF NOT EXISTS idx_clusters_level ON clusters (level);
CREATE INDEX IF NOT EXISTS idx_clusters_parent_state ON clusters (country, parent_state);

-- Per-metric data provenance: {"nightlight": "real"|"missing", "population": "real"|"mock",
-- "sme": "real"|"mock", "grid_distance": "real"|"mock", "solar_irradiance": "real"|"mock"}
-- — lets the API distinguish genuinely ingested data from pipeline mock fallbacks.
ALTER TABLE clusters ADD COLUMN IF NOT EXISTS data_quality JSONB DEFAULT '{}';

-- Solar irradiance (NASA POWER climatology, kWh/m^2/day) — 6th scoring input.
ALTER TABLE clusters ADD COLUMN IF NOT EXISTS solar_irradiance_raw FLOAT;
ALTER TABLE clusters ADD COLUMN IF NOT EXISTS solar_irradiance_score FLOAT DEFAULT 0.0;

CREATE INDEX IF NOT EXISTS idx_transmission_geometry
    ON transmission_lines USING GIST (geometry);

-- =============================================================================
-- TRIGGERS
-- =============================================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_clusters_updated_at ON clusters;
CREATE TRIGGER trg_clusters_updated_at
    BEFORE UPDATE ON clusters FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE OR REPLACE FUNCTION compute_centroid()
RETURNS TRIGGER AS $$
BEGIN NEW.centroid = ST_Centroid(NEW.geometry); RETURN NEW; END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_clusters_centroid ON clusters;
CREATE TRIGGER trg_clusters_centroid
    BEFORE INSERT OR UPDATE OF geometry ON clusters FOR EACH ROW
    EXECUTE FUNCTION compute_centroid();

-- =============================================================================
-- VIEWS — Task 3.3: Include country for filtering
-- =============================================================================

-- GeoJSON view — now includes country column
CREATE OR REPLACE VIEW v_clusters_geojson AS
SELECT
    id, name, region, state, country,
    final_score, score_tier,
    population_raw, nightlight_raw,
    grid_distance_km_raw, sme_count_raw,
    score_breakdown, area_km2, description,
    ST_AsGeoJSON(geometry)::jsonb AS geometry_json,
    ST_AsGeoJSON(centroid)::jsonb  AS centroid_json,
    last_scored_at
FROM clusters
WHERE final_score IS NOT NULL;

-- Top clusters view — now includes country so it can be filtered per-country
CREATE OR REPLACE VIEW v_top_clusters AS
SELECT
    id, name, region, state, country,
    final_score, score_tier,
    population_raw, nightlight_raw,
    grid_distance_km_raw, sme_count_raw,
    score_breakdown
FROM clusters
WHERE final_score IS NOT NULL
ORDER BY final_score DESC;

-- Country summary view — useful for the /countries API endpoint
CREATE OR REPLACE VIEW v_country_summary AS
SELECT
    country,
    COUNT(*)                        AS cluster_count,
    ROUND(AVG(final_score)::numeric, 1) AS avg_score,
    ROUND(MAX(final_score)::numeric, 1) AS max_score,
    SUM(population_raw)             AS total_population,
    COUNT(*) FILTER (WHERE score_tier = 'HIGH') AS high_count,
    COUNT(*) FILTER (WHERE score_tier = 'MED')  AS med_count,
    COUNT(*) FILTER (WHERE score_tier = 'LOW')  AS low_count
FROM clusters
WHERE final_score IS NOT NULL
GROUP BY country
ORDER BY avg_score DESC;
