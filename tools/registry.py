"""Tool registry. Decorate a function with @tool and it is available to Onyx.

The docstring's first line is what the model sees, so keep it short and clear.

    @tool(info=True)                 # returns information the user should hear
    @tool(confirm="delete {path}")   # English description used when asking first

WHETHER a call needs confirmation (or is blocked) is decided by safety/rules.py,
not here. Every call goes through run_tool, which applies the safety layer.
"""
from __future__ import annotations

import inspect
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

log = logging.getLogger("onyx.tools")


@dataclass
class ToolResult:
    ok: bool
    message: str  # short English result: goes to the model and the log
    data: Any = None


@dataclass
class Tool:
    name: str
    func: Callable[..., ToolResult]
    doc: str
    params: list[str]
    required: list[str]
    area: str
    info: bool = False  # result is information to tell the user
    confirm: Optional[str] = None  # English description template, e.g. "delete {path}"

    def describe(self, args: dict) -> str:
        """What this call will do, in plain English (for confirmation questions)."""
        if self.confirm:
            try:
                return self.confirm.format(**args)
            except (KeyError, IndexError):
                return self.confirm
        shown = ", ".join(f"{k} {v}" for k, v in args.items())
        return f"{self.name.replace('_', ' ')}" + (f" ({shown})" if shown else "")


TOOLS: dict[str, Tool] = {}


def tool(func=None, *, info: bool = False, confirm: Optional[str] = None):
    def register(f):
        sig = inspect.signature(f).parameters
        params = list(sig)
        required = [p for p, v in sig.items() if v.default is inspect.Parameter.empty]
        doc = " ".join((f.__doc__ or "").strip().split("\n\n")[0].split())
        area = f.__module__.rsplit(".", 1)[-1]
        TOOLS[f.__name__] = Tool(f.__name__, f, doc, params, required, area, info, confirm)
        return f
    return register(func) if func is not None else register


def describe_tools() -> str:
    """Tools grouped by area, one line each, for the system prompt."""
    lines, area = [], None
    for t in sorted(TOOLS.values(), key=lambda t: t.area):
        if t.area != area:
            area = t.area
            lines.append(f"[{area}]")
        params = ", ".join(p if p in t.required else f"{p}?" for p in t.params)
        tag = " (info)" if t.info else ""
        lines.append(f"- {t.name}({params}){tag}: {_short_doc(t.doc)}")
    return "\n".join(lines)


def _short_doc(doc: str, limit: int = 80) -> str:
    """First sentence, trimmed: the model needs what a tool is for, not every detail.
    (A shorter prompt is processed faster on a laptop CPU.)"""
    import re
    first = re.split(r"(?<=[.!?])\s+", doc.strip(), maxsplit=1)[0]
    return first if len(first) <= limit else first[: limit - 1].rsplit(" ", 1)[0] + "…"


# Called with (tool, args, description); returns True to go ahead.
ConfirmFn = Callable[[Tool, dict, str], bool]


def run_tool(name: Optional[str], args: Optional[dict], confirm: Optional[ConfirmFn] = None) -> Optional[ToolResult]:
    """Run a tool through the safety layer.

    Order: kill switch -> rules / secrets (block or ask) -> run -> redact -> audit.
    """
    import safety
    from safety import audit_log, rules, sensitive
    from safety.killswitch import Stopped, kill

    if not name:
        return None
    t = TOOLS.get(name)
    args = args if isinstance(args, dict) else {}
    if t is None:
        audit_log.action(str(name), args, "unknown", "blocked", False, "unknown tool")
        return ToolResult(False, f"unknown tool '{name}'")
    args = {k: v for k, v in args.items() if k in t.params and v is not None}  # ignore invented args
    if kill.halted:
        audit_log.action(name, args, "", "stopped", False, "kill switch")
        return ToolResult(False, "stopped: the user pulled the kill switch")

    verdict = safety.check(name, args)
    if verdict.decision == rules.BLOCK:
        audit_log.action(name, args, verdict.category, "blocked", False, verdict.reason)
        log.warning("blocked %s: %s", name, verdict.reason)
        return ToolResult(False, f"blocked: {verdict.reason}", verdict.category)

    missing = [p for p in t.required if p not in args]
    if missing:
        return ToolResult(False, f"{name} needs: {', '.join(missing)}")

    decision = "allowed"
    if verdict.decision == rules.CONFIRM:
        # No way to ask = no. Risky actions never run unconfirmed.
        try:
            agreed = confirm is not None and bool(confirm(t, args, t.describe(args)))
        except Exception:
            log.exception("confirmation failed")
            agreed = False
        if kill.halted:
            audit_log.action(name, args, verdict.category, "stopped", False, "kill switch")
            return ToolResult(False, "stopped: the user pulled the kill switch")
        if not agreed:
            audit_log.action(name, args, verdict.category, "declined", False, "not confirmed")
            log.info("tool %s(%s) cancelled (not confirmed)", name, sensitive.redact_any(args))
            return ToolResult(False, "cancelled: the user did not confirm")
        decision = "confirmed"

    try:
        result = t.func(**args)
    except Stopped:
        result = ToolResult(False, "stopped: the user pulled the kill switch")
        decision = "stopped"
    except TypeError as e:
        result = ToolResult(False, f"bad arguments for {name}: {e}")
    except (OSError, ValueError, LookupError) as e:  # expected: not found, not allowed, bad value
        result = ToolResult(False, str(e) or f"{name} failed")
    except Exception as e:  # a tool must never crash the assistant
        log.exception("tool %s failed", name)
        result = ToolResult(False, f"{name} failed: {e}")
    if not isinstance(result, ToolResult):
        result = ToolResult(True, str(result))
    # Whatever a tool read (clipboard, a file, a web page), secrets never reach the model or speech.
    result.message = sensitive.redact(result.message)
    audit_log.action(name, args, verdict.category, decision, result.ok, result.message)
    log.info("tool %s(%s) -> %s %s", name, sensitive.redact_any(args), result.ok, result.message[:200])
    return result
