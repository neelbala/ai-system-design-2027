"""Stage 6: call Claude directly through the Messages API, paid from your own Console credit.

Same inputs and outputs as claude_cli.call, so the gateway can use either one. The key stays in memory: it is never saved or shown.
"""
from __future__ import annotations
import getpass, os, time

# US dollars per million tokens: (model, input, output). Checked 23 December 2026 at platform.claude.com/docs/en/about-claude/pricing
MODELS = {"haiku": ("claude-haiku-5-5", 0.10, 0.50), "sonnet": ("claude-sonnet-5-6", 2.00, 10.00)}
LONGEST_REPLY, BIG_PROMPT = 2000, 3000        # tokens. BIG_PROMPT is a safe guess, used only for the spending limit
SHAPE = {"type": "object", "additionalProperties": False, "required": ["answered", "evidence", "reason"], "properties": {
    "answered": {"type": "boolean"}, "reason": {"type": "string"},
    "evidence": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["passage", "quote"], "properties": {"passage": {"type": "integer"}, "quote": {"type": "string"}}}}}}


def price(model, tokens_in, tokens_out): _, a, b = MODELS[model]; return (tokens_in * a + tokens_out * b) / 1_000_000


class DirectAPI:
    source = "api"
    guess = {m: price(m, BIG_PROMPT, LONGEST_REPLY) for m in MODELS}        # the most one call should cost

    def __init__(self, key=None, client=None):
        if client is None:
            import anthropic
            client = anthropic.Anthropic(api_key=key)
        self.client = client

    def __call__(self, prompt: str, model: str = "haiku", timeout: float = 60) -> dict:
        t = time.perf_counter()
        try:
            r = self.client.messages.create(model=MODELS[model][0], max_tokens=LONGEST_REPLY, timeout=timeout, messages=[{"role": "user", "content": prompt}],
                                            output_config={"format": {"type": "json_schema", "schema": SHAPE}})
        except Exception as e: raise RuntimeError(explain(e)) from None
        text = "".join(b.text for b in r.content if b.type == "text") if r.stop_reason == "end_turn" else ""      # cut off or refused: unreadable on purpose, but still paid for
        i, o = r.usage.input_tokens, r.usage.output_tokens
        return {"text": text, "seconds": time.perf_counter() - t, "cost": price(model, i, o), "tokens_in": i, "tokens_out": o}


def explain(e) -> str:
    """The common errors, with a next step."""
    code, text = getattr(e, "status_code", None), str(e)
    if "credit balance" in text.lower() or code == 402: return "Your Console has no credit. Add some in the Console, then try again."
    if code == 401: return "The key isn't valid. Copy it again, or create a new one in the Console."
    if code == 403: return "The key is valid but isn't allowed to do this. Check its workspace in the Console."
    if code == 404: return "This key can't find that model."
    if code == 429: return "Too many calls, or your spend limit is reached. Wait a minute, then check your usage in the Console."
    if code is None: return f"Couldn't reach the API. Check your internet connection. ({type(e).__name__})"
    return f"The API answered {code}: {text[:200]}"


def get_key(empty="Enter alone cancels") -> str:
    """From LAB_CLAUDE_KEY if you set it, otherwise typed. ANTHROPIC_API_KEY also works."""
    for n in ("LAB_CLAUDE_KEY", "ANTHROPIC_API_KEY"):
        if k := os.environ.get(n, "").strip().strip('"'): print(f"Using the key in {n}."); return k
    return getpass.getpass(f"Paste your Console API key and press Enter (nothing shows as you paste). {empty}: ").strip()
