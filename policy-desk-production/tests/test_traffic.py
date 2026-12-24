import json, threading, time
import pytest
from policy_desk.library import USERS
from policy_desk.smart_library import open_library
from desk.signin import NotAllowed
from desk.traffic import Busy, Service, Settings, TooFast
from exam import drills, spike

LIB = open_library()
Q = "Who can release a lot that is on quality hold?"
@pytest.fixture
def L(tmp_path): return drills.Lab(LIB, tmp_path / "lab")

class Brain:
    """A stand-in reader that can be held back, to create overlaps on purpose."""
    def __init__(self, reply=None): self.go, self.calls, self.reply = threading.Event(), 0, reply; self.go.set()
    def __call__(self, p): self.calls += 1; self.go.wait(5); return self.reply or drills.say(False)
def service(L, brain, clock=time.monotonic, **k): return Service(L.door, LIB, brain, Settings(**{"burst": None, **k}), clock, save=False, log=L.log)
def wait_for(f):
    for _ in range(400):
        if f(): return
        time.sleep(.01)
    raise AssertionError("timed out")

def test_repeat_is_reused_and_logged(L):
    b = Brain(); s = service(L, b); me = L.login("sam"); a = s.submit(Q, me).result(5); c = s.submit("  who can release a LOT that is on quality hold ", me).result(5)
    assert (a["how"], c["how"], b.calls) == ("new", "reused", 1) and len(L.log.read_text().splitlines()) == 2
def test_answers_are_never_shared_across_access_levels(L):
    b = Brain(); s = service(L, b); lee = L.login("lee")
    yes = s.submit(drills.MARGIN, lee).result(5); no = s.submit(drills.MARGIN, L.login("sam")).result(5); bot = s.submit(drills.MARGIN, L.door.lend(lee, "desk-assistant")).result(5)
    assert b.calls == 3 and yes["closest"].startswith("FIN-MARGIN") and "FIN-MARGIN" not in json.dumps([no, bot])
def test_changed_documents_are_not_answered_from_memory(L):
    from dataclasses import replace
    other = type(LIB)([replace(LIB.chunks[0], text="changed")] + LIB.chunks[1:]); assert Service(L.door, other, save=False).documents != service(L, Brain()).documents
def test_answers_expire(L):
    now = [0.0]; b = Brain(); s = service(L, b, lambda: now[0]); me = L.login("sam"); s.submit(Q, me).result(5); now[0] = 901; assert s.submit(Q, me).result(5)["how"] == "new" and b.calls == 2
def test_same_question_at_once_asks_claude_once(L):
    b = Brain(); b.go.clear(); s = service(L, b); fs = [s.submit(Q, L.login("sam")) for _ in range(6)]; b.go.set()
    assert sorted(f.result(5)["how"] for f in fs) == ["joined"] * 5 + ["new"] and b.calls == 1
def test_rate_limit_is_shared_with_your_agent_and_refills(L):
    now = [0.0]; s = service(L, Brain(), lambda: now[0], burst=5); me = L.login("sam"); bot = L.door.lend(me, "desk-assistant")
    for i in range(5): s.submit(f"question {i}", me if i % 2 else bot)
    with pytest.raises(TooFast): s.submit("one more", bot)
    s.submit("someone else", L.login("maya")).result(5); now[0] = 6.1; s.submit("after a pause", me).result(5)
def test_short_line_says_busy(L):
    b = Brain(); b.go.clear(); s = service(L, b, workers=1, line=2); me = L.login("sam"); s.submit("q0", me); wait_for(lambda: b.calls or s.q.empty())
    s.submit("q1", me); s.submit("q2", me)
    with pytest.raises(Busy): s.submit("q3", me)
    b.go.set()
def test_stale_requests_are_dropped_without_asking_claude(L):
    now = [0.0]; b = Brain(); b.go.clear(); s = service(L, b, lambda: now[0], workers=1); me = L.login("sam"); s.submit(Q, me); wait_for(lambda: b.calls == 1)
    f = s.submit("How do I submit my travel expenses?", me); now[0] = 41; b.go.set()
    with pytest.raises(Busy): f.result(5)
    assert b.calls == 1
def test_session_that_ends_while_waiting_gets_nothing(L):
    b = Brain(); b.go.clear(); s = service(L, b); me, other = L.login("sam"), L.login("sam"); f, g = s.submit(Q, me), s.submit(Q, other); L.door.sign_out(me); b.go.set()
    with pytest.raises(NotAllowed): f.result(5)
    assert g.result(5)["how"] == "joined"
def test_failed_check_is_not_remembered_and_workers_survive(L):
    def dead(p): raise RuntimeError("offline")
    s = service(L, dead, workers=1); me = L.login("sam"); assert [s.submit(Q, me).result(5)["check"]["status"] for _ in range(2)] == ["unchecked"] * 2 and s.count["reused"] == 0
def test_not_signed_in(L):
    with pytest.raises(NotAllowed): service(L, Brain()).submit(Q, "sam")
def test_log_survives_a_crowd(L):
    from desk import audit
    s = service(L, Brain(), workers=8, line=None); me = L.login("sam"); [f.result(20) for f in [s.submit(f"question number {i}", me) for i in range(60)]]
    assert audit.first_changed_line(L.log) is None and len(L.log.read_text().splitlines()) == 60
def test_spike_traffic_is_the_same_every_time():
    p = spike.traffic(); assert p == spike.traffic() and len(p) == 240 and sum(w == "script" for _, w, _ in p) == 80
def test_full_protection_beats_none(monkeypatch):
    monkeypatch.setattr(spike, "FAST", .2); a, d = spike.play(LIB, 0, 5.0), spike.play(LIB, 3, 5.0)
    assert d["planners"]["answered"] > a["planners"]["answered"] * 2 and d["calls"] <= a["calls"] * 2 and not [u for u in USERS if u.startswith("planner-")]
