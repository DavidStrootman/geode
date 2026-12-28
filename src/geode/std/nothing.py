"""Working with absence (D12.14 to D12.16).

Geode has no `None` literal (D12.2); `none` passes Python's `None` into Python
code and makes a variable absent.
"""

from __future__ import annotations

from typing import Any

from geode.diagnostics import GeodeRuntimeError

none = None


def or_else(value: Any, fallback: Any) -> Any:
    """`value`, or `fallback` if it is absent. Unlike Python's `or`, keeps `0`, `""` and `[]`."""
    return fallback if value is None else value


def expect(value: Any, message: str) -> Any:
    """`value`, or an error with `message` if it is absent."""
    if value is None:
        raise GeodeRuntimeError(message)
    return value


__all__ = ["expect", "none", "or_else"]
