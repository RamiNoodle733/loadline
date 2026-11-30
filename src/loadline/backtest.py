"""Walk-forward backtest: python -m loadline.backtest [--through YYYY-MM-DD] [--results DIR]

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

With MLflow installed (uv pip install -e ".[track]"), every tuning setting and the
walk-forward results are logged to the "loadline-backtest" experiment (see tracking.py).
"""
import argparse
import json
from pathlib import Path

import pandas as pd
import xgboost as xgb

from . import eia, features, tracking, weather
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


def _fit(spec, settings, train):
    settings = dict(settings)
    half_life = settings.pop("recency_half_life_days")
    weights = None
    if half_life:  # newer days count more: a day `half_life` days old counts half as much
        age_days = (train.operating_day.max() - train.operating_day).dt.days
        weights = 0.5 ** (age_days / half_life)
    model = xgb.XGBRegressor(**BASE, **settings)
    model.fit(_inputs(spec, train), train["demand_mw"] / train[spec["anchor"]] - 1, sample_weight=weights)
    return model


def _fit_predict(spec, settings, train, test):
    return test[spec["anchor"]] * (1 + _fit(spec, settings, train).predict(_inputs(spec, test)))


def _usable(rows, need_ercot=True):
    needed = ["demand_mw", "texas_temp", "demand_1_week_ago", "baseline_mw"]
    return rows.dropna(subset=needed + (["ercot_forecast_mw"] if need_ercot else []))


def tune(rows, mlflow=None):
    data = _usable(rows)
    train = data[data.operating_day < TUNE_START]
    check = data[(data.operating_day >= TUNE_START) & (data.operating_day < TEST_START)]
    chosen = {}
    for name, spec in MODELS.items():
        scores = []
        for settings in GRID:
            error = _fit_predict(spec, settings, train, check) - check["demand_mw"]
            scores.append((error.abs().mean(), error.mean(), settings))
            if mlflow:  # one run per setting, so the search can be compared side by side
                with mlflow.start_run(run_name=f"tune {name} {settings}", nested=True):
                    mlflow.log_params({"model": name, **tracking.flat("xgb", settings)})
                    mlflow.log_metrics({"check_mae_gw": error.abs().mean() / 1000, "check_bias_gw": error.mean() / 1000})
        mae, bias, best = min(scores, key=lambda s: s[0])
        chosen[name] = best
        print(f"{name}: chose {best} (Jul-Dec 2025 check: error {mae / 1000:.2f} GW, bias {bias / 1000:+.2f} GW)")
    return chosen


def walk_forward(rows, chosen, through=None):
    data = _usable(rows)
    if through is not None:
        data = data[data.operating_day <= through]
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


def log_results(mlflow, card, chosen, files):
    """The walk-forward result: settings as parameters, the scorecard as metrics, monthly errors as steps."""
    params = {"test_first_day": card["first_day"], "test_last_day": card["last_day"],
              "test_hours": card["test_hours"], "features": len(features.FEATURES), **tracking.flat("base", BASE)}
    for name, settings in chosen.items():
        params.update(tracking.flat(name, settings))
    mlflow.log_params(params)
    metrics = {}
    for label, score in card["overall"].items():
        metrics.update({f"{label}.{key}": value for key, value in score.items()})
    metrics.update({f"{label}.daily_peak_error_gw": v for label, v in card["daily_peak_error_gw"].items()})
    metrics.update({f"{label}.days_beating_ercot_pct": v for label, v in card["days_beating_ercot_pct"].items()})
    mlflow.log_metrics(metrics)
    for label, months in card["by_month_mae_gw"].items():
        for step, (_, value) in enumerate(sorted(months.items()), start=1):
            mlflow.log_metric(f"{label}.month_mae_gw", value, step=step)
    for path in files:
        mlflow.log_artifact(str(path))


def main():
    parser = argparse.ArgumentParser(description="Walk-forward backtest of the 2026 forecasts.")
    parser.add_argument("--through", help="last operating day to include (default: all data on disk)")
    parser.add_argument("--results", default=str(RESULTS), help="folder for the scorecard and predictions")
    args = parser.parse_args()
    through = pd.Timestamp(args.through) if args.through else None
    out = Path(args.results)

    rows = features.build(eia.load(), weather.load())
    with tracking.run("loadline-backtest", f"walk-forward through {args.through or 'latest'}") as mlflow:
        chosen = tune(rows, mlflow)
        predictions = walk_forward(rows, chosen, through)
        out.mkdir(parents=True, exist_ok=True)
        keep = ["operating_day", "hour", "demand_mw", "ercot_forecast_mw", "demand_1_week_ago",
                "loadline", "loadline_plus_ercot", "texas_temp", "texas_temp_observed"]
        predictions[keep].round(1).to_csv(out / "backtest_predictions.csv")
        card = scorecard(predictions)
        card["settings"] = chosen
        (out / "scorecard.json").write_text(json.dumps(card, indent=2))
        if mlflow:
            log_results(mlflow, card, chosen, [out / "scorecard.json", out / "backtest_predictions.csv"])
    print(json.dumps({k: card[k] for k in ("overall", "daily_peak_error_gw", "days_beating_ercot_pct")}, indent=2))


if __name__ == "__main__":
    main()
