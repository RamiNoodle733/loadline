"""Build the website into _site/:  python -m loadline.site

The page is made only from files in this repository: the year of demand behind the 3D opening
(visuals/year.csv, brought up to date by the nightly job), the published forecasts, the briefs, the
track record, the backtest and the evaluation. GitHub Actions rebuilds and publishes it after every
nightly run. `--images` remakes the resized pictures in site/img from visuals/ and brand/.
"""
import argparse
import hashlib
import html
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import drivers
from .config import BRIEFS, FORECASTS, RESULTS, ROOT, TRACK_RECORD, TZ

SITE = ROOT / "site"
URL = "https://raminoodle733.github.io/loadline/"
REPO = "https://github.com/RamiNoodle733/loadline"
COLORS = {"loadline": "#18A874", "ercot": "#9085E9", "actual": "#E3E9E6", "naive": "#7C8783"}
AXIS = {6: "6 a.m.", 12: "noon", 18: "6 p.m.", 24: "midnight"}


# ---------- small helpers ----------

def esc(text):
    return html.escape(str(text), quote=True)


def clock(hour):
    if hour == 0:
        return "midnight"
    if hour == 12:
        return "noon"
    return f"{hour} a.m." if hour < 12 else f"{hour - 12} p.m."


def hour_label(end):
    """The hour ending at `end` (1-24, Central), written like the briefs: '5–6 p.m.'."""
    start, finish = clock((end - 1) % 24), clock(end % 24)
    for suffix in (" a.m.", " p.m."):
        if start.endswith(suffix) and finish.endswith(suffix):
            return f"{start[: -len(suffix)]}–{finish}"
    return f"{start}–{finish}"


def day_label(day, year=True):
    day = pd.Timestamp(day)
    return f"{day:%A}, {day:%B} {day.day}" + (f", {day.year}" if year else "")


def short_day(day):
    day = pd.Timestamp(day)
    return f"{day:%b} {day.day}, {day.year}"


def gw(mw):
    return None if mw is None or pd.isna(mw) else round(float(mw) / 1000, 2)


# ---------- the brief: Markdown, with every checked number pointing at its source ----------

SOURCES = {"loadline_forecast": "Loadline's forecast", "last_full_day": "the last full day of actual demand",
           "baseline_week": "the baseline week", "same_weekday_last_year": "the same weekday last year",
           "highest_demand_in_data": "the highest demand in the data", "weather_forecast": "the weather forecast",
           "track_record": "Loadline's track record"}
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?=\s?(?:GW|°F|%))|(?<![\w.])\d+\.\d+(?![\w.])")


def flatten(value, path=()):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from flatten(inner, path + (str(key),))
    elif isinstance(value, (list, tuple)):
        for inner in value:
            yield from flatten(inner, path)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield path, float(value)


WORDING = {"gap between tomorrow forecast and it": "gap to tomorrow's forecast",
           "backtest last 30 days": "the backtest's last 30 days,", "texas": "Texas", "dallas": "Dallas",
           "houston": "Houston", "san antonio": "San Antonio", "austin": "Austin", " vs ": " versus "}


def describe(path):
    where = SOURCES.get(path[0], path[0].replace("_", " "))
    leaf = " ".join(part for part in path[1:] if part != "cities").replace("_", " ")
    for raw, nice in WORDING.items():
        leaf = leaf.replace(raw, nice)
    leaf = re.sub(r"\bgw\b", "(GW)", leaf)
    leaf = re.sub(r"\bpct\b", "(%)", leaf)
    leaf = re.sub(r"\bf\b", "(°F)", leaf)
    return f"{where}, {leaf}" if leaf else where


SIMILAR_FIELDS = (("actual_peak_gw", "peak (GW)"), ("forecast_texas_high_f", "forecast high (°F)"),
                  ("forecast_texas_low_f", "forecast low (°F)"),
                  ("actual_peak_vs_its_baseline_week_pct", "peak versus its baseline week (%)"),
                  ("loadline_backtest_peak_gw", "Loadline's backtest peak (GW)"),
                  ("loadline_peak_error_gw", "Loadline's peak error (GW)"),
                  ("ercot_forecast_peak_gw", "ERCOT's forecast peak (GW)"))


def tool_values(calls):
    """(where, value) for every number the analyst's tools returned, worded for a reader."""
    found = []
    for tool, _, output in calls:
        if not isinstance(output, dict):
            continue
        if tool == "find_similar_days":
            for day in output.get("similar_days", []):
                found += [(f"similar past days, {short_day(day['date'])}, {words}", day[key])
                          for key, words in SIMILAR_FIELDS if day.get(key) is not None]
            if "similar_days_average_peak_vs_baseline_week_pct" in output:
                found.append(("similar past days, their average peak versus baseline week (%)",
                              output["similar_days_average_peak_vs_baseline_week_pct"]))
            for key, value in (output.get("loadline_on_these_days") or {}).items():
                if isinstance(value, (int, float)):
                    found.append((f"similar past days, Loadline on those days, {key.replace('_', ' ')}", value))
        elif tool == "get_hourly_forecast":
            for hour in output.get("hours", []):
                found += [(f"the hourly forecast, {hour['hour']}, Loadline (GW)", hour["loadline_gw"]),
                          (f"the hourly forecast, {hour['hour']}, Texas temperature (°F)", hour["texas_temp_f"])]
        elif tool == "get_city_weather":
            found += [(f"{output['city']}'s forecast, high (°F)", output["high_f"]),
                      (f"{output['city']}'s forecast, low (°F)", output["low_f"])]
            for hour in output.get("hours", []):
                found += [(f"{output['city']}'s forecast, {hour['hour']} (°F)", hour["temp_f"]),
                          (f"{output['city']}'s forecast, {hour['hour']}, dew point (°F)", hour["dew_point_f"])]
        elif tool == "search_forecast_discussions":
            for result in output.get("results", []):
                found += [(f"the {result['office_name']} forecast discussion", float(n))
                          for n in re.findall(r"\d+(?:\.\d+)?", result["text"])]
    return found


