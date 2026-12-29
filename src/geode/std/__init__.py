"""The Geode standard library (D10.3, D10.6): the same `geode.std` name in Geode and Python.

Written in Python for now; modules can be ported to Geode later.
"""

from __future__ import annotations

import dataclasses
from typing import Any


def same(a: object, b: object) -> bool:
    """Whether `a` and `b` are the same object: Python's `a is b` (D10.14)."""
    return a is b


class AbsentError(ValueError):
    """Raised by `x !! "message"` when `x` is absent (D12.17, D12.18)."""


def replace[T](value: T, /, **fields: Any) -> T:
    """A copy of a struct with the given fields changed, checked like construction (D15.28)."""
    from geode.diagnostics import GeodeRuntimeError
    from geode.interpreter.runtime import struct_info

    info = struct_info(type(value))
    if info is None:
        raise GeodeRuntimeError(
            f"`replace` needs a struct, not a `{type(value).__name__}`"
        )
    for name in fields:
        if name not in info.field_names:
            raise GeodeRuntimeError(f"struct `{info.decl.name}` has no field `{name}`")
    return dataclasses.replace(value, **fields)  # ty: ignore[invalid-argument-type]


__all__ = ["AbsentError", "replace", "same"]
