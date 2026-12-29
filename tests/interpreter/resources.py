"""A context manager that records what happens to it, for the `with` tests."""

from __future__ import annotations

import types
from typing import NewType, Protocol, TypedDict


class Tracked:
    def __init__(self, *, name: str, log: list[str]) -> None:
        self.name = name
        self.log = log

    def __enter__(self) -> Tracked:
        self.log.append(f"enter {self.name}")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: types.TracebackType | None,
    ) -> None:
        suffix = f" {exc_type.__name__}" if exc_type is not None else ""
        self.log.append(f"exit {self.name}{suffix}")


class Named(Protocol):
    """A plain Protocol: `isinstance` refuses it, so only absence is checked (D8.18)."""

    name: str


class Movie(TypedDict):
    title: str


UserId = NewType("UserId", int)
