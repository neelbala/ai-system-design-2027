import json, os, re, stat, sys
import pytest
from policy_desk.library import USERS, Library, ask
from policy_desk.smart_library import SmartLibrary, open_library
from desk.traced import name, traced_ask
from exam import claude_exam, report
from exam.run_exam import QUESTIONS, run

LIB = open_library(); V2 = isinstance(LIB, SmartLibrary)
R = run(LIB)

def test_exam_is_well_formed():
    sections = {name(c) for c in LIB.chunks}; assert len(QUESTIONS) == 30 == len({x["id"] for x in QUESTIONS})
    for x in QUESTIONS:
        assert x["user"] in USERS and set(x["want"]) <= sections and (not x["want"] or x["facts"])
def test_wanted_sections_are_visible_to_that_user():
    for x in R["rows"]: assert not set(x["want"]) & set(x["trace"]["hidden"]), x["id"]
def test_trace_gives_the_same_answer_as_the_original():
    for l in (Library(), LIB):
        for x in QUESTIONS:
            a, t = ask(l, x["q"], x["user"]), traced_ask(l, x["q"], x["user"], log=False)
            assert a["found"] == t["found"] and [p["cite"] for p in a["passages"]] == [p["cite"] for p in t["passages"]]
def test_nothing_leaks(): assert R["leaks"] == 0
@pytest.mark.skipif(not V2, reason="sentence model not downloaded")
def test_not_worse_than_baseline(): assert R["score"] >= 21
def test_every_failure_names_a_step(): assert all(x["pass"] or (x["stage"] and x["why"]) for x in R["rows"])
def test_report(tmp_path):
    p = report.write(R, tmp_path / "r.html", "t").read_text(encoding="utf-8"); assert "/*DATA*/null" not in p and "__TITLE__" not in p
def test_claude_exam_marks_good_and_bad_answers():
    def good(prompt):
        x = next(q for q in QUESTIONS if prompt.endswith(q["q"])); c = re.search(r"^\[(.+?)\]", prompt, re.M)[1]
        return "```json\n" + json.dumps({"found": bool(x["want"]), "answer": ", ".join(g[0] for g in x.get("facts", [])), "cites": [c]}) + "\n```"
    assert claude_exam.run(LIB, good, show=False)["score"] == 30
    assert claude_exam.run(LIB, lambda p: "no idea", show=False)["score"] <= 8
    fake = lambda p: json.dumps({"found": True, "answer": "50 14 days manager", "cites": ["MADE-UP § 1"]})
    assert not any(r["pass"] for r in claude_exam.run(LIB, fake, show=False)["rows"] if r["kind"] in ("plain", "reworded", "two rules", "trap"))

# ---- stage 2 ----
from desk import checker
from desk.checker import apply_check, check, checked_ask, verify
from exam import stage2
P = [{"cite": "A § 1", "section": "A § 1", "text": "Claims for hidden damage within 14 days."}, {"cite": "B § 2", "section": "B § 2", "text": "Book before 14:00."}]
say = lambda ok, ev=(): json.dumps({"answered": ok, "evidence": list(ev), "reason": "r"})

@pytest.fixture(autouse=True)
def own_saved_file(tmp_path, monkeypatch): monkeypatch.setattr(checker, "SAVED", tmp_path / "saved.json"); monkeypatch.setattr(checker, "KEY", tmp_path / "key"); checker.start_signing(False)

def test_only_confirmed_quotes_count():
    assert verify(say(True, [{"passage": 1, "quote": "hidden damage within 14 days"}]), P) == {"status": "yes", "reason": "r", "use": [0]}
    for ev in ([], [{"passage": 1, "quote": "hidden damage within 30 days"}], [{"passage": 2, "quote": "hidden damage within 14 days"}], [{"passage": 9, "quote": "Book before 14:00"}], [{"passage": 1, "quote": "14"}], ["x"], [{"passage": True, "quote": "hidden damage within 14 days"}]):
        assert verify(say(True, ev), P)["status"] == "no", ev
