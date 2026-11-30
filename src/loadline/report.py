"""Turn backtest results into a scorecard and a two-day chart: python -m loadline.report"""
import json

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .config import RESULTS

INK, INK_2, MUTED = "#0b0b0b", "#52514e", "#898781"
GRID, AXIS, SURFACE = "#e1e0d9", "#c3c2b7", "#fcfcfb"
SERIES = {  # column: (legend label, color)
    "demand_mw": ("What actually happened", INK),
    "loadline": ("Loadline forecast", "#2a78d6"),
    "ercot_forecast_mw": ("ERCOT's own forecast", "#eb6834"),
    "demand_1_week_ago": ("Same hour last week", "#b4b2a9"),
}
NAMES = {"same_hour_last_week": "Same hour last week", "loadline": "Loadline (weather + history)",
         "loadline_plus_ercot": "Loadline + ERCOT's forecast", "ercot": "ERCOT's own forecast"}


def _hour_label(hour):
    return {0: "12 a.m.", 6: "6 a.m.", 12: "noon", 18: "6 p.m."}.get(hour, "")


def _peak_miss(frame, column):
    miss = (frame[column].max() - frame["demand_mw"].max()) / 1000
    return f"{abs(miss):.1f} GW {'over' if miss > 0 else 'under'}"


def chart(predictions, days):
    plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10})
    fig, axes = plt.subplots(1, len(days), figsize=(12, 5.2), dpi=200, facecolor=SURFACE)
    for ax, (day, title) in zip(axes, days.items()):
        d = predictions[predictions.operating_day == day].sort_values("hour")
        ax.set_facecolor(SURFACE)
        for column, (label, color) in reversed(list(SERIES.items())):
            ax.plot(d["hour"], d[column] / 1000, color=color, linewidth=1.6 if column != "demand_mw" else 2.2,
                    solid_capstyle="round", solid_joinstyle="round", label=label, zorder=3)
        peak = d.loc[d["demand_mw"].idxmax()]
        ax.scatter([peak["hour"]], [peak["demand_mw"] / 1000], s=46, color=INK,
                   edgecolors=SURFACE, linewidths=1.6, zorder=4)
        ax.annotate(f"Actual peak {peak['demand_mw'] / 1000:.1f} GW", (peak["hour"], peak["demand_mw"] / 1000),
                    xytext=(0, 9), textcoords="offset points", ha="center", color=INK, fontsize=9)
        misses = (f"Daily peak: Loadline {_peak_miss(d, 'loadline')},  "
                  f"ERCOT {_peak_miss(d, 'ercot_forecast_mw')}")
        ax.set_title(f"{title}\n", loc="left", fontsize=12, color=INK, fontweight="bold")
        ax.text(0, 1.02, misses, transform=ax.transAxes, color=INK_2, fontsize=9.5)
        ax.set_xticks(range(0, 24, 6), [_hour_label(h) for h in range(0, 24, 6)])
        ax.set_xlim(-0.5, 23.5)
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f} GW")
        ax.grid(axis="y", color=GRID, linewidth=0.6)
        ax.tick_params(colors=MUTED, length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(AXIS)
        lows = d[list(SERIES)].min().min() / 1000
        highs = d[list(SERIES)].max().max() / 1000
        ax.set_ylim(lows - 2, highs + 3)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles[::-1], labels[::-1], loc="lower center", ncol=4, frameon=False,
               fontsize=9.5, labelcolor=INK_2, bbox_to_anchor=(0.5, 0.0))
    fig.text(0.01, 0.985, "Texas power demand, hour by hour, on two real 2026 days", fontsize=13.5,
             color=INK, fontweight="bold", va="top")
    fig.text(0.01, 0.935, "Every forecast was made at 10 a.m. the day before, using only data that "
             "existed then. Sources: EIA-930 (ERCOT demand and forecast), Open-Meteo (ECMWF weather).",
             fontsize=9, color=INK_2, va="top")
    fig.tight_layout(rect=(0, 0.07, 1, 0.9))
    out = RESULTS / "two_real_days.png"
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    return out


def scorecard_markdown(card):
    rows = ["| Forecast | Average miss | Average miss (%) | Daily peak miss | Days closer than ERCOT |",
            "|---|---|---|---|---|"]
    for key in ("same_hour_last_week", "loadline", "loadline_plus_ercot", "ercot"):
        o = card["overall"][key]
        beat = f"{card['days_beating_ercot_pct'][key]:.0f}%" if key != "ercot" else "n/a"
        rows.append(f"| {NAMES[key]} | {o['mae_gw']:.2f} GW | {o['mape_pct']:.1f}% | "
                    f"{card['daily_peak_error_gw'][key]:.2f} GW | {beat} |")
    months = card["by_month_mae_gw"]
    month_rows = ["| Month | " + " | ".join(NAMES[k] for k in months) + " |",
                  "|---|" + "---|" * len(months)]
    for month in months["ercot"]:
        month_rows.append(f"| {month} | " + " | ".join(f"{months[k][month]:.2f}" for k in months) + " |")
    return "\n".join([
        "# Loadline backtest scorecard",
        "",
        f"Every hour from {card['first_day']} to {card['last_day']} ({card['test_hours']:,} hours, "
        f"{card['test_days']} days), forecast as if at 10:00 Central the day before. Each month's "
        "model was trained only on data from before that month. Settings were chosen on 2025 data "
        "and never tuned on 2026.",
        "",
        *rows,
        "",
        "Average miss is the mean absolute error across all hours. Daily peak miss compares each "
        "forecast's highest hour of the day with the actual highest hour.",
        "",
        "## Rules the model follows",
        "",
        "- Weather: ECMWF forecasts made about 48 hours ahead, for Dallas, Houston, San Antonio and Austin.",
        "- Demand: only days that had fully finished by issue time (two days earlier and before).",
        "- Growth: demand inputs and outputs are relative to the average of the 7 days ending two days "
        "earlier, so the model keeps up as Texas uses more power each year.",
        "",
        "## Model history",
        "",
        "- v1 predicted raw megawatts. It ran 1.68 GW low on the July to December 2025 check period, "
        "before it ever saw 2026, and 1.78 GW low on 2026 (average miss 2.16 GW). Texas demand grew "
        "faster than a tree model can extrapolate: the second half of 2026 averaged 64.0 GW, up from "
        "57.9 GW a year earlier.",
        "- v2 (current) predicts each hour relative to the baseline week. Bias on 2026: "
        f"{card['overall']['loadline']['bias_gw']:+.2f} GW.",
        "",
        "## Average miss by month (GW)",
        "",
        *month_rows,
        "",
    ])


def main():
    card = json.loads((RESULTS / "scorecard.json").read_text())
    (RESULTS / "scorecard.md").write_text(scorecard_markdown(card), encoding="utf-8")
    predictions = pd.read_csv(RESULTS / "backtest_predictions.csv", parse_dates=["operating_day"])
    path = chart(predictions, {"2026-07-22": "Record demand day: Wed, Jul 22",
                               "2026-01-26": "Cold snap: Mon, Jan 26"})
    print("wrote", RESULTS / "scorecard.md", "and", path)


if __name__ == "__main__":
    main()
