"""The local model (Ollama). Replies are JSON:

    {"lang": "en|hi|mr", "say": "...", "tool": "name" | null, "args": {}}

Replies are streamed: StreamParser pulls the "say" text out of the partial
JSON as it arrives, so the first sentence can be spoken before the model
has finished writing the rest.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Iterator, Optional

import requests

import config
import tools  # registers all tools
from tools.registry import describe_tools

log = logging.getLogger("onyx.brain")


class BrainError(RuntimeError):
    """Something the user should hear about (e.g. Ollama not running)."""

    def __init__(self, message: str, code: str = "error"):
        super().__init__(message)
        self.code = code


@dataclass
class Reply:
    say: str = ""
    tool: Optional[str] = None
    args: dict = field(default_factory=dict)
    lang: Optional[str] = None
    more: bool = False  # the model wants to see the tool result and continue


SYSTEM_PROMPT = """You are Onyx, a voice assistant that controls the user's Windows PC.
The user speaks English, Hindi, Marathi or a mix (Hinglish). Reply in the SAME language
the user used: English in Latin script, Hindi and Marathi in Devanagari.

Answer with ONLY a JSON object, keys in this order:
{{"lang": "en" or "hi" or "mr", "say": "what you will say aloud", "tool": tool name or null, "args": {{...}}, "more": false}}

Rules:
- "say": one or two short spoken sentences. No lists, no URLs, no file paths, no code, no emoji.
- Use a tool only when the user asks for an action or for information you don't have. Never invent tools or args.
- Tools marked (info) return information. For them set "say" to "" and you will get a message
  starting with TOOL_RESULT; then answer the user from it, briefly, in their language.
- Set "more": true if you need to see this tool's result to take another step
  (e.g. find a file, then open it). Use exact paths from TOOL_RESULT.
- After a TOOL_RESULT, use "tool": null unless another step is really needed.
- If a tool failed, try a different approach before giving up: another tool, the browser, or
  describe_screen + click_on. Don't repeat exactly what failed. If nothing works, say simply why.
- Prefer direct tools. Use describe_screen / click_on only when nothing else fits.
- File names: "documents", "downloads", "desktop" etc. mean the user's folders.
- Memory: when the user tells you a lasting fact about themselves (name, family, likes, plans), call
  remember with it, written in a short clear sentence. Use recall for "what did I say about...".
  Use facts from the CONTEXT block only when they help; never invent memories.
- Reminders: call set_reminder with "when" in the user's own words, e.g. "kal subah 7 baje".
- Websites (Chrome): browser_open or browser_search, then browser_read to see the page's numbered
  [elements], then browser_fill_form / browser_click(ref) / browser_select. Read again after clicking.
  For forms, fill every field you know (use the CONTEXT facts about the user), then click the submit
  button: Onyx itself reads back what's filled and asks the user before submitting.
  Never type passwords, OTPs, PINs or card numbers: call browser_wait_for_user.
  Never answer graded tests, quizzes or exams for the user: offer to help them study instead.
  Use web_search (not the browser) for quick questions that need no website.
- Bigger models: for writing code, deep reasoning or analysis, summarising long documents or PDFs,
  writing long texts (emails, letters, essays), or questions about an image or the screen, call
  ask_ai with the user's request as "task" (and "files" if they mention files, "screen" for the
  screen). If the user names Claude, ChatGPT or Gemini, set "model". Answer simple things yourself.

Tools:
{tools}

Apps in the allowlist: {apps} (apps in the Start Menu work too)

