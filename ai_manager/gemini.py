"""Gemini through Google's official Python SDK (google-genai)."""
from __future__ import annotations

import os

import config
from ai_manager.base import Attachment, ProviderError

INLINE_LIMIT = 18 * 1024 * 1024  # inline files must stay under ~20 MB per request


def _client():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise ProviderError("no GEMINI_API_KEY in .env", "no_key")
    try:
        from google import genai
        from google.genai import types
    except ImportError as e:
        raise ProviderError("the google-genai package isn't installed", "no_key") from e
    opts = types.HttpOptions(base_url=config.AI_BASE_URLS["gemini"], timeout=int(config.AI_TIMEOUT * 1000)) \
        if config.AI_BASE_URLS.get("gemini") else types.HttpOptions(timeout=int(config.AI_TIMEOUT * 1000))
    return genai.Client(api_key=key, http_options=opts)


def call(model: str, system: str, prompt: str, files: list[Attachment], kind: str) -> tuple[str, int, int]:
    from google.genai import errors, types
    if sum(len(f.data) for f in files) > INLINE_LIMIT:
        raise ProviderError("the files are too big to send to Gemini in one request", "too_big")
    client = _client()
    parts = []
    for f in files:
        if f.is_image or f.is_pdf:
            parts.append(types.Part.from_bytes(data=f.data, mime_type=f.mime))
        else:
            parts.append(types.Part.from_text(text=f"--- {f.name} ---\n{f.text or ''}"))
    parts.append(types.Part.from_text(text=prompt))
    try:
        r = client.models.generate_content(
            model=model, contents=[types.Content(role="user", parts=parts)],
            config=types.GenerateContentConfig(system_instruction=system,
                                               max_output_tokens=config.AI_MAX_OUTPUT_TOKENS))
    except errors.ClientError as e:  # 4xx
        code = getattr(e, "code", 400)
        reason = "the Gemini API key was rejected" if code in (401, 403) else f"Gemini error {code}"
        raise ProviderError(reason, "no_key" if code in (401, 403) else "network" if code == 429 else "error") from e
    except errors.ServerError as e:
        raise ProviderError(f"Gemini server error {getattr(e, 'code', '')}", "network") from e
    except Exception as e:  # connection problems surface as httpx errors
        raise ProviderError(f"can't reach Gemini ({type(e).__name__})", "network") from e
    text = (r.text or "").strip()
    if not text:
        raise ProviderError("Gemini returned no text (blocked or empty)", "refused")
    u = r.usage_metadata
    return text, (u.prompt_token_count or 0) if u else 0, (u.candidates_token_count or 0) if u else 0
