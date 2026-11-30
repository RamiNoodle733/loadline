"""ERCOT's hourly demand and ERCOT's own day-ahead forecast, from the EIA-930 survey.

EIA publishes every U.S. grid operator's hourly data in six-month CSV files (no
account needed). Each file lists one operator after another, so we stream it,
keep ERCOT's block (code "ERCO") and stop reading as soon as that block ends.
"""
import csv
from datetime import date, timedelta

import pandas as pd
import requests

from .config import RAW_EIA

REVISION_WINDOW = timedelta(days=45)  # EIA keeps revising recent hours, so refresh until then

URL = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/EIA930_BALANCE_{year}_{half}.csv"
KEEP = [
    "UTC Time at End of Hour",
    "Local Time at End of Hour",
    "Demand Forecast (MW)",
    "Demand (MW)",
    "Demand (MW) (Adjusted)",
]


def _periods(first_year=2024):
    """Each six-month file as (year, half, last day it covers), up to the one being filled now."""
    today = date.today()
    for year in range(first_year, today.year + 1):
        for half, last_day in (("Jan_Jun", date(year, 6, 30)), ("Jul_Dec", date(year, 12, 31))):
            if half == "Jul_Dec" and year == today.year and today.month < 7:
                continue
            yield year, half, last_day


def _fetch_period(year, half):
    url = URL.format(year=year, half=half)
    rows = []
    with requests.get(url, stream=True, timeout=120,
                      headers={"User-Agent": "loadline-research/0.1"}) as response:
        if response.status_code == 404:  # EIA hasn't started this file yet
            return None
        response.raise_for_status()
        lines = (raw.decode("utf-8-sig") for raw in response.iter_lines())
        header = next(csv.reader([next(lines)]))
        wanted = [header.index(name) for name in KEEP]
        for line in lines:
            row = next(csv.reader([line]))
            if row[0] == "ERCO":
                rows.append([row[i] for i in wanted])
            elif rows:  # ERCOT's block has ended
                break
    if not rows:
        raise RuntimeError(f"No ERCOT rows found in {url}")
    return pd.DataFrame(rows, columns=KEEP)


def download():
    """Save ERCOT's rows from each six-month file. Re-fetch any file EIA may still be updating."""
    RAW_EIA.mkdir(parents=True, exist_ok=True)
    for year, half, last_day in _periods():
        out = RAW_EIA / f"ERCO_{year}_{half}.csv"
        if out.exists() and last_day + REVISION_WINDOW < date.today():
            continue
        frame = _fetch_period(year, half)
        if frame is None:
            print(f"EIA {year} {half}: not published yet")
            continue
        frame.to_csv(out, index=False)
        print(f"EIA {year} {half}: {len(frame):,} ERCOT hours")


def _number(series):
    return pd.to_numeric(series.str.replace(",", "", regex=False), errors="coerce")


def load():
    """One row per hour, indexed by the UTC time the hour ends.

    demand_mw          what ERCOT actually used (EIA's cleaned value when available)
    ercot_forecast_mw  ERCOT's own day-ahead forecast for that hour
    """
    parts = [pd.read_csv(path, dtype=str, keep_default_na=False)
             for path in sorted(RAW_EIA.glob("ERCO_*.csv"))]
    raw = pd.concat(parts, ignore_index=True)
    ends = pd.to_datetime(raw["UTC Time at End of Hour"], format="%m/%d/%Y %I:%M:%S %p", utc=True)
    adjusted, reported = _number(raw["Demand (MW) (Adjusted)"]), _number(raw["Demand (MW)"])
    frame = pd.DataFrame({
        "demand_mw": adjusted.fillna(reported),
        "ercot_forecast_mw": _number(raw["Demand Forecast (MW)"]),
    })
    frame.index = pd.DatetimeIndex(ends, name="hour_end_utc")
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame
