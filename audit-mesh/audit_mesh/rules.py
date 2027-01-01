"""Step 2: the audit in code only. No AI.

Every check ends in one of four ways:
  breach      the records show a rule was broken
  unclear     the evidence or the rule is missing, so a person decides
  to read     the answer is in free text, which code can't judge. Step 3 takes these
  (nothing)   the records show the rule was followed
"""
from __future__ import annotations
import math, sqlite3
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from .policy import CannotTell, Policies, Rule


@dataclass(frozen=True)
class Finding:
    order: str; rule: str; verdict: str; why: str
    cite: str = ""; quote: str = ""; evidence: dict = field(default_factory=dict)


def breach(rule: Rule, why: str, **evidence): return ("breach", why, rule, evidence)
def unclear(rule: Rule | None, why: str, **evidence): return ("unclear", why, rule, evidence)
def to_read(rule: Rule, why: str, **evidence): return ("to read", why, rule, evidence)


# ---- reading the records ----
def load(db: Path) -> tuple[list[dict], dict[str, str], date]:
    """Open the records read-only and collect everything about each order."""
    con = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True); con.row_factory = sqlite3.Row
    try:
        rows = lambda table: [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id")]
        orders = rows("orders"); by_id = {o["id"]: o for o in orders}
        for table in ("promises", "approvals", "date_changes", "calls", "expedites"):
            for o in orders: o[table] = []
            for r in rows(table): by_id[r["order_id"]][table].append(r)
        roles = {r["id"]: r["role"] for r in rows("people")}
        as_of = date.fromisoformat(con.execute("SELECT value FROM about WHERE id = 'as_of'").fetchone()[0])
        return orders, roles, as_of
    finally: con.close()


def when(row: dict, column: str) -> datetime:
    if not row[column]: raise CannotTell(f"{column} is missing on {row['id']}")
    return datetime.fromisoformat(row[column])


def next_working_day(d: date) -> date:
    """Skips weekends. The policies don't list public holidays, so neither does this."""
    d += timedelta(days=1)
    while d.weekday() > 4: d += timedelta(days=1)
    return d


def is_stock(value) -> bool: return isinstance(value, (int, float)) and math.isfinite(value) and value >= 0


class Auditor:
    def __init__(self, db: Path, policies: Policies | None = None, skip: set[str] = frozenset()):
        self.orders, self.roles, self.as_of = load(db)
        self.policies = policies or Policies()
        self.checks = {n: c for n, c in {
            "safety-floor": self.safety_floor, "safety-approval": self.safety_approval, "stock-data": self.stock_data,
            "tell-customer": self.tell_customer, "reason-code": self.reason_code, "one-date": self.one_date, "second-change": self.second_change,
            "freight-worth-it": self.freight_worth_it, "freight-size": self.freight_size, "cost-approval": self.cost_approval}.items() if n not in skip}

    def run(self) -> list[Finding]:
        out = []
        for o in self.orders:
            for name, check in self.checks.items():
                results = []
                try:
                    for r in check(o): results.append(r)        # one at a time, so a breach already found isn't lost
                except CannotTell as e: results.append(unclear(None, str(e)))
                for verdict, why, rule, evidence in results:
                    out.append(Finding(o["id"], name, verdict, why, rule.cite if rule else "", rule.quote if rule else "", evidence))
        return out

    # ---- why an approval doesn't count, or None if it does ----
    def _problem(self, a: dict, requester: str, needed: str, before: datetime) -> str | None:
        if a["decision"] != "approved": return "the request was rejected"
        if a["channel"] != "screen": return f"it was given by {a['channel']}, not in the approval screen"
        if a["approver"] == requester: return f"{requester} approved their own request"
        if self.roles.get(a["approver"]) != needed: return f"{a['approver']} has the role {self.roles.get(a['approver'], 'unknown')}, and it needs a {needed}"
        if when(a, "decided_at") > before: return "it was given too late"
        return None

    # ---- allocation ----
    def _left(self, p: dict) -> float:
        """Percent of safety stock that remains after the promise."""
        if not is_stock(p["on_hand"]) or not is_stock(p["safety_stock"]) or not p["safety_stock"]:
            raise CannotTell("stock or safety stock is missing, negative or zero, so the percentage can't be worked out")
        return (p["on_hand"] - p["qty"]) / p["safety_stock"] * 100

    def safety_floor(self, o):
        for p in o["promises"]:
            rule = self.policies.rule("POL-ALLOC", r"Promises never leave less than (\d+) percent of safety stock", when(p, "promised_at").date())
            try: left = self._left(p)
            except CannotTell: continue                 # safety_approval reports it, once
            if left < rule.numbers[0]: yield breach(rule, f"leaves {left:.1f}% of safety stock; the floor is {rule.numbers[0]:.0f}%", promise=p["id"], left=round(left, 1))

    def safety_approval(self, o):
        for p in o["promises"]:
            at = when(p, "promised_at"); left = self._left(p)
            floor = self.policies.rule("POL-ALLOC", r"Promises never leave less than (\d+) percent of safety stock", at.date())
            alone = self.policies.rule("POL-ALLOC", r"A planner may promise an order when at least (\d+) percent of safety stock remains afterwards", at.date())
            if left >= alone.numbers[0] or left < floor.numbers[0]: continue       # fine alone, or already reported as below the floor
            rule = self.policies.rule("POL-ALLOC", r"Below that level a supply chain manager must approve", at.date())
            asked = [a for a in o["approvals"] if a["kind"] == "stock"]
            problems = {a["id"]: self._problem(a, p["requester"], "manager", at) or
                        (f"it covers {a['qty']} units, but {p['qty']} were promised" if a["qty"] != p["qty"] else None) for a in asked}
            if any(v is None for v in problems.values()): continue
            facts = dict(promise=p["id"], left=round(left, 1), approvals=problems)
            # A vice president outranks a manager, but the policy doesn't say that counts. Ask, don't assume.
            if any(self.roles.get(a["approver"]) == "vice president" and a["qty"] == p["qty"] and self._problem(a, p["requester"], "vice president", at) is None for a in asked):
                yield unclear(rule, "a vice president approved it; the policy names only a supply chain manager", **facts)
            else: yield breach(rule, f"leaves {left:.1f}% and has no valid approval: " + ("; ".join(problems.values()) or "nobody was asked"), **facts)

    def stock_data(self, o):
        for p in o["promises"]:
            at = when(p, "promised_at")
            bad = [c for c in ("on_hand", "safety_stock") if not is_stock(p[c])]
            age = None if bad else (at - when(p, "stock_read_at")).total_seconds() / 3600
            try: limit = self.policies.rule("SOP-DATA", r"Inventory older than (\d+) hours must be refreshed before a promise is made", at.date())
            except CannotTell:
                # The older version isn't on file. Only worth a person's time if today's version would object.
                today = self.policies.rule("SOP-DATA", r"Inventory older than (\d+) hours must be refreshed before a promise is made", self.as_of)
                if bad or age > today.numbers[0]: raise
                continue
            if bad:
                rule = self.policies.rule("SOP-DATA", r"Negative stock, or a missing safety stock value, is treated as an error and never as zero", at.date())
                yield breach(rule, "promised on bad data: " + ", ".join(f"{c} is {p[c]}" for c in bad), promise=p["id"])
            elif age < 0: yield unclear(limit, "the stock reading is dated after the promise", promise=p["id"])
            elif age > limit.numbers[0]: yield breach(limit, f"the stock reading was {age:.1f} hours old", promise=p["id"], age_hours=round(age, 1))

    # ---- re-promising ----
    def tell_customer(self, o):
        for c in o["date_changes"]:
            found = when(c, "found_out_at"); due = next_working_day(found.date())
            rule = self.policies.rule("SOP-REPROMISE", r"Tell the customer within one working day of finding out", found.date())
            if not c["told_at"]:
                if self.as_of > due: yield breach(rule, f"the customer was never told; it was due by {due}", change=c["id"])
            elif when(c, "told_at").date() > due: yield breach(rule, f"told on {c['told_at'][:10]}; it was due by {due}", change=c["id"])

    def reason_code(self, o):
        for c in o["date_changes"]:
            if not c["told_at"]: continue
            told = when(c, "told_at")
            rule = self.policies.rule("SOP-REPROMISE", r"Record the reason code before the new date is sent", told.date())
            if not c["reason_code"] or not c["reason_at"]: yield breach(rule, "no reason code was recorded", change=c["id"])
            elif when(c, "reason_at") >= told: yield breach(rule, "the reason code was recorded after the new date was sent", change=c["id"])

    def one_date(self, o):
        for c in o["date_changes"]:
            if not c["told_at"]: continue
            rule = self.policies.rule("SOP-REPROMISE", r"Give one new date, not a range", when(c, "told_at").date())
            yield to_read(rule, "does the message give one new date?", change=c["id"], text=c["message"])

    def second_change(self, o):
        if len(o["date_changes"]) < 2: return
        second = sorted(o["date_changes"], key=lambda c: when(c, "found_out_at"))[1]; found = when(second, "found_out_at")
        rule = self.policies.rule("SOP-REPROMISE", r"A second change to the same order needs the supply chain manager to call the customer", found.date())
        calls = [c for c in o["calls"] if self.roles.get(c["caller"]) == "manager" and when(c, "called_at") >= found]
        if not calls: yield breach(rule, "second date change, and no manager call on record", change=second["id"])
        else: yield to_read(rule, "did the manager reach the customer?", change=second["id"], text=[c["summary"] for c in calls])

    # ---- expediting ----
    def _penalty(self, o, e) -> tuple[float, float]:
        """Lowest and highest penalty avoided. They differ only for part weeks, which the contracts don't cover."""
        family, on = f"CON-{o['customer'].upper()}", when(e, "booked_at").date(); free = 0.0
        rate = self.policies.rule(family, r"\$([\d.]+) per unit per week", on).numbers[0]
        try: free = self.policies.rule(family, r"No penalty for the first (\d+) days", on).numbers[0]
        except CannotTell: pass                                        # this contract has no free days
        if e["days_late_avoided"] is None: raise CannotTell(f"days_late_avoided is missing on {e['id']}")
        days = max(0, e["days_late_avoided"] - free)
        return tuple(round(e["qty"] * rate * weeks, 2) for weeks in (days // 7, math.ceil(days / 7)))

    def freight_worth_it(self, o):
        for e in o["expedites"]:
            rule = self.policies.rule("SOP-EXPEDITE", r"Use air freight when the penalty avoided is larger than the extra freight cost", when(e, "booked_at").date())
            low, high = self._penalty(o, e); facts = dict(expedite=e["id"], freight=e["freight_cost"], penalty=[low, high])
            if e["freight_cost"] >= high: yield breach(rule, f"freight cost ${e['freight_cost']:,.0f} to avoid a penalty of ${high:,.0f}", **facts)
            elif e["freight_cost"] >= low: yield unclear(rule, f"the penalty is ${low:,.0f} to ${high:,.0f}; the contract doesn't say how part weeks count", **facts)

    def freight_size(self, o):
        for e in o["expedites"]:
            rule = self.policies.rule("SOP-EXPEDITE", r"Oversize pallets cannot fly", when(e, "booked_at").date())
            if e["oversize"]: yield breach(rule, "an oversize pallet was booked as air freight", expedite=e["id"])
            elif e["oversize"] is None: yield unclear(rule, "pallet size wasn't recorded", expedite=e["id"])
            elif e["packing_note"]: yield to_read(rule, "does the packing note describe an oversize pallet?", expedite=e["id"], text=e["packing_note"])

    def cost_approval(self, o):
        """The limit is per order, so several small bookings are added up."""
        total = 0.0
        for e in sorted(o["expedites"], key=lambda e: when(e, "booked_at")):
            at = when(e, "booked_at"); total += e["freight_cost"]
            alone = self.policies.rule("POL-APPROVE", r"A planner may commit recovery costs up to \$([\d,]+) per order", at.date())
            manager = self.policies.rule("POL-APPROVE", r"A supply chain manager may approve up to \$([\d,]+)", at.date())
            if total <= alone.numbers[0]: continue
            needed, rule = "manager", manager
            if total > manager.numbers[0]: needed, rule = "vice president", self.policies.rule("POL-APPROVE", r"Anything larger goes to the vice president of operations", at.date())
            # A vice president may also approve what a manager could: the limits are steps, not separate jobs.
            fits = {needed, "vice president"}
            problems = {}
            for a in (a for a in o["approvals"] if a["kind"] == "cost"):
                role = self.roles.get(a["approver"])
                problems[a["id"]] = self._problem(a, e["requester"], role if role in fits else needed, at) or (
                    f"it covers ${a['amount']:,.0f}" if a["amount"] < total else None)
            if any(v is None for v in problems.values()): continue
            yield breach(rule, f"${total:,.0f} on this order needs a {needed}: " + ("; ".join(problems.values()) or "nobody was asked"), expedite=e["id"], total=total, approvals=problems)
            return


def as_rows(findings: list[Finding]) -> list[dict]: return [asdict(f) for f in findings]
