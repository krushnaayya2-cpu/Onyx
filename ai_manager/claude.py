"""Claude through Anthropic's official Python SDK (Messages API)."""
from __future__ import annotations

import base64
import os

import config
from ai_manager.base import Attachment, ProviderError

# Thinking depth per task kind. Claude Opus 5.5 always thinks (adaptively); effort
# is the control, and its default is "medium", so it is always set explicitly.
EFFORT = {"code": "high", "reasoning": "high", "long": "medium", "writing": "medium", "vision": "low",
          "simple": "low"}


def _client():
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ProviderError("no ANTHROPIC_API_KEY in .env", "no_key")
    try:
        import anthropic
    except ImportError as e:
        raise ProviderError("the anthropic package isn't installed", "no_key") from e
    return anthropic.Anthropic(api_key=key, base_url=config.AI_BASE_URLS.get("anthropic"),
                               timeout=config.AI_TIMEOUT, max_retries=1)


def _content(prompt: str, files: list[Attachment]) -> list[dict]:
    blocks = []
    for f in files:  # documents and images go before the question
        if f.is_image:
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": f.mime,
                                                       "data": base64.standard_b64encode(f.data).decode()}})
        elif f.is_pdf:
            blocks.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                          "data": base64.standard_b64encode(f.data).decode()},
                           "title": f.name})
        else:
            blocks.append({"type": "document", "source": {"type": "text", "media_type": "text/plain",
                                                          "data": f.text or ""}, "title": f.name})
    blocks.append({"type": "text", "text": prompt})
    return blocks


def call(model: str, system: str, prompt: str, files: list[Attachment], kind: str) -> tuple[str, int, int]:
    import anthropic
    client = _client()
    try:
        r = client.beta.messages.create(
            model=model,
            max_tokens=config.AI_MAX_OUTPUT_TOKENS,
            system=system,
            messages=[{"role": "user", "content": _content(prompt, files)}],
            output_config={"effort": EFFORT.get(kind, "medium")},
            # If a safety classifier declines, Anthropic re-runs the request on its
            # recommended fallback model inside the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as e:
        raise ProviderError("the Anthropic API key was rejected", "no_key") from e
    except anthropic.RateLimitError as e:
        raise ProviderError("Claude is rate-limited right now", "network") from e
    except anthropic.APIStatusError as e:
        raise ProviderError(f"Claude error {e.status_code}", "network" if e.status_code >= 500 else "error") from e
    except anthropic.APIConnectionError as e:
        raise ProviderError("can't reach Anthropic (no internet?)", "network") from e
    if r.stop_reason == "refusal":
        raise ProviderError("Claude declined this request", "refused")
    text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
    if not text:
        raise ProviderError("Claude returned no text", "error")
    return text, r.usage.input_tokens or 0, r.usage.output_tokens or 0
