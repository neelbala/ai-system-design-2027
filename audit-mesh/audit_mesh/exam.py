"""Marks an audit against the answer key. Steps 3 and 4 will be marked the same way, so the results can be compared."""
from __future__ import annotations
from .rules import Finding


def mark(findings: list[Finding], key: list[dict]) -> dict:
    want = {(k["order"], rule): (verdict, k) for k in key for rule, verdict in k["answers"].items()}
    got = {v: {(f.order, f.rule) for f in findings if f.verdict == v} for v in ("breach", "unclear", "to read")}
    breaches = {p for p, (v, _) in want.items() if v == "breach"}; unsure = {p for p, (v, _) in want.items() if v == "unclear"}
    missed = breaches - got["breach"]
    name = lambda p: {"order": p[0], "rule": p[1], "name": want[p][1]["name"]} if p in want else {"order": p[0], "rule": p[1], "name": "ordinary order"}
    show = lambda pairs: [name(p) for p in sorted(pairs)]
    return {
        "breaches": len(breaches), "found": len(breaches & got["breach"]), "false_alarms": show(got["breach"] - breaches),
        "unclear": len(unsure), "unclear_found": len(unsure & got["unclear"]), "unclear_extra": show(got["unclear"] - unsure),
        "texts_to_read": sum(f.verdict == "to read" for f in findings),
        "missed_but_waiting_to_be_read": show(missed & got["to read"]),
        "missed_silently": show((missed - got["to read"] - got["unclear"]) | (unsure - got["unclear"] - got["breach"])),
    }


def mark_fresh(cases: list[dict], answers: list[dict]) -> dict:
    """Marks single texts. Expected answers are followed, broken or unclear."""
    pairs = [(c, a["verdict"]) for c, a in zip(cases, answers, strict=True)]
    pick = lambda want, got: [{"name": c["name"], "text": c["text"]} for c, v in pairs if c["expect"] in want and v in got]
    return {"texts": len(pairs), "breaches": sum(c["expect"] == "broken" for c, _ in pairs), "found": len(pick(["broken"], ["broken"])),
            "false_alarms": pick(["followed", "unclear"], ["broken"]), "missed_silently": pick(["broken", "unclear"], ["followed"]),
            "sent_to_a_person": sum(v == "unclear" for _, v in pairs), "right": sum(c["expect"] == v for c, v in pairs)}


# Set before Claude was first run, so the result can't move the line.
TARGETS = {"missed_silently": 1, "false_alarms": 3, "extra_for_a_person": 8}


def verdict(m: dict, fresh: dict, failed: int) -> str:
    """Both sets together. Missing a breach silently is the worst outcome, so it has the tightest limit."""
    if failed: return f"INCOMPLETE: {failed} texts couldn't be read, so this run doesn't count"
    totals = {"missed_silently": len(m["missed_silently"]) + len(fresh["missed_silently"]), "false_alarms": len(m["false_alarms"]) + len(fresh["false_alarms"]), "extra_for_a_person": len(m["unclear_extra"])}
    over = [f"{k.replace('_', ' ')} {v}, limit {TARGETS[k]}" for k, v in totals.items() if v > TARGETS[k]]
    return "NOT GOOD ENOUGH: " + "; ".join(over) if over else "GOOD ENOUGH for step 3"
