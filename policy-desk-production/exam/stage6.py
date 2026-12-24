"""Stage 6: what does a CORRECT answer cost?

Four versions of the desk on the same 54 questions. The first three use verdicts you already have, so they cost nothing to compare.
Costs of saved checks weren't recorded, so those versions use the average of the calls that were.
"""
from __future__ import annotations
import json
from pathlib import Path
from desk.gateway import LARGE, SMALL, Gateway
from . import stage5
from .run_exam import run as plain_run

MONEY = {"desk_per_day": 10**6, "person_per_day": 10**6}


def average(rows: list[dict], model: str, via: str) -> dict | None:
    r = [x for x in rows if x["model"] == model and x.get("via", "claude code") == via and x.get("reported", True)]
    if not r: return None
    s = sorted(x["seconds"] for x in r); return {"n": len(r), "cost": sum(x["cost"] for x in r) / len(r), "seconds": s[len(s) // 2]}


def score(view: dict) -> dict:
    """Two kinds of mistake, because they don't cost the same."""
    bad = [x for x in view["rows"] if not x["pass"]]
    return {"right": view["score"], "of": view["of"], "wrong_yes": sum(x["trace"]["found"] for x in bad), "wrong_no": sum(not x["trace"]["found"] for x in bad),
            "refused": sum(not x["trace"]["found"] for x in view["rows"])}


def from_saved(lib) -> dict:
    """Replay the stage 5 exam from saved checks only. Nothing is asked."""
    def nobody(prompt, model, timeout): raise RuntimeError("not saved yet")
    g = Gateway(nobody, MONEY, second_opinion=True, backup=False)
    try: r = stage5.run(lib, g, show_progress=False)
    except RuntimeError: r = {"errors": 1, "no_second": 0}
    if r["errors"] or r["no_second"]: raise RuntimeError("Some checks aren't saved yet. Run the stage 5 exam first (menu 15).")
    return r


def api_exam(lib, caller, cap: float, show_progress=True, save=True, spend=None) -> dict:
    """The same 54 questions, straight to the API. Verdicts are saved apart from the Claude Code ones."""
    g = Gateway(caller, MONEY, spend, second_opinion=False, backup=False); start = len(g.rows)
    r = stage5.run(lib, g, show_progress, save, cap); new = g.rows[start:]
    return {**score(r["gateway"]), "errors": r["errors"], "leaks": r["gateway"]["leaks"], "asked": r["asked"][SMALL], "new_calls": len(new), "spent": sum(x["cost"] for x in new),
            "tokens_in": sum(x.get("tokens_in", 0) for x in new), "tokens_out": sum(x.get("tokens_out", 0) for x in new),
            "rows": [{"id": x["id"], "q": x["q"], "pass": x["pass"], "found": x["trace"]["found"], "why": x["why"]} for x in r["gateway"]["rows"]]}


def compare(lib, folder: Path, spend: Path | None = None) -> dict:
    r = from_saved(lib); paid = Gateway(None, MONEY, spend).rows; n = len(stage5.EVERY)
    small, large = average(paid, SMALL, "claude code"), average(paid, LARGE, "claude code")
    if not small or not large: raise RuntimeError("There are no recorded costs yet. Run the stage 5 exam first (menu 15).")
    calls = r["asked"]
    def row(name, note, s, cost, seconds): return {"name": name, "note": note, **s, "cost": cost, "per_right": cost / s["right"] if s["right"] else None, "per_1000": cost / n * 1000, "seconds": seconds}
    out = [row("Search only", "3 passages, no reader", score(plain_run(lib, 3, None, stage5.EVERY)), 0.0, 0.0),
           row("Haiku + Sonnet", "through Claude Code", score(r["gateway"]), calls[SMALL] * small["cost"] + calls[LARGE] * large["cost"], small["seconds"]),
           row("Haiku", "through Claude Code", score(r["small"]), calls[SMALL] * small["cost"], small["seconds"])]
    f = folder / "stage6_api.json"; api = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None; a = average(paid, SMALL, "api"); differ = []
    if api and a and not api["errors"]:
        out.append(row("Haiku, direct", "through the API", {k: api[k] for k in ("right", "of", "wrong_yes", "wrong_no", "refused")}, api["asked"] * a["cost"], a["seconds"]))
        mine = {x["id"]: x["trace"]["found"] for x in r["small"]["rows"]}; differ = [x["id"] for x in api["rows"] if x["found"] != mine[x["id"]]]
    return {"questions": n, "versions": out, "differ": differ, "recorded": {"haiku": small["n"], "sonnet": large["n"], "api": a["n"] if a else 0}}


def show(r: dict):
    c = lambda v: "-" if v is None else f"{v * 100:.3f}c" if 0 < v < .001 else f"{v * 100:.2f}c"
    print(f"\n{'Version':18}{'Right':>10}{'Wrong yes':>11}{'Wrong no':>10}{'Per correct':>13}{'Per 1,000':>11}{'Reader':>9}")
    for v in r["versions"]:
        right = f"{v['right']} of {v['of']}"; print(f"{v['name']:18}{right:>10}{v['wrong_yes']:>11}{v['wrong_no']:>10}{c(v['per_right']):>13}{'$%.2f' % v['per_1000']:>11}{'%.1f s' % v['seconds']:>9}")
    print("\nPer correct: Claude's cost divided by correct results, in US cents. 'Wrong yes' is the costly mistake: someone may act on it.")
    if len(r["versions"]) < 4: print("The direct API hasn't been measured yet. That's menu 19.")
    elif r["differ"]: print(f"Claude Code and the API gave different verdicts on: {', '.join(r['differ'])}.")
    else: print("Claude Code and the API gave the same verdict on every question.")


def page(r: dict, out: Path) -> Path:
    out.write_text((Path(__file__).parent / "cost_template.html").read_text(encoding="utf-8").replace("/*DATA*/null", json.dumps(r).replace("<", "\\u003c")), encoding="utf-8"); return out
