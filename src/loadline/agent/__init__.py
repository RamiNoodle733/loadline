"""The briefing agent: turns tomorrow's forecast into a short, checked, plain-English brief.

facts.py        what is known about day D at issue time (computed by code, never by the model)
analogs.py      the most similar past days and how the forecast did on them
discussions.py  National Weather Service forecast discussions, split into passages and searchable
tools.py        the tools Claude can call, and what each one returns
checker.py      every number in a draft must appear in the facts or a tool result
workflow.py     the LangGraph workflow: write, use tools, check numbers, revise
"""
