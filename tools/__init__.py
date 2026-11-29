"""Everything Onyx can do on the PC. One module per area; each module's
@tool functions are registered automatically when the package is imported."""
from __future__ import annotations

import importlib
import pkgutil

from tools.registry import TOOLS, Tool, ToolResult, describe_tools, run_tool, tool  # noqa: F401

_SKIP = {"registry", "winapi", "paths"}

for _m in pkgutil.iter_modules(__path__):
    if _m.name not in _SKIP and not _m.name.startswith("_"):
        importlib.import_module(f"{__name__}.{_m.name}")
