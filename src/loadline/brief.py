"""Inspect forecast context or explicitly opt in to writing a new brief.

  python -m loadline.brief                     show the paused status without downloading data
  python -m loadline.brief --day 2026-07-22 --show-context   inspect a past day at its deadline
  python -m loadline.brief --show-context      print what the agent would read; no model call, no key needed
  python -m loadline.brief --fill-tool-results add tool results to briefs saved before they were recorded

The agent works under the forecast's rule: it sees only what existed at 10:00 Central on day D-1.
New briefs require --allow-paid-api and local credentials. Forecasting runs separately.
"""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from . import eia, live, weather
from .agent import checker
from .agent import facts as fact_sheet
from .agent import workflow
from .agent.discussions import Library
from .agent.tools import Toolbox
from .config import AGENT_MODEL, BRIEFS, FORECASTS, TZ


def load_dotenv(path=None):
    """Read KEY=VALUE lines from a local .env file (git ignores it), without overriding real settings."""
    from .config import ROOT
    path = path or ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def deadline(day):
    """10:00 Central on day D-1, in UTC: the forecast's deadline, and the agent's."""
    day_before = pd.Timestamp(day) - pd.Timedelta(days=1)
    return (day_before + pd.Timedelta(hours=10)).tz_localize(TZ).tz_convert("UTC")


def prepare(day, forecast, demand, weather_frame, use_embeddings=True):
    rows = fact_sheet.context_rows(day, demand, weather_frame)
    daily = fact_sheet.daily_table(rows)
    backtest = fact_sheet.backtest_daily(day)
    sheet = fact_sheet.fact_sheet(day, forecast, rows, daily, backtest, fact_sheet.live_scores(day))
    library = Library.load(min(deadline(day), pd.Timestamp.now(tz="UTC")), use_embeddings=use_embeddings)
    sheet["forecast_discussions_available"] = library.sources()
    return sheet, Toolbox(day, forecast, rows, daily, backtest, library, sheet), library


def render(sheet, state):
    forecast, weather_ = sheet["loadline_forecast"], sheet["weather_forecast"]
    verified = state["status"] == "verified"
    lines = [f"# Loadline brief: {sheet['day_label']}", ""]
    lines += [state["draft"], ""] if verified else [
        "_The written brief didn't pass the number check, so only the forecast numbers are shown._", ""]
    lines += ["| Tomorrow | |", "|---|---|",
              f"| Forecast peak | {forecast['peak_gw']} GW, {forecast['peak_hour']} Central |",
              f"| Forecast low | {forecast['low_gw']} GW, {forecast['low_hour']} Central |",
              f"| Texas high / low | {weather_['texas_high_f']}°F / {weather_['texas_low_f']}°F |", ""]
    if verified:
        lines.append(f"All {state['report']['numbers_checked']} numbers in the brief were checked against "
                     "the forecast data before publishing.")
    lines.append(f"Written by Claude ({state.get('served_by') or AGENT_MODEL}) from Loadline's forecast, "
                 "which was issued before the day began. Independent project; not affiliated with ERCOT.")
    return "\n".join(lines) + "\n"


def record(sheet, state, forecast=None):
    return {
        "day": sheet["day"],
        "written_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": state.get("served_by") or AGENT_MODEL,
        "status": state["status"],
        "numbers_checked": state["report"].get("numbers_checked"),
        "revisions": state["revisions"],
        "brief": state["draft"] if state["status"] == "verified" else None,
        "rejected_numbers": state["report"].get("unsupported", []),
        "tool_calls": [{"tool": t["tool"], "input": t["input"], "failed": t["failed"], "output": _parsed(t["output"])}
                       for t in state["tool_log"]],
        "usage": state["usage"],
        "facts": sheet,
        "forecast_hours": [{"hour_end_central": h["hour_end_central"], "loadline_mw": h["loadline_mw"]}
                           for h in (forecast or {}).get("hours", [])],
    }


def _parsed(output):
    """A tool's result as data (tools return JSON text); an error message stays text."""
    try:
        return json.loads(output)
    except (TypeError, ValueError):
        return output


