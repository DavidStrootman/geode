"""The import hook that lets Python import `.geo` modules (D3.2, D17.2, D17.4)."""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
import types
import warnings
from collections.abc import Sequence

from geode.diagnostics import Diagnostic, GeodeWarning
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


class GeodeFinder(importlib.abc.MetaPathFinder):
    """Finds `name.geo` on `sys.path` (or in a package's path)."""

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: types.ModuleType | None = None,
    ) -> importlib.machinery.ModuleSpec | None:
        name = fullname.rpartition(".")[2]
        for entry in path if path is not None else sys.path:
            directory = entry or os.getcwd()
            candidate = os.path.join(directory, name + ".geo")
            if os.path.isfile(candidate):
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