def sourcer(facts, calls=()):
    """Wraps each number in the brief with where the checker found it: the fact sheet first, then what the
    analyst's tools returned."""
    values = [(describe(path), value) for path, value in flatten(facts or {})] + tool_values(calls)

    def annotate(escaped):
        def swap(match):
            text = match.group(0)
            found = [where for where, value in values if abs(abs(value) - float(text)) < 0.051]
            source = (f"Checked against {found[0]}" if found else
                      "Checked against a tool the analyst called: similar past days, forecast discussions or the "
                      "hourly forecast")
            return f'<span class="num" tabindex="0" data-src="{esc(source)}">{text}</span>'
        return NUMBER.sub(swap, escaped)
    annotate.values = values
    return annotate


def inline(text, annotate=None):
    text = html.escape(text, quote=False)
    if annotate:
        text = annotate(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)


def markdown(text, annotate=None):
    """The little Markdown the briefs use: paragraphs, bullets, bold, italics."""
    blocks, items, para = [], [], []

    def flush():
        if para:
            css = ' class="sources"' if para[0].startswith("Sources:") else ""
            blocks.append(f"<p{css}>{' '.join(para)}</p>")
            para.clear()
        if items:
            blocks.append("<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>")
            items.clear()

    for line in text.splitlines():
        line = line.strip()
        if not line:
            flush()
        elif line.startswith(("- ", "* ", "• ")):
            if para:
                flush()
            items.append(inline(line[2:], annotate))
        elif line.startswith("#"):
            flush()
            blocks.append(f"<h4>{inline(line.lstrip('#').strip(), annotate)}</h4>")
        else:
            if items:
                flush()
            para.append(inline(line, annotate if not line.startswith("Sources:") else None))
    flush()
    return "\n".join(blocks)


def split_brief(text):
    """(headline, body) from a brief: the first line is its headline."""
    lines = text.strip().splitlines()
    headline = re.sub(r"^[#*\s]+|[*\s]+$", "", lines[0])
    return headline, "\n".join(lines[1:])


# ---------- data ----------

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_forecasts():
    return {f["day"]: f for f in (read_json(p) for p in sorted(FORECASTS.glob("*.json")))}


def load_briefs():
    found = []
    for kind, folder in (("live", BRIEFS), ("replay", BRIEFS / "replays")):
        for path in sorted(folder.glob("*.json")):
            record = read_json(path)
            record["kind"] = kind
            found.append(record)
    return found


def load_actuals():
    """Actual demand and ERCOT's day-ahead forecast for every hour of the backtest, by day."""
    table = pd.read_csv(RESULTS / "backtest_predictions.csv")
    days = {}
    for day, rows in table.groupby("operating_day"):
        rows = rows.sort_values("hour")
        days[day] = {"actual": [gw(v) for v in rows["demand_mw"]],
                     "ercot": [gw(v) for v in rows["ercot_forecast_mw"]]}
    return days


def load_scores():
    path = TRACK_RECORD / "scores.csv"
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def load_year():
    """The year behind the 3D hero: one row of 24 hourly values (GW) per day."""
    table = pd.read_csv(ROOT / "visuals" / "year.csv")
    hours = [f"h{h:02d}" for h in range(24)]
    values = table[hours].to_numpy()
    peaks = [[round(float(row.max()), 1), hour_label(int(row.argmax()) + 1)] for row in values]
    return {"days": table["day"].tolist(), "gw": table[hours].round(2).values.tolist(),
            "labels": [day_label(d) for d in table["day"]], "peak": peaks,
            "record": int(values.max(axis=1).argmax()),
            # for the card that opens when you click a day: its chart's hour labels and colors
            "axis": [AXIS.get(h + 1, "") for h in range(24)], "tips": [hour_label(h + 1) for h in range(24)],
            "colors": COLORS}


def backtest_days():
    """Each backtest day's actual demand, ERCOT's forecast and Loadline's, in GW, hour by hour. The site
    fetches this (data/days.json) the first time someone clicks a day in the 3D year."""
    table = pd.read_csv(RESULTS / "backtest_predictions.csv").sort_values("hour_end_utc")
    return {day: [[round(v / 1000, 2) for v in rows[column]] for column in ("demand_mw", "ercot_forecast_mw", "loadline")]
            for day, rows in table.groupby("operating_day")}


def calendar_data():
    """Each backtest day's average miss per hour, Loadline's and ERCOT's, for the 3D calendar."""
    table = pd.read_csv(RESULTS / "backtest_predictions.csv")
    table["loadline_miss"] = (table["loadline"] - table["demand_mw"]).abs() / 1000
    table["ercot_miss"] = (table["ercot_forecast_mw"] - table["demand_mw"]).abs() / 1000
    daily = table.groupby("operating_day")[["loadline_miss", "ercot_miss"]].mean()
    first = pd.Timestamp(daily.index.min())
    first_monday = first - pd.Timedelta(days=first.weekday())
    columns = (pd.Timestamp(daily.index.max()) - first_monday).days // 7 + 1
    return {"first_monday": str(first_monday.date()), "columns": int(columns),
            # day, Loadline's miss, ERCOT's miss (GW), and 1 where Loadline was closer (before rounding)
            "days": [[day, round(float(r.loadline_miss), 2), round(float(r.ercot_miss), 2),
                      int(r.loadline_miss < r.ercot_miss)] for day, r in daily.iterrows()]}


