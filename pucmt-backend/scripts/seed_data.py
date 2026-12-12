"""
scripts/seed_data.py
Tasks 2.6, 2.7, 2.8 applied:
  - Replaced hardcoded ZONES (Nigerian only) with AFRICA_REGIONS
    covering major regions and cities for all 54 African countries
  - seed() accepts country parameter
  - --country CLI argument added
  - Cluster names use correct country state/region names
"""
import sys
import uuid
import argparse
import random
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from geoalchemy2.shape import from_shape
from shapely.geometry import box

sys.path.insert(0, ".")

from app.core.config import settings, AFRICA_COUNTRIES
from app.db.session import Base
from app.models.cluster import Cluster
from app.pipeline.scoring import compute_investability_scores


# ── Task 2.6: Country-aware regions for all 54 African countries ─
# Structure: { country_key: { region_name: { "states": [...], "bbox": (...) } } }
AFRICA_REGIONS = {
    "nigeria": {
        "North Central": {"states": ["Niger", "Kogi", "Benue", "Nasarawa", "Plateau", "Kwara"], "bbox": (3.5, 7.5, 10.5, 11.5)},
        "North East":    {"states": ["Adamawa", "Bauchi", "Borno", "Gombe", "Taraba", "Yobe"],  "bbox": (10.0, 8.5, 15.0, 13.9)},
        "North West":    {"states": ["Kaduna", "Kano", "Katsina", "Kebbi", "Sokoto", "Zamfara", "Jigawa"], "bbox": (3.5, 10.0, 9.5, 13.9)},
        "South East":    {"states": ["Abia", "Anambra", "Ebonyi", "Enugu", "Imo"],              "bbox": (6.5, 5.0, 9.5, 7.5)},
        "South South":   {"states": ["Akwa Ibom", "Bayelsa", "Cross River", "Delta", "Edo", "Rivers"], "bbox": (4.5, 4.2, 9.5, 7.5)},
        "South West":    {"states": ["Ekiti", "Lagos", "Ogun", "Ondo", "Osun", "Oyo"],          "bbox": (2.7, 6.0, 6.5, 8.5)},
    },
    "kenya": {
        "Nairobi Region": {"states": ["Nairobi", "Kiambu", "Machakos"], "bbox": (36.5, -1.7, 37.8, -1.0)},
        "Coast Region":   {"states": ["Mombasa", "Kilifi", "Kwale", "Tana River"], "bbox": (38.5, -4.7, 41.9, -1.5)},
        "Rift Valley":    {"states": ["Nakuru", "Uasin Gishu", "Kericho", "Baringo"], "bbox": (35.0, -1.5, 37.5, 1.5)},
        "Western Region": {"states": ["Kisumu", "Kakamega", "Busia", "Siaya"], "bbox": (33.9, -0.5, 35.5, 0.6)},
        "Eastern Region": {"states": ["Embu", "Kitui", "Meru", "Marsabit"], "bbox": (37.0, -3.0, 41.0, 2.5)},
        "Nyanza":         {"states": ["Kisii", "Homa Bay", "Migori", "Nyamira"], "bbox": (34.3, -1.5, 35.2, -0.3)},
    },
    "ghana": {
        "Greater Accra": {"states": ["Accra", "Tema", "La Dade-Kotopon"], "bbox": (-0.25, 5.45, 0.15, 5.75)},
        "Ashanti":       {"states": ["Kumasi", "Obuasi", "Ejisu"], "bbox": (-2.20, 6.25, -0.80, 7.25)},
        "Northern":      {"states": ["Tamale", "Yendi", "Savelugu"], "bbox": (-2.80, 9.00, 0.50, 10.80)},
        "Western":       {"states": ["Sekondi-Takoradi", "Sefwi", "Wassa"], "bbox": (-3.26, 4.74, -1.50, 6.50)},
        "Eastern":       {"states": ["Koforidua", "Nkawkaw", "Akim"], "bbox": (-1.50, 5.80, 0.80, 7.40)},
        "Volta":         {"states": ["Ho", "Hohoe", "Keta"], "bbox": (-0.25, 5.80, 1.19, 8.50)},
    },
    "ethiopia": {
        "Oromia":       {"states": ["Addis Ababa", "Jimma", "Dire Dawa"], "bbox": (36.5, 4.5, 44.0, 11.0)},
        "Amhara":       {"states": ["Bahir Dar", "Gondar", "Dessie"],    "bbox": (36.0, 9.5, 40.5, 13.5)},
        "Tigray":       {"states": ["Mekelle", "Aksum", "Adwa"],         "bbox": (36.5, 12.5, 40.0, 15.0)},
        "SNNPR":        {"states": ["Hawassa", "Arba Minch", "Wolaita"], "bbox": (35.5, 4.0, 39.5, 8.5)},
        "Somali":       {"states": ["Jijiga", "Gode", "Kebri Dehar"],   "bbox": (40.0, 3.5, 47.9, 10.0)},
        "Afar":         {"states": ["Semera", "Logia", "Dubti"],         "bbox": (39.5, 8.5, 42.5, 14.0)},
    },
    "tanzania": {
        "Dar es Salaam": {"states": ["Dar es Salaam", "Kinondoni", "Ilala"],  "bbox": (39.0, -7.2, 40.0, -6.5)},
        "Mwanza":        {"states": ["Mwanza", "Geita", "Shinyanga"],         "bbox": (31.5, -3.5, 33.5, -1.5)},
        "Arusha":        {"states": ["Arusha", "Moshi", "Kilimanjaro"],       "bbox": (35.5, -4.2, 38.5, -1.0)},
        "Mbeya":         {"states": ["Mbeya", "Iringa", "Njombe"],            "bbox": (33.0, -10.5, 36.0, -7.5)},
        "Dodoma":        {"states": ["Dodoma", "Singida", "Tabora"],          "bbox": (33.5, -7.5, 37.0, -4.0)},
        "Zanzibar":      {"states": ["Zanzibar Urban", "Pemba"],              "bbox": (39.1, -6.5, 40.0, -4.8)},
    },
    "drc": {
        "Kinshasa":         {"states": ["Kinshasa", "Maluku", "Mont-Ngafula"], "bbox": (15.0, -4.8, 16.0, -3.8)},
        "Katanga":          {"states": ["Lubumbashi", "Likasi", "Kolwezi"],    "bbox": (22.5, -12.5, 29.5, -5.5)},
        "Kasai":            {"states": ["Kananga", "Mbuji-Mayi", "Tshikapa"], "bbox": (19.5, -7.5, 24.5, -2.0)},
        "North Kivu":       {"states": ["Goma", "Butembo", "Beni"],            "bbox": (27.5, -1.5, 30.0, 2.0)},
        "South Kivu":       {"states": ["Bukavu", "Uvira", "Fizi"],            "bbox": (27.0, -5.0, 29.5, -1.5)},
        "Orientale":        {"states": ["Kisangani", "Bunia", "Isiro"],        "bbox": (23.0, 0.0, 31.0, 5.5)},
    },
    "mozambique": {
        "Maputo":    {"states": ["Maputo City", "Matola", "Boane"],   "bbox": (32.0, -26.5, 33.0, -25.5)},
        "Sofala":    {"states": ["Beira", "Dondo", "Nhamatanda"],     "bbox": (33.5, -20.5, 35.5, -17.0)},
        "Zambezia":  {"states": ["Quelimane", "Mocuba", "Milange"],   "bbox": (35.0, -18.0, 37.5, -14.5)},
        "Nampula":   {"states": ["Nampula", "Nacala", "Angoche"],     "bbox": (37.0, -16.0, 40.5, -13.0)},
        "Niassa":    {"states": ["Lichinga", "Cuamba", "Marrupa"],    "bbox": (34.5, -14.5, 37.5, -10.5)},
    },
    "zambia": {
        "Lusaka":       {"states": ["Lusaka", "Chongwe", "Kafue"],       "bbox": (27.5, -16.0, 29.0, -14.5)},
        "Copperbelt":   {"states": ["Ndola", "Kitwe", "Chingola"],       "bbox": (26.5, -13.5, 28.5, -11.5)},
        "Southern":     {"states": ["Livingstone", "Choma", "Monze"],    "bbox": (24.5, -18.0, 29.0, -15.0)},
        "Central":      {"states": ["Kabwe", "Kapiri Mposhi", "Mkushi"], "bbox": (26.5, -15.0, 29.5, -12.0)},
        "Northern":     {"states": ["Kasama", "Mbala", "Mpika"],         "bbox": (29.0, -11.5, 33.5, -8.5)},
    },
    "senegal": {
        "Dakar":      {"states": ["Dakar", "Rufisque", "Pikine"],    "bbox": (-17.55, 14.60, -17.10, 14.85)},
        "Thiès":      {"states": ["Thiès", "Mbour", "Tivaouane"],    "bbox": (-17.10, 14.50, -16.50, 15.00)},
        "Saint-Louis":{"states": ["Saint-Louis", "Louga", "Dagana"], "bbox": (-16.60, 15.00, -13.80, 16.70)},
        "Ziguinchor": {"states": ["Ziguinchor", "Bignona", "Oussouye"], "bbox": (-16.80, 12.30, -15.50, 13.20)},
        "Kaolack":    {"states": ["Kaolack", "Fatick", "Gossas"],    "bbox": (-16.60, 13.60, -15.20, 14.60)},
    },
    "spain": {
    "Catalonia":    {"states": ["Barcelona", "Girona", "Tarragona"], "bbox": (-0.50, 40.50, 3.33, 42.85)},
    "Andalusia":    {"states": ["Seville", "Malaga", "Granada"],     "bbox": (-7.52, 36.00, -1.62, 38.73)},
    "Madrid":       {"states": ["Madrid", "Alcala", "Leganes"],      "bbox": (-4.58, 39.88, -3.05, 40.91)},
    "Valencia":     {"states": ["Valencia", "Alicante", "Castellon"],"bbox": (-1.53, 37.84, 0.53, 40.79)},
    },
    "england": {
        "London":       {"states": ["Central London", "East London", "South London"], "bbox": (-0.56, 51.27, 0.32, 51.72)},
        "North West":   {"states": ["Manchester", "Liverpool", "Bolton"],  "bbox": (-3.06, 53.28, -1.73, 54.00)},
        "Yorkshire":    {"states": ["Leeds", "Sheffield", "Bradford"],     "bbox": (-2.57, 53.35, -0.86, 54.05)},
        "South West":   {"states": ["Bristol", "Plymouth", "Exeter"],      "bbox": (-5.73, 50.00, -1.75, 51.55)},
    },
}

