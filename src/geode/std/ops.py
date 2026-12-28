"""Operator functions, named after what they do (D10.2, D10.4, D10.9, D10.20).

`|` is not an operator in Geode (D10.1), so bitwise or, set union and dict merge
go through `bit_or`, `union` and `merge`. There's no `//` operator either
(D10.12), so floor division is `floor_div`.
"""

from __future__ import annotations

import functools
import operator
from typing import Any

# Arithmetic
add = operator.add
sub = operator.sub
mul = operator.mul
true_div = operator.truediv
floor_div = operator.floordiv
mod = operator.mod
pow = operator.pow
neg = operator.neg

# Comparison and logic
eq = operator.eq
ne = operator.ne
lt = operator.lt
le = operator.le
gt = operator.gt
ge = operator.ge
not_ = operator.not_
contains = operator.contains


def same(a: object, b: object) -> bool:
    """Identity comparison, Python's `a is b`; Geode's `is` is a type test (D10.17)."""
    return a is b


# Bitwise
bit_or = operator.or_
bit_and = operator.and_
bit_xor = operator.xor
bit_not = operator.invert
shift_left = operator.lshift
shift_right = operator.rshift


def union(a: Any, b: Any) -> Any:
    """Set union: Python's `a | b` on sets."""
    return a | b


def intersection(a: Any, b: Any) -> Any:
    """Set intersection: `a & b` on sets."""
    return a & b


def difference(a: Any, b: Any) -> Any:
    """Set difference: `a - b` on sets."""
    return a - b


def merge(a: Any, b: Any) -> Any:
    """Mapping merge: Python's `a | b` on dicts; keys of `b` win."""
    return a | b


def any_of(first: Any, *rest: Any) -> Any:
    """`first | second | ...`: combines conditions such as boolean masks (D10.5)."""
    return functools.reduce(operator.or_, rest, first)


def all_of(first: Any, *rest: Any) -> Any:
    """`first & second & ...` (D10.5)."""
    return functools.reduce(operator.and_, rest, first)


# Getters
attrgetter = operator.attrgetter
itemgetter = operator.itemgetter
methodcaller = operator.methodcaller

__all__ = [
    "add",
    "all_of",
    "any_of",
    "attrgetter",
    "bit_and",
    "bit_not",
    "bit_or",
    "bit_xor",
    "contains",
    "difference",
    "eq",
    "floor_div",
    "ge",
    "gt",
    "intersection",
    "itemgetter",
    "le",
    "lt",
    "merge",
    "methodcaller",
    "mod",
    "mul",
    "ne",
    "neg",
    "not_",
    "pow",
    "same",
    "shift_left",
    "shift_right",
    "sub",
    "true_div",
    "union",
]