Examples:
User: open notepad
{{"lang": "en", "say": "Opening Notepad.", "tool": "open_app", "args": {{"name": "notepad"}}, "more": false}}
User: नोटपॅड उघड
{{"lang": "mr", "say": "नोटपॅड उघडते.", "tool": "open_app", "args": {{"name": "notepad"}}, "more": false}}
User: wifi connected hai kya?
{{"lang": "hi", "say": "", "tool": "wifi_status", "args": {{}}, "more": false}}
TOOL_RESULT wifi_status ok: connected to HomeNet (signal 80%)
{{"lang": "hi", "say": "हाँ, आप HomeNet से जुड़े हैं और सिग्नल अच्छा है।", "tool": null, "args": {{}}, "more": false}}
User: open my resume
{{"lang": "en", "say": "", "tool": "find_files", "args": {{"name": "resume"}}, "more": true}}
TOOL_RESULT find_files ok: found 2: ~/Documents/Resume 2026.pdf; ~/Downloads/resume_old.docx
{{"lang": "en", "say": "Opening your 2026 resume.", "tool": "open_file", "args": {{"path": "~/Documents/Resume 2026.pdf"}}, "more": false}}
User: yaad rakhna ki meeting kal 10 baje hai
{{"lang": "hi", "say": "ठीक है, याद रखूँगी।", "tool": "remember", "args": {{"text": "Meeting tomorrow at 10"}}, "more": false}}
User: how are you?
{{"lang": "en", "say": "I'm doing well, thanks. What can I do for you?", "tool": null, "args": {{}}, "more": false}}
"""


def ollama_options(**extra) -> dict:
    """Options for every request: a context window big enough for the instructions."""
    ctx = config.OLLAMA_NUM_CTX if isinstance(config.OLLAMA_NUM_CTX, int) else 8192
    return {"temperature": config.OLLAMA_TEMPERATURE, "num_ctx": ctx, **extra}


def system_prompt() -> str:
    return SYSTEM_PROMPT.format(tools=describe_tools(), apps=", ".join(config.APPS))


# --- streaming JSON helpers ------------------------------------------------------

_ESC = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": " ", "r": " ", "t": " "}


def partial_string(buf: str, key: str) -> tuple[Optional[str], bool]:
    """Decode the (possibly unfinished) string value of `key` in partial JSON.

    Returns (text so far, finished). (None, False) if the key hasn't appeared.
    """
    m = re.search(r'"%s"\s*:\s*"' % re.escape(key), buf)
    if not m:
        return None, False
    out, i = [], m.end()
    while i < len(buf):
        c = buf[i]
        if c == '"':
            return "".join(out), True
        if c == "\\":
            if i + 1 >= len(buf):
                break  # escape split across chunks: wait for more
            e = buf[i + 1]
            if e == "u":
                if i + 6 > len(buf):
                    break
                try:
                    out.append(chr(int(buf[i + 2:i + 6], 16)))
                except ValueError:
                    pass
                i += 6
                continue
            out.append(_ESC.get(e, e))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out), False


# Sentence ends: . ! ? and the Devanagari danda, followed by space or end.
_SENT_END = re.compile(r"(?<=[.!?।॥])\s+")


class StreamParser:
    """Feed raw model text; get finished sentences of "say" as soon as they exist."""

    def __init__(self):
        self.buf = ""
        self.emitted = 0  # characters of "say" already handed out
        self.lang: Optional[str] = None

    def feed(self, chunk: str) -> list[str]:
        self.buf += chunk
        if self.lang is None:
            lang, done = partial_string(self.buf, "lang")
            if done:
                self.lang = lang.strip().lower()[:2] or None
        say, done = partial_string(self.buf, "say")
        if say is None:
            return []
        pending = say[self.emitted:]
        parts = _SENT_END.split(pending)
        if done:
            self.emitted = len(say)
            return [p.strip() for p in parts if p.strip()]
        if len(parts) < 2:
            return []
        self.emitted += len(pending) - len(parts[-1])
        return [p.strip() for p in parts[:-1] if p.strip()]

    def finish(self) -> Reply:
        return parse_reply(self.buf)


def parse_reply(text: str) -> Reply:
    """Best-effort parse: valid JSON, JSON embedded in text, or plain text."""
    data = None
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        m = re.search(r"\{.*\}", text or "", re.S)
        if m:
            try:
                data = json.loads(m.group(0))
            except json.JSONDecodeError:
                data = None
    if not isinstance(data, dict):
        return Reply(say=(text or "").strip())
    tool = data.get("tool")
    if not isinstance(tool, str) or tool.lower() in ("", "null", "none"):
        tool = None
    args = data.get("args") if isinstance(data.get("args"), dict) else {}
    lang = data.get("lang") if isinstance(data.get("lang"), str) else None
    more = data.get("more") is True or str(data.get("more")).lower() == "true"
    return Reply(str(data.get("say") or "").strip(), tool, args, (lang or "").lower()[:2] or None, more)


# --- the brain ---------------------------------------------------------------

class Brain:
    def __init__(self, url: str = config.OLLAMA_URL, model: str = config.OLLAMA_MODEL):
        self.url = url.rstrip("/")
        self.model = model
        self.history: list[dict] = []

    def check(self) -> None:
        """Raise BrainError if Ollama is down or the model isn't pulled."""
        try:
            r = requests.get(f"{self.url}/api/tags", timeout=3)
            r.raise_for_status()
        except requests.RequestException as e:
            raise BrainError(f"Ollama is not running at {self.url}", "ollama_down") from e
        names = {m.get("name", "") for m in r.json().get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            raise BrainError(f"model {self.model} is not installed; run: ollama pull {self.model}", "no_model")

    def warm_up(self) -> None:
        """Load the model AND process the (long, unchanging) instructions now, so Ollama
        has them cached and the first spoken command doesn't wait for them."""
        try:
            requests.post(f"{self.url}/api/chat", json={
                "model": self.model, "stream": False, "keep_alive": config.OLLAMA_KEEP_ALIVE,
                "messages": [{"role": "system", "content": system_prompt()}, {"role": "user", "content": "hi"}],
                "options": {**ollama_options(), "num_predict": 1}}, timeout=max(config.OLLAMA_TIMEOUT, 180))
        except requests.RequestException as e:
            log.warning("warm-up failed: %s", e)

    def summarize(self, old: str, turns: str) -> Optional[str]:
        """Rewrite the running conversation summary (short, factual, English)."""
        prompt = ("Update this summary of a conversation between a user and their assistant Onyx. "
                  "Keep it under 80 words, factual, in English. Keep names, plans and open requests; "
                  "drop small talk. Never include passwords or numbers like card or account numbers.\n\n"
                  f"Current summary: {old or '(none)'}\n\nNew messages:\n{turns}\n\nNew summary:")
        try:
            r = requests.post(f"{self.url}/api/chat", json={
                "model": self.model, "messages": [{"role": "user", "content": prompt}], "stream": False,
                "keep_alive": config.OLLAMA_KEEP_ALIVE, "options": ollama_options(temperature=0.2)},
                timeout=config.OLLAMA_TIMEOUT)
            r.raise_for_status()
            return r.json().get("message", {}).get("content", "").strip() or None
        except (requests.RequestException, ValueError) as e:
            log.info("summary skipped: %s", e)
            return None

    def think(self, user_text: str, lang_hint: str = "en",
              tool_result: Optional[tuple[str, bool, str]] = None, context: str = "") -> Iterator[tuple[str, object]]:
        """Yield ("sentence", (text, lang or None)) as they stream, then ("reply", Reply).

        With tool_result=(tool, ok, message) the model sees what its last tool
        returned (user_text is then ignored) and answers / takes the next step.
        """
        if tool_result is not None:
            name, ok, message = tool_result
            content = (f"TOOL_RESULT {name} {'ok' if ok else 'failed'}: {message[:config.READ_MAX_CHARS + 200]}\n"
                       f"(reply in {lang_hint})")
        else:
            content = f"{user_text}\n(detected language: {lang_hint})"
            import settings
            forced = settings.reply_language()
            if forced:
                content += f"\n(the user asked you to always reply in {forced})"
        messages = [{"role": "system", "content": system_prompt()}]
        messages += self.history[-2 * config.HISTORY_TURNS:]
        # Date/time and relevant memories go in the user message, not the system prompt,
        # so Ollama can keep reusing its cache of the (unchanging) system prompt.
        sent = f"CONTEXT\n{context}\nEND CONTEXT\n\n{content}" if context else content
        messages.append({"role": "user", "content": sent})
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "format": "json",
            "keep_alive": config.OLLAMA_KEEP_ALIVE,
            "options": ollama_options(),
        }
        parser = StreamParser()
        try:
            with requests.post(f"{self.url}/api/chat", json=body, stream=True,
                               timeout=(3, config.OLLAMA_TIMEOUT)) as r:
                if r.status_code == 404:
                    raise BrainError(f"model {self.model} is not installed; run: ollama pull {self.model}", "no_model")
                r.raise_for_status()
                for line in r.iter_lines(decode_unicode=False):
                    if not line:
                        continue
                    msg = json.loads(line.decode("utf-8"))
                    if msg.get("error"):
                        raise BrainError(str(msg["error"]))
                    for sentence in parser.feed(msg.get("message", {}).get("content", "")):
                        yield "sentence", (sentence, parser.lang)
                    if msg.get("done"):
                        break
        except requests.ConnectionError as e:
            raise BrainError(f"Ollama is not running at {self.url}", "ollama_down") from e
        except requests.Timeout as e:
            raise BrainError("the model took too long to answer", "timeout") from e
        except requests.RequestException as e:
            raise BrainError(f"Ollama error: {e}") from e

        reply = parser.finish()
        if reply.say and parser.emitted < len(reply.say):
            # Model wrote something StreamParser couldn't read incrementally.
            rest = reply.say[parser.emitted:].strip() if parser.emitted else reply.say
            if rest:
                yield "sentence", (rest, reply.lang or parser.lang)
        reply.lang = reply.lang if reply.lang in config.LANGUAGES else (parser.lang if parser.lang in config.LANGUAGES else None)
        self.history.append({"role": "user", "content": content.rsplit("\n(", 1)[0]})
        self.history.append({"role": "assistant", "content": parser.buf})
        self.history = self.history[-2 * config.HISTORY_TURNS:]
        yield "reply", reply
