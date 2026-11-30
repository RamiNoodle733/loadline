"""How much does each +1°F raise Texas power demand?  python -m loadline.sensitivity

Daily peak ERCOT demand against the day's observed high temperature, on summer weekdays
(June to September, no holidays), 2024 to 2026. Demand grows every year, so each year gets its own
intercept; the shared slope is the extra GW of peak demand per °F.

Hot days come in streaks, so ordinary confidence intervals would be too narrow. The 95% interval
comes from a block bootstrap that resamples whole weeks. Assumption checks: a quadratic term
(is the effect linear?), residual autocorrelation (are errors independent?), and the slope fitted
separately for each year (is it stable?).

Writes results/temperature_sensitivity.md, .png, and .json (every day used and the fitted lines,
for the website's 3D view).
"""
import json

import numpy as np
import pandas as pd

from . import eia, features, weather
from .config import CITIES, RESULTS

RNG = np.random.default_rng(7)
BOOTSTRAP = 4000


def summer_days(demand, weather_frame):
    rows = features.build(demand, weather_frame)
    rows["houston_temp_observed"] = weather_frame["houston_temp_latest"].reindex(rows.index)
    by_day = rows.groupby("operating_day")
    daily = pd.DataFrame({
        "peak_gw": by_day["demand_mw"].max() / 1000,
        "texas_high_f": by_day["texas_temp_observed"].max(),
        "houston_high_f": by_day["houston_temp_observed"].max(),
        "weekend": by_day["is_weekend"].first(), "holiday": by_day["is_holiday"].first(),
        "hours": by_day["demand_mw"].count(),
    }).dropna()
    keep = (daily.index.month.isin([6, 7, 8, 9]) & (daily["weekend"] == 0) & (daily["holiday"] == 0)
            & (daily["hours"] >= 23))
    days = daily[keep].copy()
    days["year"] = days.index.year
    return days


def fit(days, temp="texas_high_f", quadratic=False):
    """OLS with one intercept per year. Returns (coefficients, residuals); coefficient 0 is the slope."""
    years = sorted(days["year"].unique())
    x = days[temp].to_numpy() - days[temp].mean()
    columns = [x] + ([x ** 2] if quadratic else []) + [(days["year"] == y).to_numpy(float) for y in years]
    design = np.column_stack(columns)
    coef, *_ = np.linalg.lstsq(design, days["peak_gw"].to_numpy(), rcond=None)
    return coef, days["peak_gw"].to_numpy() - design @ coef


def block_bootstrap(days, statistic):
    weeks = days.index.to_period("W")
    groups = [np.flatnonzero(weeks == w) for w in weeks.unique()]
    draws = []
    for _ in range(BOOTSTRAP):
        pick = np.concatenate([groups[i] for i in RNG.integers(0, len(groups), len(groups))])
        draws.append(statistic(days.iloc[pick]))
    return np.percentile(draws, [2.5, 97.5])


