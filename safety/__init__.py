"""Safety layer: rules (allow / confirm / block), secret detection, spoken
confirmation, an audit log of every action, and the kill switch.

check() is called by tools.registry.run_tool for EVERY tool call, so no code
path can skip it.
"""
from __future__ import annotations

from dataclasses import dataclass

from safety import rules, sensitive
from safety.killswitch import kill  # noqa: F401


@dataclass
class Verdict:
    decision: str  # rules.ALLOW / CONFIRM / BLOCK
    category: str
    reason: str = ""


def _keys(value) -> list[str]:
    """All dict keys, nested too ({"fields": {"Password": ...}} -> fields, Password)."""
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            out.append(str(k))
            out += _keys(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            out += _keys(v)
    return out


def check(tool: str, args: dict) -> Verdict:
    secret_args = [k for k in _keys(args) if sensitive.is_secret_field(k)]
    kinds = sensitive.contains(args)
    if secret_args or kinds:
        what = ", ".join(kinds) if kinds else "a " + secret_args[0]
        return Verdict(rules.BLOCK, "credentials", f"it contains {what}; the user must enter that themselves")
    cat = rules.category(tool, args)
    d = rules.decision(cat)
    reason = f"'{cat}' actions are never allowed" if d == rules.BLOCK else ""
    return Verdict(d, cat, reason)
