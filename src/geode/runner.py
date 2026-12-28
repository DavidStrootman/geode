"""Compile and run Geode source: the API used by the CLI, the import hook and tests."""

from __future__ import annotations

import sys
import types
from collections.abc import Callable

from geode.analysis import Analysis, analyze
from geode.diagnostics import CompileError, Diagnostic
from geode.interpreter import Interpreter
from geode.parser import parse
from geode.source import Source

type WarningHandler = Callable[[Diagnostic], None]


def print_warning(diagnostic: Diagnostic) -> None:
    print(diagnostic.format(), file=sys.stderr)


def compile_source(source: Source) -> Analysis:
    """Lex, parse and check a module. Raises `CompileError` if there are errors."""
    analysis = analyze(parse(source))
    if analysis.errors:
        raise CompileError(analysis.diagnostics)
    return analysis


def check_source(text: str, path: str = "<string>") -> list[Diagnostic]:
    """Every diagnostic for some source text, without running it."""
    try:
        return analyze(parse(Source(path, text))).diagnostics
    except CompileError as exc:
        return list(exc.diagnostics)


def run_in_namespace(
    source: Source,
    namespace: dict[str, object],
    module_name: str,
    on_warning: WarningHandler | None = print_warning,
) -> None:
    analysis = compile_source(source)
    if on_warning is not None:
        for warning in analysis.warnings:
            on_warning(warning)
    Interpreter(analysis, namespace, module_name).run()


def run_source(
    text: str,
    path: str = "<string>",
    module_name: str = "__main__",
    on_warning: WarningHandler | None = print_warning,
) -> types.ModuleType:
    """Run Geode source text as a module and return the module."""
    module = types.ModuleType(module_name)
    module.__file__ = path
    run_in_namespace(Source(path, text), module.__dict__, module_name, on_warning)
    return module


def run_file(
    path: str, on_warning: WarningHandler | None = print_warning
) -> types.ModuleType:
    """Run a `.geo` file as the main program (D18.20)."""
    source = Source.from_file(path)
    module = types.ModuleType("__main__")
    module.__file__ = path
    run_in_namespace(source, module.__dict__, "__main__", on_warning)
    return module
