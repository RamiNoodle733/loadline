# Loadline

**Live site: [raminoodle733.github.io/loadline](https://raminoodle733.github.io/loadline/)**, with tomorrow's forecast, the AI analyst's brief and the track record.

![A year of Texas power demand, one line per day, rendered in Blender](site/img/og.jpg)

Every day, Loadline forecasts tomorrow's hourly electricity demand on the Texas grid (ERCOT),
publishes the forecast before that day begins, and later scores it against what actually happened
and against ERCOT's own day-ahead forecast.

Independent project built on public data. Not affiliated with ERCOT.

## Live track record

A GitHub Actions job runs every day, the day before the forecast day. It commits the forecast to
[forecasts/](forecasts) before that day begins, so the commit history shows it was made in advance.
Once EIA publishes the actual demand, about a day after the day ends, the forecast is scored in
[track_record/](track_record/README.md).

## The daily brief

After each forecast is published, an AI agent (Claude, run as a LangGraph workflow) writes a short,
plain-English brief for the people who run power plants: tomorrow's peak and when it hits, what's
driving it, how much to trust it, and which hours to watch. Briefs are saved in [briefs/](briefs).

The agent works under the forecast's deadline (10:00 Central the day before) and can use:

- a fact sheet computed by code: the forecast, recent actual demand, the weather forecast, the track record
- **similar past days**: the days most like tomorrow, how high they peaked, and how far off the forecast was
- **National Weather Service forecast discussions**: the latest from the Dallas/Fort Worth, Houston and
  Austin/San Antonio offices issued before the deadline, split into passages and searched with a local
  embedding model (retrieval-augmented generation)
- the hourly forecast and each city's weather

**The number rule.** The model writes the words; code supplies the numbers. Every number in a draft has
to appear in the fact sheet or a tool result. A checker verifies that before anything is published,
sends a failing draft back with the reason (up to twice), and if it still fails, publishes only the
forecast table.

Each brief's file keeps every tool call with what the tool returned, so the website can show the
analyst's work step by step and point each number in the brief at where it came from. Briefs written
before results were saved got them back with `python -m loadline.brief --fill-tool-results`, which runs
each logged call again with the same input and deadline and keeps the results only if every number in the
brief still checks out against them (all 30 did).

```mermaid
graph TD;
  start([forecast published]) --> write
  write -- tool calls --> tools --> write
  write -- draft --> check
  check -- a number isn't backed by the data --> write
  check -- every number checks out --> publish([brief published])
```

Replay any past day with only what existed at its deadline:

```sh
python -m loadline.brief --day 2026-07-22 --show-context   # what the agent would read; no API key needed
python -m loadline.brief --day 2026-07-22                  # writes briefs/replays/2026-07-22.md
```

Writing a brief needs `ANTHROPIC_API_KEY`; the nightly job reads it from the repository's secrets and
skips the brief without it. It runs on Claude Opus 5.5, and if a safety check ever declines a request,
the API retries it on Anthropic's recommended fallback model.

## How well does the AI analyst do?

29 days of 2026 were replayed (two ordinary days a month, holidays, and the record heat), each with only
the data that existed at its deadline. Full results: [results/brief_eval.md](results/brief_eval.md).

- **The number check:** all 29 briefs passed on the first draft. 900 numbers were checked against the
  data, and none were unsupported.
- **Cost:** about $0.07 per brief at Claude Opus 5.5 list prices (median 3 tool calls); $2.02 for all 29.
- **The trust call:** when a brief said which way the peak would likely miss, it was right 11 of 22 times,
  no better than a coin flip. But on the 8 days the forecast missed by 3 GW or more, it warned the right way
  6 times. Its worst call was the record heat of July 22, 2026: no similar past day had been that hot.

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

**What drives each forecast.** XGBoost can split any prediction exactly into one contribution per input
(TreeSHAP). Loadline predicts each hour relative to its baseline week, so each contribution times the
baseline is that input's share of the forecast in MW, grouped as time of day, weather, recent demand, day of
the week and holidays, and time of year ([src/loadline/drivers.py](src/loadline/drivers.py)). Every live
forecast saves its breakdown when it's made, and `python -m loadline.drivers` recomputes the backtest's
(results/backtest_drivers.csv), keeping it only if the recomputed forecasts match the published backtest
(they match to within 0.05 MW). The website shows the breakdown for any hour you point at.

![Texas power demand on two real 2026 days](results/two_real_days.png)

## Experiment tracking (MLflow)

With MLflow installed (`uv pip install -e ".[track]"`), the backtest and the AI analyst's evaluation are
logged as experiments ([src/loadline/tracking.py](src/loadline/tracking.py)):

- **loadline-backtest:** each of the 36 tuning settings (18 per model, scored on July to December 2025)
  as its own run, so the search can be compared side by side; then the walk-forward result, with the
  chosen settings as parameters, the scorecard as metrics, each month's average miss as a curve, and the
  predictions as an artifact.
- **loadline-agent-eval:** the analyst's number-check pass rate, risk-call accuracy and cost, with one point
  per replayed brief, so a new prompt or model can be compared with this one.

`python -m loadline.backtest --through 2026-11-28 --results <folder>` logs a run that reproduces
[results/scorecard.json](results/scorecard.json) exactly.

![MLflow comparing the tuning runs' error and bias](results/mlflow_runs.png)

## How much does each +1°F raise demand?

**Each +1°F adds 1.07 GW to a summer weekday's peak** (95% CI 0.97 to 1.15 GW). That's from 252 summer
weekdays in 2024 to 2026, regressing the daily ERCOT peak on the day's high temperature with a separate
baseline for each year. Hot days come in streaks, so the interval comes from resampling whole weeks.
Assumption checks and the Houston-only number: [results/temperature_sensitivity.md](results/temperature_sensitivity.md).

![Summer peak demand against the day's high temperature](results/temperature_sensitivity.png)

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
python -m loadline.drivers          # what drove each backtest forecast (results/backtest_drivers.csv)
python -m loadline.report           # write results/scorecard.md and results/two_real_days.png
python -m loadline.sensitivity      # how much each +1°F raises summer peak demand
python -m loadline.live --dry-run   # show tomorrow's forecast without saving it
python -m loadline.evaluate         # score the replayed AI briefs (results/brief_eval.md)
python -m loadline.site             # build the website into _site/
pytest                              # the no-peeking tests

uv pip install -e ".[track]"        # optional: log the backtest and the evaluation to MLflow
mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## Data

- ERCOT hourly demand and day-ahead demand forecast: U.S. Energy Information Administration,
  [EIA-930](https://www.eia.gov/electricity/930-content/about.html) (public domain).
- Archived weather forecasts: [Open-Meteo](https://open-meteo.com/) Previous Runs API, ECMWF IFS
  model. Weather data by Open-Meteo.com, licensed CC BY 4.0.
- Forecast discussions: National Weather Service offices FWD, HGX and EWX, retrieved from the
  [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/) archive of NWS text products.