def backtest_drivers(skip=()):
    """What drove each backtest day's forecast, hour by hour, in MW (results/backtest_drivers.csv), for the
    day cards. Days in `skip` are left out: their cards show a brief's own forecast instead."""
    path = RESULTS / "backtest_drivers.csv"
    if not path.exists():
        return {}
    table = pd.read_csv(path, index_col=0)
    table = table.set_index(pd.to_datetime(table.index, utc=True)).sort_index()
    return {"groups": list(drivers.GROUPS),
            "days": {day: rows[drivers.COLUMNS].astype(int).values.tolist()
                     for day, rows in table.groupby("operating_day") if day not in skip}}


def heat_data():
    """The +1°F study's days and fitted lines (results/temperature_sensitivity.json), for its 3D view."""
    study = read_json(RESULTS / "temperature_sensitivity.json")
    return {"slope": study["slope_gw_per_f"], "mean": study["mean_high_f"], "base": study["peak_at_mean_high_gw"],
            "days": [[d["day"], d["year"], d["high_f"], d["peak_gw"]] for d in study["days"]]}


def sensitivity():
    text = (RESULTS / "temperature_sensitivity.md").read_text(encoding="utf-8")
    found = re.search(r"adds ([\d.]+) GW to the daily peak\*\* \(95% CI ([\d.]+) to ([\d.]+) GW", text)
    days = re.search(r"(\d+) summer weekdays", text)
    return {"slope": found.group(1), "low": found.group(2), "high": found.group(3),
            "days": days.group(1) if days else "252"}


def evaluation():
    path = RESULTS / "brief_eval.json"
    return read_json(path)["summary"] if path.exists() else None


# ---------- charts (drawn in the browser by site/app.js) ----------

def day_chart(forecast_mw, actual=None, ercot=None):
    count = max(len(forecast_mw or []), len(actual or []), 24)
    series = []
    if actual:
        series.append({"name": "What happened", "short": "Actual", "color": COLORS["actual"], "values": actual,
                       "width": 2, "dash": True})
    if ercot:
        series.append({"name": "ERCOT's forecast", "short": "ERCOT", "color": COLORS["ercot"], "values": ercot})
    if forecast_mw:
        series.append({"name": "Loadline's forecast", "short": "Loadline", "color": COLORS["loadline"],
                       "values": [gw(v) for v in forecast_mw], "width": 2.5})
    return {"labels": [AXIS.get(i + 1, "") for i in range(count)],
            "tips": [hour_label(i + 1) for i in range(count)],
            "unit": "GW", "digits": 1, "series": series}


def monthly_chart(scorecard):
    months = scorecard["by_month_mae_gw"]
    keys = sorted(months["loadline"])
    pick = [("loadline", "Loadline", "Loadline", COLORS["loadline"], False),
            ("ercot", "ERCOT's forecast", "ERCOT", COLORS["ercot"], False),
            ("same_hour_last_week", "Same hour last week", "Last week", COLORS["naive"], True)]
    return {"labels": [pd.Timestamp(k + "-01").strftime("%b") for k in keys],
            "tips": [pd.Timestamp(k + "-01").strftime("%B %Y") for k in keys],
            "unit": "GW", "digits": 2, "zero": True, "height": 260,
            "series": [{"name": name, "short": short, "color": color, "dash": dash,
                        "values": [months[key].get(k) for k in keys]}
                       for key, name, short, color, dash in pick]}


# ---------- page pieces ----------

TOOL_NAMES = {"find_similar_days": "similar past days", "search_forecast_discussions": "NWS forecast discussions",
              "get_hourly_forecast": "the hourly forecast", "get_city_weather": "city weather"}


def brief_view(record, forecast, actuals):
    """Everything the page needs about one brief."""
    facts = record.get("facts", {})
    lf = facts.get("loadline_forecast", {})
    hours = record.get("forecast_hours") or (forecast or {}).get("hours") or []
    seen = actuals.get(record["day"], {})
    actual_values = [v for v in seen.get("actual", []) if v is not None]
    actual_peak = max(actual_values) if actual_values else None
    verified = record.get("status") == "verified" and record.get("brief")
    if verified:
        headline, body = split_brief(record["brief"])
    else:
        headline, body = f"Loadline forecasts a {lf.get('peak_gw')} GW peak at {lf.get('peak_hour')} Central", ""
    calls = [(t["tool"], t.get("input") or {}, t.get("output"))
             for t in record.get("tool_calls", []) if not t.get("failed")]
    annotate = sourcer(facts, calls)
    return {
        "day": record["day"], "kind": record["kind"], "label": day_label(record["day"]),
        "headline": headline, "body": markdown(body, annotate) if body else "",
        "text": record.get("brief") or "", "sources": annotate.values, "facts": facts,
        "results_rerun": record.get("tool_results") == "re-run",
        "status": record.get("status"), "verified": bool(verified), "numbers": record.get("numbers_checked") or 0,
        "revisions": record.get("revisions", 0), "model": record.get("model", ""),
        "tools": sorted({TOOL_NAMES.get(t["tool"], t["tool"]) for t in record.get("tool_calls", [])}),
        "calls": calls,
        "weather": facts.get("weather_forecast"),
        "peak": lf.get("peak_gw"), "peak_hour": lf.get("peak_hour"),
        "actual_peak": round(actual_peak, 1) if actual_peak is not None else None,
        "actual_peak_hour": hour_label(seen["actual"].index(actual_peak) + 1) if actual_peak is not None else None,
        "chart": day_chart([h["loadline_mw"] for h in hours], seen.get("actual"), seen.get("ercot")),
    }


