"""Writes Python values as Lua literals for mission scripts."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


def lua_literal(value: Any) -> str:
    """Strict typed serializer, independent of LuaData's string-only subtrees."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("Non-finite Lua value")
        return repr(value)
    if isinstance(value, str):
        escaped = []
        for char in value:
            n = ord(char)
            if char in ('"', "\\"):
                escaped.append("\\" + char)
            elif n < 32 or n == 127:
                escaped.append(f"\\{n:03d}")
            else:
                escaped.append(char)
        return '"' + "".join(escaped) + '"'
    if isinstance(value, (list, tuple)):
        return "{" + ",".join(lua_literal(v) for v in value) + "}"
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("Lua table keys must be strings")
        return (
            "{"
            + ",".join(
                "[" + lua_literal(k) + "]=" + lua_literal(value[k])
                for k in sorted(value)
            )
            + "}"
        )
    raise TypeError(f"Unsupported Lua value: {type(value).__name__}")
