"""Build the website into _site/:  python -m loadline.site

The page is made only from files in this repository: the published forecasts, the briefs, the
track record and the backtest results. GitHub Actions rebuilds and publishes it after every
nightly run. `--images` remakes the resized pictures in site/img from visuals/ and brand/.
"""
import argparse
import html
import json
import re
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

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


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)


def markdown(text):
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
            items.append(inline(line[2:]))
        elif line.startswith("#"):
            flush()
            blocks.append(f"<h4>{inline(line.lstrip('#').strip())}</h4>")
        else:
            if items:
                flush()
            para.append(inline(line))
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


def sensitivity():
    text = (RESULTS / "temperature_sensitivity.md").read_text(encoding="utf-8")
    found = re.search(r"adds ([\d.]+) GW to the daily peak\*\* \(95% CI ([\d.]+) to ([\d.]+) GW", text)
    days = re.search(r"(\d+) summer weekdays", text) or re.search(r"(\d+) (?:weekdays|days)", text)
    return {"slope": found.group(1), "low": found.group(2), "high": found.group(3),
            "days": days.group(1) if days else None}


# ---------- charts (drawn in the browser by site/app.js) ----------

def day_chart(forecast_mw, actual=None, ercot=None):
    count = max(len(forecast_mw or []), len(actual or []), 24)
    series = []
    if actual:
        series.append({"name": "Actual demand", "short": "Actual", "color": COLORS["actual"], "values": actual,
                       "width": 2, "dash": True})
    if ercot:
        series.append({"name": "ERCOT's forecast", "short": "ERCOT", "color": COLORS["ercot"], "values": ercot})
    if forecast_mw:
        series.append({"name": "Loadline forecast", "short": "Loadline", "color": COLORS["loadline"],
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
            "unit": "GW", "digits": 2, "zero": True, "height": 280,
            "series": [{"name": name, "short": short, "color": color, "dash": dash,
                        "values": [months[key].get(k) for k in keys]}
                       for key, name, short, color, dash in pick]}


# ---------- page pieces ----------

def brief_view(record, forecast, actuals):
    """Everything the page needs about one brief."""
    facts = record.get("facts", {})
    lf = facts.get("loadline_forecast", {})
    hours = record.get("forecast_hours") or (forecast or {}).get("hours") or []
    forecast_mw = [h["loadline_mw"] for h in hours]
    seen = actuals.get(record["day"], {})
    actual_peak = max((v for v in seen.get("actual", []) if v is not None), default=None)
    actual_peak_hour = None
    if actual_peak is not None:
        actual_peak_hour = hour_label(seen["actual"].index(actual_peak) + 1)
    verified = record.get("status") == "verified" and record.get("brief")
    headline, body = split_brief(record["brief"]) if verified else (
        f"Loadline forecasts a {lf.get('peak_gw')} GW peak at {lf.get('peak_hour')} Central", "")
    return {
        "day": record["day"], "kind": record["kind"], "label": day_label(record["day"]),
        "headline": headline, "body": markdown(body) if body else "",
        "verified": bool(verified), "numbers": record.get("numbers_checked") or 0,
        "revisions": record.get("revisions", 0), "model": record.get("model", ""),
        "tools": [t["tool"] for t in record.get("tool_calls", [])],
        "peak": lf.get("peak_gw"), "peak_hour": lf.get("peak_hour"),
        "low": lf.get("low_gw"), "low_hour": lf.get("low_hour"),
        "high_f": facts.get("weather_forecast", {}).get("texas_high_f"),
        "low_f": facts.get("weather_forecast", {}).get("texas_low_f"),
        "issued": facts.get("forecast_issued_central"),
        "actual_peak": round(actual_peak, 1) if actual_peak is not None else None,
        "actual_peak_hour": actual_peak_hour,
        "ercot_peak": round(max(v for v in seen["ercot"] if v is not None), 1) if seen.get("ercot") else None,
        "chart": day_chart(forecast_mw, seen.get("actual"), seen.get("ercot")),
    }


TOOL_NAMES = {"find_similar_days": "similar past days", "search_forecast_discussions": "NWS forecast discussions",
              "get_hourly_forecast": "the hourly forecast", "get_city_weather": "city weather"}


def made_line(view):
    tools = sorted({TOOL_NAMES.get(t, t) for t in view["tools"]})
    parts = []
    if view["verified"]:
        parts.append(f"All {view['numbers']} numbers checked against the data before publishing")
    if tools:
        parts.append("looked up " + ", ".join(tools))
    if view["revisions"]:
        parts.append(f"{view['revisions']} revision{'s' if view['revisions'] != 1 else ''} after the number check")
    return " · ".join(parts)


def kpis(view):
    cells = [("Forecast peak", f"{view['peak']} GW", f"{view['peak_hour']} Central"),
             ("Forecast low", f"{view['low']} GW", f"{view['low_hour']} Central")]
    if view["actual_peak"] is not None:
        cells.append(("Actual peak", f"{view['actual_peak']} GW", f"{view['actual_peak_hour']}"))
    if view["high_f"] is not None:
        cells.append(("Texas high / low", f"{view['high_f']}° / {view['low_f']}°", "°F, weather forecast"))
    return "".join(f'<div class="kpi"><span class="k">{esc(k)}</span><span class="v">{esc(v)}</span>'
                   f'<span class="s">{esc(s)}</span></div>' for k, v, s in cells)


def featured(view, forecast):
    if view["kind"] == "live":
        today = datetime.now(ZoneInfo(TZ)).date().isoformat()
        eyebrow = "Tomorrow" if view["day"] > today else "Latest forecast"
        issued = pd.Timestamp(forecast["issued_at_utc"]).tz_convert(TZ) if forecast else None
        meta = (f"Published {issued:%b} {issued.day} at {issued:%I:%M %p} Central, before the day began"
                .replace(" 0", " ").replace("AM", "a.m.").replace("PM", "p.m.") if issued is not None else "")
    else:
        eyebrow = "Replay"
        meta = ("What Loadline and its AI analyst would have published the day before, using only data that "
                "existed at 10 a.m. Central that day.")
    brief = (f'<h3>{esc(view["headline"])}</h3>{view["body"]}' if view["verified"] else
             '<p class="muted">The written brief for this day didn\'t pass the number check, so only the '
             'forecast is shown.</p>')
    return f"""
  <header class="section-head"><p class="eyebrow">{esc(eyebrow)}</p><h2>{esc(view['label'])}</h2>
    <p class="meta">{esc(meta)}</p></header>
  <div class="feature">
    <div class="panel chart-panel">
      <div class="kpis">{kpis(view)}</div>
      <div class="chart" data-chart="featured"></div>
    </div>
    <article class="panel brief">
      <p class="eyebrow">The AI brief</p>
      {brief}
      <p class="made">{esc(made_line(view))}. Written by Claude ({esc(view['model'])}).</p>
    </article>
  </div>"""


def brief_cards(views):
    cards = []
    for view in views:
        tag = "Live" if view["kind"] == "live" else "Replay"
        outcome = (f'<span>Actual {view["actual_peak"]} GW</span>' if view["actual_peak"] is not None else "")
        head = re.sub(r"^[A-Z][a-z]+day, [A-Z][a-z]+ \d+: ", "", view["headline"])  # the date is shown beside it
        cards.append(f"""
    <details class="panel card" data-chart-key="{esc(view['day'])}-{view['kind']}">
      <summary>
        <span class="tag {tag.lower()}">{tag}</span>
        <span class="when">{esc(view['label'])}</span>
        <span class="head">{esc(head)}</span>
        <span class="nums"><span>Forecast {view['peak']} GW</span>{outcome}</span>
      </summary>
      <div class="card-body">
        <div class="chart" data-chart="{esc(view['day'])}-{view['kind']}"></div>
        <div class="brief">{view['body'] or '<p class="muted">Only the forecast was published for this day.</p>'}
          <p class="made">{esc(made_line(view))}.</p></div>
      </div>
    </details>""")
    return "".join(cards) or '<p class="muted">No briefs yet.</p>'


def live_table(scores, forecasts):
    if scores.empty:
        first = min(forecasts) if forecasts else None
        when = (f"The first live forecast, for {day_label(first, year=False)}, is scored once EIA publishes that "
                "day's actual demand, about two days later.") if first else (
                "Scores appear here once the first live forecast's day is over and EIA publishes its demand.")
        return f'<p class="muted">{esc(when)} Every forecast in the repository was committed before its day began.</p>'
    rows = []
    for _, r in scores.sort_values("day", ascending=False).iterrows():
        better = r["loadline_miss_gw"] <= r["ercot_miss_gw"]
        rows.append(f"<tr><td>{esc(short_day(r['day']))}</td><td class='n{' win' if better else ''}'>"
                    f"{r['loadline_miss_gw']:.2f}</td><td class='n'>{r['ercot_miss_gw']:.2f}</td>"
                    f"<td class='n'>{r['last_week_miss_gw']:.2f}</td><td class='n'>{r['actual_peak_gw']:.1f}</td>"
                    f"<td class='n'>{r['loadline_peak_gw']:.1f}</td></tr>")
    return ("<div class='table-wrap'><table><thead><tr><th>Day</th><th>Loadline miss</th><th>ERCOT miss</th>"
            "<th>Last-week miss</th><th>Actual peak</th><th>Loadline peak</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table></div><p class='note'>Average miss per hour, in GW. "
            "Highlighted where Loadline beat ERCOT.</p>")


def backtest_table(scorecard):
    names = [("same_hour_last_week", "Same hour last week"), ("loadline", "Loadline"),
             ("loadline_plus_ercot", "Loadline + ERCOT's forecast"), ("ercot", "ERCOT's own forecast")]
    overall, peaks, beat = (scorecard["overall"], scorecard["daily_peak_error_gw"],
                            scorecard.get("days_beating_ercot_pct", {}))
    rows = []
    for key, name in names:
        o = overall[key]
        beats = f"{beat[key]:.0f}%" if key in beat else "–"
        css = " class='me'" if key == "loadline" else ""
        rows.append(f"<tr{css}><td>{esc(name)}</td><td class='n'>{o['mae_gw']:.2f}</td>"
                    f"<td class='n'>{o['mape_pct']:.1f}%</td><td class='n'>{peaks[key]:.2f}</td>"
                    f"<td class='n'>{beats}</td></tr>")
    return ("<div class='table-wrap'><table><thead><tr><th>Forecast</th><th>Average miss (GW)</th>"
            "<th>Average miss (%)</th><th>Daily peak miss (GW)</th><th>Days better than ERCOT</th></tr></thead>"
            "<tbody>" + "".join(rows) + "</tbody></table></div>")


def stats(scorecard, sens, views):
    overall = scorecard["overall"]
    ratio = overall["same_hour_last_week"]["mae_gw"] / overall["loadline"]["mae_gw"]
    tiles = [(f"{overall['loadline']['mae_gw']:.2f} GW", f"average hourly miss across {scorecard['test_days']} "
              f"days of 2026 ({overall['loadline']['mape_pct']:.1f}%), forecast the day before"),
             (f"{ratio:.0f}×", "more accurate than assuming tomorrow repeats last week"),
             (f"+{float(sens['slope']):.2f} GW", "added to a summer weekday's peak by each +1°F "
              f"(95% CI {sens['low']}–{sens['high']})")]
    checked = sum(v["numbers"] for v in views if v["verified"])
    if checked:
        tiles.append((f"{checked}", f"numbers in {sum(v['verified'] for v in views)} AI briefs, every one checked "
                      "against the data before publishing"))
    return "".join(f'<div class="stat"><span class="v">{esc(v)}</span><span class="s">{esc(s)}</span></div>'
                   for v, s in tiles)


# ---------- build ----------

def build(out):
    forecasts = load_forecasts()
    actuals = load_actuals()
    scorecard = read_json(RESULTS / "scorecard.json")
    sens = sensitivity()
    views = [brief_view(r, forecasts.get(r["day"]) if r["kind"] == "live" else None, actuals)
             for r in load_briefs()]
    live_views = [v for v in views if v["kind"] == "live"]

    # Feature the newest live forecast; before there is one, the replay with the highest peak.
    if forecasts:
        newest = max(forecasts)
        top = next((v for v in live_views if v["day"] == newest), None)
        if top is None:  # a forecast without a brief
            f = forecasts[newest]
            top = brief_view({"day": newest, "kind": "live", "status": "none", "facts": {
                "loadline_forecast": _summary(f)}, "model": "", "forecast_hours": f["hours"]}, f, actuals)
    else:
        replays = [v for v in views if v["kind"] == "replay"]
        top = max(replays, key=lambda v: v["peak"] or 0) if replays else None
    charts = {"monthly": monthly_chart(scorecard)}
    if top:
        charts["featured"] = top["chart"]
    for v in views:
        charts[f"{v['day']}-{v['kind']}"] = v["chart"]

    ordered = sorted(views, key=lambda v: (v["kind"] == "live", v["day"]), reverse=True)
    first_live = min(forecasts) if forecasts else None
    eyebrow = (f"Live since {short_day(first_live)} · {len(forecasts)} forecast{'s' if len(forecasts) != 1 else ''} "
               "published" if first_live else "ERCOT day-ahead demand forecast")
    fill = {
        "eyebrow": eyebrow,
        "cta": "See tomorrow's forecast" if forecasts else "Read the latest brief",
        "stats": stats(scorecard, sens, views),
        "featured": featured(top, forecasts.get(top["day"]) if top else None) if top else "",
        "cards": brief_cards(ordered),
        "live_table": live_table(load_scores(), forecasts),
        "backtest_table": backtest_table(scorecard),
        "test_days": str(scorecard["test_days"]),
        "first_day": short_day(scorecard["first_day"]), "last_day": short_day(scorecard["last_day"]),
        "slope": sens["slope"], "slope_low": sens["low"], "slope_high": sens["high"],
        "built": datetime.now(ZoneInfo(TZ)).strftime("%b %d, %Y at %I:%M %p Central").replace(" 0", " "),
        "url": URL, "repo": REPO,
        "data": json.dumps(charts, separators=(",", ":")).replace("</", "<\\/"),
    }
    page = (SITE / "template.html").read_text(encoding="utf-8")
    for key, value in fill.items():
        page = page.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{\w+\}\}", page)
    if leftover:
        raise SystemExit(f"Template placeholders left unfilled: {leftover}")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    for name in ("style.css", "app.js"):
        shutil.copy(SITE / name, out / name)
    shutil.copytree(SITE / "img", out / "img")
    shutil.copy(RESULTS / "temperature_sensitivity.png", out / "img" / "temperature_sensitivity.png")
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
    from pathlib import Path
    build(Path(args.out))


if __name__ == "__main__":
    main()
