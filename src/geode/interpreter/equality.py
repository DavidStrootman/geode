"""Strict equality (D10.15, D10.16, D10.30, D10.31, D15.19)."""

from __future__ import annotations

from geode.diagnostics import GeodeTypeError
from geode.interpreter.runtime import struct_info
from geode.interpreter.types import describe_value
from geode.source import Span


def kind(value: object) -> object:
    """The comparison kind of a value, or None for a Python object that keeps its own `__eq__`."""
    if value is None:
        return "absent"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "List"
    if isinstance(value, tuple):
        return "Tuple"
    if isinstance(value, set | frozenset):
        return "Set"
    if isinstance(value, dict):
        return "Dict"
    if struct_info(type(value)) is not None:
        return type(value)
    return None


def _incompatible(a: object, b: object, span: Span | None) -> GeodeTypeError:
    if a is None or b is None:
        other = b if a is None else a
        return GeodeTypeError(
            f"can't compare absence (`Nothing`) with {describe_value(other)}",
            span,
            "test for absence with `is Nothing` first (D10.30)",
        )
    hint = "values of incompatible types never compare; convert one side, or write a comparison function (D10.15)"
    if struct_info(type(a)) is not None and struct_info(type(b)) is not None:
        hint = "two different struct types don't compare, even a struct and its base (D15.19)"
    return GeodeTypeError(
        f"can't compare {describe_value(a)} with {describe_value(b)}", span, hint
    )


def equal(a: object, b: object, span: Span | None = None) -> object:
    """Geode's `==`: a `bool`, or the result of a Python object's own `__eq__` (D10.17)."""
    ka, kb = kind(a), kind(b)
    if ka is None or kb is None:
        return a == b
    if ka != kb:
        raise _incompatible(a, b, span)
    if ka == "absent":
        return True
    if ka in ("bool", "number", "str", "Set"):
        return a == b
    if isinstance(a, list | tuple) and isinstance(b, list | tuple):
        return len(a) == len(b) and all(
            bool(equal(x, y, span)) for x, y in zip(a, b, strict=True)
        )
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(bool(equal(a[k], b[k], span)) for k in a)
    return (
        a == b
    )  # structs: the generated or the struct's own `__eq__` (D15.19, D15.20)


def not_equal(a: object, b: object, span: Span | None = None) -> object:
    if kind(a) is None or kind(b) is None:
        return a != b
    return not equal(a, b, span)
