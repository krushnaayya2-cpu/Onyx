"""The local model through Ollama: free, private, never leaves the PC."""
from __future__ import annotations

import base64

import requests

import config
from ai_manager.base import Attachment, ProviderError


def call(model: str, system: str, prompt: str, files: list[Attachment], kind: str) -> tuple[str, int, int]:
    images = [base64.b64encode(f.data).decode() for f in files if f.is_image]
    docs = "\n\n".join(f"--- {f.name} ---\n{f.text}" for f in files if not f.is_image and f.text)
    if any(f.is_pdf and not f.text for f in files):
        raise ProviderError("the local model can't read this PDF (no text in it)", "unsupported")
    user = {"role": "user", "content": (docs + "\n\n" + prompt) if docs else prompt}
    if images:
        user["images"] = images
    try:
        r = requests.post(f"{config.OLLAMA_URL.rstrip('/')}/api/chat", json={
            "model": model, "stream": False, "keep_alive": config.OLLAMA_KEEP_ALIVE,
            "messages": [{"role": "system", "content": system}, user],
            "options": {"temperature": 0.3, "num_ctx": 16384}}, timeout=config.AI_TIMEOUT)
    except requests.RequestException as e:
        raise ProviderError("Ollama is not running", "network") from e
    if r.status_code == 404:
        raise ProviderError(f"the local model {model} isn't installed (ollama pull {model})", "no_key")
    if r.status_code >= 400:
        raise ProviderError(f"Ollama error {r.status_code}", "error")
    data = r.json()
    text = (data.get("message", {}).get("content") or "").strip()
    if not text:
        raise ProviderError("the local model returned nothing", "error")
    return text, data.get("prompt_eval_count", 0) or 0, data.get("eval_count", 0) or 0