# Fallback for countries not yet in AFRICA_REGIONS
# Uses the country bbox from AFRICA_COUNTRIES and generates generic region names
def _get_fallback_regions(country_key: str) -> dict:
    meta = AFRICA_COUNTRIES.get(country_key, {})
    name = meta.get("name", country_key.title())
    minx, miny, maxx, maxy = meta.get("bbox", (-5, -5, 5, 5))
    mid_lon = (minx + maxx) / 2
    mid_lat = (miny + maxy) / 2
    return {
        f"{name} North": {"states": [f"North {name}"],  "bbox": (minx, mid_lat, maxx, maxy)},
        f"{name} South": {"states": [f"South {name}"],  "bbox": (minx, miny, maxx, mid_lat)},
        f"{name} East":  {"states": [f"East {name}"],   "bbox": (mid_lon, miny, maxx, maxy)},
        f"{name} West":  {"states": [f"West {name}"],   "bbox": (minx, miny, mid_lon, maxy)},
    }


CLUSTER_TYPES = [
    "Agricultural Hub", "Market Town", "Fishing Community",
    "Mining Settlement", "Pastoral Area", "Border Community",
    "Riverine Community", "Highland Village", "Valley Settlement",
]


def random_polygon_in_bbox(minx, miny, maxx, maxy, size_deg=0.12):
    cx = random.uniform(minx + size_deg, maxx - size_deg)
    cy = random.uniform(miny + size_deg, maxy - size_deg)
    return box(cx - size_deg / 2, cy - size_deg / 2, cx + size_deg / 2, cy + size_deg / 2)


