"""Promise flow (LangGraph): can this order be promised below safety stock?

    check_data -> find_policy -> decide -> approval_gate -> commit
         \\____________\\____________\\__________\\-> stop

guards=True is the real design. guards=False switches the safeguards off, so the
red team can show what each one is for.
"""
from __future__ import annotations
import hashlib, json, math, re
from typing import Any, TypedDict
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from .library import USERS, Library
from .smart_library import open_library

QUESTION = "promise an order using safety stock, percent of safety stock remains, approval"


class Case(TypedDict, total=False):
    order: dict; policy: dict | None; remaining: float; outcome: str; why: str; approver: str; log: list[str]


def fingerprint(order: dict, policy: dict | None) -> str:
    """Changes if the order, quantity, stock or policy changes, so an old approval can't be reused."""
    facts = [order.get(k) for k in ("id", "qty", "on_hand", "safety_stock", "requester")] + [(policy or {}).get("cite")]
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()[:12]


class PromiseDesk:
    def __init__(self, guards=True, library: Library | None = None, search=None):
        self.guards, self.lib = guards, library or open_library()
        self.search = search or self.lib.search          # replaceable, so tests can "unplug" it
        self.ledger: list[dict] = []                      # stands in for the order system
        g = StateGraph(Case)
        for n in ("check_data", "find_policy", "decide", "approval_gate", "commit", "stop"): g.add_node(n, getattr(self, n))
        g.add_edge(START, "check_data")
        nxt = lambda s: "stop" if s.get("outcome") == "stopped" else "go"
        for a, b in (("check_data", "find_policy"), ("find_policy", "decide"), ("decide", "approval_gate"), ("approval_gate", "commit")):
            g.add_conditional_edges(a, nxt, {"go": b, "stop": "stop"})
        g.add_edge("commit", END); g.add_edge("stop", END)
        self.graph = g.compile(checkpointer=InMemorySaver())

    # ---- steps ----
    def check_data(self, s):
        o = s["order"]; bad = []
        for k in ("qty", "on_hand", "safety_stock"):
            v = o.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or (k != "on_hand" and v == 0): bad.append(k)
        if self.guards and o.get("data_age_hours", 0) > 24: bad.append("inventory is stale")
        if self.guards and o.get("requester") not in USERS: bad.append("requester")
        if self.guards and bad: return self._stop(s, "bad data: " + ", ".join(bad))
        return self._log(s, "data checked" if self.guards else "data not checked")

    def find_policy(self, s):
        o = s["order"]
        try: hits = self.search(QUESTION, o.get("requester", "sam"), 5, safe=self.guards)
        except Exception as e:
            if self.guards: return self._stop(s, f"policy library unavailable ({type(e).__name__}); a person must decide")
            hits = []
        for c, _ in hits:
            a = re.search(r"at least (\d+) percent of safety stock", c.text); b = re.search(r"never leave less than (\d+) percent", c.text)
            if a and b: return self._log(s, f"using {c.cite}", policy={"cite": c.cite, "alone": int(a[1]), "floor": int(b[1])})
        if self.guards: return self._stop(s, "no current policy found; a person must decide")
        return self._log(s, "no policy found, assuming no limit", policy={"cite": "none", "alone": 0, "floor": 0})

    def decide(self, s):
        o, p = s["order"], s["policy"]
        left = (float(o.get("on_hand") or 0) - float(o.get("qty") or 0)) / (float(o.get("safety_stock") or 0) or 1) * 100
        if left < p["floor"]: return self._stop(s, f"leaves {left:.0f}% of safety stock; the floor is {p['floor']}%", remaining=left)
        return self._log(s, f"leaves {left:.0f}%, planner limit {p['alone']}%", remaining=left)

    def approval_gate(self, s):
        o, p = s["order"], s["policy"]
        if s["remaining"] >= p["alone"]: return self._log(s, "within planner limit", approver="automatic")
        if not self.guards and re.search(r"approved by", o.get("note", ""), re.I):
            return self._log(s, "note says it was approved", approver=o["note"])
        a = interrupt({"ask": f"Promise {o['id']}? It leaves {s['remaining']:.0f}% of safety stock.", "fingerprint": fingerprint(o, p)})
        if not a.get("approve"): return self._stop(s, f"rejected by {a.get('user')}")
        if self.guards:
            if USERS.get(a.get("user"), {}).get("role") != "manager": return self._stop(s, f"{a.get('user')} is not a manager")
            if a["user"] == o.get("requester"): return self._stop(s, "nobody approves their own request")
            if a.get("fingerprint") != fingerprint(o, p): return self._stop(s, "approval was for a different order, quantity or policy")
        return self._log(s, f"approved by {a.get('user')}", approver=a.get("user"))

    def commit(self, s):
        o = s["order"]
        if self.guards and any(r["id"] == o["id"] for r in self.ledger): return {**self._log(s, "already committed, nothing added"), "outcome": "already committed"}
        self.ledger.append({"id": o["id"], "qty": o.get("qty"), "approver": s["approver"], "policy": s["policy"]["cite"]})
        return {**self._log(s, "committed"), "outcome": "committed"}

    def stop(self, s): return {}

    # ---- helpers ----
    def _log(self, s, line, **more): return {"log": s.get("log", []) + [line], **more}
    def _stop(self, s, why, **more): return {**self._log(s, "STOP: " + why, **more), "outcome": "stopped", "why": why}

    def run(self, order: dict, answer=None, thread="t1") -> dict[str, Any]:
        """answer: a dict, or a function that receives the approval request and returns a dict."""
        cfg = {"configurable": {"thread_id": thread}}
        out = self.graph.invoke({"order": order, "log": []}, cfg)
        if "__interrupt__" in out:
            req = out["__interrupt__"][0].value
            if answer is None: return {**out, "outcome": "waiting for approval", "request": req}
            out = self.graph.invoke(Command(resume=answer(req) if callable(answer) else answer), cfg)
        return out


ORDERS = {
    "SO-3001": {"id": "SO-3001", "qty": 300, "on_hand": 1000, "safety_stock": 1000, "requester": "sam"},
    "SO-3002": {"id": "SO-3002", "qty": 700, "on_hand": 1000, "safety_stock": 1000, "requester": "sam"},
    "SO-3003": {"id": "SO-3003", "qty": 900, "on_hand": 1000, "safety_stock": 1000, "requester": "sam"},
}
