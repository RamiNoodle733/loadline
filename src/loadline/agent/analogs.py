"""Similar past days: the days most like tomorrow, and how demand (and the forecast) turned out.

A forecaster's oldest check. "Like tomorrow" means the same kind of day (weekday, weekend or
holiday), forecast high and low temperatures within a few degrees, and the same time of year.
Only days that had fully finished by the forecast's deadline (the end of D-2) are eligible, and
their temperatures are the same 48-hour-ahead forecasts the model sees, so the comparison is fair.

Demand grows every year, so each day's peak is also given relative to its own baseline week.
"""
import numpy as np
import pandas as pd

from .facts import day_label, gw


def similar_days(day, daily, backtest=None, count=5, forecast_peak_vs_baseline_pct=None):
    day = pd.Timestamp(day)
    me = daily.loc[day]
    pool = daily[(daily.index <= day - pd.Timedelta(days=2)) & (daily["hours_known"] >= 23)]
    pool = pool.dropna(subset=["temp_high", "temp_low", "peak_mw", "baseline_mw"])
    pool = pool[pool["day_type"] == me["day_type"]]
    gap = np.abs(pool.index.day_of_year - day.day_of_year)
    season_days = np.minimum(gap, 365 - gap)
    distance = ((pool["temp_high"] - me["temp_high"]).abs() / 4
                + (pool["temp_low"] - me["temp_low"]).abs() / 4
                + season_days / 30)  # 4 degrees F counts the same as a month of season
    best = pool.assign(distance=distance).nsmallest(count, "distance")

    days = []
    for when, row in best.iterrows():
        item = {
            "date": str(when.date()), "label": day_label(when),
            "forecast_texas_high_f": int(round(row["temp_high"])),
            "forecast_texas_low_f": int(round(row["temp_low"])),
            "actual_peak_gw": gw(row["peak_mw"]), "actual_peak_hour": row["peak_hour"],
            "actual_peak_vs_its_baseline_week_pct": round((row["peak_mw"] / row["baseline_mw"] - 1) * 100, 1),
        }
        if backtest is not None and when in backtest.index:
            past = backtest.loc[when]
            item["loadline_backtest_peak_gw"] = gw(past["loadline_peak_mw"])
            item["loadline_peak_error_gw"] = round(gw(past["loadline_peak_mw"]) - gw(past["actual_peak_mw"]), 1)
            item["ercot_forecast_peak_gw"] = gw(past["ercot_peak_mw"])
        days.append(item)

    result = {
        "method": ("same kind of day, forecast Texas high and low within a few degrees, same time of "
                   "year; only days that had finished before the forecast deadline"),
        "tomorrow": {"date": str(day.date()), "day_type": me["day_type"],
                     "forecast_texas_high_f": int(round(me["temp_high"])),
                     "forecast_texas_low_f": int(round(me["temp_low"]))},
        "similar_days": days,
    }
    if days:
        result["similar_days_average_peak_vs_baseline_week_pct"] = round(
            float(np.mean([d["actual_peak_vs_its_baseline_week_pct"] for d in days])), 1)
    if forecast_peak_vs_baseline_pct is not None:
        result["tomorrow"]["loadline_peak_vs_baseline_week_pct"] = forecast_peak_vs_baseline_pct
    errors = [d["loadline_peak_error_gw"] for d in days if "loadline_peak_error_gw" in d]
    if errors:
        result["loadline_on_these_days"] = {
            "days_with_a_backtest_forecast": len(errors),
            "average_peak_error_gw": round(float(np.mean(errors)), 1),
            "days_forecast_too_low": int(sum(e < 0 for e in errors)),
            "days_forecast_too_high": int(sum(e > 0 for e in errors)),
            "note": "error is forecast minus actual peak; negative means the forecast was too low",
        }
    return result