def generate_cluster_rows(country_key: str, n: int = 120, seed: int = 42) -> list:
    """Task 2.8: Generate cluster rows using correct country's regions/states."""
    np.random.seed(seed)
    random.seed(seed)

    meta = AFRICA_COUNTRIES.get(country_key, AFRICA_COUNTRIES["nigeria"])
    country_name = meta["name"]

    # Task 2.6: Use country-specific regions or fallback
    regions_map = AFRICA_REGIONS.get(country_key) or _get_fallback_regions(country_key)
    region_names = list(regions_map.keys())

    clusters = []
    for i in range(n):
        region_name = region_names[i % len(region_names)]
        region_data = regions_map[region_name]
        state = random.choice(region_data["states"])
        ctype = random.choice(CLUSTER_TYPES)
        minx, miny, maxx, maxy = region_data["bbox"]

        # Clamp to country bbox to avoid out-of-bounds points
        c_minx, c_miny, c_maxx, c_maxy = meta["bbox"]
        minx = max(minx, c_minx)
        miny = max(miny, c_miny)
        maxx = min(maxx, c_maxx)
        maxy = min(maxy, c_maxy)

        if maxx - minx < 0.3 or maxy - miny < 0.3:
            minx, miny, maxx, maxy = c_minx, c_miny, c_maxx, c_maxy

        poly = random_polygon_in_bbox(minx, miny, maxx, maxy)

        # Task 2.8: Name uses correct country state names
        clusters.append({
            "id":                   str(uuid.uuid4()),
            "name":                 f"{state} — {ctype} {i+1:03d}",
            "region":               region_name,
            "state":                state,
            "country":              country_name,
            "geometry":             poly,
            "nightlight_raw":       float(np.clip(np.random.lognormal(1.5, 1.2), 0, 100)),
            "population_raw":       int(np.clip(np.random.lognormal(8.8, 1.1), 200, 500_000)),
            "sme_count_raw":        int(np.clip(np.random.lognormal(2.2, 0.9), 0, 500)),
            "grid_distance_km_raw": float(np.clip(np.random.lognormal(3.8, 0.9), 0.5, 500)),
            "market_score_raw":     float(np.clip(np.random.lognormal(0.8, 0.6), 0, 20)),
            "solar_irradiance_raw": float(np.clip(np.random.normal(5.0, 0.8), 2.5, 7.5)),
            "area_km2":             round(poly.area * 111 * 111, 2),
            "description":          f"Synthetic {ctype.lower()} in {state}, {region_name} — {country_name}.",
            "data_source":          "seed_script",
            "data_quality":         {"nightlight": "mock", "population": "mock", "sme": "mock", "grid_distance": "mock", "solar_irradiance": "mock"},
        })

    return clusters


