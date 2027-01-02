"""MCP server: a stand-in for Jira. It runs as its own program, and is the only part that can write a ticket.

To move to Jira, replace the inside of Tickets. The tools, and the checks in front of them, stay the same.
"""
from __future__ import annotations
import sqlite3, sys
from contextlib import closing
from pathlib import Path
from typing import Any
from .approvals import NotApproved, fingerprint, verify


class Tickets:
    def __init__(self, db: Path, key: Path):
        self.db, self.key = Path(db), Path(key)
        with closing(self._open()) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS tickets (number INTEGER PRIMARY KEY, case_id TEXT UNIQUE NOT NULL, fingerprint TEXT NOT NULL, title TEXT, body TEXT, approver TEXT, approved_at TEXT)")

    def _open(self): return sqlite3.connect(self.db, timeout=30)

    def create(self, case: str, title: str, body: str, approval: dict) -> dict:
        """Safe to repeat: the database allows one ticket per case, so a retry gets the first one back."""
        try: verify(self.key.read_bytes(), approval, case, title, body)
        except NotApproved as e: return {"ok": False, "why": str(e)}
        mark = fingerprint(case, title, body)
        with closing(self._open()) as c, c:
            new = c.execute("INSERT INTO tickets (case_id, fingerprint, title, body, approver, approved_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (case_id) DO NOTHING",
                            (case, mark, title, body, approval["approver"], approval["at"])).rowcount == 1
            number, filed = c.execute("SELECT number, fingerprint FROM tickets WHERE case_id = ?", (case,)).fetchone()
        if filed != mark: return {"ok": False, "why": f"AUD-{number} already covers this case, with different wording. Update that ticket."}
        return {"ok": True, "ticket": f"AUD-{number}", "new": new}

    def all(self) -> list[dict]:
        with closing(self._open()) as c:
            return [{"ticket": f"AUD-{n}", "case": case, "title": title, "approver": who} for n, case, title, who in c.execute("SELECT number, case_id, title, approver FROM tickets ORDER BY number")]


def main(db: str, key: str):
    from mcp.server import MCPServer
    tickets = Tickets(Path(db), Path(key))
    app = MCPServer("audit-tickets", log_level="WARNING", instructions="Files audit tickets. Every ticket needs an approval signed for exactly that ticket.")

    @app.tool()
    def create_ticket(case: str, title: str, body: str, approval: dict[str, Any]) -> dict[str, Any]:
        """File one approved ticket. Repeating the same call returns the same ticket."""
        return tickets.create(case, title, body, approval)

    @app.tool()
    def list_tickets() -> dict[str, Any]:
        """List the tickets already filed."""
        return {"tickets": tickets.all()}

    app.run("stdio")


if __name__ == "__main__": main(*sys.argv[1:3])
