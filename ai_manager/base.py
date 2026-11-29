"""Shared pieces: the answer type, errors, and attachments (files -> parts)."""
from __future__ import annotations

import mimetypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


class ProviderError(Exception):
    """A model couldn't answer; the router moves on to the next one."""

    def __init__(self, reason: str, kind: str = "error"):
        super().__init__(reason)
        self.kind = kind  # no_key | budget | refused | too_big | unsupported | network | error


@dataclass
class Attachment:
    name: str
    mime: str
    data: bytes = b""
    text: Optional[str] = None  # for text files (and PDF text for models that can't read PDFs)
    pages: int = 0

    @property
    def is_image(self) -> bool:
        return self.mime in IMAGE_TYPES

    @property
    def is_pdf(self) -> bool:
        return self.mime == "application/pdf"


@dataclass
class Answer:
    text: str  # the full answer
    spoken: str = ""  # one or two sentences to say aloud
    route: str = ""  # key in AI_MODELS, e.g. "claude"
    model: str = ""  # provider model id
    kind: str = ""  # task kind the router chose
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    tried: list = field(default_factory=list)  # [(route, reason)] that failed before this one
    saved_to: Optional[str] = None
    private: bool = False


def load(path: str) -> Attachment:
    """Read a file for sending to a model. Text files become text; PDFs keep bytes (+ text)."""
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    data = p.read_bytes()
    if mime in IMAGE_TYPES:
        return Attachment(p.name, mime, data)
    if mime == "application/pdf":
        text, pages = pdf_text(data)
        return Attachment(p.name, mime, data, text, pages)
    try:
        return Attachment(p.name, "text/plain", data, data.decode("utf-8"))
    except UnicodeDecodeError:
        raise ProviderError(f"{p.name} isn't a text, PDF or image file", "unsupported")


def pdf_text(data: bytes) -> tuple[str, int]:
    try:
        import io

        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(data))
        return "\n".join((pg.extract_text() or "") for pg in r.pages), len(r.pages)
    except Exception:
        return "", 0


def text_size(prompt: str, files: list[Attachment]) -> int:
    """Characters the model must read (images count a little)."""
    return len(prompt) + sum(len(f.text or "") if not f.is_image else 1500 for f in files)