def made_line(view):
    parts = []
    if view["verified"]:
        parts.append(f"All {view['numbers']} numbers were checked against the data before it was published.")
    if view["tools"]:
        parts.append("Before writing, the analyst looked up " + ", ".join(view["tools"]) + ".")
    if view["revisions"]:
        parts.append(f"The checker sent it back {view['revisions']} time{'s' if view['revisions'] != 1 else ''}.")
    if view["model"]:
        parts.append(f"Written by Claude ({view['model']}).")
    return " ".join(parts)


def featured(view, forecast):
    if view["kind"] == "live":
        today = datetime.now(ZoneInfo(TZ)).date().isoformat()
        when = "Tomorrow" if view["day"] > today else day_label(view["day"], year=False)
        title = f"{when}: {view['peak']} GW at {view['peak_hour']}"
        if when == "Tomorrow":
            title = f"Tomorrow, {day_label(view['day'], year=False)}, peaks near {view['peak']} GW at {view['peak_hour']}"
        issued = pd.Timestamp(forecast["issued_at_utc"]).tz_convert(TZ) if forecast else None
        meta = (f"Forecast published {issued:%B} {issued.day} at {issued:%I:%M %p} Central, before the day began."
                .replace(" 0", " ").replace("AM", "a.m.").replace("PM", "p.m.") if issued is not None else "")
    else:
        title = f"On {day_label(view['day'], year=False)}, Loadline forecast a peak of {view['peak']} GW"
        if view["actual_peak"] is not None:
            title += f". It reached {view['actual_peak']} GW."
        meta = ("A replay: the forecast and brief Loadline would have published the day before, using only data that "
                f"existed at 10 a.m. Central on {short_day(pd.Timestamp(view['day']) - pd.Timedelta(days=1))}. "
                "The first live forecast appears here once it's published.")
    chart = f"""
  <h2 class="f-title">{esc(title)}</h2>
  <p class="f-meta">{esc(meta)}</p>
  <div class="f-chart{' with-drivers' if (forecast or {}).get('drivers') else ''}"><div class="chart" data-chart="featured"></div>{'<div class="drivers" data-drivers="featured"></div>' if (forecast or {}).get('drivers') else ''}</div>"""
    if view["status"] == "none":
        return chart + '<p class="hint">New AI briefs are paused. <a href="#briefs">Read archived briefs</a>.</p>'
    brief = (f'<p class="lead">{esc(view["headline"])}</p>{view["body"]}' if view["verified"] else
             "<p>The written brief for this day didn't pass the number check, so only the forecast was published.</p>")
    return chart + f"""
  <div class="f-brief">
    <article class="note">
      <h3>The analyst's brief</h3>
      {brief}
    </article>
    <aside class="f-side">
      <p class="hint">Point at any number in the brief to see what it was checked against.</p>
      <p>{esc(made_line(view))}</p>
    </aside>
  </div>
  {trace(view)}"""


def nws_time(issued):
    """'510 AM CST Mon Nov 30 2026' -> '5:10 a.m. CST on Monday, November 30'."""
    found = re.match(r"(\d{1,2})(\d{2}) (AM|PM) (\w+) \w{3} (\w{3}) (\d{1,2}) (\d{4})", issued or "")
    if not found:
        return issued
    hour, minute, half, zone, month, day, year = found.groups()
    when = pd.Timestamp(f"{month} {day} {year}")
    return f"{int(hour)}:{minute} {'a.m.' if half == 'AM' else 'p.m.'} {zone} on {when:%A}, {when:%B} {when.day}"


def too(error_gw):
    """A forecast-minus-actual error in words: '1.1 GW too low'."""
    if abs(error_gw) < 0.05:
        return "right on"
    return f"{abs(error_gw):.1f} GW too {'low' if error_gw < 0 else 'high'}"


def signed(value):
    """+5.9% or −1.8% (a true minus sign)."""
    return f"{value:+.1f}".replace("-", "−")


