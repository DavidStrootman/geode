"""The `geo` command (D1.3): `geo path/to/file.geo [args...]` runs a program."""

from __future__ import annotations

import argparse
import os
import sys

from geode.diagnostics import CompileError, Diagnostic, GeodeRuntimeError
from geode.importer import install
from geode.interpreter import geode_trace
from geode.interpreter.runtime import struct_info
from geode.runner import compile_source, print_warning, run_file
from geode.source import Source


def format_runtime_error(exc: BaseException) -> str:
    """A Geode error report with a traceback of Geode frames (D16.23)."""
    trace = geode_trace(exc)
    lines: list[str] = []
    if isinstance(exc, GeodeRuntimeError):
        lines.append(exc.diagnostic.format())
    else:
        if str(exc):
            message = f"{type(exc).__name__}: {exc}"
        elif struct_info(type(exc)) is not None:
            message = repr(exc)
        else:
            message = type(exc).__name__
        span = trace[0].span if trace else None
        lines.append(Diagnostic.error(message, span).format())
    if trace:
        lines.append("Geode traceback (most recent call last):")
        for entry in reversed(trace):
            text = entry.span.source.line_text(entry.span.line).strip()
            lines.append(f"  {entry.span} in {entry.function}")
            if text:
                lines.append(f"    {text}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="geo", description="Run a Geode program.")
    parser.add_argument(
        "--check", action="store_true", help="only check the program, don't run it"
    )
    parser.add_argument("file", help="the .geo file to run")
    parser.add_argument(
        "args", nargs=argparse.REMAINDER, help="arguments for the program"
    )
    options = parser.parse_args(argv)
    path: str = options.file
    if not os.path.isfile(path):
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    try:
        if options.check:
            analysis = compile_source(Source.from_file(path))
            for warning in analysis.warnings:
                print_warning(warning)
            return 0
        install()
        sys.argv = [path, *options.args]
        sys.path.insert(0, os.path.dirname(os.path.abspath(path)))
        run_file(path)
    except CompileError as exc:
        for diagnostic in exc.diagnostics:
            print(diagnostic.format(), file=sys.stderr)
        errors = len(exc.errors)
        print(f"{errors} error{'s' if errors != 1 else ''}", file=sys.stderr)
        return 1
    except SystemExit:
        raise
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(format_runtime_error(exc), file=sys.stderr)
        return 1
    return 0
