"""One call to Claude through Claude Code ('claude -p'), using your own sign-in. It counts toward your plan's limits.

Instructions travel in the message, not on the command line, because Windows can mangle quotes there.
"""
import json, os, shutil, subprocess, tempfile, time


def call(prompt: str, model: str = "haiku", timeout: float = 180) -> dict:
    """Returns the text, the seconds it took and the cost Claude Code reports (None if it doesn't say)."""
    started = time.perf_counter()
    exe = shutil.which("claude")
    if not exe: raise RuntimeError("Claude Code isn't installed or isn't on PATH. Install it, run 'claude' once to sign in, then try again.")
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "LAB_CLAUDE_KEY")}      # plan sign-in, not a billed key
    with tempfile.TemporaryDirectory() as d:                                                                # an empty folder: nothing of yours to read
        try:
            r = subprocess.run([exe, "-p", "--output-format", "json", "--model", model, "--permission-mode", "dontAsk", "--strict-mcp-config",
                                "--disallowedTools", "Bash,Read,Edit,Write,WebFetch,WebSearch,Glob,Grep,Task",
                                "--system-prompt", "You work for a policy desk. Reply with one JSON object and nothing else."],
                               input=prompt, capture_output=True, text=True, encoding="utf-8", env=env, cwd=d, timeout=timeout)
        except subprocess.TimeoutExpired: raise RuntimeError(f"Claude didn't answer within {timeout:.0f} seconds.")
    try: j = json.loads(r.stdout)
    except ValueError: raise RuntimeError(f"Claude Code didn't return JSON: {(r.stderr or r.stdout)[:300]}")
    if j.get("is_error"): raise RuntimeError(f"Claude Code reported: {str(j.get('result'))[:300]}")
    cost = j.get("total_cost_usd")
    return {"text": j.get("result") or "", "seconds": time.perf_counter() - started, "cost": float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None}


def claude(prompt: str, model: str = "haiku") -> str: return call(prompt, model)["text"]