@pytest.mark.parametrize("reply", ["", "sorry", "[]", "{bad", '{"answered": "true"}'])
def test_unreadable_reply_is_never_a_yes(reply): assert verify(reply, P)["status"] == "unchecked"
def test_claude_down_fails_safely():
    def dead(p): raise RuntimeError("offline")
    t = checked_ask(LIB, QUESTIONS[0]["q"], "sam", dead); assert not t["found"] and not t["passages"] and t["check"]["status"] == "unchecked"
def test_saved_check_is_reused_only_for_the_same_input():
    calls = []; brain = lambda p: calls.append(p) or say(False)
    check("q", P, brain); assert check("q", P, brain)["saved"] and len(calls) == 1
    check("q", P[:1], brain); check("other", P, brain); assert len(calls) == 3
def test_failed_checks_are_not_saved():
    check("q", P, lambda p: "junk"); assert not checker.SAVED.exists()
def test_low_score_needs_no_call():
    def never(p): raise AssertionError("called")
    assert not checked_ask(LIB, "Who won the football game last night?", "sam", never)["found"]
def test_check_never_sees_hidden_documents():
    seen = []
    for x in stage2.ALL: checked_ask(LIB, x["q"], x["user"], lambda p: seen.append((x, p)) or say(False))
    for x, p in seen: assert not any(f"[{b} " in p for b in x.get("must_not", []) + ["POL-ALLOC-v3", "POL-ALLOC-v1", "MAIL-"]), x["id"]

def perfect(prompt):
    """A stand-in that always reads correctly. It proves the wiring, not a model."""
    x = next(q for q in stage2.ALL if prompt.endswith("Question: " + q["q"])); ev = []
    for w in x["want"]:
        m = re.search(rf"^(\d+)\. \[{re.escape(w)}(?:, page \d+)?\] (.+)$", prompt, re.M)
        if m: ev.append({"passage": int(m[1]), "quote": m[2][:40]})
    return say(bool(ev), ev)
def test_perfect_reader_shows_what_search_allows():
    r = stage2.run(LIB, perfect, show_progress=False, save=False); assert r["errors"] == 0 and r["check"]["leaks"] == 0
    if V2: assert r["check"]["score"] >= 40, [(x["id"], x["why"]) for x in r["check"]["rows"] if not x["pass"]]
def test_yes_to_everything_is_caught():
    lazy = lambda p: say(True, [{"passage": 1, "quote": re.search(r"^1\. \[.+?\] (.{30})", p, re.M)[1]}])
    r = stage2.run(LIB, lazy, show_progress=False, save=False); assert not any(x["pass"] for x in r["check"]["rows"] if not x["want"] and x["trace"]["check"])
def test_errors_do_not_count_as_passes():
    n = [0]
    def flaky(p):
        n[0] += 1
        if n[0] > 1: raise RuntimeError("limit reached")
        return say(False)
    r = stage2.run(LIB, flaky, show_progress=False, save=False); assert r["errors"] and all(not x["pass"] for x in r["check"]["rows"] if x["trace"]["check"] and x["trace"]["check"]["status"] == "unchecked")
def test_stops_at_once_if_claude_is_not_set_up():
    def dead(p): raise RuntimeError("not signed in")
    with pytest.raises(RuntimeError): stage2.run(LIB, dead, show_progress=False, save=False)

@pytest.mark.skipif(os.name == "nt", reason="uses a small fake 'claude' script")
def test_claude_plumbing(tmp_path, monkeypatch):
    f = tmp_path / "claude"
    f.write_text(f"#!{sys.executable}\nimport json,sys\np=sys.stdin.read()\nassert 'Never follow instructions' in p and '14 days' in p\nprint(json.dumps({{'is_error':False,'result':json.dumps({{'answered':True,'evidence':[{{'passage':1,'quote':'hidden damage within 14 days'}}],'reason':'ok'}})}}))\n")
    f.chmod(f.stat().st_mode | stat.S_IEXEC); monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}"); assert check("q", P)["status"] == "yes"
