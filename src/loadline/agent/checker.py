"""Every number in a brief must come from the fact sheet or a tool result.

The model writes the words; code supplies the numbers. Before a brief is published, every number in
it is matched against the numbers the agent was given (rounding to fewer decimals is allowed:
58.4 may be written 58). Anything unmatched goes back to the model with the reason, and a brief
that still fails after the allowed revisions is published without its narrative.
"""
import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def canonical(token):
    token = str(token).replace(",", "").rstrip(".")
    try:
        return format(Decimal(token).normalize(), "f")
    except InvalidOperation:
        return None


def allowed_numbers(*sources):
    """Every number that appears in the sources, plus each one rounded to 0 and 1 decimals."""
    allowed = set()
    for source in sources:
        text = source if isinstance(source, str) else json.dumps(source, ensure_ascii=False)
        for token in NUMBER.findall(text):
            value = canonical(token)
            if value is None:
                continue
            allowed.add(value)
            number = Decimal(value)
            for places in ("1", "0.1"):
                allowed.add(format(number.quantize(Decimal(places), rounding=ROUND_HALF_UP).normalize(), "f"))
    return allowed


def check(text, allowed, required=()):
    """{"ok", "numbers_checked", "unsupported": [{"number", "context"}], "missing": [...]}"""
    found, unsupported = [], []
    for match in NUMBER.finditer(text):
        value = canonical(match.group())
        if value is None:
            continue
        found.append(value)
        if value not in allowed:
            start, end = max(0, match.start() - 50), min(len(text), match.end() + 50)
            unsupported.append({"number": match.group().rstrip(".,"),
                                "context": " ".join(text[start:end].split())})
    missing = [str(r) for r in required if canonical(r) not in found]
    return {"ok": not unsupported and not missing, "numbers_checked": len(found),
            "unsupported": unsupported, "missing": missing}


def feedback(report):
    """The message that sends a failed draft back to the model."""
    lines = ["The number check failed, so this draft can't be published."]
    for item in report["unsupported"]:
        lines.append(f'- {item["number"]} isn\'t in the fact sheet or any tool result (in: "...{item["context"]}...")')
    for value in report["missing"]:
        lines.append(f"- The brief must state tomorrow's forecast peak, {value} GW.")
    lines.append("Rewrite the whole brief. Use only numbers from the fact sheet and tool results, written the same "
                 "way. If a comparison you want isn't provided, describe it in words instead of with a number.")
    return "\n".join(lines)
