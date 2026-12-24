"""Who asked what, and what they were shown. Each line carries a fingerprint of the one before, so a changed line shows up."""
import hashlib, json, threading
from datetime import datetime, timezone
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "results" / "audit.jsonl"
_lock = threading.Lock()      # many people ask at once; lines must be written one by one
_print = lambda line: hashlib.sha256(line.encode()).hexdigest()

def _lines(f): return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

def record(event: str, who: str, file: Path | None = None, **details):
    f = file or FILE
    with _lock:
        old = _lines(f); f.parent.mkdir(parents=True, exist_ok=True)
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "who": who, "event": event, **details, "previous": _print(old[-1]) if old else "start"}
        with f.open("a", encoding="utf-8") as h: h.write(json.dumps(row, ensure_ascii=False) + "\n")

def first_changed_line(file: Path | None = None) -> int | None:
    """None means every line still matches. A line removed from the very end can't be detected this way."""
    before = "start"
    for n, line in enumerate(_lines(file or FILE), 1):
        try: ok = json.loads(line)["previous"] == before
        except (ValueError, KeyError, TypeError): ok = False
        if not ok: return max(1, n - 1)
        before = _print(line)
    return None
