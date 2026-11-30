"""The tools Claude can call while writing the brief. Each returns JSON text.

The fact sheet already holds the headline numbers. The tools let the agent dig further when it
judges that useful: how similar past days turned out, what NWS forecasters are watching, the
shape of the day hour by hour, and one city's weather.
"""
import json

import pandas as pd

from ..config import TZ
from ..live import day_hours
from . import analogs
from .facts import CITY_NAMES, gw, hour_label

CITY_KEYS = {name: key for key, name in CITY_NAMES.items()}


def _schema(properties, required):
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


TOOLS = [{**tool, "strict": True} for tool in [
    {
        "name": "find_similar_days",
        "description": (
            "Find the past days most like tomorrow (same kind of day, similar forecast high and low "
            "temperatures, same time of year) and show how their demand peaked, how far above their own "
            "baseline week, and, where a backtest exists, how far off Loadline's forecast was. Use it to "
            "judge whether tomorrow's forecast looks too high or too low."),
        "input_schema": _schema({"count": {"type": "integer", "description": "How many days to return, 3 to 8."}},
                                ["count"]),
    },
    {
        "name": "search_forecast_discussions",
        "description": (
            "Search the latest National Weather Service forecast discussions from the Dallas/Fort Worth "
            "(FWD), Houston/Galveston (HGX) and Austin/San Antonio (EWX) offices, issued before the "
            "forecast deadline. Returns the best-matching passages with office, issue time and section. "
            "Use it for fronts and their timing, heat or cold concerns, storms, and forecaster confidence."),
        "input_schema": _schema({
            "query": {"type": "string", "description": "What to look for, in plain words, e.g. 'cold front timing'."},
            "office": {"type": "string", "enum": ["any", "FWD", "HGX", "EWX"],
                       "description": "Limit the search to one office, or 'any'."},
        }, ["query", "office"]),
    },
    {
        "name": "get_hourly_forecast",
        "description": ("Loadline's forecast for every hour of tomorrow (Central time), with the Texas "
                        "temperature forecast for each hour. Use it to describe the shape of the day."),
        "input_schema": _schema({}, []),
    },
    {
        "name": "get_city_weather",
        "description": "Tomorrow's hourly temperature and dew point forecast for one city, with its high and low.",
        "input_schema": _schema({"city": {"type": "string", "enum": list(CITY_KEYS)}}, ["city"]),
    },
]]


class Toolbox:
    def __init__(self, day, forecast, rows, daily, backtest, library, facts):
        self.day, self.forecast, self.rows, self.daily = pd.Timestamp(day), forecast, rows, daily
        self.backtest, self.library, self.facts = backtest, library, facts
        self.target = rows.loc[day_hours(self.day)]

    def run(self, name, arguments):
        """Returns (text, failed). A failure goes back to the model as an error result, not an exception."""
        handler = getattr(self, name, None) if name in {t["name"] for t in TOOLS} else None
        if handler is None:
            return f"Error: there is no tool named {name}.", True
        try:
            return json.dumps(handler(**arguments), ensure_ascii=False), False
        except Exception as error:
            return f"Error: {error}", True

    def find_similar_days(self, count):
        return analogs.similar_days(
            self.day, self.daily, self.backtest, count=max(3, min(8, int(count))),
            forecast_peak_vs_baseline_pct=self.facts["loadline_forecast"]["peak_vs_its_baseline_week_pct"])

    def search_forecast_discussions(self, query, office):
        results = self.library.search(query, office=office)
        if not results:
            return {"results": [], "note": "no forecast discussions were available before the deadline"}
        return {"search_method": self.library.method, "results": results}

    def get_hourly_forecast(self):
        hours = []
        for hour in self.forecast["hours"]:
            stamp = pd.Timestamp(hour["hour_end_utc"])
            hours.append({"hour": hour_label(pd.Timestamp(hour["hour_end_central"])),
                          "loadline_gw": gw(hour["loadline_mw"]),
                          "texas_temp_f": int(round(self.target.loc[stamp, "texas_temp"]))})
        return {"day": str(self.day.date()), "hours": hours}

    def get_city_weather(self, city):
        key = CITY_KEYS[city]
        hours = [{"hour": hour_label(stamp.tz_convert(TZ)), "temp_f": int(round(row[f"{key}_temp"])),
                  "dew_point_f": int(round(row[f"{key}_dew"]))} for stamp, row in self.target.iterrows()]
        return {"city": city, "day": str(self.day.date()),
                "high_f": max(h["temp_f"] for h in hours), "low_f": min(h["temp_f"] for h in hours),
                "hours": hours}
