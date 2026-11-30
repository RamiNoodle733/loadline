"""What drives a forecast: each hour's forecast split into the parts the model attributes to each kind of input.

    python -m loadline.drivers      the 2026 backtest's drivers, written to results/backtest_drivers.csv

XGBoost can split any prediction into one contribution per input (TreeSHAP, the `pred_contribs` option),
and the contributions add up exactly to the prediction. Loadline predicts how far each hour will sit above
or below its baseline week (the average demand of the seven days ending two days earlier), so a
contribution times the baseline is that input's share of the forecast, in MW:

    forecast = baseline week + typical hour + time of day + weather + recent demand + day of week + time of year

"Typical hour" is the model's average lift over the baseline week (demand keeps growing); "weather" is the
temperature and humidity forecasts for the day together with the weather of the days before, since the
model weighs tomorrow's weather against last week's.

The nightly job saves these parts with every live forecast (forecasts/<day>.json, "drivers"). For the
backtest they are recomputed here with the same settings and data, and kept only if the recomputed
forecasts match results/backtest_predictions.csv to within rounding.
"""
import json

import numpy as np
import pandas as pd

from .config import CITIES, RESULTS

GROUPS = {
    "Time of day": ["hour"],
    "Weather": [*[f"{c}_temp" for c in CITIES], *[f"{c}_dew" for c in CITIES], "texas_temp", "texas_temp_day_max",
                "texas_temp_day_min", "texas_temp_2_days_ago", "baseline_week_temp"],
    "Recent demand": ["demand_2_days_ago_vs_baseline", "demand_1_week_ago_vs_baseline", "day_2_ago_peak_vs_baseline"],
    "Day of the week and holidays": ["day_of_week", "is_weekend", "is_holiday"],
    "Time of year": ["season_sin", "season_cos"],
}
COLUMNS = ["baseline_week_mw", "typical_hour_mw", *[f"{g.lower().replace(' ', '_')}_mw" for g in GROUPS]]


def explain(model, inputs, baseline_mw):
    """One row per hour: the baseline week, the typical hour and each group's share, in MW. The row sums to
    the forecast."""
    import xgboost as xgb  # here, so the website build can read GROUPS without the model's libraries
    names = list(inputs.columns)
    covered = [f for features in GROUPS.values() for f in features]
    if sorted(covered) != sorted(names):
        raise ValueError(f"inputs not grouped: {set(names) ^ set(covered)}")
    parts = model.get_booster().predict(xgb.DMatrix(inputs), pred_contribs=True)
    base = np.asarray(baseline_mw, dtype=float)
    table = {"baseline_week_mw": base, "typical_hour_mw": base * parts[:, -1]}
    for group, features in GROUPS.items():
        table[f"{group.lower().replace(' ', '_')}_mw"] = base * parts[:, [names.index(f) for f in features]].sum(axis=1)
    return pd.DataFrame(table, index=inputs.index)[COLUMNS]


def for_json(table):
    """The parts as saved with a live forecast: the column names once, then one list of MW per hour."""
    return {"columns": COLUMNS, "groups": list(GROUPS),
            "hours": [[int(round(v)) for v in row] for row in table.to_numpy()]}


def backtest_drivers():
    """Recompute the 2026 walk-forward forecasts with their drivers; keep them only if they reproduce the
    published backtest."""
    from . import backtest, eia, features, weather
    settings = json.loads((RESULTS / "scorecard.json").read_text())["settings"]["loadline"]
    published = pd.read_csv(RESULTS / "backtest_predictions.csv", parse_dates=["operating_day"], index_col=0)
    published.index = pd.to_datetime(published.index, utc=True)
    rows = features.build(eia.load(), weather.load())
    data = backtest._usable(rows)
    data = data[data.operating_day <= published.operating_day.max()]
    spec = backtest.MODELS["loadline"]
    parts = []
    for month in pd.period_range(backtest.TEST_START, data.operating_day.max(), freq="M"):
        train = data[data.operating_day < month.start_time]
        test = data[(data.operating_day >= month.start_time) & (data.operating_day <= month.end_time)]
        model = backtest._fit(spec, settings, train)
        inputs = backtest._inputs(spec, test)
        table = explain(model, inputs, test["baseline_mw"])
        table["loadline"] = test["baseline_mw"] * (1 + model.predict(inputs))
        table["operating_day"], table["hour"] = test["operating_day"], test["hour"]
        parts.append(table)
        print(f"{month}: {len(test):,} hours explained")
    table = pd.concat(parts)
    gap = (table["loadline"] - published["loadline"].reindex(table.index)).abs()
    if gap.isna().any() or gap.max() > 1:
        raise SystemExit(f"The recomputed backtest doesn't match the published one (largest gap {gap.max():.0f} MW), "
                         "so its drivers would describe different forecasts. Nothing was written.")
    total = table[COLUMNS].sum(axis=1)
    if (total - table["loadline"]).abs().max() > 1:
        raise SystemExit("The drivers don't add up to the forecasts. Nothing was written.")
    out = table[["operating_day", "hour", *COLUMNS]].round(0)
    out.to_csv(RESULTS / "backtest_drivers.csv")
    print(f"Wrote results/backtest_drivers.csv: {len(out):,} hours; recomputed forecasts match the published "
          f"backtest to within {gap.max():.2f} MW.")


if __name__ == "__main__":
    backtest_drivers()
