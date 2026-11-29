"""Tool registry. Decorate a function with @tool and it is available to Onyx.

The docstring's first line is what the model sees, so keep it short and clear.

    @tool(info=True)                 # returns information the user should hear
    @tool(confirm="delete {path}")   # must be confirmed aloud before it runs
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
    needs_confirm: Optional[Callable[[dict], bool]] = None  # decide per call (e.g. only .exe files)

    def confirm_text(self, args: dict) -> Optional[str]:
        if self.confirm is None:
            return None
        if self.needs_confirm is not None and not self.needs_confirm(args):
            return None
        try:
            return self.confirm.format(**args)
        except (KeyError, IndexError):
            return self.confirm


TOOLS: dict[str, Tool] = {}


def tool(func=None, *, info: bool = False, confirm: Optional[str] = None,
         needs_confirm: Optional[Callable[[dict], bool]] = None):
    def register(f):
        sig = inspect.signature(f).parameters
        params = list(sig)
        required = [p for p, v in sig.items() if v.default is inspect.Parameter.empty]
        doc = " ".join((f.__doc__ or "").strip().split("\n\n")[0].split())
        area = f.__module__.rsplit(".", 1)[-1]
        TOOLS[f.__name__] = Tool(f.__name__, f, doc, params, required, area, info, confirm, needs_confirm)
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
        lines.append(f"- {t.name}({params}){tag}: {t.doc}")
    return "\n".join(lines)


# Called with (tool, args, description); returns True to go ahead.
ConfirmFn = Callable[[Tool, dict, str], bool]


def run_tool(name: Optional[str], args: Optional[dict], confirm: Optional[ConfirmFn] = None) -> Optional[ToolResult]:
    if not name:
        return None
    t = TOOLS.get(name)
    if t is None:
        return ToolResult(False, f"unknown tool '{name}'")
    args = args if isinstance(args, dict) else {}
    args = {k: v for k, v in args.items() if k in t.params and v is not None}  # ignore invented args
    missing = [p for p in t.required if p not in args]
    if missing:
        return ToolResult(False, f"{name} needs: {', '.join(missing)}")
    question = t.confirm_text(args)
    if question is not None:
        # No way to ask = no. Risky actions never run unconfirmed.
        if confirm is None or not confirm(t, args, question):
            log.info("tool %s(%s) cancelled (not confirmed)", name, args)
            return ToolResult(False, "cancelled: the user did not confirm")
    try:
        result = t.func(**args)
    except TypeError as e:
        result = ToolResult(False, f"bad arguments for {name}: {e}")
    except (OSError, ValueError, LookupError) as e:  # expected: not found, not allowed, bad value
        result = ToolResult(False, str(e) or f"{name} failed")
    except Exception as e:  # a tool must never crash the assistant
        log.exception("tool %s failed", name)
        result = ToolResult(False, f"{name} failed: {e}")
    if not isinstance(result, ToolResult):
        result = ToolResult(True, str(result))
    log.info("tool %s(%s) -> %s %s", name, args, result.ok, result.message[:200])
    return result
