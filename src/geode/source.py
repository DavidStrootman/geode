"""Source text and locations inside it."""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True, eq=False)
class Source:
    """The text of one `.geo` file (or a snippet), with its path for messages."""

    path: str
    text: str
    _line_starts: tuple[int, ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        starts = [0]
        for index, char in enumerate(self.text):
            if char == "\n":
                starts.append(index + 1)
        object.__setattr__(self, "_line_starts", tuple(starts))

    @classmethod
    def from_file(cls, path: str) -> Source:
        with open(path, encoding="utf-8") as handle:
            return cls(path, handle.read())

    def location(self, offset: int) -> tuple[int, int]:
        """The 1-based line and column of a character offset."""
        line_index = bisect.bisect_right(self._line_starts, offset) - 1
        return line_index + 1, offset - self._line_starts[line_index] + 1

    def line_text(self, line: int) -> str:
        """The text of a 1-based line, without its newline."""
        if line < 1 or line > len(self._line_starts):
            return ""
        start = self._line_starts[line - 1]
        end = self.text.find("\n", start)
        return self.text[start:] if end == -1 else self.text[start:end]

    def span(self, start: int, end: int) -> Span:
        line, column = self.location(start)
        return Span(self, line, column, start, end)


@dataclass(frozen=True, slots=True)
class Span:
    """A range of source text: where a token, node or diagnostic comes from."""

    source: Source = field(compare=False, repr=False)
    line: int
    column: int
    start: int
    end: int

    @property
    def file(self) -> str:
        return self.source.path

    @property
    def text(self) -> str:
        return self.source.text[self.start : self.end]

    def to(self, other: Span) -> Span:
        """A span from the start of this one to the end of `other`."""
        return Span(
            self.source, self.line, self.column, self.start, max(self.end, other.end)
        )

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.column}"
