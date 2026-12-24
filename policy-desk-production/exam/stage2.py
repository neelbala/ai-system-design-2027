"""Stage 2 exam: does a second check beat a match score?

Three versions answer the same 42 questions, so we can see what each change adds:
  A  stage 1: 3 passages, match score only
  B  5 passages, match score only
  C  5 passages, then Claude reads them
The 12 fresh questions were written before stage 2 was built and never used to shape it. They are the fair test.
"""
from __future__ import annotations
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from desk.checker import KEEP, apply_check
from desk.claude_cli import claude
from . import report
from .run_exam import HERE, QUESTIONS, judge, run as plain_run, show, summary

FRESH = json.loads((HERE / "questions_fresh12.json").read_text(encoding="utf-8"))
ALL = QUESTIONS + FRESH


def run(lib, brain=claude, show_progress=True, save=True) -> dict:
    a, b = plain_run(lib, 3, None, ALL), plain_run(lib, KEEP, None, ALL)
    todo = [r["trace"] for r in b["rows"]]; done = [None] * len(todo)
    # One call on its own first: if Claude isn't set up, stop now instead of failing 41 times.
    first = next(i for i, t in enumerate(todo) if t["found"]); done[first] = apply_check(todo[first], brain, save)
    if done[first]["check"]["status"] == "unchecked": raise RuntimeError(f"The first check failed, so I stopped. {done[first]['check']['reason']}")
    with ThreadPoolExecutor(4) as pool:                # four at a time: a small, polite queue
        rest = [i for i in range(len(todo)) if i != first]
        for n, (i, t) in enumerate(zip(rest, pool.map(lambda i: apply_check(todo[i], brain, save), rest)), 2):
            done[i] = t
            if show_progress: print(f"\r  checked {n} of {len(todo)}", end="", flush=True)
    if show_progress: print()
    c = summary(lib.name, KEEP, b["cutoff"], [judge(x, t) for x, t in zip(ALL, done)]); c["second_check"] = True
    return {"score_only_3": a, "score_only_5": b, "check": c, "errors": sum(bool(t["check"]) and t["check"]["status"] == "unchecked" for t in done),
            "calls": sum(bool(t["check"]) and not t["check"]["saved"] for t in done)}


def table(r: dict) -> list[list]:
    def count(v, keep): rows = [x for x in v["rows"] if keep(x)]; return f"{sum(x['pass'] for x in rows)} of {len(rows)}"
    cols = [r["score_only_3"], r["score_only_5"], r["check"]]; f = lambda x: x["id"][0] == "F"
    return [[name, *(count(v, keep) for v in cols)] for name, keep in (
        ("Original 30", lambda x: not f(x)), ("  has an answer", lambda x: not f(x) and x["want"]), ("  no answer", lambda x: not f(x) and not x["want"]),
        ("Fresh 12 (the fair test)", f), ("  has an answer", lambda x: f(x) and x["want"]), ("  no answer", lambda x: f(x) and not x["want"]))]


def show_all(r: dict):
    show(r["check"]); print(f"\n{'':26}{'3 passages':>12}{'5 passages':>12}{'+ 2nd check':>13}")
    for row in table(r): print(f"{row[0]:26}{row[1]:>12}{row[2]:>12}{row[3]:>13}")
    base = {x["id"]: x["pass"] for x in r["score_only_3"]["rows"]}
    for x in r["check"]["rows"]:
        if x["pass"] != base[x["id"]]: print(f"  {'FIXED ' if x['pass'] else 'BROKEN'} {x['id']} {x['q']}")
    print(f"\nNew Claude calls: {r['calls']}. Failed checks: {r['errors']}.")
    if r["errors"]: print("The score isn't valid until every check succeeds.")


def save(r: dict, folder: Path) -> Path:
    (folder / "stage2.json").write_text(json.dumps({"table": table(r), "calls": r["calls"], "errors": r["errors"], "rows": [{"id": x["id"], "pass": x["pass"], "stage": x["stage"], "why": x["why"]} for x in r["check"]["rows"]]}, indent=1, ensure_ascii=False), encoding="utf-8")
    return report.write(r["check"], folder / "stage2.html", "Policy Desk exam: stage 2")
