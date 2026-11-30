"""The briefing workflow, as a LangGraph state graph.

    START -> write --tool calls--> tools -> write
               |
             draft
               v
             check --a number isn't backed by the data--> write (with the checker's report)
               |
             passes, or out of revisions
               v
              END

`write` calls Claude with the fact sheet and the tools. `tools` runs every tool call in the reply
and returns all the results in one message. `check` holds the draft to the number rule.
"""
import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..config import AGENT_EFFORT, AGENT_MAX_MODEL_CALLS, AGENT_MAX_REVISIONS, AGENT_MODEL
from . import checker
from .tools import TOOLS

SYSTEM_PROMPT = """\
You write Loadline's daily brief: a short note, in plain English, for people who run power plants in \
Texas, about tomorrow's electricity demand on the ERCOT grid. Loadline is an independent forecasting \
project, not ERCOT, so never present the brief as official.

You get a fact sheet with Loadline's forecast for tomorrow, recent actual demand, the weather forecast \
and Loadline's track record. Tools let you check how similar past days turned out and what National \
Weather Service forecasters are saying. Use them when they would change what you tell the reader: \
check similar days before saying how much to trust the forecast, and check the forecast discussions \
before saying anything about fronts, storms, heat or cold.

The number rule: every number you write must appear in the fact sheet or in a tool result, written the \
same way (rounding to fewer decimals is fine). Never calculate a new number: no differences, sums, \
percentages or unit conversions. If a comparison you want isn't provided, say it in words. A program \
checks every number before the brief is published and sends back any draft that breaks the rule.

Write:
- one bold headline line with tomorrow's forecast peak in GW and the hour it happens (Central time)
- three to five short bullets: what drives the day, how it compares with recent days, how much to \
trust the forecast and why, and the hours worth watching
- a last line starting "Sources:" that names the forecast discussions you used, by office and issue time

Keep it under 170 words. Use GW for demand and °F for temperature. Be direct: if tomorrow looks \
ordinary, say so rather than inventing drama."""


class BriefState(TypedDict, total=False):
    facts: dict
    messages: list
    tool_log: list
    pending: list
    draft: str
    report: dict
    revisions: int
    model_calls: int
    status: str
    usage: dict
    served_by: str


def _add_usage(total, usage):
    total = dict(total)
    for field in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        total[field] = total.get(field, 0) + (getattr(usage, field, None) or 0)
    return total


def opening_message(facts):
    return (f"Write the brief for {facts['day_label']}. Here is the fact sheet.\n\n"
            f"<fact_sheet>\n{json.dumps(facts, indent=1, ensure_ascii=False)}\n</fact_sheet>")


def build(client, toolbox, model=AGENT_MODEL, effort=AGENT_EFFORT):
    def write(state):
        if state["model_calls"] >= AGENT_MAX_MODEL_CALLS:
            return {"status": "stopped: too many model calls"}
        response = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if a safety classifier declines, the API retries on its recommended model
            output_config={"effort": effort},
            cache_control={"type": "ephemeral"},  # the fact sheet and tool results are re-sent every turn
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=state["messages"],
        )
        update = {
            # the reply goes back unchanged, thinking blocks included, as the API requires in tool loops
            "messages": state["messages"] + [{"role": "assistant", "content": response.content}],
            "model_calls": state["model_calls"] + 1,
            "usage": _add_usage(state["usage"], response.usage),
            "pending": [block for block in response.content if block.type == "tool_use"],
            "served_by": response.model,
        }
        if response.stop_reason == "tool_use":
            return {**update, "status": "tools"}
        if response.stop_reason == "end_turn":
            text = "\n".join(block.text for block in response.content if block.type == "text").strip()
            return {**update, "draft": text, "status": "drafted"}
        if response.stop_reason == "pause_turn":
            return {**update, "status": "paused"}
        return {**update, "status": f"stopped: {response.stop_reason}"}

    def tools(state):
        results, log = [], list(state["tool_log"])
        for block in state["pending"]:
            output, failed = toolbox.run(block.name, block.input)
            result = {"type": "tool_result", "tool_use_id": block.id, "content": output}
            if failed:
                result["is_error"] = True
            results.append(result)
            log.append({"tool": block.name, "input": block.input, "output": output, "failed": failed})
        # every result goes back in one message, so parallel tool calls stay parallel
        return {"messages": state["messages"] + [{"role": "user", "content": results}],
                "tool_log": log, "pending": [], "status": "tools done"}

    def check(state):
        sources = [state["facts"]] + [t["output"] for t in state["tool_log"] if not t["failed"]]
        report = checker.check(state["draft"], checker.allowed_numbers(*sources),
                               required=[state["facts"]["loadline_forecast"]["peak_gw"]])
        if report["ok"]:
            return {"report": report, "status": "verified"}
        if state["revisions"] >= AGENT_MAX_REVISIONS:
            return {"report": report, "status": "unverified"}
        return {"report": report, "revisions": state["revisions"] + 1, "status": "revise",
                "messages": state["messages"] + [{"role": "user", "content": checker.feedback(report)}]}

    graph = StateGraph(BriefState)
    graph.add_node("write", write)
    graph.add_node("tools", tools)
    graph.add_node("check", check)
    graph.add_edge(START, "write")
    graph.add_conditional_edges("write", _after_write, {"tool calls": "tools", "draft": "check",
                                                        "paused": "write", "stopped": END})
    graph.add_edge("tools", "write")
    graph.add_conditional_edges("check", _after_check, {"revise": "write", "done": END})
    return graph.compile()


def _after_write(state):
    return {"tools": "tool calls", "drafted": "draft", "paused": "paused"}.get(state["status"], "stopped")


def _after_check(state):
    return "revise" if state["status"] == "revise" else "done"


def run(client, toolbox, facts, **options):
    app = build(client, toolbox, **options)
    start = {"facts": facts, "messages": [{"role": "user", "content": opening_message(facts)}],
             "tool_log": [], "pending": [], "draft": "", "report": {}, "revisions": 0,
             "model_calls": 0, "status": "start", "usage": {}, "served_by": ""}
    return app.invoke(start, config={"recursion_limit": 80})
