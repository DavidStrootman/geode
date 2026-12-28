"""The names every Geode module can use without an import (D19).

Shared by the static checks and the interpreter, so both agree on the set.
"""

from __future__ import annotations

import builtins as _py
from typing import NoReturn

from geode.diagnostics import GeodeRuntimeError

# Names that are only types: using one as a value is an error (D19.3).
TYPE_ONLY_NAMES = frozenset(
    {"Nothing", "Never", "NoReturn", "Any", "List", "Set", "Tuple", "Dict", "Iterable"}
)

# Generic builtin types and how many type arguments they take (None: one or more).
GENERIC_ARITY: dict[str, int | None] = {
    "List": 1,
    "Set": 1,
    "Iterable": 1,
    "Dict": 2,
    "Tuple": None,
}

# Builtins that are both a type and a conversion function.
VALUE_TYPE_NAMES = frozenset({"int", "float", "str", "bool", "bytes"})

EXCEPTION_NAMES = frozenset(
    {
        "Exception",
        "ValueError",
        "TypeError",
        "KeyError",
        "IndexError",
        "LookupError",
        "RuntimeError",
        "ArithmeticError",
        "ZeroDivisionError",
        "AssertionError",
        "NotImplementedError",
        "OSError",
        "FileNotFoundError",
    }
)

FUNCTION_NAMES = frozenset(
    {
        "print",
        "len",
        "range",
        "list",
        "set",
        "tuple",
        "dict",
        "sorted",
        "reversed",
        "enumerate",
        "zip",
        "map",
        "filter",
        "min",
        "max",
        "sum",
        "abs",
        "round",
        "any",
        "all",
        "iter",
        "next",
        "repr",
        "input",
        "open",
        "chr",
        "ord",
        "hex",
        "bin",
        "oct",
        "divmod",
        "hash",
        "format",
    }
)

# Builtin functions that never return (D5.15).
NO_RETURN_NAMES = frozenset({"assert_never"})

# Every name that can be used as a type without an import.
BUILTIN_TYPE_NAMES = TYPE_ONLY_NAMES | VALUE_TYPE_NAMES | EXCEPTION_NAMES

# Every name that can be used as a value without an import.
BUILTIN_VALUE_NAMES = (
    VALUE_TYPE_NAMES | EXCEPTION_NAMES | FUNCTION_NAMES | NO_RETURN_NAMES
)

ALL_NAMES = BUILTIN_TYPE_NAMES | BUILTIN_VALUE_NAMES


def assert_never(value: object) -> NoReturn:
    """Called where a value can't exist; reaching it is an error (D12.10, D19.2)."""
    raise GeodeRuntimeError(f"assert_never() was reached with the value {value!r}")


def builtin_values() -> dict[str, object]:
    values: dict[str, object] = {
        name: getattr(_py, name)
        for name in VALUE_TYPE_NAMES | EXCEPTION_NAMES | FUNCTION_NAMES
    }
    values["assert_never"] = assert_never
    return values
