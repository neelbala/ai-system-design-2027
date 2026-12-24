"""Stage 4 test: a supply drop lands and everyone asks at once.

What's real: the search (questions are read in advance), the access filter, the queue, the rate limit, the reuse and the threads.
What's a stand-in: Claude. It waits as long as a real check, handles 4 checks at a time and refuses the rest, so no plan usage.
The test plays fast: one Claude check takes 0.5 s here, and the report converts times back using your measured speed.

Traffic, for the length of 20 Claude checks: 3 times what 4 workers can handle, about 240 questions.
  a third   one runaway script, asking something new every time
  the rest  60 planners. 6 in 10 of their questions are the same five popular ones
"""
from __future__ import annotations
import json, random, re, threading, time
from pathlib import Path
from policy_desk.library import USERS
from desk.signin import Who
from desk.traced import traced_ask
from desk.traffic import Busy, Service, Settings, TooFast
from .run_exam import QUESTIONS

FAST, SLOTS, LENGTH, TIMES, PATIENCE = .5, 4, 20, 3, 8        # PATIENCE: people give up after the time of 8 Claude checks
POPULAR = [x["q"] for x in QUESTIONS if x["want"] and x["user"] == "sam"][:5]
OTHERS = [x["q"] for x in QUESTIONS if x["want"] and x["user"] == "sam"][5:]
VERSIONS = [("No protection", "every question goes straight to Claude"), ("Queue", "4 workers, one endless line"),
            ("Queue + reuse", "repeat questions share one answer"), ("Everything", "plus a rate limit and a short line")]


class TestDoor:
    """60 made-up planners. The real sign-in has its own drills; this test is about load."""
    def who(self, s): return Who(s, "planner")


class SlowClaude:
    def __init__(self): self.slots, self.calls, self.refused = threading.Semaphore(SLOTS), 0, 0
    def __call__(self, prompt):
        if not self.slots.acquire(blocking=False): self.refused += 1; raise RuntimeError("too many requests")
        try:
            self.calls += 1; time.sleep(FAST)
            return json.dumps({"answered": True, "evidence": [{"passage": 1, "quote": re.search(r"^1\. \[.+?\] (.{20})", prompt, re.M)[1]}], "reason": "stand-in"})
        finally: self.slots.release()


def traffic(seed=7):
    r = random.Random(seed); n = int(TIMES * SLOTS * LENGTH); out = []
    for i in range(n):
        at = r.uniform(0, LENGTH * FAST)
        if i % 3 == 0: out.append((at, "script", f"For order SO-{8000 + i}: {r.choice(OTHERS)}"))
        else: out.append((at, f"planner-{r.randrange(60)}", r.choice(POPULAR) if r.random() < .6 else f"For order SO-{8000 + i}: {r.choice(OTHERS)}"))
    return sorted(out)


