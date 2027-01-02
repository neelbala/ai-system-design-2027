"""Step 5: one saved case per finding, built with LangGraph.

    ask (waits for a person) -> recheck (are the records still the same?) -> file (MCP) -> done
       \\-> rejected                \\-> records changed

Every step is saved in SQLite. If the PC stops halfway, the case carries on from the last finished step, and the
ticket server makes sure a repeated call can't create a second ticket.
"""
from __future__ import annotations
import asyncio, json, sqlite3, sys
from dataclasses import replace
from pathlib import Path
from typing import TypedDict
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from .approvals import REVIEWERS, NotApproved, fingerprint, make_key, sign
from .reader import audit         # the Policy Desk's activity log
from .rules import Auditor, Finding, as_rows

HERE = Path(__file__).resolve().parent.parent
READ_BY_CLAUDE = HERE / "results" / "step3_claude.json"
FROM_CONTRACTS = {"freight-worth-it"}        # these amounts come from contracts that not everyone may read


class TicketsDown(RuntimeError): pass


class Case(TypedDict, total=False):
    id: str; finding: dict; title: str; body: str; approval: dict; status: str; why: str; ticket: str


# ---- findings into cases ----
def case_id(f: Finding) -> str:
    row = next((f.evidence[k] for k in ("promise", "change", "expedite") if k in f.evidence), "order")
    return f"{f.order}/{f.rule}/{row}"

def one_line(text, longest: int = 300) -> str: return "".join(c for c in " ".join(str(text).split()) if c.isprintable())[:longest]

def draft(f: Finding) -> dict:
    """The exact ticket. The reviewer sees all of it, and the approval covers every word."""
    title = f"{f.order}: {'possible breach' if f.verdict == 'breach' else 'needs a decision'}, {f.rule.replace('-', ' ')}"
    why = "The amounts are left out because they come from a customer contract." if f.rule in FROM_CONTRACTS else one_line(f.why)
    lines = [f"Finding: {why}", f"Rule: \"{f.quote}\" ({f.cite})" if f.cite else "Rule: none on file that settles this"]
    if words := f.evidence.get("deciding_words"): lines.append(f"Words in the record: \"{one_line(words)}\"")
    lines.append(f"Record: {case_id(f)}")
    return {"id": case_id(f), "finding": as_rows([f])[0], "title": title, "body": "\n".join(lines)}

def current_findings(auditor: Auditor, read: Path = READ_BY_CLAUDE) -> tuple[list[Finding], int]:
    """Code findings are always worked out again. Claude's are used only if that run passed and the text is unchanged.
    Also returns how many texts nobody has read."""
    raw = auditor.run(); texts = [f for f in raw if f.verdict == "to read"]; out = [f for f in raw if f.verdict != "to read"]
    try: saved = json.loads(read.read_text(encoding="utf-8"))
    except (OSError, ValueError): return out, len(texts)
    if not str(saved.get("result", "")).startswith("GOOD ENOUGH"): return out, len(texts)
    seen = {(r["order"], r["rule"], json.dumps(r["text"])) for r in saved["readings"]}
    said = {(r["order"], r["rule"], json.dumps(r["evidence"]["text"])): r for r in saved["findings"] if "deciding_words" in r["evidence"]}
    unread = 0
    for f in texts:
        k = (f.order, f.rule, json.dumps(f.evidence["text"]))
        if k not in seen: unread += 1
        elif r := said.get(k): out.append(replace(f, verdict=r["verdict"], why=r["why"], evidence={**f.evidence, "deciding_words": r["evidence"]["deciding_words"], "steering": r["evidence"]["steering"]}))
    return out, unread

def still_true(saved: dict, auditor: Auditor) -> bool:
    """Would the audit say the same today? For free text: is the text still the same?"""
    for f in auditor.run():
        if (f.order, f.rule) != (saved["order"], saved["rule"]): continue
        if f.verdict == "to read" and "deciding_words" in saved["evidence"] and f.evidence["text"] == saved["evidence"]["text"] and f.quote == saved["quote"]: return True
        if json.loads(json.dumps(as_rows([f])[0])) == saved: return True
    return False

def people_on(order: dict) -> set[str]:
    return {r[k] for table, k in (("promises", "requester"), ("approvals", "approver"), ("calls", "caller"), ("expedites", "requester")) for r in order[table]}


