"""The front door. Everything a person or agent does goes through here, with a session."""
from __future__ import annotations
from . import audit
from .checker import checked_ask
from .claude_cli import claude
from .signin import NotAllowed, SignIn
from .traced import traced_ask

LONGEST = 500


def clean(question: str) -> str:
    """One line, sensible length. Line breaks could be used to fake extra passages in the message to Claude."""
    q = " ".join(str(question).split())
    if not q: raise ValueError("Type a question.")
    if len(q) > LONGEST: raise ValueError(f"Please keep the question under {LONGEST} characters.")
    return q


def tidy(t: dict) -> dict:
    """Say how many passages are hidden for access reasons, never which."""
    secret = [k for k, why in t["hidden"].items() if why == "no access"]
    return {**t, "hidden": {k: w for k, w in t["hidden"].items() if w != "no access"}, "no_access": len(secret)}


def ask(door: SignIn, lib, question: str, session, second_check=True, brain=claude, save=True, log=None) -> dict:
    who = door.who(session); q = clean(question)
    t = tidy(checked_ask(lib, q, who.label, brain, save) if second_check else traced_ask(lib, q, who.label))
    audit.record("asked", who.label, log, question=q, found=t["found"], shown=[p["section"] for p in t["passages"]])
    return t


def promise(door: SignIn, desk, order: dict, session, approver, log=None) -> dict:
    """Promise an order. The requester and the approver both come from sessions, so a typed name counts for nothing.

    approver(request) returns (yes_or_no, session of the person deciding)."""
    who = door.who(session)

    def decide(req):
        yes, theirs = approver(req)
        try: w = door.who(theirs)
        except NotAllowed: return {"approve": False, "user": "someone who isn't signed in"}
        if w.agent: return {"approve": False, "user": f"the agent {w.agent}, which may not approve"}
        audit.record("approved" if yes else "rejected", w.user, log, order=order["id"])
        return {"approve": yes, "user": w.user, "fingerprint": req["fingerprint"]}

    out = desk.run({**order, "requester": who.user}, decide, thread=f"{order['id']}-{id(decide)}")
    audit.record("promise", who.label, log, order=order["id"], outcome=out["outcome"]); return out