def similar_panel(output):
    """The similar past days as bars: how far each one's peak rose above the week before it, against
    the same measure for tomorrow's forecast (the dashed line)."""
    me = output.get("tomorrow", {})
    days = output.get("similar_days", [])
    mine = me.get("loadline_peak_vs_baseline_week_pct")
    values = [d["actual_peak_vs_its_baseline_week_pct"] for d in days] + ([mine] if mine is not None else [])
    low, high = min([0.0] + values), max([0.0] + values)
    spot = lambda v: (v - low) / ((high - low) or 1) * 100  # noqa: E731
    rows = []
    for d in days:
        v = d["actual_peak_vs_its_baseline_week_pct"]
        miss = (f"<small>Loadline&rsquo;s backtest peak was {too(d['loadline_peak_error_gw'])}</small>"
                if d.get("loadline_peak_error_gw") is not None else "")
        rows.append(
            f'<li><span class="sd-day"><b>{esc(short_day(d["date"]))}</b>'
            f'forecast {d["forecast_texas_high_f"]}°F high, {d["forecast_texas_low_f"]}°F low</span>'
            f'<span class="sd-track"><i style="left:{spot(min(0, v)):.1f}%;width:{abs(spot(v) - spot(0)):.1f}%"></i>'
            + (f'<s style="left:{spot(mine):.1f}%"></s>' if mine is not None else "") +
            f'</span><span class="sd-val">{signed(v)}%<small>peak {d["actual_peak_gw"]} GW, {esc(d["actual_peak_hour"])}'
            f'</small>{miss}</span></li>')
    lead = (f"Asked for {len(days)} past days like tomorrow: a {me.get('day_type', 'day')} with a forecast high of "
            f"{me.get('forecast_texas_high_f')}°F and a low of {me.get('forecast_texas_low_f')}°F, at the same time "
            "of year, and already over by the deadline.")
    key = ("Each bar is how far that day's peak rose above the average demand of the week before it."
           + (f" The dashed line is the same measure for tomorrow's forecast: {signed(mine)}%." if mine is not None else ""))
    if "similar_days_average_peak_vs_baseline_week_pct" in output:
        key += f" These days averaged {signed(output['similar_days_average_peak_vs_baseline_week_pct'])}%."
    back = output.get("loadline_on_these_days")
    if back and back.get("days_with_a_backtest_forecast"):
        n = back["days_with_a_backtest_forecast"]
        key += (f" On the {n} with a backtest forecast, Loadline's peak was {too(back['average_peak_error_gw'])} "
                "on average." if n > 1 else
                f" On the one with a backtest forecast, Loadline's peak was {too(back['average_peak_error_gw'])}.")
    return f'<p>{esc(lead)}</p><ul class="similar">{"".join(rows)}</ul><p class="t-key">{esc(key)}</p>'


def discussions_panel(given, output):
    results = output.get("results", [])
    where = {"FWD": "the Dallas/Fort Worth office", "HGX": "the Houston/Galveston office",
             "EWX": "the Austin/San Antonio office"}.get(given.get("office"), "all three offices")
    lead = (f"Searched the latest forecast discussions from {where}, issued before the deadline, for "
            f"“{given.get('query', '')}”. The best-matching passages, by {output.get('search_method', 'search')}:")
    if not results:
        return f"<p>{esc(lead)}</p><p>{esc(output.get('note', 'Nothing came back.'))}</p>"
    quotes = "".join(
        f'<blockquote class="quote"><p class="q-head">'
        f'<span class="q-match" title="How closely this passage matched the search">match {r["match"]:.2f}</span>'
        f'<b>{esc(r["office_name"])}</b>, {esc(r["section"].capitalize())} section, '
        f'issued {esc(nws_time(r["issued"]))}</p>'
        f'<p class="q-text">{esc(r["text"])}</p><button class="q-more" type="button">Show the whole passage</button>'
        f'</blockquote>' for r in results)
    return f"<p>{esc(lead)}</p>{quotes}"


def hours_strip(hours, value, label, unit, axis=True):
    """Twenty-four bars, one per hour; the highest is marked."""
    values = [h[value] for h in hours]
    low, high = min(values), max(values)
    top = values.index(high)
    gap = "" if unit == "°F" else " "  # 54.2 GW, but 69°F
    bars = "".join(
        f'<li{" class=top" if i == top else ""} title="{esc(h["hour"])}: {h[value]}{gap}{unit}">'
        f'<i style="--h:{0.12 + 0.88 * (v - low) / ((high - low) or 1):.3f}"></i></li>'
        for i, (h, v) in enumerate(zip(hours, values)))
    ticks = ('<p class="strip-axis"><span>midnight</span><span>6 a.m.</span><span>noon</span><span>6 p.m.</span>'
             '<span>midnight</span></p>' if axis else "")
    return (f'<div class="strip"><p class="strip-label">{esc(label)}: from {low}{gap}{unit} to <b>{high}{gap}{unit}</b> at '
            f'{esc(hours[top]["hour"])}</p><ol class="strip-bars">{bars}</ol>{ticks}</div>')


def hourly_panel(output):
    hours = output.get("hours", [])
    return ("<p>Read Loadline's forecast for each hour of the day, with the Texas temperature forecast for that "
            "hour.</p>" + hours_strip(hours, "loadline_gw", "Loadline's forecast", "GW", axis=False)
            + hours_strip(hours, "texas_temp_f", "Texas temperature", "°F"))


def city_panel(output):
    hours = output.get("hours", [])
    return (f"<p>Checked {esc(output['city'])}'s forecast on its own: a high of {output['high_f']}°F and a low of "
            f"{output['low_f']}°F.</p>" + hours_strip(hours, "temp_f", f"{output['city']} temperature", "°F"))


def check_panel(view):
    """Every figure in the brief beside where the checker found it."""
    seen, rows = set(), []
    for match in NUMBER.finditer(view["text"]):
        unit = re.match(r"\s?(GW|°F|%)", view["text"][match.end():])
        figure = match.group(0) + (unit.group(0) if unit else "")
        if figure in seen:
            continue
        seen.add(figure)
        found = [where for where, value in view["sources"] if abs(abs(value) - float(match.group(0))) < 0.051]
        rows.append(f'<li><b>{esc(figure)}</b><span>{esc(found[0][:1].upper() + found[0][1:]) if found else "A tool result"}</span></li>')
    sent_back = (f" It sent the draft back {view['revisions']} time{'s' if view['revisions'] != 1 else ''} first."
                 if view["revisions"] else " The first draft passed.")
    return (f"<p>Code counted {view['numbers']} numbers in the brief, clock times and dates included, and found every "
            f"one in the fact sheet or in what a tool returned.{sent_back} The figures, and where each was found:</p>"
            f'<ul class="figures">{"".join(rows)}</ul>')


