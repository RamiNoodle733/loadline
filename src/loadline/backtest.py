"""Walk-forward backtest: python -m loadline.backtest

For each month of 2026, train only on data from before that month, then forecast
every hour of the month as if each day were being predicted at 10:00 the day
before. Score against what actually happened, side by side with:
  - same hour last week (the simplest possible forecast)
  - ERCOT's own published day-ahead forecast

Two versions of our model:
  - loadline:            weather forecasts + calendar + recent demand only.
                         Predicts each hour as a percentage above/below the baseline week.
  - loadline_plus_ercot: starts from ERCOT's forecast and predicts its percentage error.
Settings were chosen once on 2025 data (train before July, check July-December)
and never tuned on 2026.
"""
import json

import pandas as pd
import xgboost as xgb

from . import eia, features, weather
from .config import RESULTS

TEST_START, TUNE_START = pd.Timestamp("2026-01-01"), pd.Timestamp("2025-07-01")
BASE = dict(learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
            min_child_weight=5, tree_method="hist", random_state=7)
GRID = [dict(max_depth=d, n_estimators=n, recency_half_life_days=h)
        for d in (4, 6, 8) for n in (400, 1000) for h in (None, 365, 120)]
MODELS = {
    "loadline": {"anchor": "baseline_mw", "inputs": features.FEATURES},
    "loadline_plus_ercot": {"anchor": "ercot_forecast_mw",
                            "inputs": [*features.FEATURES, "ercot_vs_baseline"]},
}


def _inputs(spec, frame):
    return frame.assign(ercot_vs_baseline=frame.ercot_forecast_mw / frame.baseline_mw - 1)[spec["inputs"]]


def _fit_predict(spec, settings, train, test):
    settings = dict(settings)
    half_life = settings.pop("recency_half_life_days")
    weights = None
    if half_life:  # newer days count more: a day `half_life` days old counts half as much
        age_days = (train.operating_day.max() - train.operating_day).dt.days
        weights = 0.5 ** (age_days / half_life)
    model = xgb.XGBRegressor(**BASE, **settings)
    model.fit(_inputs(spec, train), train["demand_mw"] / train[spec["anchor"]] - 1, sample_weight=weights)
    return test[spec["anchor"]] * (1 + model.predict(_inputs(spec, test)))


def _usable(rows, need_ercot=True):
    needed = ["demand_mw", "texas_temp", "demand_1_week_ago", "baseline_mw"]
    return rows.dropna(subset=needed + (["ercot_forecast_mw"] if need_ercot else []))


def tune(rows):
    data = _usable(rows)
    train = data[data.operating_day < TUNE_START]
    check = data[(data.operating_day >= TUNE_START) & (data.operating_day < TEST_START)]
    chosen = {}
    for name, spec in MODELS.items():
        scores = []
        for settings in GRID:
            error = _fit_predict(spec, settings, train, check) - check["demand_mw"]
            scores.append((error.abs().mean(), error.mean(), settings))
        mae, bias, best = min(scores, key=lambda s: s[0])
        chosen[name] = best
        print(f"{name}: chose {best} (Jul-Dec 2025 check: error {mae / 1000:.2f} GW, bias {bias / 1000:+.2f} GW)")
    return chosen


def walk_forward(rows, chosen):
    data = _usable(rows)
    out = []
    for month in pd.period_range(TEST_START, data.operating_day.max(), freq="M"):
        train = data[data.operating_day < month.start_time]
        test = data[(data.operating_day >= month.start_time) & (data.operating_day <= month.end_time)].copy()
        if test.empty:
            continue
        for name, spec in MODELS.items():
            test[name] = _fit_predict(spec, chosen[name], train, test)
        out.append(test)
        print(f"{month}: trained on {len(train):,} hours, forecast {len(test):,} hours")
    return pd.concat(out)


FORECASTS = {"same_hour_last_week": "demand_1_week_ago", "ercot": "ercot_forecast_mw",
             "loadline": "loadline", "loadline_plus_ercot": "loadline_plus_ercot"}


def _score(actual, forecast):
    error = forecast - actual
    return {"mae_gw": round(error.abs().mean() / 1000, 3),
            "mape_pct": round((error.abs() / actual).mean() * 100, 2),
            "bias_gw": round(error.mean() / 1000, 3)}


def scorecard(p):
    card = {"test_hours": len(p), "test_days": int(p.operating_day.nunique()),
            "first_day": str(p.operating_day.min().date()), "last_day": str(p.operating_day.max().date()),
            "overall": {}, "daily_peak_error_gw": {}, "days_beating_ercot_pct": {}, "by_month_mae_gw": {}}
    day = p.operating_day
    actual_peak = p.groupby(day)["demand_mw"].max()
    ercot_daily = (p["ercot_forecast_mw"] - p["demand_mw"]).abs().groupby(day).mean()
    for label, column in FORECASTS.items():
        error = p[column] - p["demand_mw"]
        card["overall"][label] = _score(p["demand_mw"], p[column])
        card["daily_peak_error_gw"][label] = round((p.groupby(day)[column].max() - actual_peak).abs().mean() / 1000, 3)
        if label != "ercot":
            card["days_beating_ercot_pct"][label] = round((error.abs().groupby(day).mean() < ercot_daily).mean() * 100, 1)
        monthly = error.abs().groupby(day.dt.strftime("%Y-%m")).mean() / 1000
        card["by_month_mae_gw"][label] = monthly.round(2).to_dict()
    return card


def main():
    rows = features.build(eia.load(), weather.load())
    chosen = tune(rows)
    predictions = walk_forward(rows, chosen)
    RESULTS.mkdir(exist_ok=True)
    keep = ["operating_day", "hour", "demand_mw", "ercot_forecast_mw", "demand_1_week_ago",
            "loadline", "loadline_plus_ercot", "texas_temp", "texas_temp_observed"]
    predictions[keep].round(1).to_csv(RESULTS / "backtest_predictions.csv")
    card = scorecard(predictions)
    card["settings"] = chosen
    (RESULTS / "scorecard.json").write_text(json.dumps(card, indent=2))
    print(json.dumps({k: card[k] for k in ("overall", "daily_peak_error_gw", "days_beating_ercot_pct")}, indent=2))


if __name__ == "__main__":
    main()
