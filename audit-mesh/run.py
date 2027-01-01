"""Makes the records, audits them with code only, and marks the result.   python run.py [--all]"""
import json, sys
from pathlib import Path
from audit_mesh.exam import mark
from audit_mesh.make_data import DB, TOTAL, build
from audit_mesh.rules import Auditor, as_rows

RESULTS = Path(__file__).resolve().parent / "results" / "step2_code_only.json"


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    key = build(); findings = Auditor(DB).run(); m = mark(findings, key)
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps({"marks": m, "findings": as_rows(findings)}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    shown = [f for f in findings if f.verdict != "to read"]
    for verdict in ("breach", "unclear"):
        some = [f for f in shown if f.verdict == verdict]; print(f"\n{verdict.upper()} ({len(some)})")
        for f in some if "--all" in sys.argv else some[:5]: print(f"  {f.order}  {f.rule:<17} {f.why}\n           {f.cite or 'no rule to cite'}")
        if "--all" not in sys.argv and len(some) > 5: print(f"  ... and {len(some) - 5} more. Use --all to see them.")
    print(f"\nMARKS: {TOTAL} orders, code only\n  Breaches found      {m['found']} of {m['breaches']}\n  False alarms        {len(m['false_alarms'])}"
          f"\n  Passed to a person  {m['unclear_found']} of {m['unclear']}, plus {len(m['unclear_extra'])} that didn't need it"
          f"\n  Texts to read       {m['texts_to_read']}, hiding {len(m['missed_but_waiting_to_be_read'])} breaches\n  Missed silently     {len(m['missed_silently'])}")
    for label in ("false_alarms", "unclear_extra", "missed_silently"):
        for x in m[label]: print(f"  {label}: {x}")
    print(f"\nFull list: {RESULTS}")


if __name__ == "__main__": main()
