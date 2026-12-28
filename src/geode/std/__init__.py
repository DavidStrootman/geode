"""The Geode standard library (D10.3, D10.6): the same `geode.std` name in Geode and Python.

Written in Python for now; modules can be ported to Geode later.
"""

from __future__ import annotations


def same(a: object, b: object) -> bool:
    """Whether `a` and `b` are the same object: Python's `a is b` (D10.14)."""
    return a is b


__all__ = ["same"]
