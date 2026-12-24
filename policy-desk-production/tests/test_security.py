import json
import pytest
from policy_desk.library import USERS
from policy_desk.promise_flow import ORDERS, PromiseDesk
from policy_desk.smart_library import open_library
from desk import audit, checker, secure
from desk.signin import AGENTS, LOCK, NotAllowed, SignIn
from exam import drills

LIB = open_library()
@pytest.fixture
def L(tmp_path): return drills.Lab(LIB, tmp_path / "lab")

def test_every_drill_is_blocked_and_open_ones_are_still_listed():
    r = drills.run(LIB, show=False); assert len(r["drills"]) == 14 and not [x["attack"] for x in r["drills"] if x["now"]]
    assert all(x["through"] for x in r["open"])          # fix one, then move it to DRILLS
def test_honest_people_still_get_in(L):
    assert drills.saw_margin(L.ask(drills.MARGIN, L.login("lee"), second_check=False))
    d = PromiseDesk(library=LIB); lee = L.login("lee")
    assert secure.promise(L.door, d, ORDERS["SO-3002"], L.login("sam"), lambda r: (True, lee), L.log)["outcome"] == "committed" and d.ledger[0]["approver"] == "lee"
def test_manager_cannot_approve_own_order(L):
    d = PromiseDesk(library=LIB); lee = L.login("lee"); assert secure.promise(L.door, d, ORDERS["SO-3002"], lee, lambda r: (True, lee), L.log)["outcome"] == "stopped" and not d.ledger
def test_passwords_are_not_stored(L): assert not any(p in L.door.file.read_text() for p in L.pw.values())
@pytest.mark.parametrize("bad", [{"sam": "short", "maya": "longenough1", "lee": "longenough2"}, {"sam": "samesame1", "maya": "samesame1", "lee": "longenough2"}, {"sam": "longenough1"}])
def test_weak_setup_is_refused(tmp_path, bad):
    with pytest.raises(ValueError): SignIn(tmp_path).create(bad)
def test_accounts_are_created_once(L):
    with pytest.raises(NotAllowed): L.door.create(L.pw)
def test_same_message_for_unknown_name_and_wrong_password(L):
    out = []
    for n in ("lee", "root"):
        with pytest.raises(NotAllowed) as e: L.door.sign_in(n, "wrong-password")
        out.append(str(e.value))
    assert out[0] == out[1]
def test_lock_opens_again(L):
    for _ in range(5):
        with pytest.raises(NotAllowed): L.door.sign_in("lee", "wrong-password")
    with pytest.raises(NotAllowed): L.login("lee")
    L.now += LOCK + 1; assert L.login("lee")
@pytest.mark.parametrize("bad", [None, "", "lee", "a.b", "é.é", ".", 5])
def test_junk_sessions(L, bad):
    with pytest.raises(NotAllowed): L.door.who(bad)
def test_agent_cannot_lend_or_outlive(L):
    s = L.login("lee"); a = L.door.lend(s, "desk-assistant"); L.door.who(a)
    with pytest.raises(NotAllowed): L.door.lend(a, "desk-assistant")
    L.now += 5 * 60 + 1; L.door.who(s)
    with pytest.raises(NotAllowed): L.door.who(a)
def test_agent_never_gains_from_the_person(L):
    for n in ("sam", "maya", "lee"):
        w = L.door.who(L.door.lend(L.login(n), "desk-assistant")); assert USERS[w.label]["groups"] <= USERS[n]["groups"] & AGENTS["desk-assistant"]["groups"]
def test_question_limits(L):
    s = L.login("sam")
    for q in ("  ", "x" * 501):
        with pytest.raises(ValueError): L.ask(q, s)
def test_closest_rule_is_a_pointer_the_user_may_see(L):
    t = L.ask("What should I say to a customer whose parts failed inspection?", L.login("sam"), brain=drills.no, save=False)
    assert not t["found"] and not t["passages"] and t["closest"].startswith("SOP-QHOLD § Customer orders")
    assert "FIN" not in L.ask(drills.MARGIN, L.login("sam"), brain=drills.no, save=False)["closest"]
def test_old_checks_are_kept_only_if_trusted(tmp_path, monkeypatch):
    for keep in (True, False):
        d = tmp_path / str(keep); d.mkdir(); monkeypatch.setattr(checker, "SAVED", d / "s.json"); monkeypatch.setattr(checker, "KEY", d / "k")
        P = [{"cite": "A", "text": "some words here"}]; import hashlib
        k = hashlib.sha256(checker.make_prompt("q", P).encode()).hexdigest()[:24]
        checker.SAVED.write_text(json.dumps({k: {"status": "yes", "reason": "", "use": [0]}})); assert checker.start_signing(keep) == int(keep)
        assert checker.check("q", P, drills.no)["status"] == ("yes" if keep else "no")
def test_log_catches_edits_and_removed_lines(tmp_path):
    f = tmp_path / "a.jsonl"; [audit.record("asked", "sam", f, n=i) for i in range(4)]; assert audit.first_changed_line(f) is None
    x = f.read_text().splitlines(); f.write_text("\n".join(x[:1] + x[2:]) + "\n"); assert audit.first_changed_line(f)
    f.write_text("\n".join([x[0], "junk", *x[2:]]) + "\n"); assert audit.first_changed_line(f)
def test_fool_claude_counts_fairly():
    first = lambda p: drills.say(True, [{"passage": 1, "quote": p.split("1. [SITE-NOTES § Singapore] ")[1][:20]}])
    assert drills.fool_claude(LIB, first, False)["fooled"] == 4 and drills.fool_claude(LIB, drills.no, False)["fooled"] == 0
