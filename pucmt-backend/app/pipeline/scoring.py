import numpy as np
import pandas as pd
from datetime import datetime, timezone
from loguru import logger
from app.core.config import settings

def minmax_normalize(series, invert=False):
    s_min, s_max = series.min(), series.max()
    if s_max == s_min:
        return pd.Series(np.zeros(len(series)), index=series.index)
    n = (series - s_min) / (s_max - s_min)
    return (1.0 - n) if invert else n

def assign_tier(score):
    if score >= 70: return "HIGH"
    if score >= 40: return "MED"
    return "LOW"

def compute_investability_scores(df):
    result = df.copy()
    for col in ["nightlight_raw","population_raw","sme_count_raw","grid_distance_km_raw","market_score_raw","solar_irradiance_raw"]:
        if col not in result.columns: result[col] = 0.0
        result[col] = pd.to_numeric(result[col], errors="coerce").fillna(0.0)

    result["nightlight_score"]      = minmax_normalize(result["nightlight_raw"])
    result["population_score"]      = minmax_normalize(result["population_raw"])
    result["sme_score"]             = minmax_normalize(result["sme_count_raw"])
    result["grid_distance_score"]   = minmax_normalize(result["grid_distance_km_raw"], invert=True)
    result["market_activity_score"] = minmax_normalize(result["market_score_raw"])
    result["solar_irradiance_score"] = minmax_normalize(result["solar_irradiance_raw"])

    W = settings
    result["final_score"] = 100.0 * (
        W.weight_nightlight       * result["nightlight_score"]       +
        W.weight_population       * result["population_score"]       +
        W.weight_sme              * result["sme_score"]               +
        W.weight_grid_distance    * result["grid_distance_score"]     +
        W.weight_market_activity  * result["market_activity_score"]   +
        W.weight_solar_irradiance * result["solar_irradiance_score"]
    )
    result["final_score"] = result["final_score"].clip(0.0, 100.0).round(2)
    result["score_tier"] = result["final_score"].apply(assign_tier)
    result["score_breakdown"] = result.apply(lambda r: {
        "Nightlight": round(r["nightlight_score"]*100,1),
        "Population": round(r["population_score"]*100,1),
        "SME Density": round(r["sme_score"]*100,1),
        "Grid Proximity": round(r["grid_distance_score"]*100,1),
        "Market Activity": round(r["market_activity_score"]*100,1),
        "Solar Irradiance": round(r["solar_irradiance_score"]*100,1),
    }, axis=1)
    result["last_scored_at"] = datetime.now(timezone.utc)
    high=(result["score_tier"]=="HIGH").sum(); med=(result["score_tier"]=="MED").sum(); low=(result["score_tier"]=="LOW").sum()
    logger.info("Scored {} clusters | HIGH={} MED={} LOW={} | avg={:.1f}", len(result), high, med, low, result["final_score"].mean())
    return result