def play(lib, version: int, seconds: float) -> dict:
    """seconds: how long a real Claude check takes. The clock is sped up to match."""
    brain, speed, rows = SlowClaude(), seconds / FAST, []; clock = lambda: time.monotonic() * speed
    s = [Settings(workers=TIMES * SLOTS * LENGTH, line=None, reuse=False, burst=None, patience=None), Settings(line=None, reuse=False, burst=None, patience=None),
         Settings(line=None, burst=None, patience=None), Settings(patience=PATIENCE * seconds)][version]
    plan = traffic()
    for who in {w for _, w, _ in plan}: USERS[who] = {"role": "planner", "groups": {"all"}}
    svc = Service(TestDoor(), lib, brain, s, clock, save=False, record=False); start = time.monotonic(); line = []
    for at, who, q in plan:
        time.sleep(max(0, start + at - time.monotonic())); line.append((round(at / FAST, 2), svc.q.qsize())); row = {"who": who, "at": time.monotonic()}; rows.append(row)
        def done(f, row=row): row["end"] = time.monotonic(); e = f.exception(); row["how"] = "busy" if isinstance(e, Busy) else "failed" if e or (f.result()["check"] or {}).get("status") == "unchecked" else "answered"
        try: svc.submit(q, who).add_done_callback(done)
        except (TooFast, Busy) as e: row.update(end=time.monotonic(), how="too fast" if isinstance(e, TooFast) else "busy")
    stop = time.monotonic() + 60
    while any("how" not in r for r in rows) and time.monotonic() < stop:
        line.append((round((time.monotonic() - start) / FAST, 2), svc.q.qsize())); time.sleep(FAST / 4)
    threading.Thread(target=svc.close, daemon=True).start()
    for who in {w for _, w, _ in plan}: USERS.pop(who, None)
    for r in rows:
        r["wait"] = (r.get("end", stop) - r["at"]) / FAST; r.setdefault("how", "failed")
        if r["how"] == "answered" and r["wait"] > PATIENCE: r["how"] = "gave up"
    def tell(rs):
        w = sorted(r["wait"] * seconds for r in rs if r["how"] == "answered")
        return {"asked": len(rs), **{h: sum(r["how"] == h for r in rs) for h in ("answered", "gave up", "failed", "busy", "too fast")}, "typical": w[len(w) // 2] if w else None, "slow": w[int(len(w) * .95)] if w else None}
    return {"name": VERSIONS[version][0], "what": VERSIONS[version][1], "planners": tell([r for r in rows if r["who"] != "script"]), "script": tell([r for r in rows if r["who"] == "script"]), "calls": brain.calls, "longest_line": max(n for _, n in line), "line": line}


def measured(folder: Path) -> tuple[float, bool]:
    try: return float(json.loads((folder / "claude_speed.json").read_text(encoding="utf-8"))["typical"]), True
    except (OSError, ValueError, KeyError, TypeError): return 5.0, False


def measure(lib, brain=None) -> dict:
    """Three real checks, one after another."""
    from desk.checker import check
    from desk.claude_cli import claude
    out = []
    for q in POPULAR[:3]:
        p = traced_ask(lib, q, "sam", 5, log=False)["passages"]; a = time.perf_counter(); check(q, p, brain or claude, save=False); out.append(round(time.perf_counter() - a, 2)); print(f"  {out[-1]:.1f} s  {q}")
    return {"seconds": out, "typical": sorted(out)[1]}


def page(r: dict, out: Path) -> Path:
    out.write_text((Path(__file__).parent / "spike_template.html").read_text(encoding="utf-8").replace("/*DATA*/null", json.dumps(r).replace("<", "\\u003c")), encoding="utf-8"); return out


def run(lib, folder: Path, show=True) -> dict:
    sec, real = measured(folder)
    if hasattr(lib, "best_similarity"):         # read the questions beforehand, or the fast clock would exaggerate that step
        from policy_desk.smart_library import embed_texts
        embed_texts([q for _, _, q in traffic()])
    out = {"seconds": sec, "measured": real, "patience": PATIENCE * sec, "versions": []}
    for v in range(4):
        if show: print(f"  playing {v + 1} of 4: {VERSIONS[v][0]}...", flush=True)
        out["versions"].append(play(lib, v, sec))
    if show:
        print(f"\nOne Claude check takes {sec:.1f} s ({'measured on this PC' if real else 'assumed; menu 13 measures yours'}). Planners give up after {PATIENCE * sec:.0f} s.\n")
        print(f"{'160 planner questions':24}{'Answered':>9}{'Gave up':>9}{'Failed':>8}{'Told busy':>11}{'Typical wait':>14}{'Slow wait':>11}{'Claude calls':>14}")
        for v in out["versions"]:
            p = v["planners"]; f = lambda x: "-" if x is None else f"{x:.0f} s"
            print(f"{v['name']:24}{p['answered']:>9}{p['gave up']:>9}{p['failed']:>8}{p['busy'] + p['too fast']:>11}{f(p['typical']):>14}{f(p['slow']):>11}{v['calls']:>14}")
        s = out["versions"][3]["script"]; print(f"\nThe runaway script asked {s['asked']} times. With everything on, {s['too fast']} were stopped by the rate limit.")
    return out
