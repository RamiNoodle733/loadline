"""The fact sheet: what the briefing agent knows about operating day D at the forecast's issue time.

Code computes every number here from the same data the forecast used, cut off at the end of day
D-2 like the forecast itself. Comparisons the brief might want (tomorrow vs. the last full day,
vs. a year ago, vs. the highest demand on record) are precomputed, so the agent never does
arithmetic. The number checker holds it to that.
"""
import holidays
import numpy as np
import pandas as pd

from .. import features
from ..config import CITIES, RESULTS, TRACK_RECORD, TZ
from ..live import day_hours

CITY_NAMES = {"dallas": "Dallas", "houston": "Houston", "san_antonio": "San Antonio", "austin": "Austin"}


def gw(mw):
    return round(float(mw) / 1000, 1)


def _clock(hour):
    if hour == 0:
        return "midnight"
    if hour == 12:
        return "noon"
    return f"{hour} a.m." if hour < 12 else f"{hour - 12} p.m."


def hour_label(hour_end):
    """The hour that ends at `hour_end` (Central). Hour ending 18:00 is '5–6 p.m.'."""
    end = pd.Timestamp(hour_end).hour
    start, finish = _clock((end - 1) % 24), _clock(end)
    for suffix in (" a.m.", " p.m."):
        if start.endswith(suffix) and finish.endswith(suffix):
            return f"{start[: -len(suffix)]}–{finish}"
    return f"{start}–{finish}"


def day_label(day):
    day = pd.Timestamp(day)
    return f"{day:%A}, {day:%B} {day.day}, {day.year}"


def _moment(stamp):
    """'Tuesday, July 21, 2026, 10:00 a.m.'"""
    hour = stamp.hour % 12 or 12
    return f"{day_label(stamp)}, {hour}:{stamp.minute:02d} {'a.m.' if stamp.hour < 12 else 'p.m.'}"


def special_day_name(day):
    day = pd.Timestamp(day).date()
    names = dict(holidays.US(years=day.year))
    if day in names:
        return names[day]
    if (day.month, day.day) == (12, 24):
        return "Christmas Eve"
    if (day.month, day.day) == (12, 31):
        return "New Year's Eve"
    if pd.Timestamp(day).weekday() == 4 and names.get(day - pd.Timedelta(days=1).to_pytimedelta(), "").startswith("Thanksgiving"):
        return "Day after Thanksgiving"
    return None


def context_rows(day, demand, weather_frame):
    """Hourly model rows from the start of the data through day D. Actual demand stops at the end
    of D-2, exactly as in the forecast; observed weather after that is blanked so it can't leak."""
    day = pd.Timestamp(day)
    cutoff = day_hours(day - pd.Timedelta(days=2))[-1]
    known = demand[demand.index <= cutoff]
    hours = day_hours(day)
    rows = features.build(known.reindex(known.index.union(hours)), weather_frame)
    rows = rows[rows.index <= hours[-1]].copy()
    rows.loc[rows.index > cutoff, "texas_temp_observed"] = np.nan
    return rows


def daily_table(rows):
    """One row per operating day: forecast temperatures, calendar, and actual demand where known."""
    by_day = rows.groupby("operating_day")
    daily = pd.DataFrame({
        "temp_high": by_day["texas_temp_day_max"].first(),
        "temp_low": by_day["texas_temp_day_min"].first(),
        "weekend": by_day["is_weekend"].first().astype(bool),
        "holiday": by_day["is_holiday"].first().astype(bool),
        "hours_known": by_day["demand_mw"].count(),
        "peak_mw": by_day["demand_mw"].max(),
        "mean_mw": by_day["demand_mw"].mean(),
        "baseline_mw": by_day["baseline_mw"].first(),
        "observed_high": by_day["texas_temp_observed"].max(),
        "observed_low": by_day["texas_temp_observed"].min(),
    })
    known = rows.dropna(subset=["demand_mw"])
    peak_at = known.groupby("operating_day")["demand_mw"].idxmax()
    daily["peak_hour"] = peak_at.map(lambda stamp: hour_label(stamp.tz_convert(TZ)))
    daily["day_type"] = np.where(daily["holiday"], "holiday", np.where(daily["weekend"], "weekend", "weekday"))
    return daily


def backtest_daily(day=None):
    """Daily peaks from the walk-forward backtest (each month's model saw only earlier data)."""
    path = RESULTS / "backtest_predictions.csv"
    if not path.exists():
        return pd.DataFrame()
    hourly = pd.read_csv(path, parse_dates=["operating_day"])
    by_day = hourly.groupby("operating_day")
    table = pd.DataFrame({
        "actual_peak_mw": by_day["demand_mw"].max(),
        "loadline_peak_mw": by_day["loadline"].max(),
        "ercot_peak_mw": by_day["ercot_forecast_mw"].max(),
        "loadline_miss_mw": by_day.apply(lambda d: (d["loadline"] - d["demand_mw"]).abs().mean()),
    })
    if day is not None:
        table = table[table.index <= pd.Timestamp(day) - pd.Timedelta(days=2)]
    return table


def live_scores(day):
    path = TRACK_RECORD / "scores.csv"
    if not path.exists():
        return pd.DataFrame()
    scores = pd.read_csv(path, parse_dates=["day"])
    scores = scores[scores["published_before_day"].astype(str).str.lower() == "true"]
    return scores[scores["day"] <= pd.Timestamp(day) - pd.Timedelta(days=2)]


