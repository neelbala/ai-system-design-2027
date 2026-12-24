"""Ask the Policy Desk a question and record what happened at every step.

The Policy Desk itself is unchanged. This runs the same steps, times them, and keeps the evidence:
  access filter -> keyword search -> meaning search -> combine -> "do we have an answer?"
"""
from __future__ import annotations
import json, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from policy_desk.library import USERS, Library

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "results" / "traces.jsonl"


def name(c) -> str: return f"{c.doc_id} § {c.heading}"       # the section, without the page number


def why_hidden(lib, c, user) -> str | None:
    if c.trust != "controlled": return "untrusted source"
    if c.status != "current": return "old version"
    if c.suspicious: return "contains instructions aimed at the AI"
    if not lib.allowed(c, user): return "no access"
    return None


def traced_ask(lib: Library, question: str, user: str, k: int = 3, cutoff: float | None = None, log: bool = True) -> dict:
    """Same answer as policy_desk.library.ask, plus a trace. k and cutoff are the two settings you can experiment with."""
    if user not in USERS: raise PermissionError(f"Unknown user {user!r}")
    steps, t0 = [], time.perf_counter()

    def step(title, fn, note):
        a = time.perf_counter(); out = fn(); b = time.perf_counter()
        steps.append({"step": title, "start_ms": round((a - t0) * 1000, 2), "ms": round((b - a) * 1000, 2), "note": note(out)}); return out

    everything = len(lib.chunks)
    hidden = step("Access filter", lambda: {name(c): w for c in lib.chunks if (w := why_hidden(lib, c, user))},
                  lambda h: f"{everything - len(h)} of {everything} passages may be searched")
    if hasattr(lib, "best_similarity"):       # version 2 turns the question into numbers once; later steps reuse them
        from policy_desk.smart_library import embed_texts
        step("Read the question", lambda: embed_texts([question]), lambda _: "question turned into 384 numbers")
    kw = step("Keyword search", lambda: lib.search(question, user, everything, "keyword"), lambda h: f"best: {name(h[0][0])}" if h else "no shared words")
    me = step("Meaning search", lambda: lib.search(question, user, everything, "meaning"), lambda h: f"best: {name(h[0][0])}")
    allhits = step("Combine rankings", lambda: lib.search(question, user, everything), lambda h: f"top {k} kept")
    hits = allhits[:k]
    best = lib.best_similarity(question, user) if hasattr(lib, "best_similarity") else None
    limit = cutoff if cutoff is not None else getattr(lib, "cutoff", None)
    decide = (lambda: bool(hits) and best >= limit) if best is not None else (lambda: lib.covers(question, hits, user))
    found = step("Do we have an answer?", decide, lambda f: ("yes" if f else "no") + (f": best match {best:.2f}, minimum {limit:.2f}" if best is not None else ""))
    rank = lambda hs: {name(c): i for i, (c, _) in reversed(list(enumerate(hs, 1)))}
    out = {"id": uuid.uuid4().hex[:8], "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "question": question, "user": user,
           "engine": lib.name, "k": k, "found": found, "best": best, "cutoff": limit, "ms": round((time.perf_counter() - t0) * 1000, 2), "steps": steps, "hidden": hidden,
           "passages": [{"cite": c.cite, "section": name(c), "text": c.text} for c, _ in hits] if found else [],
           "ranks": rank(allhits), "keyword_ranks": rank(kw), "meaning_ranks": rank(me)}
    if log:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f: f.write(json.dumps({x: out[x] for x in ("id", "at", "question", "user", "engine", "found", "ms", "steps")} | {"sections": [p["section"] for p in out["passages"]]}, ensure_ascii=False) + "\n")
    return out
