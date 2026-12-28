"""The import hook that lets Python import `.geo` modules (D3.2, D18.12, D18.18)."""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
import types
import warnings
from collections.abc import Sequence

from geode.diagnostics import Diagnostic, GeodeError, GeodeWarning
from geode.source import Source


class GeodeLoader(importlib.abc.Loader):
    """Interprets a `.geo` file into a module (phase 1; the compiler takes over later)."""

    def __init__(self, path: str) -> None:
        self.path = path

    def create_module(
        self, spec: importlib.machinery.ModuleSpec
    ) -> types.ModuleType | None:
        return None

    def exec_module(self, module: types.ModuleType) -> None:
        from geode.runner import run_in_namespace

        def warn(diagnostic: Diagnostic) -> None:
            warnings.warn(GeodeWarning(diagnostic.format()), stacklevel=2)

        run_in_namespace(
            Source.from_file(self.path), module.__dict__, module.__name__, warn
        )


class GeodeImportError(ImportError, GeodeError):
    """A `.geo` module can't be imported because of D18.13 or D18.14."""


class GeodeFinder(importlib.abc.MetaPathFinder):
    """Finds `name.geo` at each `sys.path` location, in Python's own order (D18.12)."""

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: types.ModuleType | None = None,
    ) -> importlib.machinery.ModuleSpec | None:
        if fullname == "geode" or fullname.startswith("geode."):
            return None  # always Geode itself (D18.11)
        name = fullname.rpartition(".")[2]
        for entry in path if path is not None else sys.path:
            directory = entry or os.getcwd()
            candidate = os.path.join(directory, name + ".geo")
            python_spec = importlib.machinery.PathFinder.find_spec(fullname, [entry])
            python_here = (
                python_spec is not None and python_spec.origin is not None
            )  # not a namespace package
            if not os.path.isfile(candidate):
                if python_here:
                    return None  # Python's own finder returns this same module
                continue
            if python_here:
                assert python_spec is not None
                raise GeodeImportError(
                    f"`{fullname}` is both `{candidate}` and `{python_spec.origin}`; "
                    "remove or rename one of them (D18.13)",
                    name=fullname,
                )
            if "." not in fullname and fullname in sys.stdlib_module_names:
                raise GeodeImportError(
                    f"`{candidate}` has the name of the Python standard library module `{fullname}`; "
                    "give it a more specific name, or put it in a package (D18.14)",
                    name=fullname,
                )
            return importlib.util.spec_from_file_location(
                fullname, candidate, loader=GeodeLoader(candidate)
            )
        return None


_FINDER = GeodeFinder()


def install() -> None:
    """Put the Geode finder after the builtin and frozen importers, before Python's path finder."""
    if any(isinstance(finder, GeodeFinder) for finder in sys.meta_path):
        return
    index = len(sys.meta_path)
    for position, finder in enumerate(sys.meta_path):
        if finder is importlib.machinery.PathFinder:
            index = position
            break
    sys.meta_path.insert(index, _FINDER)


def uninstall() -> None:
    sys.meta_path[:] = [
        finder for finder in sys.meta_path if not isinstance(finder, GeodeFinder)
    ]
