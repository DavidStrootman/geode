"""The names every Geode module can use without `use` (D19).

Shared by the static checks and the interpreter, so both agree on the set.
"""

from __future__ import annotations

import builtins as _py
from typing import NoReturn

from geode.diagnostics import GeodeRuntimeError

# Names that are only types: using one as a value is an error (D19.8).
TYPE_ONLY_NAMES = frozenset(
    {
        "Nothing",
        "Never",
        "NoReturn",
        "List",
        "Set",
        "Tuple",
        "Dict",
        "Iterable",
    }
)

# Generic builtin types and how many type arguments they take (None: one or more).
GENERIC_ARITY: dict[str, int | None] = {
    "List": 1,
    "Set": 1,
    "Iterable": 1,
    "Dict": 2,
    "Tuple": None,
}

# Builtins that are both a type and a conversion function (D19.1).
VALUE_TYPE_NAMES = frozenset({"int", "float", "str", "bool"})

# D19.2
EXCEPTION_NAMES = frozenset(
    {
        "Exception",
        "ValueError",
        "TypeError",
        "KeyError",
        "IndexError",
        "RuntimeError",
        "OSError",
    }
)

# D19.1, without the conversions above.
FUNCTION_NAMES = frozenset(
    {
        "print",
        "input",
        "open",
        "len",
        "range",
        "enumerate",
        "zip",
        "map",
        "filter",
        "sorted",
        "reversed",
        "min",
        "max",
        "sum",
        "abs",
        "round",
        "repr",
        "list",
        "set",
        "tuple",
        "dict",
    }
)

# Builtin functions that never return (D5.25).
NO_RETURN_NAMES = frozenset({"assert_never"})


# Every name that can be used as a type without `use`.
BUILTIN_TYPE_NAMES = TYPE_ONLY_NAMES | VALUE_TYPE_NAMES | EXCEPTION_NAMES

# Every name that can be used as a value without `use`.
BUILTIN_VALUE_NAMES = (
    VALUE_TYPE_NAMES | EXCEPTION_NAMES | FUNCTION_NAMES | NO_RETURN_NAMES
)

ALL_NAMES = BUILTIN_TYPE_NAMES | BUILTIN_VALUE_NAMES

# Python builtins that Geode replaces with something else (D19.3).
REPLACED_BUILTINS = {
    "isinstance": "use a type test: `x is Circle` (D10.13)",
    "issubclass": "use a type test: `x is Circle` (D10.13)",
    "id": "for identity, use `geode.std.same(a, b)` (D10.14)",
    "pow": "use the `**` operator (D19.3)",
    "None": "Geode has no `None` (D12.2); absence comes from a bare `return`, and `x is Nothing` tests for it",
}

# Python builtins left out on purpose (D19.3).
DYNAMIC_BUILTINS = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "__import__",
    }
)


def assert_never(value: object) -> NoReturn:
    """Called where a value can't exist; reaching it is an error (D12.10, D19.1)."""
    raise GeodeRuntimeError(f"assert_never() was reached with the value {value!r}")


def builtin_values() -> dict[str, object]:
    values: dict[str, object] = {
        name: getattr(_py, name)
        for name in VALUE_TYPE_NAMES | EXCEPTION_NAMES | FUNCTION_NAMES
    }
    values["assert_never"] = assert_never
    return values
