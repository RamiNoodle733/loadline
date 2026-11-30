"""Build the model's inputs: one row per hour, using only what was known at issue time.

Issue time for operating day D is 10:00 Central on day D-1. So every input is one of:
  - the calendar (always known)
  - a weather forecast made about 48 hours ahead (known before issue time)
  - actual demand and weather from day D-2 or earlier (already happened)

Texas demand grows every year, and tree models can't predict levels they've never
seen. So demand inputs are expressed relative to a baseline: the average demand
over the 7 days ending on D-2. The model predicts how far above or below that
baseline each hour will be.
"""
import holidays
import numpy as np
import pandas as pd

from .config import CITIES, TZ

FEATURES = [
    # calendar
    "hour", "day_of_week", "is_weekend", "is_holiday", "season_sin", "season_cos",
    # 48-hour-ahead weather forecast for the hour being predicted
    *[f"{city}_temp" for city in CITIES],
    *[f"{city}_dew" for city in CITIES],
    "texas_temp", "texas_temp_day_max", "texas_temp_day_min",
    # what already happened, relative to the baseline week
    "demand_2_days_ago_vs_baseline", "demand_1_week_ago_vs_baseline",
    "day_2_ago_peak_vs_baseline", "texas_temp_2_days_ago", "baseline_week_temp",
]


def _special_days(years):
    days = set(holidays.US(years=years).keys())
    for year in years:
        days |= {pd.Timestamp(year, 12, 24).date(), pd.Timestamp(year, 12, 31).date()}
        thanksgiving = next(d for d, name in holidays.US(years=year).items() if "Thanksgiving" in name)
        days.add(thanksgiving + pd.Timedelta(days=1))  # the Friday after
    return days


def build(demand, weather):
    """demand: from eia.load(); weather: from weather.load(). Returns one row per hour."""
    # Weather is reported at the top of each hour; average the start and end of each hour.
    weather = weather.asfreq("h")
    weather = ((weather + weather.shift(1)) / 2).reindex(demand.index)

    rows = demand.copy()
    starts = (rows.index - pd.Timedelta(hours=1)).tz_convert(TZ)
    rows["operating_day"] = pd.to_datetime(starts.date)
    rows["hour"] = starts.hour
    rows["day_of_week"] = starts.day_of_week
    rows["is_weekend"] = (starts.day_of_week >= 5).astype(int)
    special = _special_days(range(starts.year.min(), starts.year.max() + 1))
    rows["is_holiday"] = pd.Series(starts.date, index=rows.index).isin(special).astype(int)
    angle = 2 * np.pi * starts.day_of_year / 365.25
    rows["season_sin"], rows["season_cos"] = np.sin(angle), np.cos(angle)

    for city in CITIES:
        rows[f"{city}_temp"] = weather[f"{city}_temp_fc"]
        rows[f"{city}_dew"] = weather[f"{city}_dew_fc"]
    rows["texas_temp"] = sum(weather[f"{c}_temp_fc"] * p["weight"] for c, p in CITIES.items())
    by_day = rows.groupby("operating_day")["texas_temp"]
    rows["texas_temp_day_max"] = by_day.transform("max")
    rows["texas_temp_day_min"] = by_day.transform("min")

    # What already happened by issue time (day D-2 and earlier).
    observed = sum(weather[f"{c}_temp_latest"] * p["weight"] for c, p in CITIES.items())
    rows["texas_temp_observed"] = observed  # for after-the-fact analysis only, never an input
    rows["demand_2_days_ago"] = rows["demand_mw"].shift(48, freq="h").reindex(rows.index)
    rows["demand_1_week_ago"] = rows["demand_mw"].shift(168, freq="h").reindex(rows.index)
    rows["texas_temp_2_days_ago"] = observed.shift(48, freq="h").reindex(rows.index)

    daily = rows.groupby("operating_day").agg(
        mean=("demand_mw", "mean"), peak=("demand_mw", "max"), temp=("texas_temp_observed", "mean")
    ).asfreq("D")  # a missing day stays a visible gap instead of shifting the 7-day window
    day_2_ago = daily.shift(2, freq="D")                   # day D-2's numbers, used on day D
    week_to_day_2_ago = daily.rolling(7).mean().shift(2, freq="D")  # days D-8 through D-2
    rows["baseline_mw"] = rows["operating_day"].map(week_to_day_2_ago["mean"])
    rows["baseline_week_temp"] = rows["operating_day"].map(week_to_day_2_ago["temp"])
    rows["demand_2_days_ago_vs_baseline"] = rows["demand_2_days_ago"] / rows["baseline_mw"] - 1
    rows["demand_1_week_ago_vs_baseline"] = rows["demand_1_week_ago"] / rows["baseline_mw"] - 1
    rows["day_2_ago_peak_vs_baseline"] = rows["operating_day"].map(day_2_ago["peak"]) / rows["baseline_mw"] - 1
    return rows
