# How much does each +1°F raise Texas power demand?

Summer weekdays (June to September, no holidays), 2024 to 2026: 252 days. Daily peak ERCOT demand (EIA-930) against the day's observed high temperature (population-weighted average of Dallas, Houston, San Antonio and Austin), with a separate baseline for each year because demand grows.

**Each +1°F adds 1.07 GW to the daily peak** (95% CI 0.97 to 1.15 GW, block bootstrap over weeks). Using Houston's high alone: 0.88 GW per °F (95% CI 0.70 to 1.01). The model explains 86% of the day-to-day variation in summer peaks.

## Assumption checks

- **Is it linear?** Adding a squared term gives -0.016 GW per °F² (95% CI -0.030 to -0.006). The interval excludes zero: each extra degree matters less on hotter days.
- **Are the errors independent?** Lag-1 correlation of the residuals is 0.60. Errors on neighboring days are related, which is why the interval comes from resampling whole weeks instead of the textbook formula.
- **Is it stable?** Slope fitted separately for each year: 2024: 1.17 GW/°F, 2025: 0.87 GW/°F, 2026: 1.11 GW/°F.

Reproduce: `python -m loadline.sensitivity`.
