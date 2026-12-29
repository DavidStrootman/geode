"""Python interop helpers (D8.20, D12.20).

`none` is Python's `None`, for passing to Python functions only. `unchecked(value)`
skips the runtime type check of the binding it is the value of, but not the
absence check.
"""

from __future__ import annotations

none = None


class Unchecked:
    """A value whose next type check is skipped (D8.20). The interpreter unwraps it."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        self.value = value

    def __repr__(self) -> str:
        return f"unchecked({self.value!r})"


def unchecked[T](value: T) -> T:
    """Skip the runtime type check for one value; it is still checked for absence (D8.20, D12.5)."""
    return Unchecked(value)  # ty: ignore[invalid-explicit-return]


__all__ = ["Unchecked", "none", "unchecked"]
