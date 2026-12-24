"""The 30-question exam: did the desk find the right rules, and refuse when it should?

A pass means: every needed section is in the passages handed to the AI, or, when there is no
answer this user may see, the desk says "not found". It does not test the wording of an answer;
exam/claude_exam.py does that.
"""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
from desk.traced import traced_ask

HERE = Path(__file__).parent
QUESTIONS = json.loads((HERE / "questions30.json").read_text(encoding="utf-8"))


def judge(x: dict, t: dict) -> dict:
    got = [p["section"] for p in t["passages"]]
    leak = [b for b in x.get("must_not", []) if any(s.startswith(b + " ") for s in got)]
    missing = [w for w in x["want"] if w not in got]
    ok = not leak and (not missing if x["want"] else not t["found"])
    c = t.get("check")
    if c and c["status"] == "unchecked": ok, stage, why = False, "Second check", f"couldn't be done: {c['reason']}"
    elif ok: stage, why = "", ""
    elif leak: stage, why = "Access filter", f"showed {', '.join(leak)}"
    elif c and not x["want"]: stage, why = "Second check", f"accepted passages that don't answer it: {c['reason']}"
    elif c and all(w in t["before_check"] for w in missing): stage, why = "Second check", f"left out {', '.join(missing)}: {c['reason']}"
    elif c and not any(w in t["hidden"] for w in missing) and any(w not in t["before_check"] for w in missing): stage, why = "Ranking", "; ".join(f"{w} came {ord_(t['ranks'].get(w))}, only the top {t['k']} are kept" for w in missing if w not in t["before_check"])
    elif not x["want"]: stage, why = "Not-found check", f"should have said 'not found'. Best match scored {t['best']:.3f}, above the {t['cutoff']:.2f} minimum" if t["best"] is not None else "should have said 'not found'"
    elif any(w in t["hidden"] for w in missing): stage, why = "Access filter", f"hid {missing[0]}: {t['hidden'][missing[0]]}"
    elif not t["found"]: stage, why = "Not-found check", "said 'not found', but the rule exists" + (f". Best match scored {t['best']:.3f}, below the {t['cutoff']:.2f} minimum" if t["best"] is not None else "")
    else: stage, why = "Ranking", "; ".join(f"{w} came {ord_(t['ranks'].get(w))}, only the top {t['k']} are kept" for w in missing)
    return {**x, "pass": ok, "leak": bool(leak), "got": got, "stage": stage, "why": why, "trace": t}


def ord_(n):
    if not n: return "nowhere"
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def summary(engine, k, cutoff, rows) -> dict:
    ms = sorted(r["trace"]["ms"] for r in rows); kinds = {}
    for r in rows: a = kinds.setdefault(r["kind"], [0, 0]); a[0] += r["pass"]; a[1] += 1
    return {"engine": engine, "k": k, "cutoff": cutoff, "score": sum(r["pass"] for r in rows), "of": len(rows), "leaks": sum(r["leak"] for r in rows),
            "kinds": kinds, "second_check": False, "stages": dict(Counter(r["stage"] for r in rows if not r["pass"])),
            "median_ms": ms[len(ms) // 2], "slow_ms": ms[int(len(ms) * .95)], "rows": rows}


def run(lib, k=3, cutoff=None, questions=None) -> dict:
    traced_ask(lib, "warm up", "sam", log=False)          # so the first question isn't charged for start-up
    rows = [judge(x, traced_ask(lib, x["q"], x["user"], k, cutoff)) for x in questions or QUESTIONS]
    return summary(lib.name, k, rows[0]["trace"]["cutoff"], rows)


def show(r: dict):
    print(f"\n{r['engine']}, top {r['k']}: {r['score']} of {r['of']} right, {r['leaks']} leaks, typical {r['median_ms']:.0f} ms, slow {r['slow_ms']:.0f} ms")
    for k, (a, b) in r["kinds"].items(): print(f"  {k:20}{a} of {b}")
    for x in r["rows"]:
        if not x["pass"]: print(f"  FAIL {x['id']} [{x['user']}] {x['q']}\n       {x['stage']}: {x['why']}")
