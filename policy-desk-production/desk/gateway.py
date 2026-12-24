"""Stage 5: the one desk every Claude call goes through.

  Route     the small model reads first. A second opinion from the large model after a "no" is possible, but switched off
            in limits.json: on 23 December 2026 it agreed all 21 times, fixed nothing and nearly doubled the cost.
  Backup    if one model fails, use the other. After 3 failures in a row a model is left alone for a minute.
  Budget    a daily limit for the desk and for each person. At 80 percent, second opinions stop. At 100 percent, a person decides.
  Record    every call: who for, which model, how long, what it cost.

Both models come from the same provider through the same sign-in. A real backup would be a second provider.
"""
from __future__ import annotations
import json, threading, time
from datetime import date
from pathlib import Path
from .checker import check
from .claude_cli import call
from .traced import ROOT

SMALL, LARGE = "haiku", "sonnet"
SPEND, LIMITS = ROOT / "results" / "spend.jsonl", Path(__file__).with_name("limits.json")
GUESS = {SMALL: .02, LARGE: .06}          # held back while a call is running, and used if no cost is reported. Deliberately high.
FAILS, REST, SAVE_AT = 3, 60, .8


class Unavailable(RuntimeError): pass     # this model can't be asked right now
class OverBudget(RuntimeError): pass


class Gateway:
    def __init__(self, ask=call, limits: dict | None = None, spend: Path | None = None, clock=time.monotonic, today=lambda: date.today().isoformat(), second_opinion=None, backup=True):
        self.ask, self.file, self.clock, self.today = ask, spend or SPEND, clock, today
        self.limits = limits or json.loads(LIMITS.read_text(encoding="utf-8")); self.backup = backup
        self.second_opinion = self.limits.get("second_opinion", False) if second_opinion is None else second_opinion
        self.source, self.guess = getattr(ask, "source", "claude code"), getattr(ask, "guess", GUESS)       # stage 6: Claude Code or the API
        self.lock, self.held, self.fails, self.rest_until = threading.Lock(), [], {}, {}
        self.rows = []
        if self.file.exists():
            for line in self.file.read_text(encoding="utf-8").splitlines():
                try: r = json.loads(line); r["cost"] = float(r["cost"]); r["day"], r["person"]; self.rows.append(r)
                except (ValueError, KeyError, TypeError): pass

    # ---- money ----
    def used(self, person: str | None = None) -> float:
        day = self.today(); mine = lambda p: person is None or p == person
        return sum(r["cost"] for r in self.rows if r["day"] == day and mine(r["person"])) + sum(c for p, c in self.held if mine(p))

    def share(self, person: str) -> float:
        """How much of the tighter limit is gone, from 0 to 1."""
        return max(self.used() / self.limits["desk_per_day"], self.used(person) / self.limits["person_per_day"])

    # ---- one call ----
    def _call(self, model: str, person: str, prompt: str, path: list) -> str:
        with self.lock:
            if self.rest_until.get(model, 0) > self.clock(): raise Unavailable(f"{model} is resting after repeated failures")
            hold = (person, self.guess[model])
            if self.used() + hold[1] > self.limits["desk_per_day"] + 1e-9: raise OverBudget("the desk's Claude budget for today is used up")
            if self.used(person) + hold[1] > self.limits["person_per_day"] + 1e-9: raise OverBudget("your Claude budget for today is used up")
            self.held.append(hold)
        out = None
        try: out = self.ask(prompt, model, 60); return out["text"]
        except RuntimeError as e: raise Unavailable(f"{model} failed: {e}") from None
        finally:
            with self.lock:
                self.held.remove(hold)
                if out:
                    self.fails[model] = 0; cost = out["cost"] if out["cost"] is not None else self.guess[model]
                    row = {"day": self.today(), "person": person, "model": model, "seconds": round(out["seconds"], 2), "cost": cost, "reported": out["cost"] is not None, "via": self.source, **{k: out[k] for k in ("tokens_in", "tokens_out") if k in out}}
                    self.rows.append(row); path[-1].update(seconds=row["seconds"], cost=cost); self.file.parent.mkdir(parents=True, exist_ok=True)
                    with self.file.open("a", encoding="utf-8") as f: f.write(json.dumps(row) + "\n")
                else:
                    self.fails[model] = self.fails.get(model, 0) + 1
                    if self.fails[model] >= FAILS: self.rest_until[model] = self.clock() + REST; self.fails[model] = FAILS - 1     # after the rest, one more failure rests it again

    def _try(self, model, question, passages, person, save, path) -> dict:
        path.append({"model": model, "seconds": 0, "cost": 0})
        try: v = check(question, passages, lambda p: self._call(model, person, p, path), save, ("" if self.source == "claude code" else self.source + "|") + ("" if model == SMALL else model + "|"))
        except (Unavailable, OverBudget) as e: v = {"status": "unchecked", "reason": str(e), "use": [], "saved": False, "budget": isinstance(e, OverBudget)}
        path[-1].update(status=v["status"], saved=v["saved"]); return v

    # ---- the route ----
    def decide(self, question: str, passages: list[dict], person: str, save=True) -> dict:
        path = []; first = self._try(SMALL, question, passages, person, save, path); v, route = first, SMALL
        if first["status"] == "unchecked" and self.backup and not first.get("budget"):
            v = self._try(LARGE, question, passages, person, save, path); route = f"{LARGE} as backup"
            if v["status"] == "unchecked": v = {**v, "reason": f"{first['reason']}; {v['reason']}"}
        elif first["status"] == "no" and self.second_opinion:
            if self.share(person) >= SAVE_AT: route = f"{SMALL} only, to save budget"
            else:
                second = self._try(LARGE, question, passages, person, save, path)
                if second["status"] == "yes": v, route = second, f"{SMALL} said no, {LARGE} found it"
                elif second["status"] == "no": route = f"{SMALL} and {LARGE} agree"
                else: route = f"{SMALL} only, no second opinion available"      # the "no" stands: that is the safe answer
        return {**v, "saved": all(p["saved"] for p in path), "route": route, "path": path, "first": {k: first[k] for k in ("status", "reason", "use", "saved")}}

    def summary(self) -> dict:
        day = [r for r in self.rows if r["day"] == self.today()]; out = {}
        for r in day:
            for group in (r["model"], r["person"]): a = out.setdefault(group, {"calls": 0, "cost": 0.0, "seconds": []}); a["calls"] += 1; a["cost"] += r["cost"]; a["seconds"].append(r["seconds"])
        return out
