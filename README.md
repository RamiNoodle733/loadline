# Loadline

Every day, Loadline forecasts tomorrow's hourly electricity demand on the Texas grid (ERCOT),
publishes the forecast before that day begins, and later scores it against what actually happened
and against ERCOT's own day-ahead forecast.

Independent project built on public data. Not affiliated with ERCOT.

## Live track record

A GitHub Actions job runs every day, the day before the forecast day. It commits the forecast to
[forecasts/](forecasts) before that day begins, so the commit history shows it was made in advance.
Once EIA publishes the actual demand, about a day after the day ends, the forecast is scored in
[track_record/](track_record/README.md).

## Backtest results

Every hour from January 1 to November 28, 2026, forecast as if at 10:00 Central the day before.
Each month's model was trained only on data from before that month.

| Forecast | Average miss | Average miss (%) |
|---|---|---|
| Same hour last week | 4.43 GW | 7.7% |
| Loadline (weather + history) | 1.48 GW | 2.5% |
| Loadline + ERCOT's forecast | 1.10 GW | 1.9% |
| ERCOT's own forecast | 1.01 GW | 1.7% |

Full numbers, model history and month-by-month results: [results/scorecard.md](results/scorecard.md).

![Texas power demand on two real 2026 days](results/two_real_days.png)

## The rules

A forecast for day D is made the day before, by 10:00 Central, when ERCOT's day-ahead market
closes. The model may only use what existed then:

- weather forecasts made about 48 hours ahead (ECMWF, via Open-Meteo)
- actual demand from days that had fully finished (D-2 and earlier)
- the calendar

[tests/test_no_peeking.py](tests/test_no_peeking.py) replaces every actual value after that deadline
with random numbers and checks that the model's inputs for day D don't change. The nightly job runs it
before every forecast.

## Run it

```sh
uv venv .venv && uv pip install -e ".[dev]"
python -m loadline.fetch            # download ERCOT demand/forecast (EIA-930) and archived weather forecasts
python -m loadline.backtest         # train month by month and score 2026
python -m loadline.report           # write results/scorecard.md and results/two_real_days.png
python -m loadline.live --dry-run   # show tomorrow's forecast without saving it
pytest                              # the no-peeking tests
```

## Data

- ERCOT hourly demand and day-ahead demand forecast: U.S. Energy Information Administration,
  [EIA-930](https://www.eia.gov/electricity/930-content/about.html) (public domain).
- Archived weather forecasts: [Open-Meteo](https://open-meteo.com/) Previous Runs API, ECMWF IFS
  model. Weather data by Open-Meteo.com, licensed CC BY 4.0.