def fill_tool_results(demand, weather_frame):
    """Add what each tool returned to briefs saved before tool results were recorded.

    Each logged call is run again with the same input, against the same data cut off at the same deadline,
    beside the fact sheet the analyst read. The brief passed the number check against its fact sheet and its
    tool results when it was written, so it must pass again against the re-run results; if it doesn't, the
    results are left out rather than shown as something the analyst might not have seen."""
    for path in sorted(BRIEFS.glob("*.json")) + sorted((BRIEFS / "replays").glob("*.json")):
        saved = json.loads(path.read_text(encoding="utf-8"))
        calls = saved.get("tool_calls") or []
        if not calls or all("output" in call for call in calls):
            continue
        day = pd.Timestamp(saved["day"])
        forecast = {"day": saved["day"], "issued_at_utc": deadline(day).isoformat(), "hours": [
            {**hour, "hour_end_utc": pd.Timestamp(hour["hour_end_central"]).tz_convert("UTC").isoformat()}
            for hour in saved["forecast_hours"]]}
        _, toolbox, _ = prepare(day, forecast, demand, weather_frame)
        toolbox.facts = saved["facts"]
        results = [toolbox.run(call["tool"], call["input"]) for call in calls]
        if saved.get("brief"):
            sources = [saved["facts"]] + [text for text, failed in results if not failed]
            report = checker.check(saved["brief"], checker.allowed_numbers(*sources),
                                   required=[saved["facts"]["loadline_forecast"]["peak_gw"]])
            if not report["ok"]:
                print(f"{path.name}: the re-run results don't support every number in the brief "
                      f"({[u['number'] for u in report['unsupported']]}), so they were left out.")
                continue
        for call, (text, failed) in zip(calls, results):
            call["output"] = _parsed(text)
        saved["tool_results"] = "re-run"  # same tools, inputs and deadline, run after the brief was written
        path.write_text(json.dumps(saved, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        print(f"{path.name}: added {len(calls)} tool result(s).")


def main():
    parser = argparse.ArgumentParser(description="Inspect forecast context or opt into a new brief.",
                                     allow_abbrev=False)
    parser.add_argument("--allow-paid-api", action="store_true",
                        help="explicitly allow Claude API charges for this run only")
    parser.add_argument("--day", help="replay this past day instead of writing tomorrow's brief")
    parser.add_argument("--skip-download", action="store_true", help="use the data already on disk")
    parser.add_argument("--show-context", action="store_true", help="print what the agent would read and stop")
    parser.add_argument("--fill-tool-results", action="store_true",
                        help="add tool results to briefs saved before they were recorded, then stop")
    args = parser.parse_args()

    if not (args.allow_paid_api or args.show_context or args.fill_tool_results):
        print("New AI briefs are paused. Use --show-context to inspect the inputs without Claude.")
        return

    if not args.skip_download:
        eia.download()
        weather.download()
    demand, weather_frame = eia.load(), weather.load()
    if args.fill_tool_results:
        fill_tool_results(demand, weather_frame)
        return

    tomorrow = datetime.now(ZoneInfo(TZ)).date() + timedelta(days=1)
    day = pd.Timestamp(args.day or tomorrow)
    replay = day.date() < tomorrow
    published = FORECASTS / f"{day.date()}.json"
    if published.exists():
        forecast = json.loads(published.read_text())
    elif replay or args.show_context:
        forecast = live.make_forecast(day, demand, weather_frame)
        if replay:
            forecast["issued_at_utc"] = deadline(day).isoformat()  # what the forecast would have been then
    else:
        print(f"No published forecast for {day.date()} yet, so there's no brief to write.")
        return
    if not replay and not args.show_context and (BRIEFS / f"{day.date()}.md").exists():
        print(f"The brief for {day.date()} is already written.")
        return

    sheet, toolbox, library = prepare(day, forecast, demand, weather_frame)
    if library.problems:
        print("Some forecast discussions were unavailable:", "; ".join(library.problems))

    if args.show_context:
        print(json.dumps(sheet, indent=1, ensure_ascii=False))
        print("\nfind_similar_days ->", toolbox.run("find_similar_days", {"count": 5})[0])
        hits = toolbox.run("search_forecast_discussions", {"query": "temperatures, fronts and heat or cold", "office": "any"})
        print("\nsearch_forecast_discussions ->", hits[0][:3000])
        return

    load_dotenv()
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        print("No ANTHROPIC_API_KEY, so the brief was skipped.")
        return
    import anthropic
    state = workflow.run(anthropic.Anthropic(), toolbox, sheet)
    print(f"Brief for {day.date()}: {state['status']} after {state['model_calls']} model call(s), "
          f"{len(state['tool_log'])} tool call(s), {state['revisions']} revision(s).")

    folder = BRIEFS / "replays" if replay else BRIEFS
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{day.date()}.md").write_text(render(sheet, state), encoding="utf-8")
    (folder / f"{day.date()}.json").write_text(json.dumps(record(sheet, state, forecast), indent=1, ensure_ascii=False,
                                                          default=str) + "\n", encoding="utf-8")
    print(f"Saved {folder.name}/{day.date()}.md")


if __name__ == "__main__":
    main()