def trace(view, prefix="step"):
    """What the analyst did for this brief, in order, from the tool calls it recorded. Each step opens to
    show what it asked for and what came back. `prefix` keeps the ids apart when there are several."""
    steps = []
    for tool, given, output in view["calls"]:
        result = output if isinstance(output, dict) else None
        if tool == "find_similar_days":
            steps.append(("similar", f"Pulled up the {given.get('count', 5)} most similar past days",
                          result and similar_panel(result)))
        elif tool == "search_forecast_discussions":
            office = {"FWD": " from Dallas/Fort Worth", "HGX": " from Houston", "EWX": " from Austin/San Antonio"}.get(
                given.get("office"), "")
            steps.append(("nws", f"Searched the Weather Service's forecast discussions{office} for "
                                 f"“{given.get('query', '')}”", result and discussions_panel(given, result)))
        elif tool == "get_hourly_forecast":
            steps.append(("forecast", "Read the hourly forecast", result and hourly_panel(result)))
        elif tool == "get_city_weather":
            steps.append(("weather", f"Checked the forecast for {given.get('city', 'a city')}",
                          result and city_panel(result)))
    if not steps:
        return ""
    steps.append(("analyst", "Wrote the brief", None))
    if view["verified"]:
        sent_back = (f", after {view['revisions']} rewrite{'s' if view['revisions'] != 1 else ''}"
                     if view["revisions"] else "")
        steps.append(("check", f"Checked all {view['numbers']} numbers against the data{sent_back}",
                      check_panel(view)))
    items, panels = [], []
    first = next((i for i, step in enumerate(steps) if step[2]), None)
    for i, (icon, text, panel) in enumerate(steps):
        face = f'<img src="img/icons/{icon}.png" alt="" width="88" height="88"><span>{esc(text)}</span>'
        if panel:
            items.append(f'<li style="--i:{i}"><button class="step" type="button" aria-controls="{prefix}-{i}" '
                         f'aria-expanded="{"true" if i == first else "false"}">{face}</button></li>')
            panels.append(f'<section class="t-panel" id="{prefix}-{i}" aria-label="{esc(text)}"'
                          f'{"" if i == first else " hidden"}>{panel}</section>')
        else:
            items.append(f'<li style="--i:{i}"><div class="step">{face}</div></li>')
    note = ('<p class="t-note">This brief was written before Loadline saved what its tools returned, so these results '
            "were re-created by running the same tools with the same requests and the same deadline. Every number in "
            "the brief matches them.</p>" if view["results_rerun"] and panels else "")
    return f"""
  <div class="trace">
    <h3>How the analyst wrote it</h3>
    <p class="t-hint">Open a step to see what the analyst asked for and what came back.</p>
    <ol class="trace-steps">{"".join(items)}</ol>
    <div class="t-panels">{"".join(panels)}{note}</div>
  </div>"""


def brief_rows(views):
    rows = []
    for view in views:
        head = re.sub(r"^[A-Z][a-z]+day, [A-Z][a-z]+ \d+: ", "", view["headline"])  # the date is shown beside it
        outcome = f" It reached {view['actual_peak']} GW." if view["actual_peak"] is not None else ""
        kind = "Live" if view["kind"] == "live" else "Replay"
        rows.append(f"""
    <details class="row" id="brief-{esc(view['day'])}-{view['kind']}">
      <summary>
        <span class="r-day">{esc(short_day(view['day']))}<small>{kind}</small></span>
        <span class="r-head">{esc(head)}</span>
        <span class="r-num">{view['peak']} GW forecast.<small>{esc(outcome.strip()) or "Not scored yet."}</small></span>
      </summary>
      <div class="r-body">
        <div class="chart" data-chart="{esc(view['day'])}-{view['kind']}"></div>
        <div class="note">{view['body'] or '<p>Only the forecast was published for this day.</p>'}
          <p class="made">{esc(made_line(view))}</p></div>
        {f'<div class="row-trace" data-src="traces/{esc(view["day"])}-{view["kind"]}.html"></div>' if view["calls"] else ""}
      </div>
    </details>""")
    return "".join(rows) or "<p>No briefs yet.</p>"


def hero_key(year):
    """The key under the headline: what the lines in the 3D year are, and the forecast in front of them."""
    items = [f'<li><i class="ramp"></i>Each line is one day on the grid, {esc(short_day(year["days"][0]))} to '
             f'{esc(short_day(year["days"][-1]))}, warming from steel to amber as its peak climbs.</li>']
    if year.get("next"):
        items.append('<li><i class="next"></i>In front, in emerald: the next day, as Loadline forecast it.</li>')
    return f'<ul class="hero-key">{"".join(items)}</ul>'


def bars(scorecard):
    """The Blender render of the three bars (visuals/bars.py), with each forecast's name and value under it."""
    overall = scorecard["overall"]
    rows = [("Same hour last week", overall["same_hour_last_week"]["mae_gw"]),
            ("Loadline", overall["loadline"]["mae_gw"]),
            ("ERCOT's own forecast", overall["ercot"]["mae_gw"])]
    alt = ("Three metal bars, as tall as each forecast's average miss per hour in 2026: "
           + ", ".join(f"{name} {value:.2f} GW" for name, value in rows))
    labels = "".join(f"<span>{esc(name)}<b>{value:.2f} GW</b></span>" for name, value in rows)
    return (f'<figure class="bars3d"><img src="img/bars.webp" alt="{esc(alt)}" width="1400" height="894" loading="lazy">'
            f'<div class="bar-labels">{labels}</div>'
            "<figcaption>Average miss per hour across 2026, built in Blender from the scorecard. Lower is better."
            "</figcaption></figure>")

