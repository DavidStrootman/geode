"""One diagnostic type for errors and warnings, plus the exceptions that carry them."""

from __future__ import annotations

import enum
from collections.abc import Iterable
from dataclasses import dataclass

from geode.source import Span


class Severity(enum.Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    severity: Severity
    message: str
    span: Span | None
    hint: str | None = None

    @classmethod
    def error(
        cls, message: str, span: Span | None, hint: str | None = None
    ) -> Diagnostic:
        return cls(Severity.ERROR, message, span, hint)

    @classmethod
    def warning(
        cls, message: str, span: Span | None, hint: str | None = None
    ) -> Diagnostic:
        return cls(Severity.WARNING, message, span, hint)

    @property
    def is_error(self) -> bool:
        return self.severity is Severity.ERROR

    def format(self) -> str:
        """`file:line:column: error: message`, the source line, a marker and the hint."""
        if self.span is None:
            lines = [f"{self.severity.value}: {self.message}"]
        else:
            span = self.span
            lines = [f"{span}: {self.severity.value}: {self.message}"]
            text = span.source.line_text(span.line)
            if text:
                gutter = f"{span.line:>4} | "
                lines.append(gutter + text)
                line_end = len(text) + 1
                width = max(1, min(span.end - span.start, line_end - span.column))
                lines.append(" " * (len(gutter) + span.column - 1) + "^" * width)
        if self.hint:
            lines.append(f"  hint: {self.hint}")
        return "\n".join(lines)

    def __str__(self) -> str:
        return self.format()


class GeodeError(Exception):
    """Base class for every error Geode reports."""


class CompileError(GeodeError):
    """Lexing, parsing or checking found errors; the program doesn't run."""

    def __init__(self, diagnostics: Iterable[Diagnostic]) -> None:
        self.diagnostics = tuple(diagnostics)
        super().__init__("\n".join(d.format() for d in self.diagnostics))

    @property
    def errors(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.diagnostics if d.is_error)


class GeodeWarning(UserWarning):
    """A Geode warning, issued through Python's `warnings` when Python imports a `.geo` module."""


class GeodeRuntimeError(GeodeError):
    """An error raised by the interpreter while running a program (D16.23)."""

    def __init__(
        self, message: str, span: Span | None = None, hint: str | None = None
    ) -> None:
        self.message = message
        self.span = span
        self.hint = hint
        super().__init__(message)

    @property
    def diagnostic(self) -> Diagnostic:
        return Diagnostic.error(self.message, self.span, self.hint)

    def __str__(self) -> str:
        if self.span is None:
            return self.message
        return f"{self.span}: {self.message}"


class GeodeTypeError(GeodeRuntimeError, TypeError):
    """A value doesn't match its declared type (D8.12)."""