def fact_sheet(day, forecast, rows, daily, backtest=None, live_scores=None):
    day = pd.Timestamp(day)
    last_full = day - pd.Timedelta(days=2)
    hourly = pd.Series({pd.Timestamp(h["hour_end_central"]): h["loadline_mw"] for h in forecast["hours"]})
    peak_at, low_at = hourly.idxmax(), hourly.idxmin()
    peak = gw(hourly.max())
    target = rows.loc[day_hours(day)]
    me, before = daily.loc[day], daily.loc[last_full]

    sheet = {
        "day": str(day.date()),
        "day_label": day_label(day),
        "day_type": me["day_type"],
        "holiday_name": special_day_name(day),
        "forecast_issued_central": _moment(pd.Timestamp(forecast["issued_at_utc"]).tz_convert(TZ)),
        "loadline_forecast": {
            "peak_gw": peak, "peak_hour": hour_label(peak_at),
            "low_gw": gw(hourly.min()), "low_hour": hour_label(low_at),
            "average_gw": gw(hourly.mean()),
            "hours_in_day": len(hourly),
            "model": forecast.get("model"),
            "peak_vs_its_baseline_week_pct": round((hourly.max() / me["baseline_mw"] - 1) * 100, 1),
        },
        "last_full_day": {
            "date": str(last_full.date()), "label": day_label(last_full),
            "actual_peak_gw": gw(before["peak_mw"]), "actual_peak_hour": before["peak_hour"],
            "actual_average_gw": gw(before["mean_mw"]),
            "tomorrow_peak_minus_this_peak_gw": round(peak - gw(before["peak_mw"]), 1),
            "tomorrow_peak_vs_this_peak_pct": round((hourly.max() / before["peak_mw"] - 1) * 100, 1),
        },
        "baseline_week": {
            "from": str((day - pd.Timedelta(days=8)).date()), "to": str(last_full.date()),
            "average_gw": gw(me["baseline_mw"]),
        },
    }

    year_ago = day - pd.Timedelta(days=364)  # same weekday, one year earlier
    if year_ago in daily.index and pd.notna(daily.loc[year_ago, "peak_mw"]):
        then = daily.loc[year_ago]
        sheet["same_weekday_last_year"] = {
            "date": str(year_ago.date()), "label": day_label(year_ago),
            "actual_peak_gw": gw(then["peak_mw"]), "actual_peak_hour": then["peak_hour"],
            "tomorrow_peak_minus_that_peak_gw": round(peak - gw(then["peak_mw"]), 1),
        }

    known = daily[daily.index <= last_full].dropna(subset=["peak_mw"])
    top = known["peak_mw"].idxmax()
    highest = gw(known.loc[top, "peak_mw"])
    sheet["highest_demand_in_data"] = {
        "data_starts": str(known.index.min().date()),
        "peak_gw": highest, "date": str(top.date()), "label": day_label(top),
        "hour": known.loc[top, "peak_hour"],
        "tomorrow_forecast_is_above_it": bool(peak > highest),
        "gap_between_tomorrow_forecast_and_it_gw": round(abs(peak - highest), 1),
    }

    cities = {}
    for city in CITIES:
        cities[CITY_NAMES[city]] = {
            "high_f": int(round(target[f"{city}_temp"].max())),
            "low_f": int(round(target[f"{city}_temp"].min())),
            "highest_dew_point_f": int(round(target[f"{city}_dew"].max())),
        }
    weather = {
        "source": "ECMWF forecast made about 48 hours ahead, via Open-Meteo",
        "texas_note": "Texas = population-weighted average of Dallas, Houston, San Antonio and Austin",
        "texas_high_f": int(round(target["texas_temp"].max())),
        "texas_low_f": int(round(target["texas_temp"].min())),
        "cities": cities,
    }
    if pd.notna(before["observed_high"]):
        weather["last_full_day_observed_texas_high_f"] = int(round(before["observed_high"]))
        weather["last_full_day_observed_texas_low_f"] = int(round(before["observed_low"]))
        weather["texas_high_change_vs_last_full_day_f"] = int(round(target["texas_temp"].max())) - int(round(before["observed_high"]))
    sheet["weather_forecast"] = weather

    record = {}
    if backtest is not None and not backtest.empty:
        recent = backtest[backtest.index <= last_full].tail(30)
        if len(recent):
            record["backtest_last_30_days"] = {
                "from": str(recent.index.min().date()), "to": str(recent.index.max().date()),
                "average_hourly_miss_gw": gw(recent["loadline_miss_mw"].mean()),
                "average_peak_error_gw": gw((recent["loadline_peak_mw"] - recent["actual_peak_mw"]).mean()),
                "note": "peak error is forecast minus actual; negative means the forecast was too low",
            }
    if live_scores is not None and not live_scores.empty:
        record["live"] = {"days_scored": int(len(live_scores)),
                          "average_hourly_miss_gw": round(float(live_scores["loadline_miss_gw"].mean()), 2),
                          "ercot_average_hourly_miss_gw": round(float(live_scores["ercot_miss_gw"].mean()), 2)}
    sheet["track_record"] = record or {"note": "no scored days yet"}
    return sheet

