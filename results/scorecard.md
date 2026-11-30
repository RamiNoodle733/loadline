# Loadline backtest scorecard

Every hour from 2026-01-01 to 2026-11-28 (7,968 hours, 332 days), forecast as if at 10:00 Central the day before. Each month's model was trained only on data from before that month. Settings were chosen on 2025 data and never tuned on 2026.

| Forecast | Average miss | Average miss (%) | Daily peak miss | Days closer than ERCOT |
|---|---|---|---|---|
| Same hour last week | 4.43 GW | 7.7% | 5.83 GW | 6% |
| Loadline (weather + history) | 1.48 GW | 2.5% | 1.85 GW | 24% |
| Loadline + ERCOT's forecast | 1.10 GW | 1.9% | 1.40 GW | 43% |
| ERCOT's own forecast | 1.01 GW | 1.7% | 1.27 GW | n/a |

Average miss is the mean absolute error across all hours. Daily peak miss compares each forecast's highest hour of the day with the actual highest hour.

## Rules the model follows

- Weather: ECMWF forecasts made about 48 hours ahead, for Dallas, Houston, San Antonio and Austin.
- Demand: only days that had fully finished by issue time (two days earlier and before).
- Growth: demand inputs and outputs are relative to the average of the 7 days ending two days earlier, so the model keeps up as Texas uses more power each year.

## Model history

- v1 predicted raw megawatts. It ran 1.68 GW low on the July to December 2025 check period, before it ever saw 2026, and 1.78 GW low on 2026 (average miss 2.16 GW). Texas demand grew faster than a tree model can extrapolate: the second half of 2026 averaged 64.0 GW, up from 57.9 GW a year earlier.
- v2 (current) predicts each hour relative to the baseline week. Bias on 2026: +0.02 GW.

## Average miss by month (GW)

| Month | Same hour last week | ERCOT's own forecast | Loadline (weather + history) | Loadline + ERCOT's forecast |
|---|---|---|---|---|
| 2026-01 | 5.12 | 1.51 | 2.25 | 1.35 |
| 2026-02 | 4.90 | 0.73 | 1.20 | 0.84 |
| 2026-03 | 4.05 | 0.90 | 1.32 | 0.84 |
| 2026-04 | 5.78 | 0.85 | 1.16 | 0.94 |
| 2026-05 | 5.91 | 1.41 | 2.03 | 1.35 |
| 2026-06 | 4.77 | 1.20 | 1.40 | 1.21 |
| 2026-07 | 3.94 | 1.04 | 1.50 | 1.27 |
| 2026-08 | 1.85 | 1.05 | 1.21 | 1.10 |
| 2026-09 | 2.34 | 0.94 | 1.83 | 1.11 |
| 2026-10 | 7.08 | 0.86 | 1.37 | 1.01 |
| 2026-11 | 2.86 | 0.55 | 0.96 | 1.11 |
