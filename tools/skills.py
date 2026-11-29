"""Skills Onyx has learned: list them, forget one, or ask for a different approach."""
from __future__ import annotations

from skills import store
from tools.registry import ToolResult, tool


def _label(s: store.Skill) -> str:
    return s.examples[0] if s.examples else s.name


@tool(info=True)
def list_skills() -> ToolResult:
    """The tasks Onyx has learned to do (saved skills)."""
    skills = [s for s in store.load_all() if not s.retired]
    if not skills:
        return ToolResult(True, "no skills learned yet", [])
    labels = [_label(s) for s in skills]
    return ToolResult(True, f"{len(skills)} skills: " + "; ".join(labels), labels)


@tool(confirm="forget the skill '{name}'")
def forget_skill(name: str = "") -> ToolResult:
    """Delete a learned skill ("" = the one used last). Asks first."""
    s = store.find_by_name(name) if name else store.last_used()
    if s is None:
        return ToolResult(False, f"no skill like '{name}'" if name else "no skills yet")
    store.delete(s)
    return ToolResult(True, f"forgot the skill: {_label(s)}", _label(s))


@tool
def redo_skill(name: str = "") -> ToolResult:
    """'Do it differently next time': stop reusing a skill; next time work it out again."""
    s = store.find_by_name(name) if name else store.last_used()
    if s is None:
        return ToolResult(False, "no skill to change")
    s.retired = True
    s.avoid.append(" → ".join(st["tool"] for st in s.steps))
    store.save(s)
    return ToolResult(True, f"next time I'll work out '{_label(s)}' a different way", _label(s))
