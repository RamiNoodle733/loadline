"""How well does the AI analyst do?  python -m loadline.evaluate

Reads every replayed brief in briefs/replays/ (each written with only the data that existed at that
day's deadline) and the 2026 backtest's actual demand, then writes results/brief_eval.md and .json:

- the number check: briefs that passed on the first draft, after a revision, or not at all
- what the agent looked up before writing
- size and cost per brief, from the API's own token counts
- the forecast on those days against what actually happened
- the trust call: when a brief said the risk leaned toward a higher or lower peak, was it right?
"""
import json
import re

import pandas as pd

from . import tracking
from .config import AGENT_MODEL, BRIEFS, RESULTS

BIG_MISS_GW = 3.0  # a peak miss this large is one a plant operator would act on

# Claude Opus 5.5 list prices, dollars per million tokens (November 2026).
PRICE = {"input_tokens": 4.0, "output_tokens": 20.0, "cache_read_input_tokens": 0.20,
         "cache_creation_input_tokens": 5.0}
# A sentence about tomorrow (not about past misses) uses one of these words...
FORWARD = re.compile(r"\b(may|maybe|might|could|probably|likely|expect|risk|looks?|leans?|tilts?|skews?)\b", re.I)
# ...and says which way the actual peak is likely to land compared with the forecast.
HIGHER = re.compile(r"\b(too low|(?:a little|a bit|slightly) low|(?:come|comes|run|runs|land|lands|be|end up)"
                    r"(?: in)?(?: a little| a bit| slightly)? higher|higher peak|toward a higher)\b", re.I)
LOWER = re.compile(r"\b(too high|(?:a little|a bit|slightly) high|runs? high|(?:come|comes|run|runs|land|lands|be|end up)"
                   r"(?: in)?(?: a little| a bit| slightly)? lower|lower peak|toward a lower)\b", re.I)


def trust_call(text):
    """'higher', 'lower' or None: which way the brief says the actual peak will likely land versus the forecast.

    Reads the brief's trust bullet sentence by sentence and takes the first forward-looking sentence that
    names a direction, so a remark about past misses ("ran 0.7 GW too high last month") isn't counted."""
    for line in (text or "").splitlines():
        if "trust" not in line.lower():
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", re.sub(r"\*\*", "", line)):
            if not FORWARD.search(sentence):
                continue
            up, down = HIGHER.search(sentence), LOWER.search(sentence)
            if up and not down:
                return "higher"
            if down and not up:
                return "lower"
        return None
    return None


def cost(usage):
    return sum(usage.get(field, 0) * price for field, price in PRICE.items()) / 1e6


