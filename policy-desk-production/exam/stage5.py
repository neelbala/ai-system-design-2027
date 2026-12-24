"""Stage 5 exam: does a second opinion from the large model rescue wrong refusals, without causing wrong answers?

The small model's own verdict is kept from the same run, so both columns come from the same calls.
The 12 newest questions were written before the gateway was built or run. They are the fair test.
"""
from __future__ import annotations
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from desk.checker import KEEP, apply_check
from desk.gateway import LARGE, SMALL, Gateway
from desk.traced import traced_ask
from . import report
from .run_exam import HERE, judge, summary
from .stage2 import ALL

NEW = json.loads((HERE / "questions_new12.json").read_text(encoding="utf-8"))
EVERY = ALL + NEW
CAP = 2.00


def small_only(t: dict) -> dict:
    """What the desk would have said with the small model alone."""
    c = t["check"]
    if not c: return t
    f = c["first"]; found = f["status"] == "yes"
    return {**t, "found": found, "check": {**f, "path": c["path"][:1]}, "passages": [t["all_passages"][i] for i in f["use"]]}


def run(lib, gateway: Gateway | None = None, show_progress=True, save=True, cap=None) -> dict:
    g = gateway or Gateway(limits={"desk_per_day": 10**6, "person_per_day": 10**6}, second_opinion=True); start = len(g.rows)
    g.limits = {"desk_per_day": 10**6, "person_per_day": g.used("exam") + (CAP if cap is None else cap)}      # this run stops at $2, whatever else happened today
    traced_ask(lib, "warm up", "sam", log=False)
    def one(x):
        t = traced_ask(lib, x["q"], x["user"], KEEP, log=False); return t
    base = [one(x) for x in EVERY]
    def ask(t):      # charged to "exam", but the access rights are still each user's own: the search above already applied them
        return {**apply_check({**t, "user": "exam"}, g, save), "user": t["user"], "all_passages": t["passages"]}
    done = [None] * len(base); first = next(i for i, t in enumerate(base) if t["found"]); done[first] = ask(base[first])
    if done[first]["check"]["status"] == "unchecked": raise RuntimeError(f"The first check failed, so I stopped. {done[first]['check']['reason']}")
    with ThreadPoolExecutor(4) as pool:
        rest = [i for i in range(len(base)) if i != first]
        for n, (i, t) in enumerate(zip(rest, pool.map(lambda i: ask(base[i]), rest)), 2):
            done[i] = t
            if show_progress: print(f"\r  checked {n} of {len(base)}", end="", flush=True)
    if show_progress: print()
    views = [summary(lib.name, KEEP, base[0]["cutoff"], [judge(x, f(t)) for x, t in zip(EVERY, done)]) for f in (small_only, lambda t: t)]
    for v in views: v["second_check"] = True
    calls = {m: [r for r in g.rows[start:] if r["model"] == m] for m in (SMALL, LARGE)}
    return {"small": views[0], "gateway": views[1], "errors": sum(bool(t["check"]) and t["check"]["status"] == "unchecked" for t in done),
            "no_second": sum(bool(t["check"]) and ("no second opinion" in t["check"]["route"] or "save budget" in t["check"]["route"]) for t in done),
            "asked": {m: sum(any(p["model"] == m for p in t["check"]["path"]) for t in done if t["check"]) for m in (SMALL, LARGE)}, "rescued": [x["id"] for x, t in zip(EVERY, done) if t["check"] and "found it" in t["check"]["route"]],
            "calls": {m: {"n": len(c), "cost": sum(r["cost"] for r in c), "typical": sorted(r["seconds"] for r in c)[len(c) // 2] if c else None, "reported": all(r["reported"] for r in c)} for m, c in calls.items()}}


def table(r: dict) -> list[list]:
    def count(v, keep): rows = [x for x in v["rows"] if keep(x)]; return f"{sum(x['pass'] for x in rows)} of {len(rows)}"
    n = lambda x: x["id"][0] == "G"
    return [[name, count(r["small"], keep), count(r["gateway"], keep)] for name, keep in (
        ("Earlier 42", lambda x: not n(x)), ("  has an answer", lambda x: not n(x) and x["want"]), ("  no answer", lambda x: not n(x) and not x["want"]),
        ("New 12 (the fair test)", n), ("  has an answer", lambda x: n(x) and x["want"]), ("  no answer", lambda x: n(x) and not x["want"]))]


def show_all(r: dict):
    print(f"\n{'':26}{'Small only':>12}{'Gateway':>12}")
    for a, b, c in table(r): print(f"{a:26}{b:>12}{c:>12}")
    before = {x["id"]: x["pass"] for x in r["small"]["rows"]}; print()
    for x in r["gateway"]["rows"]:
        if x["pass"] != before[x["id"]]: print(f"  {'FIXED ' if x['pass'] else 'BROKEN'} {x['id']} {x['q']}")
    for x in r["gateway"]["rows"]:
        if not x["pass"]: print(f"  FAIL   {x['id']} {x['q']}\n         {x['stage']}: {x['why']}")
    print()
    for m, c in r["calls"].items():
        if c["n"]: print(f"  {m:8}{c['n']:3} new calls, typical {c['typical']:.1f} s, ${c['cost']:.4f} in total, ${c['cost'] / c['n']:.4f} each{'' if c['reported'] else ' (some costs are guesses)'}")
        else: print(f"  {m:8}  0 new calls")
    print(f"\nRestricted documents shown: {r['gateway']['leaks']}. Failed checks: {r['errors']}. Missing second opinions: {r['no_second']}.")
    if r["errors"] or r["no_second"]: print("The score isn't final until both are 0. Run it again to finish; completed checks are saved.")


def save(r: dict, folder: Path) -> Path:
    (folder / "stage5.json").write_text(json.dumps({"table": table(r), **{k: r[k] for k in ("calls", "errors", "no_second", "rescued")},
        "rows": [{"id": x["id"], "pass": x["pass"], "stage": x["stage"], "why": x["why"], "route": (x["trace"]["check"] or {}).get("route")} for x in r["gateway"]["rows"]]}, indent=1, ensure_ascii=False), encoding="utf-8")
    return report.write(r["gateway"], folder / "stage5.html", "Policy Desk exam: stage 5")
