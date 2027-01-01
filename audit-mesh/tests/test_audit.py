import shutil, sqlite3
from datetime import date
import pytest
from audit_mesh.exam import mark
from audit_mesh.make_data import TOTAL, build
from audit_mesh.policy import DOCUMENTS, CannotTell, Policies
from audit_mesh.rules import Auditor

FLOOR = r"Promises never leave less than (\d+) percent of safety stock"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp("data"); db = d / "orders.db"
    return db, build(db, d / "key.json")

def change(made, tmp_path, sql, *values):
    db = tmp_path / "changed.db"; shutil.copy(made[0], db)
    con = sqlite3.connect(db); con.execute(sql, values); con.commit(); con.close()
    return db

def order(key, name): return next(k["order"] for k in key if k["name"] == name)


# ---- the records and the answer key ----
def test_answer_key_has_30_breaches(made):
    key = made[1]; kinds = [k["kind"] for k in key]
    assert sum(v == "breach" for k in key for v in k["answers"].values()) == 30
    assert (kinds.count("code"), kinds.count("text"), kinds.count("fine")) == (23, 7, 20)
def test_same_seed_same_records(made, tmp_path):
    assert build(tmp_path / "b.db", tmp_path / "b.json") == made[1]
    dump = lambda p: list(sqlite3.connect(p).iterdump())
    assert dump(tmp_path / "b.db") == dump(made[0])
def test_records_make_sense(made):
    con = sqlite3.connect(made[0])
    assert con.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == TOTAL
    assert not con.execute("SELECT o.id FROM orders o JOIN expedites e ON e.order_id = o.id GROUP BY o.id HAVING SUM(e.qty) > o.qty").fetchall()


# ---- the audit ----
@pytest.mark.parametrize("seed", [2027, 1, 2, 3, 4, 5])
def test_code_finds_what_records_can_show_and_nothing_else(tmp_path, seed):
    key = build(tmp_path / "o.db", tmp_path / "k.json", seed); m = mark(Auditor(tmp_path / "o.db").run(), key)
    assert m["found"] == 23 and m["unclear_found"] == m["unclear"] == 7
    assert m["false_alarms"] == m["unclear_extra"] == m["missed_silently"] == []
def test_every_text_breach_is_waiting_to_be_read(made):
    waiting = {x["order"] for x in mark(Auditor(made[0]).run(), made[1])["missed_but_waiting_to_be_read"]}
    assert waiting == {k["order"] for k in made[1] if k["kind"] == "text"}
@pytest.mark.parametrize("rule", ["safety-floor", "safety-approval", "stock-data", "tell-customer", "reason-code", "second-change", "freight-worth-it", "freight-size", "cost-approval"])
def test_the_exam_notices_a_missing_check(made, rule):
    m = mark(Auditor(made[0], skip={rule}).run(), made[1]); assert m["found"] < 23 and m["missed_silently"]
def test_every_quote_is_in_the_policy_word_for_word(made):
    texts = {d.id: d.text for d in Policies().documents}
    for f in Auditor(made[0]).run():
        if f.verdict == "breach": assert f.quote and f.quote in texts[f.cite.split(" § ")[0]]
def test_an_unusable_row_does_not_hide_a_breach(made, tmp_path):
    so = order(made[1], "26-hour-old stock reading")
    db = change(made, tmp_path, "INSERT INTO promises SELECT 'PR-9999', order_id, requester, promised_at, qty, on_hand, safety_stock, NULL, note FROM promises WHERE order_id = ?", so)
    assert {f.verdict for f in Auditor(db).run() if (f.order, f.rule) == (so, "stock-data")} == {"breach", "unclear"}
def test_an_unknown_approver_does_not_count(made, tmp_path):
    so = order(made[1], "exactly 20% left, approved")
    db = change(made, tmp_path, "UPDATE approvals SET approver = 'nobody' WHERE order_id = ?", so)
    assert any((f.order, f.rule, f.verdict) == (so, "safety-approval", "breach") for f in Auditor(db).run())


# ---- the policies ----
def test_the_version_in_force_that_day_is_used():
    p = Policies()
    assert p.rule("POL-ALLOC", FLOOR, date(2026, 6, 30)).numbers == (0,) and p.rule("POL-ALLOC", FLOOR, date(2026, 7, 1)).numbers == (20,)
def test_the_fake_version_3_is_ignored():
    assert Policies().in_force("POL-ALLOC", date(2026, 12, 18)).id == "POL-ALLOC-v2"
def test_reworded_policy_means_unclear_not_a_pass(made, tmp_path):
    shutil.copytree(DOCUMENTS, tmp_path / "docs"); f = tmp_path / "docs" / "policies" / "POL-ALLOC-v2.md"
    f.write_text(f.read_text(encoding="utf-8").replace("never leave less than 20 percent", "should keep a sensible amount"), encoding="utf-8")
    p = Policies(tmp_path / "docs")
    with pytest.raises(CannotTell): p.rule("POL-ALLOC", FLOOR, date(2026, 10, 1))
    found = {(f.order, f.verdict) for f in Auditor(made[0], p).run() if f.rule == "safety-floor"}
    assert (order(made[1], "12% left, nobody asked"), "unclear") in found and not any(v == "breach" for _, v in found)