def eval_block(summary):
    if not summary:
        return ""
    return f"""
  <div class="eval">
    <p><strong>{summary['passed_first_draft']} of {summary['briefs']}</strong> replayed briefs passed the number check
      on the first draft. {summary['numbers_checked']:,} numbers were checked; none were unsupported.</p>
    <p>When the forecast missed by {summary['big_miss_gw']:g} GW or more, the brief's warning pointed the right way
      <strong>{summary['big_miss_calls_right']} of {summary['big_miss_calls']}</strong> times. Across all
      {summary['trust_calls']} calls it was {summary['trust_calls_right']} for {summary['trust_calls']}, a coin flip.</p>
    <p>About ${summary['median_cost_usd']:.2f} per brief. <a href="{REPO}/blob/main/results/brief_eval.md">The full
      evaluation</a>, including the record-heat day it got wrong.</p>
  </div>"""


def live_table(scores, forecasts):
    if scores.empty:
        first = min(forecasts) if forecasts else None
        text = (f"The first live forecast, for {day_label(first, year=False)}, is scored once EIA publishes that "
                "day's actual demand, about two days later." if first else
                "Live scores appear here once the first live forecast's day is over and EIA publishes its demand.")
        return f'<p class="quiet">{esc(text)} Every forecast in the repository was committed before its day began.</p>'
    rows = []
    for _, r in scores.sort_values("day", ascending=False).iterrows():
        better = r["loadline_miss_gw"] <= r["ercot_miss_gw"]
        rows.append(f"<tr><td>{esc(short_day(r['day']))}</td><td class='n{' win' if better else ''}'>"
                    f"{r['loadline_miss_gw']:.2f}</td><td class='n'>{r['ercot_miss_gw']:.2f}</td>"
                    f"<td class='n'>{r['actual_peak_gw']:.1f}</td><td class='n'>{r['loadline_peak_gw']:.1f}</td></tr>")
    return ("<div class='table-wrap'><table><thead><tr><th>Day</th><th>Loadline miss (GW)</th><th>ERCOT miss (GW)</th>"
            "<th>Actual peak (GW)</th><th>Loadline peak (GW)</th></tr></thead><tbody>" + "".join(rows) +
            "</tbody></table></div>")


# ---------- build ----------

