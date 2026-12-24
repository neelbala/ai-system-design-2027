"""Policy Desk, production edition. Start it with START.cmd, or: python menu.py"""
import getpass, json, os, shutil, subprocess, time, urllib.request, webbrowser
from pathlib import Path
from desk import audit, checker, secure
from desk.signin import NotAllowed, SignIn
from desk.traffic import Busy, Service, TooFast
from desk.api_call import DirectAPI, get_key
from desk.gateway import Gateway
from desk.reader import make
from exam import claude_exam, drills, gateway_drills, report, spike, stage2, stage5, stage6
from exam.run_exam import run, show

R = Path(__file__).resolve().parent / "results"
_lib = _desk = _key = None
door, session = SignIn(), None

def lib():
    global _lib
    if _lib is None:
        from policy_desk.smart_library import open_library
        print("Opening the library..."); _lib = open_library(); print("Search engine:", _lib.name)
    return _lib

def key(empty):
    """Asked for once, then kept in memory until you close this window."""
    global _key
    if not _key: _key = get_key(empty)
    return _key

def desk():
    global _desk
    if _desk is None: r = make(key("Enter alone uses Claude Code instead")); print("Reader:", r.name); _desk = Service(door, lib(), r)
    return _desk

def number(text, default, kind, low, high):
    while True:
        v = input(f"{text} [{default}]: ").strip()
        try: v = kind(v) if v else default
        except ValueError: v = None
        if v is not None and low <= v <= high: return v
        print(f"  Please type a number from {low} to {high}.")

def set_up():
    """First start only: the person at the keyboard chooses the passwords. They are stored as salted hashes, never as text."""
    print("First, give each made-up person a password. Use at least 8 characters, make them all different,\nand don't reuse a real one. Nothing shows while you type.")
    while not door.ready:
        try: door.create({n: getpass.getpass(f"  Password for {n} ({r}): ") for n, r in (("sam", "planner"), ("maya", "account manager"), ("lee", "manager"))}); print("Accounts created.")
        except ValueError as e: print(f"  {e} Let's start again.")
    if not checker.KEY.exists():
        n = len(checker._saved())
        keep = n > 0 and input(f"\nYou have {n} saved Claude checks from stage 2. Keep them, if nobody has edited that file? y/n [y]: ").strip().lower() != "n"
        checker.start_signing(keep)

def sign_in():
    global session
    if session:
        try: door.sign_out(session)
        except NotAllowed: pass
        session = None; print("Signed out.")
    user = input("Name: sam (planner), maya (account manager), lee (manager). Enter to skip: ").strip().lower()
    if user:
        try: session = door.sign_in(user, getpass.getpass("Password (nothing shows while you type): ")); audit.record("signed in", user); print(f"Signed in as {user}.")
        except NotAllowed as e: audit.record("sign-in refused", user[:40]); print(e)

def me():
    try: return door.who(session)
    except NotAllowed: return None

def ask_one(second_check=False):
    if not me(): sign_in()
    if not me(): return
    use = session
    if input("Ask through the desk-assistant agent instead of as yourself? y/n [n]: ").strip().lower() == "y": use = door.lend(session, "desk-assistant")
    who = door.who(use).label
    while (q := input(f"\n[{who}] Your question (Enter to stop): ").strip()):
        a = time.perf_counter()
        try: t = desk().submit(q, use).result() if second_check else secure.ask(door, lib(), q, use, False)
        except (NotAllowed, ValueError, TooFast, Busy) as e: print(" ", e); continue
        if t.get("how") == "reused": print(f"  REUSED an answer from the last 15 minutes in {(time.perf_counter() - a) * 1000:.0f} ms. No search, no Claude call. The first time went like this:")
        for s in t["steps"]: print(f"  {s['step']:24}{s['ms']:7.1f} ms   {s['note']}")
        if t["no_access"]: print(f"  {t['no_access']} passages were left out because {who} may not see them.")
        if (t.get("check") or {}).get("status") == "unchecked": print("  RESULT: the second check couldn't be done, so ask a person.")
        elif t.get("closest"): print(f"  RESULT: I couldn't confirm an answer. The closest rule you can see is [{t['closest']}]. Check with a person.")
        elif not t["found"]: print("  RESULT: nothing in the documents you can see answers this.")
        for p in t["passages"]: print(f"  [{p['cite']}]\n     {p['text']}")

def baseline_page(): webbrowser.open((R / "baseline.html").as_uri())

def exam():
    r = run(lib()); show(r); p = report.write(r, R / "latest.html", "Policy Desk exam: latest run"); print("\nOpening the report:", p.name); webbrowser.open(p.as_uri())

def experiment():
    print("Two settings to try. The baseline is 3 passages and a minimum match of 0.25.")
    k = number("Passages kept", 3, int, 1, 15); c = number("Minimum match score", 0.25, float, 0, 1)
    r = run(lib(), k, c); base = {x["id"]: x["pass"] for x in json.loads((R / "baseline.json").read_text(encoding="utf-8"))["rows"]}
    show(r); print(f"\nBaseline {sum(base.values())}, now {r['score']}.")
    for x in r["rows"]:
        if x["pass"] != base[x["id"]]: print(f"  {'FIXED ' if x['pass'] else 'BROKEN'} {x['id']} {x['q']}")
    report.write(r, R / "experiment.html", "Policy Desk exam: experiment"); print("Report saved as results/experiment.html")

