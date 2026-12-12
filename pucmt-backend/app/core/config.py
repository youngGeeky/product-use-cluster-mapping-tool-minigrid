"""
app/core/config.py
Typed settings loaded from .env via pydantic-settings.
Tasks 1.1, 1.2, 1.3 applied:
  - Country-aware data paths using {country} folder structure
  - ACTIVE_COUNTRY setting to switch countries
  - AFRICA_COUNTRIES dict covering all 54 African countries
"""
from functools import lru_cache
from typing import Dict, List, Any
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# ── Task 1.3: All 54 African countries ──────────────────────
# Keys are lowercase slugs used in .env and folder names.
# bbox = (minLon, minLat, maxLon, maxLat)
# center = (lat, lon) for map initialisation
AFRICA_COUNTRIES: Dict[str, Dict[str, Any]] = {
    # ── West Africa ──────────────────────────────────────────
    "nigeria": {
        "name": "Nigeria", "iso": "NG", "iso3": "NGA",
        "bbox": (2.68, 4.27, 14.68, 13.89),
        "center": (9.082, 8.675),
        "region": "West Africa",
    },
    "ghana": {
        "name": "Ghana", "iso": "GH", "iso3": "GHA",
        "bbox": (-3.26, 4.74, 1.19, 11.17),
        "center": (7.946, -1.023),
        "region": "West Africa",
    },
    "senegal": {
        "name": "Senegal", "iso": "SN", "iso3": "SEN",
        "bbox": (-17.54, 12.31, -11.35, 16.69),
        "center": (14.497, -14.452),
        "region": "West Africa",
    },
    "ivory_coast": {
        "name": "Ivory Coast", "iso": "CI", "iso3": "CIV",
        "bbox": (-8.60, 4.36, -2.49, 10.74),
        "center": (7.540, -5.547),
        "region": "West Africa",
    },
    "cameroon": {
        "name": "Cameroon", "iso": "CM", "iso3": "CMR",
        "bbox": (8.50, 1.65, 16.19, 13.08),
        "center": (3.848, 11.502),
        "region": "West Africa",
    },
    "mali": {
        "name": "Mali", "iso": "ML", "iso3": "MLI",
        "bbox": (-4.24, 10.15, 4.27, 25.00),
        "center": (17.570, -3.996),
        "region": "West Africa",
    },
    "burkina_faso": {
        "name": "Burkina Faso", "iso": "BF", "iso3": "BFA",
        "bbox": (-5.52, 9.40, 2.40, 15.08),
        "center": (12.364, -1.534),
        "region": "West Africa",
    },
    "niger": {
        "name": "Niger", "iso": "NE", "iso3": "NER",
        "bbox": (0.16, 11.69, 15.90, 23.52),
        "center": (17.607, 8.082),
        "region": "West Africa",
    },
    "guinea": {
        "name": "Guinea", "iso": "GN", "iso3": "GIN",
        "bbox": (-15.08, 7.19, -7.64, 12.67),
        "center": (9.946, -11.667),
        "region": "West Africa",
    },
    "guinea_bissau": {
        "name": "Guinea-Bissau", "iso": "GW", "iso3": "GNB",
        "bbox": (-16.71, 10.92, -13.64, 12.68),
        "center": (11.804, -15.180),
        "region": "West Africa",
    },
    "sierra_leone": {
        "name": "Sierra Leone", "iso": "SL", "iso3": "SLE",
        "bbox": (-13.30, 6.91, -10.28, 10.00),
        "center": (8.460, -11.779),
        "region": "West Africa",
    },
    "liberia": {
        "name": "Liberia", "iso": "LR", "iso3": "LBR",
        "bbox": (-11.49, 4.36, -7.37, 8.55),
        "center": (6.428, -9.430),
        "region": "West Africa",
    },
    "togo": {
        "name": "Togo", "iso": "TG", "iso3": "TGO",
        "bbox": (-0.15, 6.10, 1.81, 11.14),
        "center": (8.619, 0.825),
        "region": "West Africa",
    },
    "benin": {
        "name": "Benin", "iso": "BJ", "iso3": "BEN",
        "bbox": (0.78, 6.24, 3.84, 12.41),
        "center": (9.308, 2.315),
        "region": "West Africa",
    },
    "mauritania": {
        "name": "Mauritania", "iso": "MR", "iso3": "MRT",
        "bbox": (-17.07, 14.72, -4.83, 27.30),
        "center": (21.007, -10.940),
        "region": "West Africa",
    },
    "cape_verde": {
        "name": "Cape Verde", "iso": "CV", "iso3": "CPV",
        "bbox": (-25.36, 14.80, -22.67, 17.20),
        "center": (16.002, -24.013),
        "region": "West Africa",
    },
    "gambia": {
        "name": "Gambia", "iso": "GM", "iso3": "GMB",
        "bbox": (-16.82, 13.06, -13.80, 13.83),
        "center": (13.443, -15.310),
        "region": "West Africa",
    },

    # ── East Africa ──────────────────────────────────────────
    "kenya": {
        "name": "Kenya", "iso": "KE", "iso3": "KEN",
        "bbox": (33.91, -4.67, 41.90, 4.62),
        "center": (-1.286, 36.817),
        "region": "East Africa",
    },
    "ethiopia": {
        "name": "Ethiopia", "iso": "ET", "iso3": "ETH",
        "bbox": (32.99, 3.40, 47.99, 15.00),
        "center": (9.145, 40.489),
        "region": "East Africa",
    },
    "tanzania": {
        "name": "Tanzania", "iso": "TZ", "iso3": "TZA",
        "bbox": (29.34, -11.75, 40.44, -0.99),
        "center": (-6.369, 34.889),
        "region": "East Africa",
    },
    "uganda": {
        "name": "Uganda", "iso": "UG", "iso3": "UGA",
        "bbox": (29.57, -1.48, 35.00, 4.23),
        "center": (1.373, 32.290),
        "region": "East Africa",
    },
    "rwanda": {
        "name": "Rwanda", "iso": "RW", "iso3": "RWA",
        "bbox": (28.86, -2.84, 30.90, -1.05),
        "center": (-1.940, 29.874),
        "region": "East Africa",
    },
    "burundi": {
        "name": "Burundi", "iso": "BI", "iso3": "BDI",
        "bbox": (28.99, -4.47, 30.85, -2.31),
        "center": (-3.373, 29.919),
        "region": "East Africa",
    },
    "somalia": {
        "name": "Somalia", "iso": "SO", "iso3": "SOM",
        "bbox": (40.99, -1.69, 51.41, 12.02),
        "center": (5.152, 46.200),
        "region": "East Africa",
    },
    "djibouti": {
        "name": "Djibouti", "iso": "DJ", "iso3": "DJI",
        "bbox": (41.77, 10.93, 43.42, 12.71),
        "center": (11.825, 42.590),
        "region": "East Africa",
    },
    "eritrea": {
        "name": "Eritrea", "iso": "ER", "iso3": "ERI",
        "bbox": (36.44, 12.36, 43.14, 18.00),
        "center": (15.179, 39.782),
        "region": "East Africa",
    },

    # ── Central Africa ───────────────────────────────────────
    "drc": {
        "name": "DR Congo", "iso": "CD", "iso3": "COD",
        "bbox": (12.20, -13.46, 31.31, 5.39),
        "center": (-4.038, 21.759),
        "region": "Central Africa",
    },
    "central_african_republic": {
        "name": "Central African Republic", "iso": "CF", "iso3": "CAF",
        "bbox": (14.42, 2.22, 27.46, 11.00),
        "center": (6.611, 20.939),
        "region": "Central Africa",
    },
    "chad": {
        "name": "Chad", "iso": "TD", "iso3": "TCD",
        "bbox": (13.47, 7.44, 24.00, 23.45),
        "center": (15.454, 18.732),
        "region": "Central Africa",
    },
    "republic_of_congo": {
        "name": "Republic of Congo", "iso": "CG", "iso3": "COG",
        "bbox": (11.21, -5.03, 18.65, 3.71),
        "center": (-0.228, 15.827),
        "region": "Central Africa",
    },
    "gabon": {
        "name": "Gabon", "iso": "GA", "iso3": "GAB",
        "bbox": (8.70, -3.98, 14.52, 2.32),
        "center": (-0.803, 11.609),
        "region": "Central Africa",
    },
    "equatorial_guinea": {
        "name": "Equatorial Guinea", "iso": "GQ", "iso3": "GNQ",
        "bbox": (8.03, 0.92, 11.34, 3.79),
        "center": (1.650, 10.268),
        "region": "Central Africa",
    },
    "sao_tome_and_principe": {
        "name": "São Tomé and Príncipe", "iso": "ST", "iso3": "STP",
        "bbox": (6.46, 0.02, 7.47, 1.70),
        "center": (0.187, 6.613),
        "region": "Central Africa",
    },

    # ── Southern Africa ──────────────────────────────────────
    "south_africa": {
        "name": "South Africa", "iso": "ZA", "iso3": "ZAF",
        "bbox": (16.48, -34.83, 32.89, -22.12),
        "center": (-30.559, 22.937),
        "region": "Southern Africa",
    },
    "mozambique": {
        "name": "Mozambique", "iso": "MZ", "iso3": "MOZ",
        "bbox": (30.22, -26.87, 40.84, -10.47),
        "center": (-18.665, 35.530),
        "region": "Southern Africa",
    },
    "zambia": {
        "name": "Zambia", "iso": "ZM", "iso3": "ZMB",
        "bbox": (21.99, -18.08, 33.70, -8.22),
        "center": (-13.133, 27.849),
        "region": "Southern Africa",
    },
    "zimbabwe": {
        "name": "Zimbabwe", "iso": "ZW", "iso3": "ZWE",
        "bbox": (25.24, -22.42, 33.06, -15.61),
        "center": (-19.015, 29.154),
        "region": "Southern Africa",
    },
    "malawi": {
        "name": "Malawi", "iso": "MW", "iso3": "MWI",
        "bbox": (32.69, -17.13, 35.92, -9.37),
        "center": (-13.254, 34.302),
        "region": "Southern Africa",
    },
    "botswana": {
        "name": "Botswana", "iso": "BW", "iso3": "BWA",
        "bbox": (19.99, -26.91, 29.37, -17.78),
        "center": (-22.328, 24.685),
        "region": "Southern Africa",
    },
    "namibia": {
        "name": "Namibia", "iso": "NA", "iso3": "NAM",
        "bbox": (11.73, -28.97, 25.26, -16.95),
        "center": (-22.958, 18.490),
        "region": "Southern Africa",
    },
    "angola": {
        "name": "Angola", "iso": "AO", "iso3": "AGO",
        "bbox": (11.64, -18.04, 24.08, -4.39),
        "center": (-11.202, 17.874),
        "region": "Southern Africa",
    },
    "madagascar": {
        "name": "Madagascar", "iso": "MG", "iso3": "MDG",
        "bbox": (43.18, -25.60, 50.48, -11.94),
        "center": (-18.766, 46.869),
        "region": "Southern Africa",
    },
    "lesotho": {
        "name": "Lesotho", "iso": "LS", "iso3": "LSO",
        "bbox": (27.01, -30.65, 29.46, -28.57),
        "center": (-29.610, 28.234),
        "region": "Southern Africa",
    },
    "eswatini": {
        "name": "Eswatini", "iso": "SZ", "iso3": "SWZ",
        "bbox": (30.80, -27.32, 32.13, -25.72),
        "center": (-26.522, 31.466),
        "region": "Southern Africa",
    },
    "comoros": {
        "name": "Comoros", "iso": "KM", "iso3": "COM",
        "bbox": (43.21, -12.39, 44.54, -11.36),
        "center": (-11.875, 43.872),
        "region": "Southern Africa",
    },
    "mauritius": {
        "name": "Mauritius", "iso": "MU", "iso3": "MUS",
        "bbox": (57.31, -20.52, 57.79, -19.98),
        "center": (-20.348, 57.552),
        "region": "Southern Africa",
    },

    # ── North Africa ─────────────────────────────────────────
    "egypt": {
        "name": "Egypt", "iso": "EG", "iso3": "EGY",
        "bbox": (24.70, 22.00, 36.90, 31.67),
        "center": (26.820, 30.802),
        "region": "North Africa",
    },
    "sudan": {
        "name": "Sudan", "iso": "SD", "iso3": "SDN",
        "bbox": (21.94, 8.68, 38.61, 22.23),
        "center": (12.862, 30.218),
        "region": "North Africa",
    },
    "south_sudan": {
        "name": "South Sudan", "iso": "SS", "iso3": "SSD",
        "bbox": (23.44, 3.49, 35.94, 12.22),
        "center": (6.877, 31.307),
        "region": "North Africa",
    },
    "libya": {
        "name": "Libya", "iso": "LY", "iso3": "LBY",
        "bbox": (9.39, 19.50, 25.16, 33.17),
        "center": (26.335, 17.229),
        "region": "North Africa",
    },
    "tunisia": {
        "name": "Tunisia", "iso": "TN", "iso3": "TUN",
        "bbox": (7.52, 30.23, 11.56, 37.35),
        "center": (33.886, 9.537),
        "region": "North Africa",
    },
    "algeria": {
        "name": "Algeria", "iso": "DZ", "iso3": "DZA",
        "bbox": (-8.68, 18.96, 11.99, 37.09),
        "center": (28.034, 1.659),
        "region": "North Africa",
    },
    "morocco": {
        "name": "Morocco", "iso": "MA", "iso3": "MAR",
        "bbox": (-17.01, 27.67, -1.12, 35.92),
        "center": (31.792, -7.086),
        "region": "North Africa",
    },

    # ── Europe ─────────────────────────────────────────────
    "spain": {
        "name": "Spain", "iso": "ES", "iso3": "ESP",
        "bbox": (-9.39, 35.95, 4.33, 43.75),
        "center": (40.416, -3.703),
        "region": "Europe",
    },
    "england": {
        "name": "England", "iso": "GB", "iso3": "GBR",
        "bbox": (-5.77, 49.96, 1.77, 55.81),
        "center": (52.355, -1.174),
        "region": "Europe",
    },
}

