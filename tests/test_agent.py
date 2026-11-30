"""The briefing agent: number checking, forecast-discussion parsing, the workflow, and no peeking.

No test here calls the Claude API. The workflow runs against a fake client that plays back scripted
replies, so the loop, the tool handling and the number checker are tested exactly as they run.
"""
import json
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd

from loadline.agent import analogs, checker, discussions, workflow
from loadline.agent import facts as fact_sheet
from loadline.live import day_hours

from test_no_peeking import DAY, _change_after, _fake_data

# ---------------------------------------------------------------- the number checker

FACTS = {"day_label": "Tuesday, December 1, 2026",
         "loadline_forecast": {"peak_gw": 58.4, "peak_hour": "6–7 p.m."},
         "last_full_day": {"actual_peak_gw": 55.0, "tomorrow_peak_minus_this_peak_gw": 3.4}}


def test_numbers_from_the_facts_pass_and_invented_ones_fail():
    allowed = checker.allowed_numbers(FACTS)
    good = checker.check("**Peak 58.4 GW, 6–7 p.m.** That's 3.4 GW above Sunday's 55 GW.", allowed, [58.4])
    assert good["ok"], good
    bad = checker.check("**Peak 58.4 GW.** That's 6.2% above Sunday.", allowed, [58.4])
    assert not bad["ok"] and [u["number"] for u in bad["unsupported"]] == ["6.2"]


def test_rounding_down_is_allowed_but_the_peak_is_required():
    allowed = checker.allowed_numbers(FACTS)
    assert checker.check("Demand tops out near 58 GW.", allowed)["ok"]
    report = checker.check("Demand tops out near 58 GW.", allowed, required=[58.4])
    assert not report["ok"] and report["missing"] == ["58.4"]
    assert "58.4 GW" in checker.feedback(report)


# ---------------------------------------------------------------- forecast discussions

AFD = """\
FXUS64 KHGX 211125
AFDHGX

Area Forecast Discussion
National Weather Service Houston/Galveston TX
625 AM CDT Tue Jul 21 2026

.KEY MESSAGES...

- Hot conditions persist through the week with the hottest days
  Tuesday and Wednesday.

&&

.DISCUSSION...
Ridging will build over Texas. Highs reach the upper 90s with
heat index values near 110.

&&

.AVIATION...
VFR conditions. Light south winds.

&&

$$
"""


def test_discussions_keep_the_weather_sections_and_drop_aviation():
    items = discussions.passages(AFD, "HGX")
    assert [i["section"] for i in items] == ["KEY MESSAGES", "DISCUSSION"]
    assert items[0]["issued"] == "625 AM CDT Tue Jul 21 2026"
    assert items[1]["text"] == "Ridging will build over Texas. Highs reach the upper 90s with heat index values near 110."
    library = discussions.Library(items, use_embeddings=False)
    assert library.search("heat index", count=1)[0]["section"] == "DISCUSSION"


# ---------------------------------------------------------------- the workflow, with a fake Claude

def _reply(blocks, stop):
    usage = NS(input_tokens=100, output_tokens=20, cache_creation_input_tokens=0, cache_read_input_tokens=80)
    return NS(content=blocks, stop_reason=stop, usage=usage, model="claude-opus-5-5")


class FakeClaude:
    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **request):
        self.requests.append(request)
        return self.replies.pop(0)


class FakeTools:
    def __init__(self):
        self.calls = []

    def run(self, name, arguments):
        self.calls.append(name)
        return json.dumps({"similar_days_average_peak_vs_baseline_week_pct": 12.5}), False


def test_workflow_uses_tools_and_sends_back_a_draft_with_an_invented_number():
    claude = FakeClaude([
        _reply([NS(type="tool_use", id="t1", name="find_similar_days", input={"count": 5})], "tool_use"),
        _reply([NS(type="text", text="**Peak 58.4 GW at 6–7 p.m.** About 9.9 GW above normal.")], "end_turn"),
        _reply([NS(type="text", text="**Peak 58.4 GW at 6–7 p.m.** Similar days ran 12.5% above their week.")], "end_turn"),
    ])
    tools = FakeTools()
    state = workflow.run(claude, tools, FACTS)

    assert state["status"] == "verified" and state["revisions"] == 1 and state["model_calls"] == 3
    assert tools.calls == ["find_similar_days"]
    first = claude.requests[0]
    assert first["model"] == "claude-opus-5-5" and first["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in first["betas"] and "tool_choice" not in first
    assert all(tool["strict"] for tool in first["tools"])
    results = claude.requests[1]["messages"][-1]["content"]   # the tool result went back in one message
    assert results[0]["type"] == "tool_result" and results[0]["tool_use_id"] == "t1"
    assert "9.9" in claude.requests[2]["messages"][-1]["content"]  # the checker's report named the number
    assert state["usage"]["cache_read_input_tokens"] == 240


def test_a_draft_that_keeps_failing_is_not_published():
    bad = _reply([NS(type="text", text="**Peak 58.4 GW.** Up 9.9 GW.")], "end_turn")
    state = workflow.run(FakeClaude([bad, bad, bad]), FakeTools(), FACTS)
    assert state["status"] == "unverified" and state["model_calls"] == 3


# ---------------------------------------------------------------- no peeking

def _forecast(day):
    hours = day_hours(day)
    return {"issued_at_utc": "2026-01-29T16:00:00+00:00", "model": "test",
            "hours": [{"hour_end_utc": h.isoformat(), "hour_end_central": h.tz_convert("America/Chicago").isoformat(),
                       "loadline_mw": 50_000 + 500 * k} for k, h in enumerate(hours)]}


def _context(demand, weather):
    rows = fact_sheet.context_rows(DAY, demand, weather)
    daily = fact_sheet.daily_table(rows)
    sheet = fact_sheet.fact_sheet(DAY, _forecast(DAY), rows, daily)
    similar = analogs.similar_days(DAY, daily, count=5)
    return json.dumps(sheet, sort_keys=True, default=str), json.dumps(similar, sort_keys=True, default=str)


def test_fact_sheet_and_similar_days_ignore_everything_after_day_d_minus_2():
    demand, weather = _fake_data()
    deadline = day_hours(DAY - pd.Timedelta(days=2))[-1]
    assert _context(demand, weather) == _context(*_change_after(demand, weather, deadline))


def test_that_no_peeking_check_would_catch_a_leak():
    demand, weather = _fake_data()
    one_hour_early = day_hours(DAY - pd.Timedelta(days=2))[-2]
    assert _context(demand, weather) != _context(*_change_after(demand, weather, one_hour_early))
