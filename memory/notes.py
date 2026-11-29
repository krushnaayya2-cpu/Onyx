"""Facts, notes and past tasks: saved as text, searched by meaning.

Search = cosine similarity of embeddings (when available) blended with a
script-independent keyword score, so "notepad" finds "नोटपैड" and a missing
embedding model only makes search a little less clever, never broken.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

import config
from memory import db
from memory.embed import Embedder
from voice.text import normalize

log = logging.getLogger("onyx.memory")

embedder = Embedder()
_embed_lock = threading.Lock()


@dataclass
class Memory:
    id: int
    created: float
    kind: str
    text: str
    lang: Optional[str] = None
    score: float = 0.0


def add(text: str, kind: str = "fact", lang: Optional[str] = None, source: str = "") -> int:
    text = " ".join(str(text).split())
    with db.connect() as con:
        # Saying the same thing twice shouldn't store it twice.
        row = con.execute("SELECT id FROM memories WHERE text = ? AND kind = ?", (text, kind)).fetchone()
        if row:
            con.execute("UPDATE memories SET created = ? WHERE id = ?", (time.time(), row["id"]))
            return row["id"]
        cur = con.execute("INSERT INTO memories (created, kind, text, lang, source) VALUES (?, ?, ?, ?, ?)",
                          (time.time(), kind, text, lang, source))
        new_id = cur.lastrowid
    threading.Thread(target=embed_pending, name="embed", daemon=True).start()
    return new_id


def embed_pending(limit: int = 64) -> int:
    """Embed memories saved without a vector (or with another model's). Returns how many."""
    with _embed_lock:
        with db.connect() as con:
            rows = con.execute("SELECT id, text FROM memories WHERE vec IS NULL OR vec_model IS NOT ? LIMIT ?",
                               (embedder.model, limit)).fetchall()
        if not rows:
            return 0
        vecs = embedder.embed([r["text"] for r in rows])
        if vecs is None:
            return 0
        with db.connect() as con:
            for r, v in zip(rows, vecs):
                con.execute("UPDATE memories SET vec = ?, vec_model = ? WHERE id = ?",
                            (v.astype(np.float32).tobytes(), embedder.model, r["id"]))
        return len(rows)


def _trigrams(s: str) -> set[str]:
    s = f"  {s} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


_STOP = {"the", "a", "an", "is", "my", "i", "to", "of", "and", "about", "what", "did", "say", "do", "you", "know",
         "me", "for", "on", "in", "at", "it", "that", "this", "was", "ka", "ki", "ke", "hai", "mera", "meri", "kya",
         "ky", "ky", "h", "aah", "mj", "mla", "bdl", "baddal", "kay", "ky"}


def _keyword_score(query: str, text: str) -> float:
    """0..1 overlap of normalised words, with trigram fuzz for spelling/script differences."""
    q = [w for w in normalize(query).split() if w not in _STOP and len(w) > 1]
    t = normalize(text)
    if not q or not t:
        return 0.0
    words = set(t.split())
    hits = 0.0
    for w in q:
        if w in words:
            hits += 1
        else:
            tw = _trigrams(w)
            best = max((len(tw & _trigrams(x)) / len(tw | _trigrams(x)) for x in words), default=0.0)
            if best >= 0.45:
                hits += best
    return hits / len(q)


def search(query: str, limit: int = config.MEMORY_TOP_K, min_score: float = config.MEMORY_MIN_SCORE,
           kinds: Optional[tuple[str, ...]] = None) -> list[Memory]:
    """Memories that match the meaning of query, best first."""
    if not query.strip():
        return []
    with db.connect() as con:
        sql = "SELECT id, created, kind, text, lang, vec, vec_model FROM memories"
        params: list = []
        if kinds:
            sql += f" WHERE kind IN ({','.join('?' * len(kinds))})"
            params += list(kinds)
        rows = con.execute(sql, params).fetchall()
    if not rows:
        return []
    qv = embedder.embed_one(query) if any(r["vec"] is not None for r in rows) else None
    if qv is None and any(r["vec"] is None for r in rows):
        embed_pending()  # opportunistic; harmless if the model is missing
    out = []
    for r in rows:
        kw = _keyword_score(query, r["text"])
        score = kw
        if qv is not None and r["vec"] is not None and r["vec_model"] == embedder.model:
            v = np.frombuffer(r["vec"], dtype=np.float32)
            if v.shape == qv.shape:
                cos = float(np.dot(v, qv))
                score = max(cos, 0.9 * kw)
        if score >= min_score:
            out.append(Memory(r["id"], r["created"], r["kind"], r["text"], r["lang"], score))
    out.sort(key=lambda m: (-m.score, -m.created))
    return out[:limit]


def latest(kinds: tuple[str, ...] = ("fact", "note")) -> Optional[Memory]:
    with db.connect() as con:
        r = con.execute(f"SELECT id, created, kind, text, lang FROM memories WHERE kind IN "
                        f"({','.join('?' * len(kinds))}) ORDER BY created DESC, id DESC LIMIT 1", kinds).fetchone()
    return Memory(r["id"], r["created"], r["kind"], r["text"], r["lang"]) if r else None


def delete(memory_id: int) -> bool:
    with db.connect() as con:
        return con.execute("DELETE FROM memories WHERE id = ?", (memory_id,)).rowcount > 0


def all_memories() -> list[Memory]:
    with db.connect() as con:
        rows = con.execute("SELECT id, created, kind, text, lang FROM memories ORDER BY created").fetchall()
    return [Memory(r["id"], r["created"], r["kind"], r["text"], r["lang"]) for r in rows]
