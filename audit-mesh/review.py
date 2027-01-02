"""Step 5 on screen: sign in, look at each case, and decide. Nothing is filed without your yes."""
from __future__ import annotations
import getpass
from pathlib import Path
from audit_mesh.approvals import REVIEWERS, NotApproved
from audit_mesh.make_data import DB, build
from audit_mesh.cases import CaseDesk, TicketsDown      # also puts the Policy Desk folder on the path
from desk import audit, signin

PRIVATE = Path(__file__).resolve().parent / "private"


def open_door(folder: Path = PRIVATE):
    """The Policy Desk's sign-in, with this project's reviewers and its own accounts file."""
    signin.PEOPLE = {n: {"role": r, "groups": {"all"}} for n, r in REVIEWERS.items()}
    return signin.SignIn(folder)


def sign_in(door):
    if not door.ready:
        print("First time: choose a different password for each reviewer, at least 8 characters. Nothing shows while you type.")
        while not door.ready:
            try: door.create({n: getpass.getpass(f"  Password for {n} ({r}): ") for n, r in REVIEWERS.items()})
            except ValueError as e: print(f"  {e}")
    while True:
        name = input(f"\nYour name ({', '.join(REVIEWERS)}), or Enter to stop: ").strip().lower()
        if not name: return None
        try: return door.sign_in(name, getpass.getpass("Password: "))
        except signin.NotAllowed as e: print(e)


def tell(out: dict):
    print({"filed": f"  Filed as {out.get('ticket')}.", "rejected": "  Closed. Nothing was filed."}.get(out["status"], f"  Not filed: {out.get('why')}"))


def main():
    if not DB.exists(): build()
    door = open_door(); session = sign_in(door)
    if not session: return
    desk = CaseDesk(PRIVATE, DB, door)
    try:
        if bad := audit.first_changed_line(desk.log): print(f"\nWARNING: line {bad} of the activity log was changed.")
        work = desk.refresh()
        for out in work["finished"]: print(f"\nPicked up where it stopped: {out['title']}"); tell(out)
        if work["unread"]: print(f"\n{work['unread']} texts haven't been read, so breaches in them aren't here. Run option 3 first.")
        print(f"\n{len(work['waiting'])} cases are waiting.")
        for n, s in enumerate(work["waiting"], 1):
            print(f"\n[{n} of {len(work['waiting'])}] {s['title']}\n  " + s["body"].replace("\n", "\n  "))
            try: desk.may_review(s, session)
            except NotApproved as e: print(f"  Skipped: {e}"); continue
            answer = ""
            while answer not in ("y", "n", "s", "q"): answer = input("  File this ticket? y = yes, n = no, s = skip, q = stop: ").strip().lower()
            if answer == "q": break
            if answer == "s": continue
            if answer == "y": tell(desk.approve(s, session)); continue
            reason = ""
            while not reason: reason = input("  Why not? ").strip()
            tell(desk.reject(s, session, reason))
    except (TicketsDown, NotApproved, signin.NotAllowed) as e: print(f"\nStopped: {e} Start again to carry on. Decisions so far are saved.")
    finally: desk.close()


if __name__ == "__main__": main()
