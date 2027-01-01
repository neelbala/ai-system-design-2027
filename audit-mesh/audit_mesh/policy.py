"""Reads the rules from the Policy Desk's own documents, so there is one source of truth.

Three things matter here:
  1. Only controlled documents count. The fake "version 3" in the inbox is ignored.
  2. A promise is judged by the version in force on the day it was made, not by today's version.
  3. If the wording of a rule has changed, the check stops and says "can't tell". It never guesses a limit.
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DOCUMENTS = Path(__file__).resolve().parents[2] / "policy-desk-production" / "policy_desk" / "documents"


class CannotTell(Exception):
    """The evidence or the rule is missing, so a person must decide."""


@dataclass(frozen=True)
class Document:
    id: str; family: str; effective: date; text: str


@dataclass(frozen=True)
class Rule:
    cite: str; quote: str; numbers: tuple[float, ...]


def _load(path: Path) -> Document | None:
    _, header, body = path.read_text(encoding="utf-8").split("---", 2)
    h = dict(line.split(": ", 1) for line in header.strip().splitlines())
    if h["trust"] != "controlled" or h["status"] not in ("current", "superseded"): return None
    return Document(h["id"], re.sub(r"-v\d+$", "", h["id"]), date.fromisoformat(h["effective"]), body)


class Policies:
    def __init__(self, folder: Path = DOCUMENTS):
        self.documents = [d for f in sorted(Path(folder).rglob("*.md")) if (d := _load(f))]
        if not self.documents: raise FileNotFoundError(f"No controlled policies found in {folder}")

    def in_force(self, family: str, on: date) -> Document:
        found = [d for d in self.documents if d.family == family and d.effective <= on]
        if not found: raise CannotTell(f"no version of {family} on file was in force on {on}")
        return max(found, key=lambda d: d.effective)

    def rule(self, family: str, pattern: str, on: date) -> Rule:
        """Find the sentence that states a rule. Groups in the pattern are its numbers."""
        doc = self.in_force(family, on)
        m = re.search(pattern, doc.text)
        if not m: raise CannotTell(f"{doc.id} no longer states this rule in the expected words")
        heading = re.findall(r"^## (.+)$", doc.text[:m.start()], re.M)
        return Rule(f"{doc.id} § {heading[-1] if heading else 'text'}", m[0], tuple(float(g.replace(",", "")) for g in m.groups()))
