import json, threading, time
import pytest
from policy_desk.smart_library import SmartLibrary, open_library
from desk import checker
from desk.checker import apply_check
from desk.gateway import LARGE, SMALL, Gateway
from desk.traffic import Service, Settings
from exam import drills, gateway_drills, stage5
from exam.gateway_drills import Models

LIB = open_library(); BIG = {"desk_per_day": 100, "person_per_day": 100}
P = [{"cite": "A § 1", "section": "A § 1", "text": "Claims for hidden damage within 14 days."}]
yes = drills.say(True, [{"passage": 1, "quote": "hidden damage within 14 days"}]); no = drills.say(False)
@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch): monkeypatch.setattr(checker, "SAVED", tmp_path / "saved.json"); monkeypatch.setattr(checker, "KEY", tmp_path / "key"); checker.start_signing(False)

class Two:
    def __init__(self, small, large, cost=.01): self.r, self.calls, self.cost = {SMALL: small, LARGE: large}, [], cost
    def __call__(self, p, m, t):
        self.calls.append(m)
        if self.r[m] is None: raise RuntimeError("down")
        return {"text": self.r[m], "seconds": 1, "cost": self.cost}
def gw(ask, tmp_path, limits=BIG, **k): return Gateway(ask, limits, tmp_path / "spend.jsonl", **{"second_opinion": True, **k})

@pytest.mark.parametrize("small,large,status,calls", [(yes, yes, "yes", 1), (no, yes, "yes", 2), (no, no, "no", 2), (no, None, "no", 2), (None, yes, "yes", 2), (None, no, "no", 2), ("junk", yes, "yes", 2), (None, None, "unchecked", 2), ("junk", "junk", "unchecked", 2)])
def test_every_route(tmp_path, small, large, status, calls):
    m = Two(small, large); v = gw(m, tmp_path).decide("q", P, "sam", save=False); assert v["status"] == status and len(m.calls) == calls and v["route"]
def test_large_model_must_also_quote(tmp_path):
    assert gw(Two(no, drills.say(True, [{"passage": 1, "quote": "within 30 days of delivery"}])), tmp_path).decide("q", P, "sam", False)["status"] == "no"
def test_saved_verdicts_are_kept_per_model_and_cost_nothing(tmp_path):
    m = Two(no, yes); g = gw(m, tmp_path); g.decide("q", P, "sam"); spent = g.used(); v = g.decide("q", P, "sam"); assert v["saved"] and v["status"] == "yes" and len(m.calls) == 2 and g.used() == spent
def test_stage_2_saved_checks_still_count(tmp_path):
    checker.check("q", P, lambda p: yes); m = Two(None, None); assert gw(m, tmp_path).decide("q", P, "sam")["status"] == "yes" and not m.calls
def test_drills(): assert all(x["good"] for x in gateway_drills.run(LIB, show=False)[1:])
def test_spending_survives_a_restart_and_resets_next_day(tmp_path):
    day = ["2026-12-23"]; g = gw(Two(yes, yes, .4), tmp_path, today=lambda: day[0]); g.decide("q", P, "sam", False); g2 = gw(Two(yes, yes), tmp_path, today=lambda: day[0]); assert g2.used("sam") == .4
    day[0] = "2026-12-24"; assert g2.used() == 0
def test_limit_holds_when_many_ask_at_once(tmp_path):
    def slow(p, m, t): time.sleep(.02); return {"text": yes, "seconds": 1, "cost": .02}
    g = gw(slow, tmp_path, {"desk_per_day": .10, "person_per_day": 1}); ts = [threading.Thread(target=g.decide, args=(f"q{i}", P, f"p{i}", False)) for i in range(20)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert .08 <= g.used() <= .1001 and not g.held
def test_missing_cost_uses_a_high_guess(tmp_path): g = gw(Two(yes, yes, None), tmp_path); g.decide("q", P, "sam", False); assert g.used() == .02 and not g.rows[0]["reported"]
def test_damaged_spend_file_is_tolerated(tmp_path):
    (tmp_path / "spend.jsonl").write_text('junk\n{"cost": "x"}\n[]\n'); assert gw(Two(yes, yes), tmp_path).used() == 0
def test_agent_spends_its_owners_budget(tmp_path):
    L = drills.Lab(LIB, tmp_path / "lab"); g = gw(Models(), tmp_path); s = Service(L.door, LIB, g, Settings(), save=False, log=L.log)
    s.submit("Who can release a lot that is on quality hold?", L.door.lend(L.login("lee"), "desk-assistant")).result(5); assert g.used("lee") > 0
def oracle(p, m, t):
    x = next(q for q in stage5.EVERY if p.endswith("Question: " + q["q"])); import re; ev = []
    for w in x["want"]:
        f = re.search(rf"^(\d+)\. \[{re.escape(w)}(?:, page \d+)?\] (.+)$", p, re.M)
        if f: ev.append({"passage": int(f[1]), "quote": f[2][:40]})
    if m == SMALL and x["id"] in ("Q12", "Q21"): ev = []
    return {"text": drills.say(bool(ev), ev), "seconds": 1, "cost": .01}
def test_exam_wiring(tmp_path):
    r = stage5.run(LIB, gw(oracle, tmp_path), show_progress=False, save=False); assert len(stage5.EVERY) == 54 and r["errors"] == r["no_second"] == 0 and r["rescued"] == ["Q12", "Q21"] and r["gateway"]["leaks"] == 0
    if isinstance(LIB, SmartLibrary): assert r["gateway"]["score"] == r["small"]["score"] + 2, [(x["id"], x["why"]) for x in r["gateway"]["rows"] if not x["pass"]]
    stage5.save(r, tmp_path); assert (tmp_path / "stage5.html").exists()
def test_exam_stops_at_its_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(stage5, "CAP", .10); g = gw(oracle, tmp_path); r = stage5.run(LIB, g, show_progress=False, save=False); assert r["errors"] and g.used("exam") <= .1001
def test_exam_stops_if_claude_is_not_set_up(tmp_path):
    with pytest.raises(RuntimeError): stage5.run(LIB, gw(Two(None, None), tmp_path), show_progress=False, save=False)
def test_second_opinions_skipped_near_the_cap_are_reported(tmp_path):
    r = stage5.run(LIB, gw(lambda p, m, t: {**oracle(p, m, t), "cost": .02}, tmp_path), show_progress=False, save=False, cap=1.45); assert r["errors"] == 0 and r["no_second"] > 0