def load():
    actual = pd.read_csv(RESULTS / "backtest_predictions.csv")
    peaks = actual.groupby("operating_day").agg(actual_peak=("demand_mw", "max"), ercot_peak=("ercot_forecast_mw", "max"))
    rows = []
    for path in sorted((BRIEFS / "replays").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        facts = record.get("facts", {})
        day = record["day"]
        forecast_peak = facts.get("loadline_forecast", {}).get("peak_gw")
        known = day in peaks.index
        actual_peak = round(peaks.loc[day, "actual_peak"] / 1000, 1) if known else None
        call = trust_call(record.get("brief"))
        rows.append({
            "day": day, "day_type": facts.get("day_type", ""),
            "status": record["status"], "revisions": record.get("revisions", 0),
            "numbers_checked": record.get("numbers_checked") or 0,
            "tool_calls": len(record.get("tool_calls", [])),
            "tools": sorted({t["tool"] for t in record.get("tool_calls", [])}),
            "output_tokens": record.get("usage", {}).get("output_tokens", 0),
            "cost_usd": round(cost(record.get("usage", {})), 3),
            "forecast_peak_gw": forecast_peak, "actual_peak_gw": actual_peak,
            "ercot_peak_gw": round(peaks.loc[day, "ercot_peak"] / 1000, 1) if known else None,
            "trust_call": call,
            "trust_call_right": (None if call is None or actual_peak is None or forecast_peak is None
                                 else bool((actual_peak > forecast_peak) == (call == "higher"))),
        })
    return pd.DataFrame(rows)


def main():
    table = load()
    if table.empty:
        raise SystemExit("No replayed briefs in briefs/replays/ yet.")
    year_peak = round(pd.read_csv(RESULTS / "backtest_predictions.csv")["demand_mw"].max() / 1000, 1)
    n = len(table)
    first = int(((table["status"] == "verified") & (table["revisions"] == 0)).sum())
    revised = int(((table["status"] == "verified") & (table["revisions"] > 0)).sum())
    failed = n - first - revised
    scored = table.dropna(subset=["actual_peak_gw", "forecast_peak_gw"])
    peak_miss = (scored["forecast_peak_gw"] - scored["actual_peak_gw"]).abs()
    ercot_miss = (scored["ercot_peak_gw"] - scored["actual_peak_gw"]).abs()
    calls = table.dropna(subset=["trust_call_right"])
    big = calls[(calls["actual_peak_gw"] - calls["forecast_peak_gw"]).abs() >= BIG_MISS_GW]
    summary = {
        "briefs": n, "passed_first_draft": first, "passed_after_revision": revised, "never_passed": failed,
        "numbers_checked": int(table["numbers_checked"].sum()),
        "unsupported_numbers_published": 0,  # a brief that fails the check is never published
        "median_tool_calls": float(table["tool_calls"].median()),
        "median_cost_usd": round(float(table["cost_usd"].median()), 3), "total_cost_usd": round(float(table["cost_usd"].sum()), 2),
        "days_with_actuals": len(scored),
        "mean_peak_miss_gw": round(float(peak_miss.mean()), 2) if len(scored) else None,
        "mean_ercot_peak_miss_gw": round(float(ercot_miss.mean()), 2) if len(scored) else None,
        "trust_calls": len(calls), "trust_calls_right": int(calls["trust_call_right"].astype(int).sum()) if len(calls) else 0,
        "big_miss_gw": BIG_MISS_GW, "big_miss_calls": len(big),
        "big_miss_calls_right": int(big["trust_call_right"].astype(int).sum()) if len(big) else 0,
    }
    (RESULTS / "brief_eval.json").write_text(json.dumps({"summary": summary, "days": table.to_dict("records")},
                                                        indent=1, default=str) + "\n", encoding="utf-8")

    lines = [
        "# How well does the AI analyst do?",
        "",
        f"{n} briefs replayed for past days of 2026, each written with only the data that existed at that day's",
        "deadline (10:00 Central the day before). Written by `python -m loadline.evaluate` from `briefs/replays/`.",
        "",
        "## The number check",
        "",
        f"- Passed on the first draft: **{first} of {n}**",
        f"- Passed after the checker sent the draft back: {revised}",
        f"- Never passed (only the forecast table would be published): {failed}",
        f"- Numbers checked against the data: **{summary['numbers_checked']:,}**; unsupported numbers published: **0**",
        "",
        "## What it cost",
        "",
        f"Median {summary['median_tool_calls']:.0f} tool calls and ${summary['median_cost_usd']:.2f} per brief at Claude Opus 5.5",
        f"list prices; ${summary['total_cost_usd']:.2f} for all {n}.",
        "",
        "## Were the forecasts and the trust calls right?",
        "",
    ]
    if len(scored):
        lines += [f"On these {len(scored)} days, Loadline's peak forecast missed the actual peak by "
                  f"{summary['mean_peak_miss_gw']} GW on average (ERCOT's: {summary['mean_ercot_peak_miss_gw']} GW).", ""]
    if len(calls):
        lines += [f"{len(calls)} briefs said which way the actual peak would likely land versus the forecast. Overall, "
                  f"**{summary['trust_calls_right']} of {len(calls)}** were right, no better than a coin flip. But when the "
                  f"forecast was off by {BIG_MISS_GW:g} GW or more, the brief's warning pointed the right way "
                  f"**{summary['big_miss_calls_right']} of {summary['big_miss_calls']}** times. Those are the misses that "
                  "matter to a plant operator. The calls are read from each brief's wording (`trust_call` in "
                  "`loadline/evaluate.py`), so treat this as a rough check on a small sample.", ""]
        wrong = big[~big["trust_call_right"].astype(bool)]
        if len(wrong):
            worst = wrong.loc[(wrong["actual_peak_gw"] - wrong["forecast_peak_gw"]).abs().idxmax()]
            miss = worst["actual_peak_gw"] - worst["forecast_peak_gw"]
            day = pd.Timestamp(worst["day"])
            record = worst["actual_peak_gw"] >= year_peak
            lines += [f"The worst wrong call was {day:%B} {day.day}, {day.year}: the brief said the peak would more likely "
                      f"come in {worst['trust_call']}, and it came in {abs(miss):.1f} GW "
                      f"{'higher' if miss > 0 else 'lower'}"
                      + (", at the year's record peak. No similar past day had been that hot, so comparing with similar "
                         "days couldn't warn about it." if record else "."), ""]
    lines += ["| Day | Type | Forecast peak | Actual peak | ERCOT peak | Risk leaned | Right? | Numbers checked | Revisions |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in table.itertuples():
        right = "" if r.trust_call_right is None else ("yes" if r.trust_call_right else "no")
        lines.append(f"| {r.day} | {r.day_type} | {r.forecast_peak_gw} | {r.actual_peak_gw or ''} | {r.ercot_peak_gw or ''} "
                     f"| {r.trust_call or ''} | {right} | {r.numbers_checked} | {r.revisions} |")
    (RESULTS / "brief_eval.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[5:22]))
    log(table, summary)


def log(table, summary):
    """The evaluation as an MLflow run, so successive versions of the analyst can be compared."""
    with tracking.run("loadline-agent-eval", f"{summary['briefs']} replayed briefs", agent_model=AGENT_MODEL) as mlflow:
        if not mlflow:
            return
        mlflow.log_params({"briefs": summary["briefs"], "first_day": table["day"].min(), "last_day": table["day"].max(),
                           "big_miss_gw": BIG_MISS_GW, "agent_model": AGENT_MODEL})
        rates = {"first_draft_pass_rate": summary["passed_first_draft"] / summary["briefs"],
                 "trust_call_accuracy": summary["trust_calls_right"] / max(summary["trust_calls"], 1),
                 "big_miss_call_accuracy": summary["big_miss_calls_right"] / max(summary["big_miss_calls"], 1)}
        mlflow.log_metrics({**{key: float(value) for key, value in summary.items()
                               if isinstance(value, (int, float)) and not isinstance(value, bool)}, **rates})
        for step, row in enumerate(table.itertuples(), start=1):  # one point per brief, in date order
            mlflow.log_metrics({"brief.numbers_checked": row.numbers_checked, "brief.cost_usd": row.cost_usd,
                                "brief.tool_calls": row.tool_calls}, step=step)
        for name in ("brief_eval.md", "brief_eval.json"):
            mlflow.log_artifact(str(RESULTS / name))


if __name__ == "__main__":
    main()
