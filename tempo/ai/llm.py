"""Thin wrapper around the Anthropic API for tips and NPC lines.

Every caller has a template fallback, so complete() returns None on any problem:
no key, LLM_DISABLED=1, network error, timeout, refusal or an empty answer.
Keys live in .env (see .env.example), never in code.
"""
import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
_client = None


def _get_client():
    global _client
    if os.getenv("LLM_DISABLED") == "1" or os.getenv("LLM_PROVIDER", "anthropic") != "anthropic":
        return None
    if _client is None:
        try:
            import anthropic
            _client = anthropic.Anthropic(max_retries=0)
        except Exception:
            return None
    return _client


def complete(system: str, prompt: str, max_tokens: int = 400, timeout: float = 8.0) -> str | None:
    client = _get_client()
    if client is None:
        return None
    import anthropic
    try:
        resp = client.with_options(timeout=timeout).beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": prompt}],
        )
    except (anthropic.APIStatusError, anthropic.APIConnectionError, anthropic.APITimeoutError):
        return None
    except Exception:
        return None
    if resp.stop_reason == "refusal":
        return None
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    return text or None