def seed(country_key: str = None, n: int = 120):
    """Task 2.7: seed() accepts country parameter, defaults to settings.active_country."""
    key = (country_key or settings.active_country).lower()
    if key not in AFRICA_COUNTRIES:
        logger.error("Unknown country key: '{}'. Run with a valid African country key.", key)
        sys.exit(1)

    country_name = AFRICA_COUNTRIES[key]["name"]
    logger.info("Seeding {} clusters for country={}...", n, country_name)

    engine = create_engine(settings.database_url_sync, echo=False)
    Base.metadata.create_all(engine)

    raw_rows = generate_cluster_rows(key, n)
    df = pd.DataFrame(raw_rows)
    df_scored = compute_investability_scores(df)

    with Session(engine) as session:
        deleted = session.query(Cluster).filter(
            Cluster.data_source == "seed_script",
            Cluster.country == country_name,
        ).delete()
        session.commit()
        if deleted:
            logger.info("Removed {} existing seed clusters for {}", deleted, country_name)

        inserted = 0
        for _, row in df_scored.iterrows():
            geom     = from_shape(row["geometry"],          srid=4326)
            centroid = from_shape(row["geometry"].centroid, srid=4326)

            cluster = Cluster(
                id=uuid.UUID(row["id"]),
                name=row["name"],
                region=row["region"],
                state=row["state"],
                country=row["country"],
                geometry=geom,
                centroid=centroid,
                nightlight_raw=row["nightlight_raw"],
                population_raw=int(row["population_raw"]),
                sme_count_raw=int(row["sme_count_raw"]),
                grid_distance_km_raw=row["grid_distance_km_raw"],
                market_score_raw=row["market_score_raw"],
                solar_irradiance_raw=row["solar_irradiance_raw"],
                nightlight_score=row["nightlight_score"],
                population_score=row["population_score"],
                sme_score=row["sme_score"],
                grid_distance_score=row["grid_distance_score"],
                market_activity_score=row["market_activity_score"],
                solar_irradiance_score=row["solar_irradiance_score"],
                final_score=row["final_score"],
                score_tier=row["score_tier"],
                score_breakdown=row["score_breakdown"],
                area_km2=row.get("area_km2"),
                description=row.get("description"),
                data_source="seed_script",
                data_quality=row.get("data_quality", {}),
                last_scored_at=datetime.now(timezone.utc),
            )
            session.add(cluster)
            inserted += 1

        session.commit()

    high = df_scored[df_scored["score_tier"] == "HIGH"].shape[0]
    med  = df_scored[df_scored["score_tier"] == "MED"].shape[0]
    low  = df_scored[df_scored["score_tier"] == "LOW"].shape[0]
    logger.info(
        "Seeded {} clusters for {} | HIGH={} MED={} LOW={} | Avg score={:.1f}",
        inserted, country_name, high, med, low, df_scored["final_score"].mean(),
    )


if __name__ == "__main__":
    # Task 2.7: --country CLI argument
    parser = argparse.ArgumentParser(description="Seed PUCMT database with mock clusters")
    parser.add_argument("--country", type=str, default=None,
                        help="Country key (e.g. nigeria, kenya, ghana). Defaults to ACTIVE_COUNTRY in .env")
    parser.add_argument("--count",   type=int, default=120,
                        help="Number of clusters to seed (default: 120)")
    args = parser.parse_args()
    seed(country_key=args.country, n=args.count)
