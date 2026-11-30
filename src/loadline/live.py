"""The nightly job: python -m loadline.live

Runs once a day, the day before the forecast day (Central time):
  1. download the newest ERCOT and weather data
  2. score every published forecast whose real demand is now known
  3. train on everything known so far and forecast every hour of tomorrow
  4. save it to forecasts/<day>.json, before that day begins

GitHub Actions runs this and commits the files, so every forecast is public, with
a timestamp, before the day it predicts. To look without saving anything:
  python -m loadline.live --dry-run [--day 2026-11-28] [--skip-download]
"""
import argparse
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from . import backtest, drivers, eia, features, weather
from .config import FORECASTS, LIVE_MODEL, MODEL_VERSION, TRACK_RECORD, TZ, WEATHER_MODEL

REQUIRED = ["baseline_mw", "demand_2_days_ago", "demand_1_week_ago", "texas_temp"]


class NotReady(SystemExit):
    """EIA hasn't published the day before yesterday's demand yet, so the forecast has to wait."""


def day_hours(day):
    """UTC end time of every hour in a Central-time operating day (23, 24 or 25 hours)."""
    start = pd.Timestamp(day).tz_localize(TZ)
    end = (pd.Timestamp(day) + pd.Timedelta(days=1)).tz_localize(TZ)
    return pd.date_range(start, end, freq="h", inclusive="right").tz_convert("UTC")


def make_forecast(day, demand, weather_frame):
    """Forecast every hour of `day` using actual demand only through the end of day D-2."""
    day = pd.Timestamp(day)
    hours = day_hours(day)
    day_2_before = day_hours(day - pd.Timedelta(days=2))
    if demand["demand_mw"].reindex(day_2_before).isna().any():
        raise NotReady(f"Actual demand for {(day - pd.Timedelta(days=2)).date()} isn't published yet. "
                       "Try again later.")
    known = demand[demand.index <= day_2_before[-1]]
    rows = features.build(known.reindex(known.index.union(hours)), weather_frame)
    target = rows.loc[hours]
    missing = [column for column in REQUIRED if target[column].isna().any()]
    if missing:
        raise SystemExit(f"Inputs missing for {day.date()}: {missing}")
    train = backtest._usable(rows[rows.index <= day_2_before[-1]], need_ercot=False)
    spec = backtest.MODELS["loadline"]
    model = backtest._fit(spec, LIVE_MODEL, train)
    inputs = backtest._inputs(spec, target)
    predicted = target[spec["anchor"]] * (1 + model.predict(inputs))
    try:  # what each kind of input contributes; extra, so it must never stop the forecast
        parts = drivers.for_json(drivers.explain(model, inputs, target[spec["anchor"]]))
    except Exception as error:
        print(f"Couldn't split the forecast into its drivers ({error}); publishing it without them.")
        parts = None
    forecast = {
        "day": str(day.date()),
        "issued_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": f"loadline {MODEL_VERSION}",
        "rules": "Uses actual demand only through the end of day D-2 and weather forecasts "
                 "made about 48 hours ahead.",
        "actual_demand_used_through_utc": day_2_before[-1].isoformat(),
        "weather_model": WEATHER_MODEL,
        "trained_on_hours": len(train),
        "hours": [{"hour_end_utc": stamp.isoformat(),
                   "hour_end_central": stamp.tz_convert(TZ).isoformat(),
                   "loadline_mw": round(float(value))}
                  for stamp, value in predicted.items()],
    }
    if parts:
        forecast["drivers"] = parts
    return forecast


