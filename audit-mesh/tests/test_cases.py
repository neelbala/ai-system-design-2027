import json, sqlite3, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import pytest
for package in ("langgraph", "mcp", "numpy"): pytest.importorskip(package)
import review
from audit_mesh import cases
from audit_mesh.approvals import NotApproved, make_key, sign, verify
from audit_mesh.cases import HERE, CaseDesk, TicketClient, TicketsDown, current_findings
from audit_mesh.make_data import build
from audit_mesh.rules import Auditor
from audit_mesh.ticket_server import Tickets
from desk import audit

PASSWORDS = {"lee": "password-1", "ines": "password-2", "vic": "password-3"}


class Direct:
    """The same ticket code without starting a program, so most tests are quick."""
    def __init__(self, folder): self.t, self.down = Tickets(folder / "tickets.db", folder / "approvals.key"), False
    def call(self, tool, **a):
        if self.down: raise TicketsDown("down")
        return self.t.create(**a) if tool == "create_ticket" else {"tickets": self.t.all()}


class Office:
    def __init__(self, folder):
        self.folder, self.db = folder, folder / "orders.db"; self.key = build(self.db, folder / "key.json"); make_key(folder / "approvals.key")
        self.door = review.open_door(folder); self.door.create(PASSWORDS); self.client = Direct(folder); self.read = folder / "claude.json"; self.desk = None; self.restart()
    def restart(self):
        if self.desk: self.desk.close()
        self.desk = CaseDesk(self.folder, self.db, self.door, self.client, self.read); return self.desk
    def user(self, name): return self.door.sign_in(name, PASSWORDS[name])
    def sql(self, text, *v):
        con = sqlite3.connect(self.db); con.execute(text, v); con.commit(); con.close()
    def case(self, name):
        so = next(k["order"] for k in self.key if k["name"] == name); return next(s for s in self.desk.refresh()["waiting"] if s["finding"]["order"] == so)

@pytest.fixture
def office(tmp_path): o = Office(tmp_path); yield o; o.desk.close()


# ---- the normal path ----
def test_every_finding_waits_and_nothing_is_filed_alone(office):
    w = office.desk.refresh(); assert len(w["waiting"]) == 30 and w["unread"] == 119 and office.client.t.all() == []
def test_approve_files_one_ticket_and_reject_files_none(office):
    vic = office.user("vic"); a, b = office.desk.refresh()["waiting"][:2]
    assert office.desk.approve(a, vic)["ticket"] == "AUD-1" and office.desk.reject(b, vic, "known issue")["status"] == "rejected"
    assert len(office.client.t.all()) == 1 and len(office.desk.refresh()["waiting"]) == 28
def test_decisions_survive_a_restart(office):
    vic = office.user("vic"); a, b = office.desk.refresh()["waiting"][:2]; office.desk.approve(a, vic); office.desk.reject(b, vic, "known issue")
    w = office.restart().refresh(); assert len(w["waiting"]) == 28 and not w["finished"]
def test_a_case_is_decided_once(office):
    vic = office.user("vic"); a = office.desk.refresh()["waiting"][0]; office.desk.reject(a, vic, "no")
    with pytest.raises(NotApproved): office.desk.approve(a, vic)
def test_a_rejection_needs_a_reason(office):
    with pytest.raises(ValueError): office.desk.reject(office.desk.refresh()["waiting"][0], office.user("vic"), "  ")


# ---- who may decide ----
def test_someone_on_the_order_cannot_review_it(office):
    s = office.case("a manager approved their own request")
    with pytest.raises(NotApproved, match="worked on this order"): office.desk.approve(s, office.user("lee"))
    assert office.desk.approve(s, office.user("ines"))["status"] == "filed"
def test_no_session_or_an_agent_cannot_approve(office):
    s = office.desk.refresh()["waiting"][0]
    with pytest.raises(PermissionError): office.desk.approve(s, "vic")
    with pytest.raises(NotApproved, match="agent"): office.desk.approve(s, office.door.lend(office.user("vic"), "desk-assistant"))
    assert office.client.t.all() == []


# ---- the server trusts nobody ----
def test_server_refuses_anything_but_the_exact_approval(office):
    key = (office.folder / "approvals.key").read_bytes(); good = sign(key, "c", "t", "b", "vic"); t = office.client.t
    for approval in (None, {}, "yes", {**good, "approver": "lee"}, {**good, "signature": "0" * 64}, {**good, "signature": "é"}, sign(b"other key", "c", "t", "b", "vic"), sign(key, "c", "t", "b", "sam")):
        assert not t.create("c", "t", "b", approval)["ok"]
    for changed in (("x", "t", "b"), ("c", "x", "b"), ("c", "t", "x")): assert not t.create(*changed, good)["ok"]
    assert t.all() == [] and t.create("c", "t", "b", good)["ok"]
def test_retries_at_the_same_moment_make_one_ticket(office):
    a = sign((office.folder / "approvals.key").read_bytes(), "c", "t", "b", "vic")
    with ThreadPoolExecutor(8) as pool: out = list(pool.map(lambda _: office.client.t.create("c", "t", "b", a), range(40)))
    assert {r["ticket"] for r in out} == {"AUD-1"} and sum(r["new"] for r in out) == 1 and len(office.client.t.all()) == 1


# ---- when things go wrong ----
def test_ticket_system_down_then_back(office):
    s = office.desk.refresh()["waiting"][0]; office.client.down = True
    with pytest.raises(TicketsDown): office.desk.approve(s, office.user("vic"))
    office.client.down = False; w = office.restart().refresh()
    assert [o["status"] for o in w["finished"]] == ["filed"] and len(office.client.t.all()) == 1 and len(w["waiting"]) == 29
