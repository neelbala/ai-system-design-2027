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
