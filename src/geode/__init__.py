"""Geode: an interpreted language close to Python.

Importing `geode` installs the import hook, so Python code can import `.geo`
modules afterwards (D3.2, D18.18).
"""

from geode.diagnostics import (
    CompileError,
    Diagnostic,
    GeodeError,
    GeodeRuntimeError,
    GeodeTypeError,
    GeodeWarning,
    Severity,
)
from geode.importer import install as install_import_hook
from geode.runner import check_source, run_file, run_source

__all__ = [
    "CompileError",
    "Diagnostic",
    "GeodeError",
    "GeodeRuntimeError",
    "GeodeTypeError",
    "GeodeWarning",
    "Severity",
    "check_source",
    "install_import_hook",
    "main",
    "run_file",
    "run_source",
]

install_import_hook()


def main() -> None:
    """Entry point of the `geo` script."""
    import sys

    from geode.cli import main as cli_main

    sys.exit(cli_main())
