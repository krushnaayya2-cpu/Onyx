"""Ask bigger AI models (Claude, ChatGPT, Gemini) or the local one, via the AI manager."""
from __future__ import annotations

from typing import Optional

from tools.registry import ToolResult, tool

NAMES = {
    "local": {"en": "the local model", "hi": "लोकल मॉडल", "mr": "लोकल मॉडेल"},
    "local-vision": {"en": "the local model", "hi": "लोकल मॉडल", "mr": "लोकल मॉडेल"},
    "claude": {"en": "Claude", "hi": "Claude", "mr": "Claude"},
    "gpt": {"en": "ChatGPT", "hi": "ChatGPT", "mr": "ChatGPT"},
    "gemini-pro": {"en": "Gemini", "hi": "Gemini", "mr": "Gemini"},
    "gemini-flash": {"en": "Gemini", "hi": "Gemini", "mr": "Gemini"},
}
_FELL_BACK = {"en": "{a} wasn't available, so {b} answered. ", "hi": "{a} उपलब्ध नहीं था, इसलिए {b} ने जवाब दिया। ",
              "mr": "{a} उपलब्ध नव्हतं, म्हणून {b} ने उत्तर दिलं. "}
_PRIVATE = {"en": "I kept this on your PC because it's private. ",
            "hi": "यह निजी है, इसलिए मैंने इसे आपके पीसी पर ही रखा। ",
            "mr": "हे खाजगी आहे, म्हणून मी ते तुमच्या पीसीवरच ठेवलं. "}
_SAVED = {"en": " I've saved the full answer in Documents, Onyx answers.",
          "hi": " पूरा जवाब Documents के Onyx answers फ़ोल्डर में सेव कर दिया है।",
          "mr": " पूर्ण उत्तर Documents मधल्या Onyx answers फोल्डरमध्ये सेव्ह केलं आहे."}
_BUDGET = {"en": " By the way, you've used most of this month's AI budget.",
           "hi": " वैसे, इस महीने का ज़्यादातर AI बजट इस्तेमाल हो चुका है।",
           "mr": " तसं, या महिन्याचं बहुतेक AI बजेट वापरून झालं आहे."}
WAIT = {"en": "One moment, I'm asking {m}.", "hi": "एक पल, मैं {m} से पूछ रही हूँ।",
        "mr": "एक क्षण, मी {m}ला विचारते."}


def _n(route: str, lang: str) -> str:
    return NAMES.get(route, {}).get(lang) or NAMES.get(route, {}).get("en", route)


def spoken_reply(data: dict, lang: str) -> str:
    """What Onyx says after a model answers: the summary, plus who/where if it matters."""
    from ai_manager import usage
    lang = lang if lang in ("en", "hi", "mr") else "en"
    out = ""
    if data.get("private"):
        out += _PRIVATE[lang]
    tried = [r for r, why in data.get("tried", []) if "too long" not in why and "images" not in why]
    if tried and tried[0] != data.get("route") and not data.get("private"):
        out += _FELL_BACK[lang].format(a=_n(tried[0], lang), b=_n(data["route"], lang))
    out += data.get("spoken", "")
    if data.get("saved_to"):
        out += _SAVED[lang]
    if usage.crossed_warning():
        out += _BUDGET[lang]
    return out.strip()


def _resolve(files) -> list[str]:
    if not files:
        return []
    if isinstance(files, str):
        files = [files]
    from tools.files import _locate
    out = []
    for f in files:
        f = str(f)
        out.append("screen" if f.lower() in ("screen", "my screen", "the screen") else str(_locate(f)))
    return out


@tool(info=True)
def ask_ai(task: str, model: str = "auto", files: Optional[list] = None, kind: str = "") -> ToolResult:
    """Hand a hard task to a stronger AI model: writing code, deep reasoning or analysis, long documents,
    writing long texts, or images/the screen. model: "auto" (best for the task), "claude", "gpt", "gemini"
    or "local". files: file names/paths to include, or "screen"."""
    from ai_manager.base import ProviderError
    from ai_manager.router import run
    from memory import context as memory_context
    from safety import context
    try:
        ans = run(str(task), model=str(model or "auto"), files=_resolve(files), kind=str(kind or ""),
                  lang=context.lang(), context=memory_context.build(str(task)))
    except ProviderError as e:
        return ToolResult(False, f"no AI model could answer: {e}")
    data = {"spoken": ans.spoken, "route": ans.route, "model": ans.model, "kind": ans.kind,
            "saved_to": ans.saved_to, "tried": ans.tried, "private": ans.private, "cost": ans.cost}
    return ToolResult(True, f"{ans.route} ({ans.model}) answered: {ans.spoken}", data)


@tool(info=True)
def ai_usage() -> ToolResult:
    """How much of this month's cloud AI budget has been used, and by which models."""
    from ai_manager import usage
    r = usage.report()
    per = "; ".join(f"{k}: {v['calls']} calls, ${v['cost']:.2f}" for k, v in r["models"].items()) or "no cloud calls"
    return ToolResult(True, f"{r['month']}: ${r['spent']:.2f} of ${r['budget']:.2f} used ({per})", r)


@tool
def mark_private(path: str) -> ToolResult:
    """Mark a file or folder as private: it will never be sent to a cloud AI model."""
    from ai_manager import privacy
    from tools.files import _locate
    p = _locate(str(path))
    privacy.mark(str(p))
    return ToolResult(True, f"{p.name} is now private", str(p))
