"""Stage 7: the desk as a small web service.   python -m uvicorn web:app --port 8000

GET /         the page            POST /sign-in   {"user", "password"} -> a cookie scripts can't read
GET /health   is it alive?        POST /ask       {"question", "agent"}      POST /sign-out
Everything goes through the same sign-in, rate limit, queue, access filter and second check as the menu.
"""
from __future__ import annotations
import asyncio, os
from pathlib import Path
from urllib.parse import urlsplit
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route
from desk import audit, checker
from desk.signin import NotAllowed, SignIn
from desk.traffic import Busy, Service, TooFast

PAGE = Path(__file__).with_name("page.html")
COOKIE = "desk_session"
SAFE = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def create(door: SignIn, service: Service, reader: str, log=None) -> Starlette:
    say = lambda body, status=200: JSONResponse(body, status, headers=SAFE)

    async def body(r) -> dict | None:
        """Only this page may post here: JSON, from the same address, and small."""
        origin = r.headers.get("origin")
        if r.headers.get("content-type", "").split(";")[0] != "application/json" or (origin and urlsplit(origin).netloc != r.headers.get("host")): return None
        raw = b""
        async for part in r.stream():
            raw += part
            if len(raw) > 10_000: return None
        import json
        try: j = json.loads(raw or b"{}")
        except ValueError: return None
        return j if isinstance(j, dict) else None

    async def page(r): return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers=SAFE)
    async def health(r): return say({"ok": True, "passages": len(service.lib.chunks), "search": service.lib.name, "reader": reader, "accounts": door.ready})
    async def me(r):
        try: w = door.who(r.cookies.get(COOKIE)); return say({"user": w.user, "role": w.role})
        except NotAllowed: return say({"user": None, "accounts": door.ready})

    async def sign_in(r):
        j = await body(r)
        if j is None: return say({"error": "Bad request."}, 400)
        if not door.ready: return say({"error": "No accounts yet. Open START.cmd once to create them."}, 503)
        user = str(j.get("user", ""))[:40]
        try: s = await run_in_threadpool(door.sign_in, user, str(j.get("password", ""))[:200])
        except NotAllowed as e: await run_in_threadpool(audit.record, "sign-in refused", user, log); return say({"error": str(e)}, 401)
        await run_in_threadpool(audit.record, "signed in", user, log); out = say({"user": user, "role": door.who(s).role})
        out.set_cookie(COOKIE, s, httponly=True, samesite="strict", max_age=1800); return out       # behind HTTPS, add secure=True

    async def sign_out(r):
        if await body(r) is None: return say({"error": "Bad request."}, 400)
        try: door.sign_out(r.cookies.get(COOKIE))
        except NotAllowed: pass
        out = say({"ok": True}); out.delete_cookie(COOKIE); return out

    async def ask(r):
        j = await body(r)
        if j is None: return say({"error": "Bad request."}, 400)
        try:
            s = r.cookies.get(COOKIE)
            if j.get("agent") is True: s = door.lend(s, "desk-assistant")
            t = await asyncio.wait_for(asyncio.wrap_future(service.submit(j.get("question", ""), s)), 120)
        except NotAllowed as e: return say({"error": str(e)}, 401)
        except TooFast as e: return say({"error": str(e)}, 429)
        except Busy as e: return say({"error": str(e)}, 503)
        except asyncio.TimeoutError: return say({"error": "That took too long. Please try again."}, 504)
        except ValueError as e: return say({"error": str(e)}, 400)
        except Exception: return say({"error": "Something went wrong. Ask a person."}, 500)               # details stay out of the browser
        c = t.get("check") or {}
        return say({"found": t["found"], "unsure": c.get("status") == "unchecked", "closest": t.get("closest"), "how": t["how"], "no_access": t["no_access"],
                    "passages": [{"cite": p["cite"], "text": p["text"]} for p in t["passages"]], "steps": [{k: x[k] for k in ("step", "ms", "note")} for x in t["steps"]]})

    hosts = os.environ.get("DESK_HOSTS", "localhost,127.0.0.1").split(",")
    return Starlette(routes=[Route("/", page), Route("/health", health), Route("/me", me), Route("/sign-in", sign_in, methods=["POST"]), Route("/sign-out", sign_out, methods=["POST"]), Route("/ask", ask, methods=["POST"])],
                     middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=hosts)])


def start() -> Starlette:
    """What the server runs. The key arrives in the environment and is removed from it straight away."""
    from desk.reader import make
    from policy_desk.smart_library import open_library
    reader = make(os.environ.pop("LAB_CLAUDE_KEY", "").strip() or None); door = SignIn(); lib = open_library()
    if not checker.KEY.exists(): checker.start_signing(False)
    return create(door, Service(door, lib, reader), reader.name)


def __getattr__(name):            # built only when the server asks for it, so tests can import this file freely
    if name == "app": globals()["app"] = a = start(); return a
    raise AttributeError(name)
