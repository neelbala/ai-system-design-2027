"""The exam: questions with known answers. Run it after every change.

questions.json        15 questions used while building, so scores here flatter the system
questions_fresh.json  15 questions written before version 2 was run and not used to tune it: the fair test

Once you change something because of a fresh question, it isn't fresh any more. Write new ones.
"""
import json
from pathlib import Path
from .library import Library, ask

HERE = Path(__file__).parent
load = lambda f: json.loads((HERE / f).read_text(encoding="utf-8"))
SETS = {"original": "questions.json", "fresh": "questions_fresh.json"}

def run(lib=None, questions="original", show=True):
    from .smart_library import open_library
    lib = lib or open_library(); qs = load(SETS[questions]); known = [x for x in qs if x["want"]]
    table = {}
    for mode in ("keyword", "meaning", "hybrid"):
        ranks = [[c.doc_id for c, _ in lib.search(x["q"], x["user"], 3, mode)] for x in known]
        table[mode] = {"right_first": sum(r[:1] == [x["want"]] for r, x in zip(ranks, known)),
                       "in_top_3": sum(x["want"] in r for r, x in zip(ranks, known)), "of": len(known)}
    rows = []
    for x in qs:
        a = ask(lib, x["q"], x["user"]); docs = [p["cite"].split(" §")[0] for p in a["passages"]]
        ok = (x["want"] in docs) if x["want"] else (not a["found"] and x.get("must_not") not in docs)
        rows.append({"question": x["q"], "user": x["user"], "expected": x["want"] or "say 'not found'", "got": docs or ["not found"], "pass": ok,
                     "leak": bool(x.get("must_not")) and x["must_not"] in docs})
    if show:
        print(f"\n=== {lib.name}, {questions} questions ===\nSearch method     right doc first   right doc in top 3")
        for m, t in table.items(): print(f"  {m:14}  {t['right_first']:>3} of {t['of']}          {t['in_top_3']:>3} of {t['of']}")
        for r in rows: print(f"  {'PASS' if r['pass'] else 'FAIL'}  [{r['user']}] {r['question']}  -> {', '.join(r['got'])}")
        print(f"  Score: {sum(r['pass'] for r in rows)} of {len(rows)}. Restricted documents leaked: {sum(r['leak'] for r in rows)}")
    return {"methods": table, "exam": rows, "score": sum(r["pass"] for r in rows)}

def compare():
    from .smart_library import SmartLibrary
    out = {}
    for lib in (Library(), SmartLibrary()):
        for s in SETS: out[f"{lib.name} | {s}"] = run(lib, s)
    print(f"\n{'Same documents, same questions':34}{'original':>10}{'fresh':>8}")
    for lib in dict.fromkeys(k.split(" | ")[0] for k in out): print(f"  {lib:32}{out[lib + ' | original']['score']:>7}/15{out[lib + ' | fresh']['score']:>5}/15")
    Path("results").mkdir(exist_ok=True); Path("results/search_compare.json").write_text(json.dumps(out, indent=1), encoding="utf-8")

if __name__ == "__main__": compare()
