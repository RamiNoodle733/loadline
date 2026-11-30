"""Shared settings: where files live, which cities we read weather for, and the forecast rules."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW_EIA = ROOT / "data" / "raw" / "eia"
RAW_WEATHER = ROOT / "data" / "raw" / "weather"
PROCESSED = ROOT / "data" / "processed"
RESULTS = ROOT / "results"
FORECASTS = ROOT / "forecasts"          # one file per forecast day, published by the nightly job
TRACK_RECORD = ROOT / "track_record"    # how every published forecast turned out
BRIEFS = ROOT / "briefs"                # the agent's plain-English brief for each forecast day
RAW_NWS = ROOT / "data" / "raw" / "nws"         # National Weather Service forecast discussions
MODEL_CACHE = ROOT / "data" / "raw" / "models"  # the small text-embedding model used for search

TZ = "America/Chicago"  # ERCOT's operating days run on Central time
FIRST_DAY = "2024-01-01"

# Weather points: the four largest ERCOT metros, at their main airports.
# Weights are approximate shares of their combined metro population and are
# only used to build one "Texas temperature" summary feature.
CITIES = {
    "dallas":      {"lat": 32.8998, "lon": -97.0403, "weight": 0.40},
    "houston":     {"lat": 29.9844, "lon": -95.3414, "weight": 0.36},
    "san_antonio": {"lat": 29.5337, "lon": -98.4698, "weight": 0.13},
    "austin":      {"lat": 30.1945, "lon": -97.6699, "weight": 0.11},
}

# ECMWF's global model, as archived by Open-Meteo's Previous Runs API.
WEATHER_MODEL = "ecmwf_ifs025"

# The forecast rule: a forecast for operating day D is issued at 10:00 Central
# on day D-1 (when ERCOT's day-ahead market closes). Anything the model sees must
# have existed by then:
#   - actual demand only through the end of day D-2
#   - weather forecasts made at least 48 hours before each target hour
DEMAND_LAG_HOURS = (48, 168)  # same hour 2 days earlier, same hour 1 week earlier

# The live model's settings, frozen from the backtest's 2025 tuning (python -m loadline.backtest).
MODEL_VERSION = "v2"
LIVE_MODEL = {"max_depth": 4, "n_estimators": 1000, "recency_half_life_days": None}

# The briefing agent (python -m loadline.brief).
AGENT_MODEL = "claude-opus-5-5"
AGENT_EFFORT = "high"
AGENT_MAX_MODEL_CALLS = 12   # hard stop for the tool loop
AGENT_MAX_REVISIONS = 2      # times the number checker can send a draft back

# NWS forecast offices covering the four cities.
NWS_OFFICES = {"FWD": "Dallas/Fort Worth", "HGX": "Houston/Galveston", "EWX": "Austin/San Antonio"}
