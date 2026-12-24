"""Stage 5 drills: what happens when a model fails or the money runs out? No Claude calls; both models are stand-ins."""
from __future__ import annotations
import json, re, tempfile, time
from pathlib import Path
from desk.gateway import LARGE, REST, SMALL, Gateway
from desk.traced import traced_ask
from desk.checker import KEEP, apply_check
from .run_exam import QUESTIONS

ASK = [x for x in QUESTIONS if x["want"]][:20]
YES = lambda p: json.dumps({"answered": True, "evidence": [{"passage": 1, "quote": re.search(r"^1\. \[.+?\] (.{20})", p, re.M)[1]}], "reason": "stand-in"})


class Models:
    def __init__(self, down=(), cost=.01, reply=YES): self.down, self.cost, self.reply, self.calls = set(down), cost, reply, {SMALL: 0, LARGE: 0}
    def __call__(self, prompt, model, timeout):
        self.calls[model] += 1
        if model in self.down: raise RuntimeError("no reply")
        return {"text": self.reply(prompt), "seconds": 1.0, "cost": self.cost}


def ask_all(lib, g, person="sam", n=20):
    out = [apply_check({**traced_ask(lib, x["q"], x["user"], KEEP, log=False), "user": person}, g, save=False)["check"] for x in ASK[:n]]
    return {s: sum(v["status"] == s for v in out) for s in ("yes", "no", "unchecked")}


def run(lib, show=True) -> list[dict]:
    rows, big = [], {"desk_per_day": 100, "person_per_day": 100}
    with tempfile.TemporaryDirectory() as d:
        new = lambda m, i, **k: Gateway(m, k.pop("limits", big), Path(d) / f"{i}.jsonl", second_opinion=True, **k)
        def add(name, got, good, note): rows.append({"drill": name, **got, "good": bool(good), "note": note})
        m = Models([SMALL]); r = ask_all(lib, new(m, 1, backup=False)); add("Small model down, no gateway", r, False, f"{m.calls[SMALL]} calls to a dead model" if r["unchecked"] != 20 else "every question lands on a person")
        m = Models([SMALL]); r = ask_all(lib, new(m, 2)); add("Small model down", r, r["yes"] == 20 and m.calls[SMALL] <= 4, f"the large model took over; the dead one was tried only {m.calls[SMALL]} times")
        now = [0.0]; m = Models([SMALL]); g = new(m, 3, clock=lambda: now[0]); ask_all(lib, g, n=5); m.down.clear(); now[0] = REST + 1; before = m.calls[LARGE]; r = ask_all(lib, g)
        add("Small model comes back", r, m.calls[LARGE] == before and r["yes"] == 20, "after a minute's rest it is used again")
        m = Models([SMALL, LARGE]); r = ask_all(lib, new(m, 4)); add("Both models down", r, r["yes"] == 0 and sum(m.calls.values()) <= 6, f"nothing is guessed; only {sum(m.calls.values())} calls were wasted")
        m = Models(cost=.05); g = new(m, 5, limits={"desk_per_day": 10, "person_per_day": .30}); r = ask_all(lib, g); spent = g.used("sam"); other = ask_all(lib, g, "maya", 2)
        add("One person overspends", r, spent <= .3001 and other["yes"] == 2, f"stopped at ${spent:.2f} of $0.30; a colleague could still ask")
        m = Models(cost=.05, reply=lambda p: json.dumps({"answered": False, "evidence": [], "reason": "stand-in"})); g = new(m, 6, limits={"desk_per_day": 10, "person_per_day": 1}); r = ask_all(lib, g, n=14)
        add("Budget nearly used", r, m.calls[LARGE] < m.calls[SMALL], f"second opinions stopped first: {m.calls[LARGE]} large and {m.calls[SMALL]} small calls")
    if show:
        print(f"\n{'Drill':32}{'Answered':>9}{'Refused':>9}{'To a person':>13}   What happened")
        for x in rows: print(f"{x['drill']:32}{x['yes']:>9}{x['no']:>9}{x['unchecked']:>13}   {'' if x['good'] or 'no gateway' in x['drill'] else 'PROBLEM: '}{x['note']}")
    return rows