def real_claude():
    if input("Claude writes up to 30 short answers. This counts toward your Claude plan's limits. Go ahead? y/n: ").strip().lower() != "y": return
    try: out = claude_exam.run(lib())
    except RuntimeError as e: return print(e)
    (R / "claude_exam.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8"); print("Saved as results/claude_exam.json")

def ask_checked():
    print("Each new question makes one short Claude call: about 0.02 cents of Console credit through the API, or plan usage through Claude Code."); ask_one(True)

def stage2_exam():
    if input("This asks Claude about up to 41 questions, one short call each. It counts toward your plan's limits.\nFinished checks are saved, so running it again only repeats what's missing. Go ahead? y/n: ").strip().lower() != "y": return
    try: r = stage2.run(lib())
    except RuntimeError as e: return print(e)
    stage2.show_all(r)
    if r["errors"]: return print("No report written, because some checks failed. Run this again to finish them.")
    p = stage2.save(r, R); print("\nOpening the report:", p.name); webbrowser.open(p.as_uri())

def promise():
    from policy_desk.promise_flow import ORDERS, PromiseDesk
    if not me(): sign_in()
    if not me(): return
    for i, o in ORDERS.items(): print(f"  {i}: {o['qty']} units, {o['on_hand']} on hand, safety stock {o['safety_stock']}")
    o = ORDERS.get(input("Which order? [SO-3002]: ").strip().upper() or "SO-3002")
    if not o: return print("Unknown order.")
    def approver(req):
        print("\n  PAUSED: " + req["ask"] + "\n  A manager must sign in to decide."); n = input("  Name: ").strip().lower()
        try: theirs = door.sign_in(n, getpass.getpass("  Password: "))
        except NotAllowed as e: print(" ", e); return False, None
        return input("  Approve? y/n: ").strip().lower() == "y", theirs
    r = secure.promise(door, PromiseDesk(library=lib()), o, session, approver); print(); [print("  " + x) for x in r["log"]]; print("  Result:", r["outcome"])

def run_drills(): (R / "drills.json").write_text(json.dumps(drills.run(lib()), indent=1, ensure_ascii=False), encoding="utf-8"); print("\nSaved as results/drills.json")

def fool():
    if input("This shows Claude 4 poisoned passages, one short call each. It counts toward your plan's limits. Go ahead? y/n: ").strip().lower() != "y": return
    (R / "fool_claude.json").write_text(json.dumps(drills.fool_claude(lib()), indent=1, ensure_ascii=False), encoding="utf-8"); print("Saved as results/fool_claude.json")

def activity():
    if not me(): sign_in()
    if not me() or me().role != "manager": return print("Only a manager can read the activity log. Sign in as lee.")
    for line in audit._lines(audit.FILE)[-15:]:
        try: r = json.loads(line)
        except ValueError: print("  (unreadable line)"); continue
        print(f"  {r.get('at', '')}  {r.get('who', ''):24}{r.get('event', ''):18}{r.get('question') or r.get('order') or ''}")
    n = audit.first_changed_line(); print("\nNo line has been changed." if n is None else f"\nWARNING: the log was changed at or near line {n}.")

def speed():
    if input("This times 3 short Claude calls, which count toward your plan's limits. Go ahead? y/n: ").strip().lower() != "y": return
    r = spike.measure(lib()); (R / "claude_speed.json").write_text(json.dumps(r), encoding="utf-8"); print(f"Typical: {r['typical']:.1f} s. The traffic test will use this.")

def traffic_test():
    print("This takes about a minute and a half and makes no Claude calls.")
    r = spike.run(lib(), R); (R / "spike.json").write_text(json.dumps(r), encoding="utf-8"); p = spike.page(r, R / "spike.html"); print("\nOpening the report:", p.name); webbrowser.open(p.as_uri())

def stage5_exam():
    print("54 questions through the gateway. Checks you already have are reused, so expect about 30 to 45 new calls,\nsome to the larger Sonnet model, which uses more of your plan. It stops by itself at $2.00 of reported cost.")
    if input("Go ahead? y/n: ").strip().lower() != "y": return
    try: r = stage5.run(lib())
    except RuntimeError as e: return print(e)
    stage5.show_all(r)
    if r["errors"] or r["no_second"]: return
    p = stage5.save(r, R); print("\nOpening the report:", p.name); webbrowser.open(p.as_uri())

def gateway_test(): (R / "gateway_drills.json").write_text(json.dumps(gateway_drills.run(lib()), indent=1), encoding="utf-8"); print("\nSaved as results/gateway_drills.json")

