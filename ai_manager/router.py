"""Which model answers, and how.

1. Read the files; decide if the task is private (then: local only).
2. Classify: vision / long document / code / reasoning / writing / simple
   (or the model the user named: "ask Claude ...").
3. Try the models for that kind in config.AI_ROUTES order. Skip ones with no
   API key, too little context, or not enough budget left; on an error or a
   refusal move to the next one. The local model is always last.
4. Write a proper prompt for the model from the short spoken command, ask for
   a final SPOKEN: line in the user's language, record tokens and cost, and
   save long answers as a document.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import unicodedata
from pathlib import Path
from typing import Optional

import config
from ai_manager import base, privacy, prompts, usage
from ai_manager.base import Answer, Attachment, ProviderError

log = logging.getLogger("onyx.ai")


def _provider(name: str):
    if name == "anthropic":
        from ai_manager import claude as mod
    elif name == "openai":
        from ai_manager import openai as mod
    elif name == "gemini":
        from ai_manager import gemini as mod
    else:
        from ai_manager import ollama as mod
    return mod


def _rx(p: str) -> re.Pattern:
    return re.compile(unicodedata.normalize("NFC", p), re.IGNORECASE)


KIND_WORDS = [
    ("code", _rx(r"\b(?:code|coding|program|script|function|class|bug|debug|stack ?trace|exception|compile|"
                 r"python|javascript|typescript|java|c\+\+|sql|regex|api|html|css|excel formula|macro|"
                 r"powershell|bash|git)\b|कोड|प्रोग्राम|स्क्रिप्ट|प्रोग्रॅम")),
    ("reasoning", _rx(r"\b(?:think (?:it )?through|analy[sz]e|analysis|compare|comparison|pros and cons|"
                      r"should i|which is better|trade-?offs?|plan|strategy|decide|decision|why does|why is|"
                      r"explain (?:why|how)|prove|solve|calculate|estimate|budget for|reason)\b|"
                      r"विश्लेषण|तुलना|फायदे|नुकसान|सोचकर|योजना|क्या मुझे|करू का|विचार करून|ठरव")),
    ("writing", _rx(r"\b(?:write|draft|compose|rewrite|email|e-mail|letter|essay|poem|story|speech|caption|"
                    r"post for|application|cover letter|resume|cv|message to|reply to|translate)\b|"
                    r"लिखो|लिख दो|ईमेल|पत्र|निबंध|कविता|अर्ज|लिहा|लिहून दे|पत्र लिह")),
]
NAMED = [
    ("claude", _rx(r"\bclaude\b|क्लॉड|क्लाउड|क्लोड")),
    ("gpt", _rx(r"\b(?:chat ?gpt|gpt|openai|open ai)\b|चैट ?जीपीटी|चॅट ?जीपीटी")),
    ("gemini-pro", _rx(r"\bgemini pro\b|जेमिनी प्रो")),
    ("gemini-flash", _rx(r"\bgemini\b|जेमिनी|जेमिनाय")),
    ("local", _rx(r"\b(?:local|offline|ollama|on my pc)\b|लोकल|ऑफलाइन")),
]


def named_model(text: str) -> Optional[str]:
    for key, rx in NAMED:
        if rx.search(text):
            return key
    return None


def classify(prompt: str, files: list[Attachment]) -> str:
    if any(f.is_image for f in files):
        return "vision"
    if base.text_size(prompt, files) > config.AI_LONG_CHARS or any(f.pages > 15 for f in files):
        return "long"
    for kind, rx in KIND_WORDS:
        if rx.search(prompt):
            return kind
    if files:
        return "long" if any(f.is_pdf for f in files) else "simple"
    return "simple"


def route_for(kind: str, model: str = "auto") -> list[str]:
    order = list(config.AI_ROUTES.get(kind, config.AI_ROUTES["simple"]))
    if model and model != "auto":
        key = model if model in config.AI_MODELS else named_model(model) or model
        if key in config.AI_MODELS:
            order = [key] + [k for k in order if k != key]
    # The local model is always the last resort.
    last = "local-vision" if kind == "vision" else "local"
    if last not in order:
        order.append(last)
    return order


def _load_files(paths: list[str]) -> list[Attachment]:
    out = []
    for p in paths:
        if p == "screen":
            import io

            from tools import system
            buf = io.BytesIO()
            system.grabber().convert("RGB").save(buf, format="PNG")
            out.append(Attachment("screen.png", "image/png", buf.getvalue()))
        else:
            out.append(base.load(p))
    return out


def _fallback_spoken(text: str) -> str:
    """No SPOKEN line: the first two sentences, without markdown."""
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"[#*_`>|]+", " ", t)
    t = " ".join(t.split())
    parts = re.split(r"(?<=[.!?।])\s+", t)
    return " ".join(parts[:2])[:400]


def _answers_dir() -> Path:
    if config.AI_ANSWERS_DIR:
        return Path(config.AI_ANSWERS_DIR).expanduser()
    from tools import paths
    return (paths.user_folder("documents") or paths.home()) / "Onyx answers"


def save_answer(command: str, ans: Answer) -> str:
    folder = _answers_dir()
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w\- ]+", "", command, flags=re.UNICODE).strip()[:50] or "answer"
    p = folder / f"{dt.datetime.now():%Y-%m-%d %H-%M} {slug}.md"
    p.write_text(f"# {command}\n\n_Answered by {ans.route} ({ans.model}), {dt.datetime.now():%d %b %Y %H:%M}_\n\n"
                 f"{ans.text}\n", encoding="utf-8")
    return str(p)


def run(command: str, model: str = "auto", files: Optional[list] = None, kind: str = "",
        lang: str = "en", context: str = "") -> Answer:
    paths = [str(f) for f in (files or [])]
    atts = _load_files(paths)
    why_private = privacy.reason(command, paths, atts)
    if why_private:
        kind_ = "private"
        order = route_for("private")
        if any(a.is_image for a in atts):
            order = ["local-vision", "local"]
        if model and model not in ("auto", "local", "local-vision"):
            log.info("ignoring requested model %s: %s", model, why_private)
    else:
        kind_ = kind if kind in config.AI_ROUTES else classify(command, atts)
        order = route_for(kind_, model if model != "auto" else (named_model(command) or "auto"))
        if not config.AI_SHARE_MEMORY:
            context = ""  # personal memories stay on the PC unless allowed
    chars = base.text_size(command, atts) + len(context)
    system = prompts.system(kind_, lang)
    user = prompts.user(command, context)
    tried: list[tuple[str, str]] = []
    for route in order:
        spec = config.AI_MODELS.get(route)
        if spec is None:
            continue
        if chars > spec.get("context_chars", 10**9):
            tried.append((route, "too long for this model"))
            continue
        if atts and any(a.is_image for a in atts) and not spec.get("vision"):
            tried.append((route, "can't see images"))
            continue
        if not usage.allows(route, chars):
            tried.append((route, "monthly AI budget reached"))
            continue
        try:
            text, tin, tout = _provider(spec["provider"]).call(spec["model"], system, user, atts, kind_)
        except ProviderError as e:
            log.info("%s failed: %s", route, e)
            tried.append((route, str(e)))
            continue
        body, spoken = prompts.split_spoken(text)
        ans = Answer(body, spoken or _fallback_spoken(body), route, spec["model"], kind_, tin, tout,
                     usage.record(route, tin, tout), tried, private=bool(why_private))
        if len(body) > 600 or "```" in body:
            ans.saved_to = save_answer(command, ans)
        log.info("answered by %s (%s, %s): %d in / %d out tokens, $%.4f", route, spec["model"], kind_,
                 tin, tout, ans.cost)
        return ans
    raise ProviderError("no model could answer: " + "; ".join(f"{r}: {w}" for r, w in tried), "error")
