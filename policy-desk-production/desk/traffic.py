"""Stage 4: stay useful when everyone asks at once.

  signed in? -> asking too fast? -> same question just answered? -> someone already asking it? -> room in the queue? -> a worker
Cheap checks come first, so a flood is turned away before it costs anything.

  Rate limit   each person gets 5 questions at once, then 10 a minute. Their agents share it.
  Reuse        an answer is kept 15 minutes, only for people with the SAME access, and only while the documents are unchanged.
  Join         if the same question is already being answered, wait for that answer instead of asking Claude twice.
  Queue        4 workers share one line. The line is short on purpose: an honest "busy" beats an answer nobody waited for.
"""
from __future__ import annotations
import copy, hashlib, queue, threading, time
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass, field
from policy_desk.library import USERS
from . import audit
from .checker import KEEP, RULES, apply_check
from .claude_cli import claude
from .secure import clean, tidy
from .traced import traced_ask


class TooFast(Exception): pass
class Busy(Exception): pass


@dataclass
class Settings:
    workers: int = 4
    line: int | None = 24            # None: no limit
    reuse: bool = True
    keep_seconds: float = 15 * 60
    burst: float | None = 5          # None: no rate limit
    per_minute: float = 10
    patience: float | None = 40      # seconds in the line before a request is dropped. None: never


class RateLimit:
    """A bucket of tokens per person: each question takes one, and they drip back over time."""
    def __init__(self, burst, per_minute, clock): self.burst, self.rate, self.clock, self.b = burst, per_minute / 60, clock, {}
    def wait(self, person: str) -> float:
        now = self.clock(); left, last = self.b.get(person, (self.burst, now)); left = min(self.burst, left + (now - last) * self.rate)
        ok = left >= 1; self.b[person] = (left - 1 if ok else left, now); return 0 if ok else (1 - left) / self.rate


@dataclass
class Job:
    key: tuple; question: str; label: str; at: float
    waiting: list = field(default_factory=list)      # (future, session, label, joined)


class Service:
    def __init__(self, door, lib, brain=claude, settings: Settings | None = None, clock=time.monotonic, save=True, log=None, record=True):
        self.door, self.lib, self.brain, self.s, self.clock, self.save, self.log, self.record = door, lib, brain, settings or Settings(), clock, save, log, record
        self.documents = hashlib.sha256((RULES + repr(lib.chunks)).encode()).hexdigest()[:16]       # changes when any document or rule changes
        self.limit = RateLimit(self.s.burst, self.s.per_minute, clock) if self.s.burst else None
        self.answers, self.running, self.q = OrderedDict(), {}, queue.Queue(self.s.line or 0)
        self.lock, self.search = threading.Lock(), threading.Lock(); self.count = dict.fromkeys(("asked", "reused", "joined", "too_fast", "busy", "worked", "dropped"), 0)
        self.threads = [threading.Thread(target=self._work, daemon=True) for _ in range(self.s.workers)]; [t.start() for t in self.threads]

    def submit(self, question: str, session) -> Future:
        who = self.door.who(session); q = clean(question); f = Future()
        key = (tuple(sorted(USERS[who.label]["groups"])), " ".join(q.lower().split()).rstrip("?!. "), self.documents)
        with self.lock:
            self.count["asked"] += 1
            if self.limit and (w := self.limit.wait(who.user)):
                self.count["too_fast"] += 1; raise TooFast(f"You're asking faster than the desk allows. Try again in {w:.0f} seconds.")
            if self.s.reuse:
                if (hit := self.answers.get(key)) and self.clock() - hit[0] < self.s.keep_seconds:
                    self.count["reused"] += 1; self._give(f, session, who.label, q, hit[1], "reused"); return f
                if job := self.running.get(key):
                    self.count["joined"] += 1; job.waiting.append((f, session, who.label, True)); return f
            job = Job(key, q, who.label, self.clock(), [(f, session, who.label, False)])
            try: self.q.put_nowait(job)
            except queue.Full: self.count["busy"] += 1; raise Busy("The desk is busy. Please try again in a minute.") from None
            if self.s.reuse: self.running[key] = job
        return f

    def _give(self, f, session, label, question, t, how):
        """Each person's session is checked again here: it may have ended while they waited."""
        try:
            self.door.who(session); t = {**copy.deepcopy(t), "how": how}
            if self.record: audit.record("asked", label, self.log, question=question, found=t["found"], shown=[p["section"] for p in t["passages"]], how=how)
            f.set_result(t)
        except Exception as e: f.set_exception(e)

    def _work(self):
        while (job := self.q.get()) is not None:
            t = error = None
            try:
                if self.s.patience and self.clock() - job.at > self.s.patience: raise Busy("The desk is busy and your question waited too long. Please try again.")
                with self.search: t = traced_ask(self.lib, job.question, job.label, KEEP, log=self.record)
                t = tidy(apply_check(t, self.brain, self.save))
            except Exception as e: error = e
            with self.lock:
                self.count["dropped" if isinstance(error, Busy) else "worked"] += 1; self.running.pop(job.key, None)
                unsure = t and (t.get("check") or {}).get("status") == "unchecked"
                if t and self.s.reuse and not unsure:                      # never keep a failed check
                    self.answers[job.key] = (self.clock(), t)
                    while len(self.answers) > 1000: self.answers.popitem(last=False)
            for f, session, label, joined in job.waiting:
                f.set_exception(error) if error else self._give(f, session, label, job.question, t, "joined" if joined else "new")

    def close(self):
        for _ in self.threads: self.q.put(None)
        for t in self.threads: t.join(5)
