# How well does the AI analyst do?

29 briefs replayed for past days of 2026, each written with only the data that existed at that day's
deadline (10:00 Central the day before). Written by `python -m loadline.evaluate` from `briefs/replays/`.

## The number check

- Passed on the first draft: **29 of 29**
- Passed after the checker sent the draft back: 0
- Never passed (only the forecast table would be published): 0
- Numbers checked against the data: **900**; unsupported numbers published: **0**

## What it cost

Median 3 tool calls and $0.07 per brief at Claude Opus 5.5
list prices; $2.02 for all 29.

## Were the forecasts and the trust calls right?

On these 29 days, Loadline's peak forecast missed the actual peak by 2.37 GW on average (ERCOT's: 1.83 GW).

22 briefs said which way the actual peak would likely land versus the forecast. Overall, **11 of 22** were right, no better than a coin flip. But when the forecast was off by 3 GW or more, the brief's warning pointed the right way **6 of 8** times. Those are the misses that matter to a plant operator. The calls are read from each brief's wording (`trust_call` in `loadline/evaluate.py`), so treat this as a rough check on a small sample.

The worst wrong call was July 22, 2026: the brief said the peak would more likely come in lower, and it came in 4.1 GW higher, at the year's record peak. No similar past day had been that hot, so comparing with similar days couldn't warn about it.

| Day | Type | Forecast peak | Actual peak | ERCOT peak | Risk leaned | Right? | Numbers checked | Revisions |
|---|---|---|---|---|---|---|---|---|
| 2026-01-07 | weekday | 54.4 | 54.5 | 55.5 | lower | no | 24 | 0 |
| 2026-01-21 | weekday | 53.7 | 52.5 | 54.8 | higher | no | 25 | 0 |
| 2026-01-26 | weekday | 77.0 | 75.6 | 85.2 | nan |  | 33 | 0 |
| 2026-02-04 | weekday | 59.0 | 55.8 | 56.5 | higher | no | 30 | 0 |
| 2026-02-18 | weekday | 53.6 | 54.6 | 54.8 | lower | no | 34 | 0 |
| 2026-03-04 | weekday | 58.0 | 60.2 | 59.8 | higher | yes | 32 | 0 |
| 2026-03-18 | weekday | 52.6 | 52.0 | 52.8 | nan |  | 36 | 0 |
| 2026-04-08 | weekday | 55.8 | 56.9 | 55.1 | higher | yes | 27 | 0 |
| 2026-04-22 | weekday | 57.2 | 58.2 | 56.8 | higher | yes | 29 | 0 |
| 2026-05-06 | weekday | 65.7 | 60.7 | 65.5 | lower | yes | 37 | 0 |
| 2026-05-20 | weekday | 67.1 | 64.0 | 68.0 | lower | yes | 25 | 0 |
| 2026-05-25 | holiday | 74.2 | 69.7 | 71.1 | lower | yes | 28 | 0 |
| 2026-06-03 | weekday | 76.3 | 71.0 | 74.8 | nan |  | 29 | 0 |
| 2026-06-17 | weekday | 83.5 | 78.3 | 78.3 | lower | yes | 32 | 0 |
| 2026-06-24 | weekday | 82.7 | 82.1 | 82.1 | higher | no | 26 | 0 |
| 2026-07-01 | weekday | 83.8 | 81.4 | 83.2 | higher | no | 34 | 0 |
| 2026-07-04 | holiday | 79.4 | 82.2 | 79.6 | nan |  | 39 | 0 |
| 2026-07-15 | weekday | 74.4 | 66.1 | 71.7 | nan |  | 26 | 0 |
| 2026-07-22 | weekday | 87.0 | 91.1 | 89.9 | lower | no | 34 | 0 |
| 2026-08-05 | weekday | 87.7 | 86.8 | 89.2 | higher | no | 32 | 0 |
| 2026-08-12 | weekday | 87.1 | 88.1 | 87.7 | lower | no | 34 | 0 |
| 2026-08-19 | weekday | 89.5 | 89.7 | 90.4 | higher | yes | 33 | 0 |
| 2026-09-07 | holiday | 83.7 | 86.4 | 86.6 | higher | yes | 29 | 0 |
| 2026-09-16 | weekday | 87.9 | 86.2 | 88.2 | higher | no | 25 | 0 |
| 2026-10-07 | weekday | 68.7 | 73.2 | 72.5 | higher | yes | 31 | 0 |
| 2026-10-21 | weekday | 62.6 | 63.0 | 62.1 | nan |  | 29 | 0 |
| 2026-11-04 | weekday | 55.4 | 58.5 | 56.4 | higher | yes | 32 | 0 |
| 2026-11-18 | weekday | 52.4 | 53.4 | 53.3 | lower | no | 38 | 0 |
| 2026-11-26 | holiday | 58.5 | 58.7 | 58.4 | nan |  | 37 | 0 |