def score(demand):
    """Compare every published forecast with what happened, once the numbers are in."""
    records = []
    for path in sorted(FORECASTS.glob("*.json")):
        published = json.loads(path.read_text())
        hours = pd.DatetimeIndex([h["hour_end_utc"] for h in published["hours"]])
        ours = pd.Series([h["loadline_mw"] for h in published["hours"]], index=hours, dtype=float)
        actual = demand["demand_mw"].reindex(hours)
        ercot = demand["ercot_forecast_mw"].reindex(hours)
        last_week = pd.Series(demand["demand_mw"].reindex(hours - pd.Timedelta(hours=168)).values, index=hours)
        if actual.isna().any() or ercot.isna().any() or last_week.isna().any():
            continue  # not published yet

        def miss(forecast):
            return round((forecast - actual).abs().mean() / 1000, 2)

        records.append({
            "day": published["day"],
            "loadline_miss_gw": miss(ours), "ercot_miss_gw": miss(ercot), "last_week_miss_gw": miss(last_week),
            "actual_peak_gw": round(actual.max() / 1000, 1),
            "loadline_peak_gw": round(ours.max() / 1000, 1), "ercot_peak_gw": round(ercot.max() / 1000, 1),
            "issued_at_utc": published["issued_at_utc"],
            "published_before_day": pd.Timestamp(published["issued_at_utc"]) < hours[0] - pd.Timedelta(hours=1),
        })
    columns = ["day", "loadline_miss_gw", "ercot_miss_gw", "last_week_miss_gw", "actual_peak_gw",
               "loadline_peak_gw", "ercot_peak_gw", "issued_at_utc", "published_before_day"]
    table = pd.DataFrame(records, columns=columns)
    TRACK_RECORD.mkdir(exist_ok=True)
    table.to_csv(TRACK_RECORD / "scores.csv", index=False)
    (TRACK_RECORD / "README.md").write_text(_summary(table), encoding="utf-8")
    return table


def _summary(table):
    lines = ["# Live track record", "",
             "Every forecast in [forecasts/](../forecasts) was published by the nightly GitHub Actions job "
             "before the day it predicts. A day is scored here once EIA publishes ERCOT's actual demand and "
             "ERCOT's own day-ahead forecast for it, usually a day or two after it ends. A miss is the average "
             "gap between forecast and actual demand across the day's hours.", ""]
    table = table[table["published_before_day"].astype(bool)]
    if table.empty:
        return "\n".join(lines + ["No published forecast has been scored yet.", ""])
    days, wins = len(table), int((table.loadline_miss_gw < table.ercot_miss_gw).sum())
    lines += [f"{days} day{'s' if days != 1 else ''} scored. Average miss: Loadline "
              f"{table.loadline_miss_gw.mean():.2f} GW, ERCOT {table.ercot_miss_gw.mean():.2f} GW, same hour "
              f"last week {table.last_week_miss_gw.mean():.2f} GW. Loadline was closer than ERCOT on "
              f"{wins} of {days} days.", "",
              "| Day | Loadline miss | ERCOT miss | Same hour last week | Actual peak | Loadline peak | ERCOT peak |",
              "|---|---|---|---|---|---|---|"]
    for r in table.sort_values("day", ascending=False).itertuples():
        lines.append(f"| {r.day} | {r.loadline_miss_gw:.2f} GW | {r.ercot_miss_gw:.2f} GW | "
                     f"{r.last_week_miss_gw:.2f} GW | {r.actual_peak_gw:.1f} GW | {r.loadline_peak_gw:.1f} GW | "
                     f"{r.ercot_peak_gw:.1f} GW |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Forecast tomorrow's ERCOT demand and score past forecasts.")
    parser.add_argument("--dry-run", action="store_true", help="print the forecast; save nothing")
    parser.add_argument("--day", help="forecast this day instead of tomorrow (dry runs only)")
    parser.add_argument("--skip-download", action="store_true", help="use the data already on disk")
    parser.add_argument("--wait-ok", action="store_true",
                        help="if EIA hasn't published the data yet, stop quietly; a later run will forecast")
    args = parser.parse_args()
    if args.day and not args.dry_run:
        parser.error("--day only works with --dry-run; published forecasts are always for tomorrow")

    if not args.skip_download:
        eia.download()
        weather.download()
    demand, weather_frame = eia.load(), weather.load()

    if not args.dry_run:
        print(f"Scored {len(score(demand))} published forecast(s).")

    day = date.fromisoformat(args.day) if args.day else datetime.now(ZoneInfo(TZ)).date() + timedelta(days=1)
    path = FORECASTS / f"{day}.json"
    if path.exists() and not args.dry_run:
        print(f"Forecast for {day} is already published.")
        return
    try:
        forecast = make_forecast(day, demand, weather_frame)
    except NotReady as waiting:
        if not args.wait_ok:
            raise
        print(f"{waiting} A later run today will publish the forecast.")
        return
    peak = max(forecast["hours"], key=lambda h: h["loadline_mw"])
    print(f"Forecast for {day}: peak {peak['loadline_mw'] / 1000:.1f} GW, "
          f"hour ending {peak['hour_end_central'][11:16]} Central")
    if not args.dry_run:
        FORECASTS.mkdir(exist_ok=True)
        path.write_text(json.dumps(forecast, indent=2) + "\n")
        print(f"Saved {path.name}")


if __name__ == "__main__":
    main()