# ---- talking to the ticket server ----
class TicketClient:
    """Starts the MCP server for each call and stops it afterwards."""
    def __init__(self, folder: Path): self.args = ["-m", "audit_mesh.ticket_server", str(folder / "tickets.db"), str(folder / "approvals.key")]

    def call(self, tool: str, **arguments) -> dict:
        async def go():
            from mcp import Client, StdioServerParameters
            async with Client(StdioServerParameters(command=sys.executable, args=self.args, cwd=str(HERE)), read_timeout_seconds=30) as c:
                return await c.call_tool(tool, arguments)
        try: r = asyncio.run(go())
        except Exception as e: raise TicketsDown(f"The ticket system didn't answer ({type(e).__name__}).") from None
        if r.is_error or not isinstance(r.structured_content, dict): raise TicketsDown("The ticket system reported an error.")
        return r.structured_content


class CaseDesk:
    def __init__(self, folder: Path, orders_db: Path, door, client=None, read: Path = READ_BY_CLAUDE):
        self.folder, self.orders_db, self.door, self.read = Path(folder), orders_db, door, read
        self.log = self.folder / "audit.jsonl"; make_key(self.folder / "approvals.key")
        self.client = client or TicketClient(self.folder)
        self.con = sqlite3.connect(self.folder / "cases.db", check_same_thread=False)
        g = StateGraph(Case)
        g.add_node("ask", self._ask); g.add_node("recheck", self._recheck); g.add_node("file", self._file)
        g.add_edge(START, "ask"); g.add_edge("file", END)
        for a, b in (("ask", "recheck"), ("recheck", "file")): g.add_conditional_edges(a, lambda s: "go" if s["status"] == "approved" else "stop", {"go": b, "stop": END})
        self.graph = g.compile(checkpointer=SqliteSaver(self.con))

    def close(self): self.con.close()

    # ---- steps ----
    def _ask(self, s): return interrupt({"title": s["title"], "body": s["body"]})
    def _recheck(self, s):
        if still_true(s["finding"], Auditor(self.orders_db)): return {}
        return {"status": "records changed", "why": "The records changed after this was drafted, so nothing was filed."}
    def _file(self, s):
        r = self.client.call("create_ticket", case=s["id"], title=s["title"], body=s["body"], approval=s["approval"])
        return {"status": "filed", "ticket": r["ticket"]} if r["ok"] else {"status": "refused", "why": r["why"]}

    # ---- cases ----
    # A case whose wording changes is a new version, so an old decision can't carry over to it.
    def _cfg(self, s): return {"configurable": {"thread_id": f"{s['id']}:{fingerprint(s['id'], s['title'], s['body'])[:16]}"}}

    def refresh(self) -> dict:
        """Audit again, open a case for each finding, and finish anything that was interrupted."""
        auditor = Auditor(self.orders_db); findings, unread = current_findings(auditor, self.read)
        self.orders = {o["id"]: o for o in auditor.orders}
        filed = {t["case"]: t["ticket"] for t in self.client.call("list_tickets")["tickets"]}
        waiting, finished = [], []
        for s in map(draft, findings):
            cfg = self._cfg(s); snap = self.graph.get_state(cfg)
            if snap.next and snap.next[0] != "ask": finished.append(self._run(None, cfg))         # approved before, but not finished
            elif s["id"] in filed: continue
            elif not snap.values or snap.next:
                if not snap.values: self.graph.invoke(s, cfg)
                waiting.append(s)
        return {"waiting": waiting, "finished": finished, "unread": unread}

    def _run(self, step, cfg) -> dict:
        out = self.graph.invoke(step, cfg)
        audit.record(out["status"], "case desk", self.log, case=out["id"], ticket=out.get("ticket"), why=out.get("why"))
        return out

    def may_review(self, s: dict, session) -> str:
        """Returns the reviewer's name, or raises with the reason they can't."""
        w = self.door.who(session)
        if w.agent: raise NotApproved("An agent can't review a case.")
        if w.user not in REVIEWERS: raise NotApproved("Only a manager or the vice president reviews cases.")
        if w.user in people_on(self.orders[s["finding"]["order"]]): raise NotApproved(f"{w.user} worked on this order, so someone else must review it.")
        return w.user

    def _waiting(self, s):
        if self.graph.get_state(self._cfg(s)).next != ("ask",): raise NotApproved("This case isn't waiting for a decision.")

    def approve(self, s: dict, session) -> dict:
        who = self.may_review(s, session); self._waiting(s)
        approval = sign((self.folder / "approvals.key").read_bytes(), s["id"], s["title"], s["body"], who)
        audit.record("approved", who, self.log, case=s["id"], fingerprint=approval["fingerprint"])
        return self._run(Command(resume={"status": "approved", "approval": approval}), self._cfg(s))

    def reject(self, s: dict, session, reason: str) -> dict:
        who = self.may_review(s, session); self._waiting(s); reason = one_line(reason)
        if not reason: raise ValueError("Give a reason, so the next person knows why.")
        return self._run(Command(resume={"status": "rejected", "why": f"{who}: {reason}"}), self._cfg(s))
