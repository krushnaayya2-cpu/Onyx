"""Replaying a skill: fill in parameters and earlier results, run each step
through the normal tool gate (so safety rules and confirmations still apply)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from skills.learn import Step, first_output
from skills.store import Skill


@dataclass
class Replay:
    ok: bool
    steps: list[Step] = field(default_factory=list)
    failed_at: Optional[int] = None  # 1-based step number
    error: str = ""
    stopped: bool = False  # cancelled / blocked / kill switch: don't try to recover


def fill(value, params: dict, outputs: dict):
    if isinstance(value, dict):
        return {k: fill(v, params, outputs) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, params, outputs) for v in value]
    if not isinstance(value, str):
        return value
    whole = re.fullmatch(r"\{(step\d+|[^{}]+)\}", value)
    if whole:  # the value is exactly one placeholder: keep the original type
        key = whole.group(1)
        if key.startswith("step") and key[4:].isdigit():
            return outputs.get(int(key[4:]), value)
        if key in params:
            return params[key]

    def sub(m):
        key = m.group(1)
        if key.startswith("step") and key[4:].isdigit():
            return str(outputs.get(int(key[4:]), m.group(0)))
        return str(params.get(key, m.group(0)))
    return re.sub(r"\{([^{}]+)\}", sub, value)


def find_element(name: str) -> Optional[int]:
    """Browser: the [ref] of the element with this name on the current page."""
    from browser.controller import controller
    from voice.text import normalize, similar
    snap = controller.read()
    want = normalize(name)
    best, score = None, 0.0
    for e in snap.get("elements", []):
        n = normalize(e.get("name", ""))
        s = 1.0 if n == want else similar(n, want)
        if s > score:
            best, score = e["ref"], s
    return best if score >= 0.8 else None


def replay(skill: Skill, params: dict, run_step: Callable[[str, dict], object]) -> Replay:
    outputs: dict[int, object] = {}
    done: list[Step] = []
    for i, step in enumerate(skill.steps, 1):
        args = fill(step.get("args", {}), params, outputs)
        element = ""
        if "element" in args:
            element = args.pop("element")
            ref = find_element(element)
            if ref is None:
                return Replay(False, done, i, f"can't find '{element}' on the page")
            args["ref"] = ref
        result = run_step(step["tool"], args)
        if result is None or not result.ok:
            msg = getattr(result, "message", "no result")
            stopped = msg.startswith(("cancelled", "stopped", "blocked"))
            return Replay(False, done, i, msg, stopped)
        done.append(Step(step["tool"], args, True, result.message, result.data, element=element))
        outputs[i] = first_output(result.data) if first_output(result.data) is not None else result.message
    return Replay(True, done)
