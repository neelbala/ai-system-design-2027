"""Who may approve a ticket, and proof that they did.

An approval is signed for one exact ticket: change a word and it no longer fits. The ticket server checks the
signature itself, so nothing else, including an agent, can file a ticket without a person.
"""
from __future__ import annotations
import hashlib, hmac, json, secrets
from datetime import datetime, timezone
from pathlib import Path

REVIEWERS = {"lee": "manager", "ines": "manager", "vic": "vice president"}
SIGNED = ("case", "fingerprint", "approver", "at")


class NotApproved(PermissionError): pass


def fingerprint(case: str, title: str, body: str) -> str: return hashlib.sha256(json.dumps([case, title, body]).encode()).hexdigest()


def make_key(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f: f.write(secrets.token_bytes(32))
    except FileExistsError: pass


def _signature(key: bytes, a: dict) -> str: return hmac.new(key, json.dumps([a[k] for k in SIGNED]).encode(), hashlib.sha256).hexdigest()


def sign(key: bytes, case: str, title: str, body: str, approver: str) -> dict:
    a = {"case": case, "fingerprint": fingerprint(case, title, body), "approver": approver, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return {**a, "signature": _signature(key, a)}


def verify(key: bytes, approval, case: str, title: str, body: str):
    """Raises NotApproved unless this approval was given for exactly this ticket."""
    if not isinstance(approval, dict) or not all(isinstance(approval.get(k), str) for k in (*SIGNED, "signature")): raise NotApproved("There is no approval.")
    if not hmac.compare_digest(approval["signature"].encode(), _signature(key, approval).encode()): raise NotApproved("The approval isn't genuine.")
    if approval["approver"] not in REVIEWERS: raise NotApproved("The approver isn't a reviewer.")
    if approval["case"] != case or approval["fingerprint"] != fingerprint(case, title, body): raise NotApproved("The approval was for a different ticket.")