# Convenience: list of all country keys
ALL_COUNTRY_KEYS: List[str] = list(AFRICA_COUNTRIES.keys())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_name: str = "PUCMT API"
    app_version: str = "1.0.0"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://pucmt:pucmt_pass@localhost:5432/pucmt_db"
    )
    database_url_sync: str = Field(
        default="postgresql+psycopg2://pucmt:pucmt_pass@localhost:5432/pucmt_db"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 3600

    # CORS
    cors_origins: str = "http://localhost:3000,http://localhost:3001"

    @property
    def cors_origins_list(self):
        return [o.strip() for o in self.cors_origins.split(",")]

    # ── Task 1.2: Active country switch ─────────────────────
    active_country: str = "nigeria"

    @field_validator("active_country", mode="before")
    @classmethod
    def validate_country(cls, v: str) -> str:
        key = v.lower().strip()
        if key not in AFRICA_COUNTRIES:
            raise ValueError(
                f"'{v}' is not a supported African country. "
                f"Valid keys: {', '.join(sorted(AFRICA_COUNTRIES.keys()))}"
            )
        return key

    @property
    def active_country_meta(self) -> dict:
        """Returns the full metadata dict for the active country."""
        return AFRICA_COUNTRIES[self.active_country]

    # ── Task 1.1: Country-aware data paths ──────────────────
    # Paths use {country} placeholder resolved at runtime
    @property
    def nightlight_tiff_path(self) -> str:
        return f"data/raw/{self.active_country}/nightlight.tif"

    @property
    def population_tiff_path(self) -> str:
        return f"data/raw/{self.active_country}/population.tif"

    @property
    def transmission_lines_path(self) -> str:
        return f"data/raw/{self.active_country}/transmission_lines.geojson"

    @property
    def admin_boundaries_path(self) -> str:
        return f"data/raw/{self.active_country}/admin_boundaries.geojson"

    @property
    def sme_csv_path(self) -> str:
        return f"data/raw/{self.active_country}/sme_data.csv"

    # Scoring weights — must sum to 1.0
    weight_nightlight: float = 0.25
    weight_population: float = 0.20
    weight_sme: float = 0.15
    weight_grid_distance: float = 0.15
    weight_market_activity: float = 0.10
    weight_solar_irradiance: float = 0.15

    @field_validator("weight_nightlight", "weight_population", "weight_sme",
                     "weight_grid_distance", "weight_market_activity",
                     "weight_solar_irradiance", mode="before")
    @classmethod
    def validate_weight(cls, v: float) -> float:
        assert 0.0 <= float(v) <= 1.0, "Weights must be between 0 and 1"
        return float(v)

    # Pagination
    default_page_size: int = 50
    max_page_size: int = 2000
    top_clusters_limit: int = 20

    # ── API key authentication ──────────────────────────────
    api_keys: str = ""

    @property
    def api_keys_list(self):
        return [k.strip() for k in self.api_keys.split(",") if k.strip()]

    # ── Bulk export ──────────────────────────────────────────
    export_max_rows: int = 5000


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
