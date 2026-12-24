"""Which route reads the passages? The direct API if there is a key, with Claude Code as the backup on a PC that has it."""
from __future__ import annotations
import shutil
from .api_call import DirectAPI
from .gateway import Gateway


class WithBackupRoute:
    """Ask the first gateway. If it couldn't check at all, ask the second. Both share one budget and one spending record."""
    def __init__(self, first: Gateway, second: Gateway):
        self.first, self.second = first, second; second.rows, second.held, second.lock = first.rows, first.held, first.lock
        self.name = "direct API, with Claude Code as backup"
    def decide(self, question, passages, person, save=True) -> dict:
        v = self.first.decide(question, passages, person, save)
        if v["status"] != "unchecked" or v.get("budget"): return v
        w = self.second.decide(question, passages, person, save)
        return {**w, "route": f"{w['route']} through Claude Code, because the API failed", "path": v["path"] + w["path"], "reason": w["reason"] if w["status"] != "unchecked" else f"{v['reason']} {w['reason']}"}


def make(key: str | None = None, **k):
    code = shutil.which("claude")
    if not key: g = Gateway(**k); g.name = "Claude Code" if code else "none: no API key was given"; return g
    if code: return WithBackupRoute(Gateway(DirectAPI(key), backup=False, **k), Gateway(**k))
    g = Gateway(DirectAPI(key), **k); g.name = "direct API"; return g