def build(out):
    forecasts = load_forecasts()
    actuals = load_actuals()
    scorecard = read_json(RESULTS / "scorecard.json")
    sens = sensitivity()
    views = [brief_view(r, forecasts.get(r["day"]) if r["kind"] == "live" else None, actuals)
             for r in load_briefs()]
    live_views = [v for v in views if v["kind"] == "live"]

    # Feature the newest live forecast; before there is one, the replay of the year's record day.
    if forecasts:
        newest = max(forecasts)
        top = next((v for v in live_views if v["day"] == newest), None)
        if top is None:  # a forecast without a brief
            f = forecasts[newest]
            top = brief_view({"day": newest, "kind": "live", "status": "none", "facts": {
                "loadline_forecast": _summary(f)}, "forecast_hours": f["hours"]}, f, actuals)
    else:
        replays = [v for v in views if v["kind"] == "replay"]
        top = max(replays, key=lambda v: v["peak"] or 0) if replays else None
    charts = {"monthly": monthly_chart(scorecard), "year": load_year(), "heat": heat_data(),
              "calendar": calendar_data()}
    year = charts["year"]
    year["backtest"] = [scorecard["first_day"], scorecard["last_day"]]
    # In front of the 3D year: Loadline's newest forecast, when it's for a day after the year ends.
    if forecasts and max(forecasts) > year["days"][-1]:
        newest = forecasts[max(forecasts)]
        summary = _summary(newest)
        year["next"] = {"day": newest["day"], "label": day_label(newest["day"], year=False),
                        "gw": [round(h["loadline_mw"] / 1000, 2) for h in newest["hours"]],
                        "peak": [summary["peak_gw"], summary["peak_hour"]]}
    # Days in the 3D year that have a brief: clicking one links to it (a live brief over a replay).
    charts["year"]["briefs"] = {v["day"]: f"brief-{v['day']}-{v['kind']}"
                                for v in sorted(views, key=lambda v: v["kind"] == "live")}
    if top:
        charts["featured"] = top["chart"]
        saved = (forecasts.get(top["day"]) or {}).get("drivers") if top["kind"] == "live" else None
        if saved:
            hours = saved["hours"]
            totals = [h["loadline_mw"] for h in forecasts[top["day"]]["hours"]]
            charts["featured_drivers"] = {"groups": saved["groups"], "hours": hours, "tips": top["chart"]["tips"],
                                          "totals": totals, "peak": totals.index(max(totals))}
    # Without a new brief, show the most recent dated weather example from the archive.
    weather_view = top if top and top.get("weather") else max(
        (v for v in views if v.get("weather")), key=lambda v: v["day"], default=None)
    if weather_view:
        charts["weather"] = {"day": weather_view["label"], "cities": weather_view["weather"]["cities"]}
    weather_day = day_label(weather_view["day"], year=weather_view is not top) if weather_view else "the forecast day"
    if weather_view and weather_view is not top:
        weather_day += " (archived example)"
    for v in views:
        charts[f"{v['day']}-{v['kind']}"] = v["chart"]

    ordered = sorted(views, key=lambda v: (v["kind"] == "live", v["day"]), reverse=True)
    fill = {
        "featured": featured(top, forecasts.get(top["day"]) if top else None) if top else "",
        "rows": brief_rows(ordered),
        "brief_count": str(len(views)),
        "weather_day": weather_day,
        "hero_key": hero_key(year),
        "bars": bars(scorecard),
        "eval": eval_block(evaluation()),
        "live_table": live_table(load_scores(), forecasts),
        "test_days": str(scorecard["test_days"]),
        "calendar_days": str(len(charts["calendar"]["days"])),
        "closer_days": str(sum(closer for *_, closer in charts["calendar"]["days"])),
        "first_day": short_day(scorecard["first_day"]), "last_day": short_day(scorecard["last_day"]),
        "slope": sens["slope"], "slope_low": sens["low"], "slope_high": sens["high"], "slope_days": sens["days"],
        "built": datetime.now(ZoneInfo(TZ)).strftime("%B %d, %Y at %I:%M %p Central").replace(" 0", " ")
                 .replace("AM", "a.m.").replace("PM", "p.m."),
        "url": URL, "repo": REPO,
        "data": json.dumps(charts, separators=(",", ":")).replace("</", "<\\/"),
    }
    page = (SITE / "template.html").read_text(encoding="utf-8")
    for key, value in fill.items():
        page = page.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{\w+\}\}", page)
    if leftover:
        raise SystemExit(f"Template placeholders left unfilled: {leftover}")

    # Stamp each stylesheet and script with a hash of its contents, so a browser that cached an older
    # version fetches the new one as soon as it changes.
    stamps = {}
    for name in ("style.css", "app.js", "js/year.js", "js/emblem.js", "js/texas.js", "js/heat.js",
                 "js/calendar.js", "js/day.js"):
        stamps[name] = hashlib.sha1((SITE / name).read_bytes()).hexdigest()[:10]
        page = page.replace(f'"{name}"', f'"{name}?v={stamps[name]}"')

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    for name in ("style.css", "app.js"):
        shutil.copy(SITE / name, out / name)
    shutil.copytree(SITE / "js", out / "js")
    for script in (out / "js").glob("*.js"):  # modules that import the shared day card get its stamp too
        text = script.read_text(encoding="utf-8")
        if '"./day.js"' in text:
            script.write_text(text.replace('"./day.js"', f'"./day.js?v={stamps["js/day.js"]}"'), encoding="utf-8")
    shutil.copytree(SITE / "img", out / "img")
    shutil.copy(RESULTS / "temperature_sensitivity.png", out / "img" / "temperature_sensitivity.png")
    # A brief's day shows the forecast that brief was written about (a replay retrains the model for its own
    # day, so it can differ a little from the backtest, which retrains monthly).
    days = backtest_days()
    for v in views:
        written = next((s["values"] for s in v["chart"]["series"] if s["short"] == "Loadline"), None)
        if v["day"] in days and written and len(written) == len(days[v["day"]][2]):
            days[v["day"]][2] = written
    (out / "traces").mkdir()  # each brief's steps, loaded when its row in the list is opened
    for v in views:
        if v["calls"]:
            (out / "traces" / f"{v['day']}-{v['kind']}.html").write_text(
                trace(v, prefix=f"{v['day']}-{v['kind']}-step"), encoding="utf-8")
    (out / "data").mkdir()
    (out / "data" / "days.json").write_text(json.dumps(days, separators=(",", ":")), encoding="utf-8")
    (out / "data" / "drivers.json").write_text(json.dumps(backtest_drivers(skip={v["day"] for v in views}),
                                                          separators=(",", ":")), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print(f"Built {out / 'index.html'}: {len(forecasts)} live forecast(s), {len(views)} brief(s).")


def _summary(forecast):
    hours = [(h["loadline_mw"], pd.Timestamp(h["hour_end_central"]).hour or 24) for h in forecast["hours"]]
    peak, low = max(hours), min(hours)
    return {"peak_gw": round(peak[0] / 1000, 1), "peak_hour": hour_label(peak[1]),
            "low_gw": round(low[0] / 1000, 1), "low_hour": hour_label(low[1])}


def images():
    """Resize the renders and logo for the web (run once; the results are committed in site/img)."""
    from PIL import Image
    img = SITE / "img"
    img.mkdir(parents=True, exist_ok=True)
    hero = Image.open(ROOT / "visuals" / "renders" / "hero.jpg").convert("RGB")
    hero.resize((2000, round(2000 * hero.height / hero.width)), Image.LANCZOS).save(
        img / "hero.jpg", quality=82, optimize=True, progressive=True)
    og = hero.resize((1200, round(1200 * hero.height / hero.width)), Image.LANCZOS)
    top = (og.height - 630) // 2
    og.crop((0, top, 1200, top + 630)).save(img / "og.jpg", quality=85, optimize=True)
    emblem = Image.open(ROOT / "brand" / "logo" / "emblem-hero.jpg").convert("RGB")
    emblem.resize((480, 480), Image.LANCZOS).save(img / "emblem.jpg", quality=85, optimize=True)
    for name in ("favicon.svg", "favicon.ico", "icon-180.png", "icon-192.png", "loadline-mark-emerald.svg"):
        shutil.copy(ROOT / "brand" / "logo" / name, img / ("mark.svg" if name.startswith("loadline-mark") else name))
    print("Images written to", img)


def main():
    parser = argparse.ArgumentParser(description="Build the Loadline website.")
    parser.add_argument("--out", default=str(ROOT / "_site"), help="output folder (default: _site)")
    parser.add_argument("--images", action="store_true", help="remake the resized images in site/img first")
    args = parser.parse_args()
    if args.images:
        images()
    build(Path(args.out))


if __name__ == "__main__":
    main()
