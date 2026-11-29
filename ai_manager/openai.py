"""OpenAI models through OpenAI's official Python SDK (Responses API)."""
from __future__ import annotations

import base64
import os

import config
from ai_manager.base import Attachment, ProviderError

EFFORT = {"code": "high", "reasoning": "high", "long": "medium", "writing": "medium", "vision": "low",
          "simple": "low"}


def _client():
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ProviderError("no OPENAI_API_KEY in .env", "no_key")
    try:
        import openai  # the installed SDK (this file is ai_manager.openai)
    except ImportError as e:
        raise ProviderError("the openai package isn't installed", "no_key") from e
    return openai.OpenAI(api_key=key, base_url=config.AI_BASE_URLS.get("openai"),
                         timeout=config.AI_TIMEOUT, max_retries=1)


def _input(prompt: str, files: list[Attachment]) -> list[dict]:
    content = []
    for f in files:
        b64 = base64.standard_b64encode(f.data).decode()
        if f.is_image:
            content.append({"type": "input_image", "image_url": f"data:{f.mime};base64,{b64}"})
        elif f.is_pdf:
            content.append({"type": "input_file", "filename": f.name, "file_data": f"data:application/pdf;base64,{b64}"})
        else:
            content.append({"type": "input_text", "text": f"--- {f.name} ---\n{f.text or ''}"})
    content.append({"type": "input_text", "text": prompt})
    return [{"role": "user", "content": content}]


def call(model: str, system: str, prompt: str, files: list[Attachment], kind: str) -> tuple[str, int, int]:
    import openai
    client = _client()
    try:
        r = client.responses.create(model=model, instructions=system, input=_input(prompt, files),
                                    max_output_tokens=config.AI_MAX_OUTPUT_TOKENS,
                                    reasoning={"effort": EFFORT.get(kind, "medium")})
    except openai.AuthenticationError as e:
        raise ProviderError("the OpenAI API key was rejected", "no_key") from e
    except openai.RateLimitError as e:
        raise ProviderError("OpenAI is rate-limited or out of credit", "network") from e
    except openai.APIStatusError as e:
        raise ProviderError(f"OpenAI error {e.status_code}", "network" if e.status_code >= 500 else "error") from e
    except openai.APIConnectionError as e:
        raise ProviderError("can't reach OpenAI (no internet?)", "network") from e
    text = (r.output_text or "").strip()
    if not text:
        raise ProviderError("OpenAI returned no text", "refused")
    u = r.usage
    return text, getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0
