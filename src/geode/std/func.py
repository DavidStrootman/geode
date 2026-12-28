"""Functional helpers in the style of `functools` (D10.9, D10.29)."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

reduce = functools.reduce


def identity(value: Any) -> Any:
    """Returns its argument."""
    return value


def compose(*functions: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """`compose(f, g)(x)` is `f(g(x))`."""

    def composed(value: Any) -> Any:
        for function in reversed(functions):
            value = function(value)
        return value

    return composed


__all__ = ["compose", "identity", "reduce"]
