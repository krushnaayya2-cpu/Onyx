"""Text -> vector with a local Ollama embedding model (multilingual by default).

If the model isn't installed or Ollama is down, embed() returns None and
search falls back to keyword matching, so memory always works.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import numpy as np
import requests

import config

log = logging.getLogger("onyx.memory")


class Embedder:
    def __init__(self, url: str = config.OLLAMA_URL, model: str = config.EMBED_MODEL):
        self.url = url.rstrip("/")
        self.model = model
        self._down_until = 0.0  # don't hammer a missing model/server on every call

    def embed(self, texts: list[str]) -> Optional[list[np.ndarray]]:
        if not texts or not self.model:
            return None
        if time.monotonic() < self._down_until:
            return None
        try:
            r = requests.post(f"{self.url}/api/embed", json={"model": self.model, "input": texts,
                                                             "keep_alive": config.OLLAMA_KEEP_ALIVE},
                              timeout=config.EMBED_TIMEOUT)
            if r.status_code == 404 and "model" not in r.text.lower():
                # Ollama older than 0.3.4: one text per call on /api/embeddings
                vecs = []
                for t in texts:
                    r2 = requests.post(f"{self.url}/api/embeddings", json={"model": self.model, "prompt": t},
                                       timeout=config.EMBED_TIMEOUT)
                    r2.raise_for_status()
                    vecs.append(r2.json()["embedding"])
            else:
                r.raise_for_status()
                vecs = r.json()["embeddings"]
        except (requests.RequestException, KeyError, ValueError) as e:
            log.info("embedding unavailable (%s); using keyword search for a while", e)
            self._down_until = time.monotonic() + 60
            return None
        out = []
        for v in vecs:
            a = np.asarray(v, dtype=np.float32)
            n = float(np.linalg.norm(a))
            out.append(a / n if n else a)
        return out

    def embed_one(self, text: str) -> Optional[np.ndarray]:
        r = self.embed([text])
        return r[0] if r else None
