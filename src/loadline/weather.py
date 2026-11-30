"""Archived weather forecasts from Open-Meteo's Previous Runs API (free, no account).

For every hour, the API keeps what the weather model predicted for that hour
when it ran earlier. "previous_day2" means the forecast made about 48 hours
ahead, which is old enough to have existed before our 10:00 issue time the day
before. That is the only weather the model is allowed to use.

"temperature_2m" (the newest forecast, close to what actually happened) is kept
for after-the-fact analysis only. It is never a model input.

Weather data by Open-Meteo.com, licensed CC BY 4.0.
"""
from datetime import date, timedelta

import pandas as pd
import requests

from .config import CITIES, FIRST_DAY, RAW_WEATHER, WEATHER_MODEL

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
VARIABLES = {
    "temperature_2m_previous_day2": "temp_fc",
    "dew_point_2m_previous_day2": "dew_fc",
    "temperature_2m": "temp_latest",
}


def _chunks(first, last, days=180):
    start = first
    while start <= last:
        end = min(start + timedelta(days=days - 1), last)
        yield start, end
        start = end + timedelta(days=1)


def download(last_day=None):
    RAW_WEATHER.mkdir(parents=True, exist_ok=True)
    first = date.fromisoformat(FIRST_DAY)
    # Two days past today in UTC covers every hour of tomorrow in Central time.
    last = last_day or date.today() + timedelta(days=2)
    for city, point in CITIES.items():
        pieces = []
        for start, end in _chunks(first, last):
            response = requests.get(URL, timeout=120, params={
                "latitude": point["lat"],
                "longitude": point["lon"],
                "hourly": ",".join(VARIABLES),
                "models": WEATHER_MODEL,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "temperature_unit": "fahrenheit",
                "timezone": "UTC",
            })
            response.raise_for_status()
            pieces.append(pd.DataFrame(response.json()["hourly"]))
        frame = pd.concat(pieces, ignore_index=True)
        frame.to_csv(RAW_WEATHER / f"{WEATHER_MODEL}_{city}.csv", index=False)
        filled = frame["temperature_2m_previous_day2"].notna()
        print(f"Weather {city}: {len(frame):,} hours, 48h-ahead forecast present for "
              f"{filled.sum():,} (from {frame.loc[filled, 'time'].min()})")


def load():
    """One row per UTC instant, with columns like houston_temp_fc (degrees F)."""
    columns = []
    for city in CITIES:
        frame = pd.read_csv(RAW_WEATHER / f"{WEATHER_MODEL}_{city}.csv")
        frame.index = pd.to_datetime(frame.pop("time"), utc=True)
        columns.append(frame.rename(columns={v: f"{city}_{name}" for v, name in VARIABLES.items()}))
    weather = pd.concat(columns, axis=1).sort_index()
    weather.index.name = "time_utc"
    return weather
