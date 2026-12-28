"""Shared helpers for the Geode tests."""

from __future__ import annotations

import contextlib
import io
import textwrap

import pytest

from geode.diagnostics import CompileError, Diagnostic
from geode.lexer import Token, TokenKind, lex
from geode.parser import ast, parse
from geode.runner import check_source, run_source
from geode.source import Source


def dedent(text: str) -> str:
    return textwrap.dedent(text).strip("\n") + "\n"


def tokens(text: str) -> list[Token]:
    return lex(Source("test.geo", text))


def kinds(text: str) -> list[TokenKind]:
    return [token.kind for token in tokens(text)]


def parse_module(text: str) -> ast.Module:
    return parse(Source("test.geo", dedent(text)))


def diagnostics(text: str) -> list[Diagnostic]:
    return check_source(dedent(text), "test.geo")


def errors(text: str) -> list[Diagnostic]:
    return [d for d in diagnostics(text) if d.is_error]


def warnings(text: str) -> list[Diagnostic]:
    return [d for d in diagnostics(text) if not d.is_error]


def error(text: str) -> Diagnostic:
    """The single (or first) error for some source text."""
    found = errors(text)
    assert found, "expected an error"
    return found[0]


def lex_error(text: str) -> Diagnostic:
    with pytest.raises(CompileError) as info:
        tokens(text)
    return info.value.diagnostics[0]


def run(text: str) -> str:
    """Run a program and return what it printed. Warnings are ignored."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        run_source(dedent(text), "test.geo", on_warning=None)
    return out.getvalue()


def run_lines(text: str) -> list[str]:
    return run(text).splitlines()


def assert_clean(text: str) -> None:
    found = diagnostics(text)
    assert not found, "\n".join(d.format() for d in found)