def main():
    days = summer_days(eia.load(), weather.load())
    slope = fit(days)[0][0]
    low, high = block_bootstrap(days, lambda d: fit(d)[0][0])
    houston = fit(days, "houston_high_f")[0][0]
    h_low, h_high = block_bootstrap(days, lambda d: fit(d, "houston_high_f")[0][0])
    quad = fit(days, quadratic=True)[0][1]
    q_low, q_high = block_bootstrap(days, lambda d: fit(d, quadratic=True)[0][1])
    residuals = fit(days)[1]
    lag1 = float(np.corrcoef(residuals[:-1], residuals[1:])[0, 1])
    per_year = {int(y): round(float(fit(d)[0][0]), 2) for y, d in days.groupby("year") if len(d) > 30}
    r2 = 1 - residuals.var() / days["peak_gw"].var()

    lines = [
        "# How much does each +1°F raise Texas power demand?", "",
        f"Summer weekdays (June to September, no holidays), {days.index.min().year} to {days.index.max().year}: "
        f"{len(days)} days. Daily peak ERCOT demand (EIA-930) against the day's observed high temperature "
        "(population-weighted average of Dallas, Houston, San Antonio and Austin), with a separate baseline "
        "for each year because demand grows.", "",
        f"**Each +1°F adds {slope:.2f} GW to the daily peak** (95% CI {low:.2f} to {high:.2f} GW, block "
        f"bootstrap over weeks). Using Houston's high alone: {houston:.2f} GW per °F (95% CI {h_low:.2f} to "
        f"{h_high:.2f}). The model explains {r2:.0%} of the day-to-day variation in summer peaks.", "",
        "## Assumption checks", "",
        f"- **Is it linear?** Adding a squared term gives {quad:+.3f} GW per °F² (95% CI {q_low:+.3f} to "
        f"{q_high:+.3f}). " + ("The interval includes zero, so a straight line is adequate."
                                if q_low < 0 < q_high else
                                "The interval excludes zero: each extra degree matters "
                                + ("more" if quad > 0 else "less") + " on hotter days."),
        f"- **Are the errors independent?** Lag-1 correlation of the residuals is {lag1:.2f}. Errors on "
        "neighboring days are related, which is why the interval comes from resampling whole weeks instead "
        "of the textbook formula.",
        "- **Is it stable?** Slope fitted separately for each year: "
        + ", ".join(f"{y}: {v:.2f} GW/°F" for y, v in per_year.items()) + ".", "",
        "Reproduce: `python -m loadline.sensitivity`.", "",
    ]
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "temperature_sensitivity.md").write_text("\n".join(lines), encoding="utf-8")
    _chart(days, slope)
    coef = fit(days)[0]
    years = sorted(days["year"].unique())
    data = {  # each year's fitted line: peak = peak_at_mean_high[year] + slope * (high - mean_high)
        "slope_gw_per_f": round(float(slope), 4), "ci_gw_per_f": [round(float(low), 2), round(float(high), 2)],
        "mean_high_f": round(float(days["texas_high_f"].mean()), 3),
        "peak_at_mean_high_gw": {str(y): round(float(coef[1 + k]), 3) for k, y in enumerate(years)},
        "days": [{"day": str(d.date()), "year": int(r.year), "high_f": round(float(r.texas_high_f), 1),
                  "peak_gw": round(float(r.peak_gw), 2)} for d, r in days.iterrows()],
    }
    (RESULTS / "temperature_sensitivity.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print("\n".join(lines[4:7]))


def _chart(days, slope):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colors = {2024: "#8C9792", 2025: "#9085E9", 2026: "#18A874"}
    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=150)
    fig.patch.set_facecolor("#0B0F0E")
    ax.set_facecolor("#0B0F0E")
    coef, _ = fit(days)
    years = sorted(days["year"].unique())
    center = days["texas_high_f"].mean()
    for k, year in enumerate(years):
        d = days[days["year"] == year]
        color = colors.get(year, "#E3E9E6")
        ax.scatter(d["texas_high_f"], d["peak_gw"], s=14, color=color, alpha=0.75, linewidths=0, label=str(year))
        xs = np.linspace(d["texas_high_f"].min(), d["texas_high_f"].max(), 2)
        ax.plot(xs, coef[1 + k] + coef[0] * (xs - center), color=color, linewidth=2)
    ax.set_xlabel("Day's high temperature, °F (Texas, population-weighted)", color="#8C9792")
    ax.set_ylabel("Daily peak demand, GW", color="#8C9792")
    ax.set_title(f"Each +1°F adds about {slope:.1f} GW to a summer weekday's peak", color="#E3E9E6",
                 loc="left", fontsize=12)
    ax.tick_params(colors="#8C9792")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#2A3330")
    ax.grid(color="#1B2321", linewidth=0.8)
    ax.legend(frameon=False, labelcolor="#E3E9E6", loc="upper left")
    fig.tight_layout()
    fig.savefig(RESULTS / "temperature_sensitivity.png", facecolor=fig.get_facecolor())


if __name__ == "__main__":
    main()
