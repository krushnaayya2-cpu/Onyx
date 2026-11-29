"""Turning a successful multi-step run into a reusable skill.

Generalising: a tool argument that is a piece of the command becomes a
parameter ("open my resume" + find_files(name="resume") -> trigger
"open my {name}"); an argument that came from an earlier step's result
becomes a reference ("{step1}"). Browser clicks are saved by the element's
name, not its page-specific [number].
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from safety import sensitive
from skills import store
from skills.store import Skill

log = logging.getLogger("onyx.skills")

BROWSER_REF_TOOLS = {"browser_click", "browser_type", "browser_select", "browser_check"}


@dataclass
class Step:
    tool: str
    args: dict
    ok: bool
    message: str = ""
    data: Any = None
    say: str = ""  # what the model said with this step
    element: str = ""  # browser: the name of the element [ref] pointed at


@dataclass
class Run:
    """What happened while handling one command."""
    command: str
    lang: str
    steps: list[Step] = field(default_factory=list)
    succeeded: bool = False
    seconds: float = 0.0
    final_say: str = ""


def norm(text: str) -> str:
    t = unicodedata.normalize("NFC", str(text)).lower()
    t = re.sub(r"[^\w\s{}~/\\.:-]+", " ", t, flags=re.UNICODE)
    t = re.sub(r"(?<!\w)[.:-]+|[.:-]+(?!\w)", " ", t)
    return " ".join(t.split())


def _outputs(data) -> list[str]:
    if isinstance(data, str):
        return [data]
    if isinstance(data, (list, tuple)):
        return [x for x in data if isinstance(x, str)]
    if isinstance(data, dict):
        return [v for k, v in data.items() if isinstance(v, str) and k in ("path", "url", "id", "text")]
    return []


def first_output(data):
    outs = _outputs(data)
    return outs[0] if outs else None


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    try:
        from tools import paths
        return str(paths.resolve(a)).lower() == str(Path(b)).lower()
    except Exception:
        return False


class _Generaliser:
    def __init__(self, command: str):
        self.cmd = norm(command)
        self.template = self.cmd
        self.params: dict[str, str] = {}  # param name -> value (normalised)
        self.outputs: list[list[str]] = []

    def value(self, key: str, v):
        if isinstance(v, dict):
            return {k: self.value(k, x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.value(key, x) for x in v]
        if not isinstance(v, str):
            return v
        for i, outs in enumerate(self.outputs, 1):
            if any(_same(v, o) for o in outs):
                return "{step%d}" % i
        n = norm(v)
        for name, val in self.params.items():
            if n == val:
                return "{%s}" % name
        if len(n) >= 3 and re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", self.template):
            name = re.sub(r"\W+", "_", key).strip("_") or "x"
            base, k = name, 2
            while name in self.params:
                name, k = f"{base}{k}", k + 1
            literal = re.sub(r"\{[^}]*\}", "", self.template.replace(n, "", 1))
            if len(re.findall(r"\w{2,}", literal)) == 0:
                return v  # the whole command would be a parameter: too vague to reuse
            self.params[name] = n
            self.template = re.sub(r"(?<!\w)" + re.escape(n) + r"(?!\w)", "{%s}" % name, self.template, count=1)
            return "{%s}" % name
        return v


def generalise(run: Run) -> Optional[Skill]:
    good = [s for s in run.steps if s.ok]
    if len(good) < 2:
        return None
    if sensitive.contains(run.command) or any(sensitive.contains(s.args) for s in good):
        return None  # never store anything secret
    g = _Generaliser(run.command)
    steps = []
    for s in good:
        args = {k: g.value(k, v) for k, v in s.args.items()}
        if s.tool in BROWSER_REF_TOOLS and "ref" in args:
            if not s.element:
                return None  # can't replay a click we can't name
            args.pop("ref")
            args["element"] = s.element
        steps.append({"tool": s.tool, "args": args})
        g.outputs.append(_outputs(s.data))
    tools = " → ".join(s["tool"] for s in steps)
    return Skill(name=g.template, description=f"{tools} (learned from \"{run.command}\")", triggers=[g.template],
                 params=list(g.params), steps=steps, examples=[run.command], languages=[run.lang],
                 say=run.final_say, say_params=dict(g.params),
                 stats={"uses": 0, "successes": 0, "failures": 0, "learned_seconds": round(run.seconds, 2),
                        "replay_seconds": 0.0})


def _signature(skill: Skill) -> list:
    return [(s["tool"], sorted(s["args"])) for s in skill.steps]


def learn(run: Run, replacing: Optional[Skill] = None) -> Optional[Skill]:
    """Save (or update) the skill for a successful run. Returns it, or None if nothing to learn."""
    if not run.succeeded:
        return None
    new = generalise(run)
    if new is None:
        return None
    if replacing is not None:
        # A retired skill, or a skill whose step failed and was repaired: keep its file and history.
        replacing.steps, replacing.params, replacing.retired = new.steps, new.params, False
        replacing.description = new.description
        if new.triggers[0] not in replacing.triggers:
            replacing.triggers.append(new.triggers[0])
        if run.command not in replacing.examples:
            replacing.examples.append(run.command)
        replacing.say, replacing.say_params = new.say, new.say_params
        log.info("updated skill %s", replacing.name)
        return store.save(replacing)
    for s in store.load_all():
        if _signature(s) == _signature(new) and (new.triggers[0] in s.triggers or s.steps == new.steps):
            if run.command not in s.examples:
                s.examples.append(run.command)
            for t in new.triggers:
                if t not in s.triggers:
                    s.triggers.append(t)
            if run.lang not in s.languages:
                s.languages.append(run.lang)
            return store.save(s)
    log.info("learned skill %s: %s", new.name, new.description)
    return store.save(new)
