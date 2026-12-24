"""Turns an exam result into one web page: the score, the match-score chart, and a trace for every question."""
import json
from pathlib import Path

def slim(r: dict) -> dict:
    keep = ("id", "kind", "user", "q", "want", "pass", "stage", "why", "got")
    return {**{k: v for k, v in r.items() if k != "rows"}, "rows": [{**{k: x[k] for k in keep}, "best": x["trace"]["best"], "ms": x["trace"]["ms"], "steps": x["trace"]["steps"],
            "hidden": len(x["trace"]["hidden"]), "ranks": {w: x["trace"]["ranks"].get(w) for w in x["want"]}, "passages": x["trace"]["passages"]} for x in r["rows"]]}

def write(r: dict, out: Path, title: str):
    data = json.dumps(slim(r), ensure_ascii=False).replace("<", "\\u003c")
    page = (Path(__file__).parent / "report_template.html").read_text(encoding="utf-8")
    out.write_text(page.replace("__TITLE__", title).replace("/*DATA*/null", data), encoding="utf-8"); return out