def spending():
    g = Gateway(); print(f"Today: ${g.used():.4f}. Limits: ${g.limits['desk_per_day']:.2f} for the desk, ${g.limits['person_per_day']:.2f} per person (change them in desk/limits.json).")
    for k, v in g.summary().items(): print(f"  {k:12}{v['calls']:4} calls   ${v['cost']:.4f}   typical {sorted(v['seconds'])[len(v['seconds']) // 2]:.1f} s")
    print("Claude Code costs measure plan usage; they aren't a bill. API costs are paid from your Console credit.")

def cost_page(r):
    stage6.show(r); (R / "stage6.json").write_text(json.dumps(r, indent=1), encoding="utf-8"); p = stage6.page(r, R / "stage6.html"); print("\nOpening the report:", p.name); webbrowser.open(p.as_uri())

def costs():
    try: cost_page(stage6.compare(lib(), R))
    except RuntimeError as e: print(e)

def api_exam():
    print("Up to 54 questions, one Haiku call each, straight to the API. This is paid from your Console credit, not your Claude plan.\nAt the listed prices it should cost about 1 to 3 cents. Finished checks are saved.")
    cap = number("Stop before spending more than, in dollars", 0.10, float, 0.01, 1)
    k = key("Enter alone cancels")
    if not k: return print("No key, so nothing was sent.")
    try: r = stage6.api_exam(lib(), DirectAPI(k), cap)
    except RuntimeError as e: return print(e)
    print(f"\nThrough the API: {r['right']} of {r['of']} right. {r['new_calls']} new calls, {r['tokens_in']:,} tokens in, {r['tokens_out']:,} out, ${r['spent']:.4f}.")
    for x in r["rows"]:
        if not x["pass"]: print(f"  FAIL {x['id']} {x['q']}\n       {x['why']}")
    if r["errors"]: return print(f"{r['errors']} checks failed, so nothing was compared. Run this again to finish them.")
    (R / "stage6_api.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8"); costs()

def release_check():
    import release
    release.main()

def docker(*a, **k): return subprocess.run(["docker", *a], cwd=R.parent, **k)

def start_docker():
    if not shutil.which("docker") or docker("info", capture_output=True).returncode: return print("Docker isn't running. Open Docker Desktop, wait until it says it's running, then try again.")
    print("Close other copies of this menu while the packaged desk is running: both write to the same log.")
    k = key("Enter alone starts it without Claude, so every question goes to a person")
    print("Building and starting. The first time downloads about 1 GB and can take several minutes...")
    if docker("compose", "up", "--build", "--detach", env={**os.environ, "LAB_CLAUDE_KEY": k or ""}).returncode: return print("Docker couldn't start the desk. The lines above say why.")
    for _ in range(60):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3) as r: h = json.load(r)
            print(f"Running at http://localhost:8000. Reader: {h['reader']}."); return webbrowser.open("http://localhost:8000")
        except (OSError, ValueError): time.sleep(2)
    print("It started but isn't answering. Its last lines:"); docker("compose", "logs", "--tail", "20")

def stop_docker(): print("Stopped." if not docker("compose", "down").returncode else "Docker couldn't stop it. The lines above say why.")

MENU = [("Open the baseline report", baseline_page), ("Ask a question and see its trace", ask_one), ("Run the 30-question exam", exam),
        ("Experiment: change a setting and compare", experiment), ("Real Claude writes the answers (uses your plan)", real_claude),
        ("Stage 2: ask a question with the second check", ask_checked), ("Stage 2: run the exam with the second check (uses your plan)", stage2_exam),
        ("Sign in as someone else, or sign out", sign_in), ("Stage 3: promise an order, with a signed-in approver", promise),
        ("Stage 3: run the 14 attack drills (no Claude calls)", run_drills), ("Stage 3: can Claude be fooled? 4 calls (uses your plan)", fool), ("Stage 3: read the activity log (manager only)", activity),
        ("Stage 4: time a real Claude check, 3 calls (uses your plan)", speed), ("Stage 4: run the traffic spike (no Claude calls)", traffic_test),
        ("Stage 5: exam through the gateway (uses your plan)", stage5_exam), ("Stage 5: outage and budget drills (no Claude calls)", gateway_test), ("Stage 5: what have we spent today?", spending),
        ("Stage 6: cost per correct answer (no Claude calls)", costs), ("Stage 6: measure the direct API (uses Console credit)", api_exam),
        ("Stage 7: may this version be released? (no Claude calls)", release_check), ("Stage 7: start the packaged desk in Docker", start_docker), ("Stage 7: stop the packaged desk", stop_docker)]

def main():
    if not door.ready or not checker.KEY.exists(): set_up()
    while True:
        w = me(); print(f"\nPolicy Desk, production edition\nSigned in: {f'{w.user} ({w.role})' if w else 'nobody'}\n"); [print(f"  {i}. {t}") for i, (t, _) in enumerate(MENU, 1)]; print("  0. Quit")
        c = input("\nChoose: ").strip()
        if c == "0": return
        if c.isdigit() and 1 <= int(c) <= len(MENU):
            try: MENU[int(c) - 1][1]()
            except Exception as e: print(f"Something went wrong: {type(e).__name__}: {e}")
            input("\nPress Enter for the menu...")

if __name__ == "__main__":
    try: main()
    except (EOFError, KeyboardInterrupt): print()
