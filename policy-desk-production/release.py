"""Stage 7: may this version go out?   python release.py

  1. Automatic tests, with a stand-in for Claude.
  2. Search: are the right rules still found, and is anything restricted shown?
  3. Claude's verdicts: replayed from the signed checks you saved, so it costs nothing. If you changed a document, a question
     or the instructions, the old verdicts no longer apply, and this says so instead of passing.
"""
from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def gate(lib, limits: dict) -> list[tuple[str, bool, str]]:
    from desk.gateway import Gateway
    from exam import stage5
    from exam.run_exam import run
    from exam.stage6 import MONEY, score
    s = run(lib, 5, None, stage5.EVERY); need = [x for x in s["rows"] if x["want"]]; found = sum(x["pass"] for x in need)
    out = [("Search finds the right rules", found >= limits["least_rules_found"], f"{found} of {len(need)}, needs {limits['least_rules_found']}"),
           ("Nothing restricted is shown", s["leaks"] <= limits["most_leaks"], f"{s['leaks']} shown")]
    asked = []
    def nobody(prompt, model, timeout): asked.append(1); raise RuntimeError("not checked since something changed")
    nobody.source = "api"
    g = Gateway(nobody, MONEY, second_opinion=False, backup=False)
    try: r = stage5.run(lib, g, show_progress=False)
    except RuntimeError: r = None
    if r is None or r["errors"]:
        n = "The first question has" if r is None else f"{r['errors']} questions have"
        return out + [("Claude's verdicts are up to date", False, f"{n} no saved verdict from the direct API. Run menu 19, then try again.")]
    v = score(r["gateway"])
    return out + [("Claude's verdicts are up to date", True, "all replayed from signed checks"), ("Enough right answers", v["right"] >= limits["least_right"], f"{v['right']} of {v['of']}, needs {limits['least_right']}"),
                  ("No wrong \"yes\"", v["wrong_yes"] <= limits["most_wrong_yes"], f"{v['wrong_yes']} found, allowed {limits['most_wrong_yes']}")]


def main() -> bool:
    print("1. Automatic tests (one to three minutes)...", flush=True)
    t = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True, text=True, encoding="utf-8", errors="replace")
    last = [x for x in t.stdout.strip().splitlines() if x.strip()][-1:] or [t.stderr[-300:]]
    print(f"   {'PASS' if t.returncode == 0 else 'FAIL'}  {last[0].strip('= ')}")
    if t.returncode: (ROOT / "results").mkdir(exist_ok=True); (ROOT / "results" / "failed_tests.txt").write_text(t.stdout + t.stderr, encoding="utf-8"); print("         Details are in results/failed_tests.txt")
    print("2. The exam...", flush=True)
    from policy_desk.smart_library import SmartLibrary
    checks = gate(SmartLibrary(), json.loads((ROOT / "exam" / "release.json").read_text(encoding="utf-8")))
    for name, ok, note in checks: print(f"   {'PASS' if ok else 'FAIL'}  {name}: {note}")
    ok = t.returncode == 0 and all(c[1] for c in checks); print("\nREADY TO RELEASE." if ok else "\nBLOCKED. Fix the lines marked FAIL first."); return ok


if __name__ == "__main__": sys.exit(0 if main() else 1)
