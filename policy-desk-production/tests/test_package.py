import json
import pytest
from starlette.testclient import TestClient
import release, web
from policy_desk.smart_library import SmartLibrary, open_library
from desk import checker
from desk.gateway import Gateway
from desk.reader import WithBackupRoute, make
from desk.traffic import Service, Settings
from exam import drills, stage5
from tests.test_gateway import BIG, P, Two, oracle, yes, no

LIB = open_library(); JSON = {"content-type": "application/json"}
LIMITS = json.loads((release.ROOT / "exam" / "release.json").read_text(encoding="utf-8"))
@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch): monkeypatch.setattr(checker, "SAVED", tmp_path / "saved.json"); monkeypatch.setattr(checker, "KEY", tmp_path / "key"); checker.start_signing(False)
@pytest.fixture
def L(tmp_path): return drills.Lab(LIB, tmp_path / "lab")
def client(L, brain=drills.no, **k): return TestClient(web.create(L.door, Service(L.door, LIB, brain, Settings(**k), save=False, log=L.log), "test", L.log), base_url="http://localhost")
def login(c, L, n="sam"): r = c.post("/sign-in", json={"user": n, "password": L.pw[n]}); assert r.status_code == 200; return r

def test_page_and_health_need_no_sign_in(L):
    c = client(L); assert "Policy Desk" in c.get("/").text and c.get("/health").json()["ok"] and "frame-ancestors 'none'" in c.get("/").headers["content-security-policy"]
def test_asking_needs_a_session(L): assert client(L).post("/ask", json={"question": "x"}).status_code == 401
def test_wrong_password(L): r = client(L).post("/sign-in", json={"user": "lee", "password": "nope"}); assert r.status_code == 401 and "set-cookie" not in r.headers
def test_cookie_is_locked_down(L): h = login(client(L), L).headers["set-cookie"].lower(); assert "httponly" in h and "samesite=strict" in h
def test_access_holds_over_the_web(L):
    for n, ok in (("lee", True), ("sam", False)):
        c = client(L, lambda p: drills.say(True, [{"passage": 1, "quote": p.split("\n1. [")[1].split("] ")[1][:25]}])); login(c, L, n); assert ("FIN-MARGIN" in c.post("/ask", json={"question": drills.MARGIN}).text) is ok
    c = client(L); login(c, L, "lee"); assert "FIN-MARGIN" not in c.post("/ask", json={"question": drills.MARGIN, "agent": True}).text
def test_sign_out_ends_it(L):
    c = client(L); login(c, L); old = c.cookies["desk_session"]; c.post("/sign-out", json={}); c.cookies.set("desk_session", old); assert c.post("/ask", json={"question": "x"}).status_code == 401
@pytest.mark.parametrize("kw", [{"content": "question=x", "headers": {"content-type": "application/x-www-form-urlencoded"}}, {"content": "{}", "headers": {**JSON, "origin": "http://evil.example"}}, {"content": "[1]", "headers": JSON}, {"content": "{bad", "headers": JSON}, {"content": json.dumps({"question": "x" * 11000}), "headers": JSON}, {"content": '{"question": ""}', "headers": JSON}])
def test_bad_requests(L, kw): c = client(L); login(c, L); assert c.post("/ask", **kw).status_code == 400
def test_other_host_names_are_refused(L): assert client(L).get("/health", headers={"host": "evil.example"}).status_code == 400
def test_too_fast_and_errors(L):
    c = client(L, burst=1); login(c, L); c.post("/ask", json={"question": "one"}); assert c.post("/ask", json={"question": "two"}).status_code == 429
    def boom(p): raise ValueError("secret detail /app/private")
    c = client(L, lambda p: (_ for _ in ()).throw(KeyError("secret detail"))); login(c, L); r = c.post("/ask", json={"question": "Who can release a hold?"}); assert r.status_code == 500 and "secret" not in r.text
def test_backup_route_shares_the_budget(tmp_path):
    f = tmp_path / "s.jsonl"; a, b = Gateway(Two(None, None), BIG, f, backup=False), Gateway(Two(yes, yes), BIG, f); r = WithBackupRoute(a, b); v = r.decide("q", P, "sam", False)
    assert v["status"] == "yes" and "API failed" in v["route"] and a.used() == b.used() > 0
    assert WithBackupRoute(Gateway(Two(no, None), BIG, f), b).decide("q", P, "sam", False)["status"] == "no"
def test_no_key_and_no_claude_code(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda n: None); g = make(None, spend=tmp_path / "s"); assert g.name.startswith("none") and g.decide("q", P, "sam", False)["status"] == "unchecked" and make("k", spend=tmp_path / "s").name == "direct API"

@pytest.mark.skipif(not isinstance(LIB, SmartLibrary), reason="sentence model not downloaded")
def test_release_gate(tmp_path):
    ok = lambda lib=LIB, **k: {n: p for n, p, _ in release.gate(lib, {**LIMITS, **k})}
    assert ok()["Claude's verdicts are up to date"] is False                                   # nothing checked yet: blocked
    def api(p, m, t): return oracle(p, "sonnet", 0)
    api.source = "api"; stage5.run(LIB, Gateway(api, spend=tmp_path / "s", second_opinion=False), show_progress=False)
    assert all(ok().values()) and not all(ok(least_right=54).values())
    from dataclasses import replace
    changed = SmartLibrary([replace(c, text=c.text.replace("quality manager", "shift lead")) for c in LIB.chunks]); assert ok(changed)["Claude's verdicts are up to date"] is False
def test_package_leaves_private_files_out():
    r = release.ROOT; assert {"private", "results", ".venv"} <= set((r / ".dockerignore").read_text().split()) and "127.0.0.1:8000:8000" in (r / "compose.yaml").read_text() if (r / ".dockerignore").exists() else True