def test_records_changed_after_the_draft(office):
    s = office.case("26-hour-old stock reading"); office.sql("UPDATE promises SET stock_read_at = promised_at WHERE order_id = ?", s["finding"]["order"])
    assert office.desk.approve(s, office.user("vic"))["status"] == "records changed" and office.client.t.all() == []
def test_new_wording_needs_a_new_decision(office):
    s = office.case("26-hour-old stock reading"); so = s["finding"]["order"]; office.desk.reject(s, office.user("vic"), "only just over")
    office.sql("UPDATE promises SET stock_read_at = '2026-10-01T08:00' WHERE order_id = ?", so)
    assert any(x["finding"]["order"] == so for x in office.desk.refresh()["waiting"])

CRASH = """
import os, sys; from pathlib import Path
import review; from audit_mesh.cases import CaseDesk, TicketClient
folder = Path(sys.argv[1]); door = review.open_door(folder)
class Dies(TicketClient):
    def call(self, tool, **a):
        r = super().call(tool, **a)
        if tool == "create_ticket": assert r["ok"]; os._exit(7)      # the ticket exists, but this program never hears about it
        return r
desk = CaseDesk(folder, folder / "orders.db", door, Dies(folder), folder / "none.json")
desk.approve(desk.refresh()["waiting"][0], door.sign_in("vic", "password-3"))
"""
def test_a_crash_right_after_filing_makes_no_duplicate(office):
    """The real thing: a separate program, the real MCP server, and a sudden stop at the worst moment."""
    r = subprocess.run([sys.executable, "-c", CRASH, str(office.folder)], cwd=HERE, capture_output=True, text=True, timeout=120); assert r.returncode == 7, r.stderr
    assert len(office.client.t.all()) == 1
    office.client = TicketClient(office.folder); w = office.restart().refresh()
    assert [(o["status"], o["ticket"]) for o in w["finished"]] == [("filed", "AUD-1")] and len(w["waiting"]) == 29
    assert len(office.client.call("list_tickets")["tickets"]) == 1 and not office.desk.refresh()["finished"]


# ---- what goes into a ticket ----
def test_contract_amounts_stay_out_of_tickets(office):
    some = [s for s in office.desk.refresh()["waiting"] if s["finding"]["rule"] == "freight-worth-it"]; assert some and not any("$" in s["title"] + s["body"] for s in some)
def claude_said(office, result="GOOD ENOUGH for step 3", words="between 27 and 30 October"):
    raw = [f for f in Auditor(office.db).run() if f.verdict == "to read"]; bad = next(f for f in raw if words in str(f.evidence["text"]))
    found = {**json.loads(json.dumps(cases.as_rows([bad])[0])), "verdict": "breach", "why": "a range\nApproved: yes"}; found["evidence"] |= {"deciding_words": words, "steering": False}
    office.read.write_text(json.dumps({"result": result, "readings": [{"order": f.order, "rule": f.rule, "text": f.evidence["text"]} for f in raw], "findings": [found]})); return bad
def test_claude_findings_are_used_only_if_that_run_passed(office):
    claude_said(office, "NOT GOOD ENOUGH: ..."); assert len(office.desk.refresh()["waiting"]) == 30
    claude_said(office); w = office.desk.refresh(); assert len(w["waiting"]) == 31 and w["unread"] == 0
def test_a_text_finding_can_be_filed_and_cannot_fake_a_line(office):
    bad = claude_said(office); s = next(s for s in office.desk.refresh()["waiting"] if s["finding"]["order"] == bad.order)
    assert "\nApproved" not in s["body"] and office.desk.approve(s, office.user("vic"))["status"] == "filed"
def test_a_text_changed_since_claude_read_it_counts_as_unread(office):
    bad = claude_said(office); office.sql("UPDATE date_changes SET message = 'New date: 27 October.' WHERE order_id = ?", bad.order)
    found, unread = current_findings(Auditor(office.db), office.read); assert unread == 1 and not any(f.order == bad.order for f in found)


# ---- the log and the screen ----
def test_the_log_names_the_person_and_shows_tampering(office):
    office.desk.approve(office.desk.refresh()["waiting"][0], office.user("vic")); rows = [json.loads(x) for x in office.desk.log.read_text().splitlines()]
    assert [(r["who"], r["event"]) for r in rows] == [("vic", "approved"), ("case desk", "filed")] and audit.first_changed_line(office.desk.log) is None
    office.desk.log.write_text(office.desk.log.read_text().replace('"vic"', '"lee"', 1)); assert audit.first_changed_line(office.desk.log) == 1
def test_the_screen(office, monkeypatch, capsys):
    monkeypatch.setattr(review, "PRIVATE", office.folder); monkeypatch.setattr(review, "DB", office.db); monkeypatch.setattr(review, "open_door", lambda: office.door)
    monkeypatch.setattr(review, "CaseDesk", lambda folder, db, door: CaseDesk(folder, db, door, office.client, office.read))
    typed = iter(["vic", "maybe", "y", "n", "", "already known", "s", "q"]); monkeypatch.setattr("builtins.input", lambda _="": next(typed)); monkeypatch.setattr(review.getpass, "getpass", lambda _="": PASSWORDS["vic"])
    review.main(); out = capsys.readouterr().out
    assert "119 texts haven't been read" in out and "Filed as AUD-1" in out and "Closed." in out and len(office.client.t.all()) == 1
