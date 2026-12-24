import json
from types import SimpleNamespace as N
import pytest
from policy_desk.smart_library import open_library
from desk import checker
from desk.api_call import DirectAPI, SHAPE, price
from desk.gateway import SMALL, Gateway
from exam import drills, stage5, stage6
from tests.test_gateway import P, oracle, yes

LIB = open_library()
@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch): monkeypatch.setattr(checker, "SAVED", tmp_path / "saved.json"); monkeypatch.setattr(checker, "KEY", tmp_path / "key"); checker.start_signing(False)

class Client:
    """Stands in for the Anthropic client and records what would be sent."""
    def __init__(self, answer, stop="end_turn", fail=None): self.sent, self.answer, self.stop, self.fail, self.messages = [], answer, stop, fail, self
    def create(self, **k):
        self.sent.append(k)
        if self.fail: raise self.fail
        return N(content=[N(type="thinking", thinking="x"), N(type="text", text=self.answer(k["messages"][0]["content"]))], stop_reason=self.stop, usage=N(input_tokens=1000, output_tokens=200))
def api(tmp_path, client, **k): return Gateway(DirectAPI(client=client), {"desk_per_day": 1, "person_per_day": 1}, tmp_path / "spend.jsonl", **k)

def test_price(): assert price("haiku", 1_000_000, 1_000_000) == pytest.approx(.60) and price("sonnet", 1000, 200) == pytest.approx(.004)
def test_request_and_cost(tmp_path):
    c = Client(lambda p: yes); g = api(tmp_path, c); v = g.decide("q", P, "sam", False); k = c.sent[0]
    assert v["status"] == "yes" and k["model"] == "claude-haiku-5-5" and k["output_config"]["format"]["schema"] is SHAPE and g.used() == pytest.approx(.0002) and g.rows[0]["via"] == "api" and g.rows[0]["tokens_in"] == 1000
def test_cut_off_reply_is_paid_for_but_not_trusted(tmp_path):
    g = api(tmp_path, Client(lambda p: yes, stop="max_tokens"), backup=False); assert g.decide("q", P, "sam", False)["status"] == "unchecked" and g.used() > 0
@pytest.mark.parametrize("code,word", [(401, "key"), (402, "credit"), (429, "Wait"), (500, "500")])
def test_errors_are_explained_and_never_show_the_key(tmp_path, code, word):
    e = Exception("boom"); e.status_code = code; v = api(tmp_path, Client(None, fail=e), backup=False).decide("q", P, "sam", False); assert v["status"] == "unchecked" and word in v["reason"]
def test_api_and_claude_code_verdicts_are_kept_apart(tmp_path):
    checker.check("q", P, lambda p: drills.say(False)); c = Client(lambda p: yes); assert api(tmp_path, c).decide("q", P, "sam")["status"] == "yes" and len(c.sent) == 1
def test_second_opinion_is_off_by_default(tmp_path):
    calls = []; g = Gateway(lambda p, m, t: calls.append(m) or {"text": drills.say(False), "seconds": 1, "cost": .01}, spend=tmp_path / "s.jsonl"); g.decide("q", P, "sam", False); assert calls == [SMALL]
def test_whole_comparison(tmp_path):
    s = tmp_path / "spend.jsonl"
    with pytest.raises(RuntimeError): stage6.compare(LIB, tmp_path, s)          # nothing saved yet
    stage5.run(LIB, Gateway(oracle, spend=s, second_opinion=True), show_progress=False)
    a = stage6.compare(LIB, tmp_path, s); assert [v["name"] for v in a["versions"]] == ["Search only", "Haiku + Sonnet", "Haiku"]
    c = Client(lambda p: oracle(p, "sonnet", 0)["text"]); r = stage6.api_exam(LIB, DirectAPI(client=c), .10, False, spend=s); assert r["errors"] == 0 and r["new_calls"] == r["asked"] == len(c.sent)
    (tmp_path / "stage6_api.json").write_text(json.dumps(r)); b = stage6.compare(LIB, tmp_path, s); d = {v["name"]: v for v in b["versions"]}
    assert b["differ"] == ["Q12", "Q21"] and d["Haiku, direct"]["per_right"] < d["Haiku"]["per_right"] < d["Haiku + Sonnet"]["per_right"] and d["Search only"]["wrong_yes"] > 10
    for v in b["versions"]: assert v["right"] + v["wrong_yes"] + v["wrong_no"] == v["of"] == 54
    assert "/*DATA*/null" not in stage6.page(b, tmp_path / "c.html").read_text(encoding="utf-8")
def test_api_exam_stops_at_its_cap(tmp_path):
    r = stage6.api_exam(LIB, DirectAPI(client=Client(lambda p: drills.say(False))), .01, False, False, tmp_path / "s.jsonl"); assert r["errors"] and r["spent"] <= .0101
