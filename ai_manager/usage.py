"""Token and cost tracking per month (data/ai_usage.json), and the monthly budget.

Before a cloud call the cost is estimated pessimistically; if it could push the
month over AI_MONTHLY_BUDGET_USD the call is skipped (the router falls back to
the local model). After the call the real token counts are recorded.
"""
from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path

import config

_lock = threading.Lock()


def _path() -> Path:
    return config.DATA_DIR / "ai_usage.json"


def _month() -> str:
    return dt.date.today().strftime("%Y-%m")


def _load() -> dict:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def cost(route: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = config.AI_MODELS[route].get("price", (0.0, 0.0))
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


def estimate(route: str, chars: int) -> float:
    """Worst-case-ish cost: ~3 chars per token in, a long answer out."""
    return cost(route, chars // 3 + 500, 4000)


def spent(month: str | None = None) -> float:
    m = _load().get(month or _month(), {})
    return round(sum(v.get("cost", 0.0) for v in m.values()), 6)


def allows(route: str, chars: int) -> bool:
    if config.AI_MODELS[route].get("price", (0, 0)) == (0.0, 0.0):
        return True
    return spent() + estimate(route, chars) <= config.AI_MONTHLY_BUDGET_USD


def record(route: str, input_tokens: int, output_tokens: int) -> float:
    c = cost(route, input_tokens, output_tokens)
    with _lock:
        data = _load()
        m = data.setdefault(_month(), {})
        row = m.setdefault(route, {"model": config.AI_MODELS[route]["model"], "calls": 0,
                                   "input_tokens": 0, "output_tokens": 0, "cost": 0.0})
        row["calls"] += 1
        row["input_tokens"] += input_tokens
        row["output_tokens"] += output_tokens
        row["cost"] = round(row["cost"] + c, 6)
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(_path())
    return c


def report() -> dict:
    return {"month": _month(), "spent": spent(), "budget": config.AI_MONTHLY_BUDGET_USD,
            "models": _load().get(_month(), {})}


_warned: set[str] = set()


def crossed_warning() -> bool:
    """True once per month when spending passes AI_BUDGET_WARN of the budget."""
    m = _month()
    if m in _warned or config.AI_MONTHLY_BUDGET_USD <= 0:
        return False
    if spent() >= config.AI_BUDGET_WARN * config.AI_MONTHLY_BUDGET_USD:
        _warned.add(m)
        return True
    return False
