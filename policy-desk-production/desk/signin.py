"""Stage 3: who is asking?

  password -> checked against a salted hash -> a signed session that expires
Everything after that takes the SESSION, never a typed name. The role is looked up here, so nobody can claim one.

Agents get their own identity. An agent working for a person sees only what BOTH may see, and can never approve.
This is a local stand-in for a company sign-in. At work, use Microsoft Entra ID instead of storing passwords.
"""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, threading, time
from dataclasses import dataclass
from pathlib import Path
from policy_desk.library import USERS

PRIVATE = Path(__file__).resolve().parent.parent / "private"
PEOPLE = {n: dict(u) for n, u in USERS.items()}                      # sam, maya, lee
AGENTS = {"desk-assistant": {"groups": {"all", "account"}, "on": True}}   # may never read manager-only documents
SESSION, AGENT_SESSION, TRIES, LOCK = 30 * 60, 5 * 60, 5, 60          # seconds, seconds, wrong passwords, seconds


class NotAllowed(PermissionError): pass


@dataclass(frozen=True)
class Who:
    user: str; role: str; agent: str | None = None
    @property
    def label(self): return f"{self.user} via {self.agent}" if self.agent else self.user


def _hash(password: str, salt: bytes) -> str: return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


class SignIn:
    def __init__(self, folder: Path = PRIVATE, clock=time.time):
        self.file, self.clock = Path(folder) / "accounts.json", clock
        self._lock = threading.Lock(); self._secret, self._ended = secrets.token_bytes(32), set()    # new at every start, so old sessions die with the program

    # ---- accounts ----
    @property
    def ready(self) -> bool: return self.file.exists()
    def _read(self) -> dict: return json.loads(self.file.read_text(encoding="utf-8"))
    def _write(self, d):
        self.file.parent.mkdir(parents=True, exist_ok=True); tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8"); os.replace(tmp, self.file)

    def create(self, passwords: dict[str, str]):
        """Once only. Afterwards nobody can quietly give an account a new password."""
        if self.ready: raise NotAllowed("Accounts already exist.")
        if set(passwords) != set(PEOPLE): raise ValueError("Every person needs a password.")
        if any(len(p) < 8 for p in passwords.values()): raise ValueError("Use at least 8 characters.")
        if len(set(passwords.values())) < len(passwords): raise ValueError("Give each person a different password.")
        out = {}
        for n, p in passwords.items(): salt = secrets.token_bytes(16); out[n] = {"salt": salt.hex(), "hash": _hash(p, salt), "wrong": 0, "locked_until": 0}
        self._write(out)

    def sign_in(self, user: str, password: str) -> str:
        with self._lock: return self._sign_in(user, password)         # one at a time, so wrong tries are all counted

    def _sign_in(self, user: str, password: str) -> str:
        users = self._read(); a = users.get(user)
        if a and a["locked_until"] > self.clock(): raise NotAllowed("Too many wrong passwords. Wait a minute, then try again.")
        good = hmac.compare_digest(_hash(password, bytes.fromhex(a["salt"]) if a else b"0" * 16), a["hash"] if a else "0" * 128)
        if a:
            a["wrong"] = 0 if good else a["wrong"] + 1
            if a["wrong"] >= TRIES: a["wrong"], a["locked_until"] = 0, self.clock() + LOCK
            self._write(users)
        if not (a and good): raise NotAllowed("Wrong name or password.")      # the same words either way, so names can't be fished for
        return self._issue({"user": user, "agent": None}, SESSION)

    # ---- sessions ----
    def _sign(self, body: str) -> str: return hmac.new(self._secret, body.encode(), hashlib.sha256).hexdigest()
    def _issue(self, claims: dict, seconds: int) -> str:
        body = base64.urlsafe_b64encode(json.dumps({**claims, "id": secrets.token_hex(8), "until": self.clock() + seconds}).encode()).decode()
        return f"{body}.{self._sign(body)}"

    def _claims(self, session) -> dict:
        body, _, sig = str(session or "").partition(".")
        if not hmac.compare_digest(sig.encode(), self._sign(body).encode()): raise NotAllowed("Please sign in.")
        c = json.loads(base64.urlsafe_b64decode(body))
        if c["until"] <= self.clock(): raise NotAllowed("Your session has expired. Sign in again.")
        if c["id"] in self._ended or c.get("parent") in self._ended: raise NotAllowed("This session was ended. Sign in again.")
        return c

    def who(self, session) -> Who:
        c = self._claims(session); user, agent = c["user"], c["agent"]
        w = Who(user, PEOPLE[user]["role"], agent)
        if agent:
            if not AGENTS.get(agent, {}).get("on"): raise NotAllowed(f"The agent {agent} is switched off.")
            USERS[w.label] = {"role": "agent", "groups": PEOPLE[user]["groups"] & AGENTS[agent]["groups"]}      # what BOTH may see
        return w

    def lend(self, session, agent: str) -> str:
        """Let an agent work for you: a short session of its own that ends when yours does."""
        c = self._claims(session)
        if c["agent"]: raise NotAllowed("An agent can't pass your access on to another agent.")
        if agent not in AGENTS: raise NotAllowed("Unknown agent.")
        return self._issue({"user": c["user"], "agent": agent, "parent": c["id"]}, min(AGENT_SESSION, c["until"] - self.clock()))

    def sign_out(self, session): self._ended.add(self._claims(session)["id"])
