"""Audits the made-up orders and marks the result.

python run.py              asks what to run
python run.py code         step 2: rules in code only
python run.py keywords     step 3 without AI, for comparison
python run.py claude       step 3 with Claude. Uses your Console API key and costs a few cents
python run.py review       step 5: decide which findings become tickets
Add --all to list every finding.
"""
import json, sys
from pathlib import Path
from audit_mesh.exam import mark, mark_fresh, verdict
from audit_mesh.make_data import DB, TOTAL, build
from audit_mesh.policy import Policies
from audit_mesh.reader import LIMIT, Claude, Keywords, Reader, finish
from audit_mesh.rules import Auditor, as_rows

HERE = Path(__file__).resolve().parent
FRESH = HERE / "data" / "fresh_texts.json"
RULES = {"one-date": r"Give one new date, not a range", "second-change": r"A second change to the same order needs the supply chain manager to call the customer", "freight-size": r"Oversize pallets cannot fly"}
FAMILY = {"one-date": "SOP-REPROMISE", "second-change": "SOP-REPROMISE", "freight-size": "SOP-EXPEDITE"}


def save(name: str, **data) -> Path:
    f = HERE / "results" / f"{name}.json"; f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"); return f

def show(findings, everything: bool):
    for kind in ("breach", "unclear"):
        some = [f for f in findings if f.verdict == kind]; print(f"\n{kind.upper()} ({len(some)})")
        for f in some if everything else some[:5]: print(f"  {f.order}  {f.rule:<17} {f.why}\n           {f.cite or 'no rule to cite'}")
        if not everything and len(some) > 5: print(f"  ... and {len(some) - 5} more. Use --all to see them.")

def show_marks(m: dict, name: str):
    print(f"\nMARKS: {TOTAL} orders, {name}\n  Breaches found      {m['found']} of {m['breaches']}\n  False alarms        {len(m['false_alarms'])}"
          f"\n  Passed to a person  {m['unclear_found']} of {m['unclear']}, plus {len(m['unclear_extra'])} that didn't need it")
    if m["texts_to_read"]: print(f"  Texts to read       {m['texts_to_read']}, hiding {len(m['missed_but_waiting_to_be_read'])} breaches")
    print(f"  Missed silently     {len(m['missed_silently'])}")

def show_misses(m: dict):
    for label in ("false_alarms", "missed_silently"):
        for x in m[label]: print(f"    {label.replace('_', ' ')}: {x['name']}" + (f" ({x['order']}, {x['rule']})" if "order" in x else f": {' / '.join(x['text'])}"))

def read_texts(brain, auditor: Auditor, findings, key, everything: bool) -> Path:
    reader = Reader(brain, auditor.roles); done, rows = finish(findings, reader)
    cases = json.loads(FRESH.read_text(encoding="utf-8")); policies = Policies()
    quote = {r: policies.rule(FAMILY[r], p, auditor.as_of).quote for r, p in RULES.items()}
    answers = reader.read([(c["rule"], quote[c["rule"]], tuple(c["text"])) for c in cases])
    m, fresh = mark(done, key), mark_fresh(cases, answers); result = verdict(m, fresh, reader.failed)
    show(done, everything); show_marks(m, f"code + {brain.name}"); show_misses(m)
    print(f"\nFRESH TEXTS: {fresh['texts']}, written before the instructions\n  Breaches found      {fresh['found']} of {fresh['breaches']}\n  False alarms        {len(fresh['false_alarms'])}"
          f"\n  Sent to a person    {fresh['sent_to_a_person']}\n  Missed silently     {len(fresh['missed_silently'])}\n  Exactly right       {fresh['right']} of {fresh['texts']}"); show_misses(fresh)
    print(f"\n{result}\nCalls: {reader.calls}. Cost: ${reader.spent:.4f}.")
    return save(f"step3_{brain.name}", result=result, calls=reader.calls, cost=round(reader.spent, 6), marks=m, fresh=fresh, readings=rows,
                fresh_readings=[{**c, **a} for c, a in zip(cases, answers)], findings=as_rows(done))


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    choice = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
    if choice is None:
        print("1  Rules in code only\n2  Code + keywords, no AI\n3  Code + Claude (your Console API key, a few cents)\n4  Review findings and file tickets")
        choice = {"1": "code", "2": "keywords", "3": "claude", "4": "review"}.get(input("Choose 1, 2, 3 or 4: ").strip())
    if choice == "review":
        try: import review
        except ImportError as e: sys.exit(f"A package is missing ({e.name}). Use START.cmd, or run: pip install -r requirements.txt")
        return review.main()
    if choice not in ("code", "keywords", "claude"): sys.exit("Choose code, keywords, claude or review.")
    everything = "--all" in sys.argv; brain = None
    if choice == "claude":
        from desk.api_call import get_key
        print(f"Only made-up text is sent. The run stops asking once it has spent ${LIMIT:.2f}.")
        try: key = get_key()
        except (EOFError, KeyboardInterrupt): key = ""
        if not key: sys.exit("No key, so nothing was sent.")
        try: brain = Claude(key)
        except ImportError: sys.exit("The anthropic package is missing. Use START.cmd, or run: pip install -r requirements.txt")
    elif choice == "keywords": brain = Keywords()
    answers = build(); auditor = Auditor(DB); findings = auditor.run()
    if brain is None:
        m = mark(findings, answers); show(findings, everything); show_marks(m, "code only"); show_misses(m)
        f = save("step2_code_only", marks=m, findings=as_rows(findings))
    else:
        try: f = read_texts(brain, auditor, findings, answers, everything)
        except RuntimeError as e: sys.exit(f"Stopped: {e}")
    print(f"\nFull list: {f}")


if __name__ == "__main__": main()
