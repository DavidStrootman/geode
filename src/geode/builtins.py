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
        "Any",
        "List",
        "Set",
        "Tuple",
        "Dict",
        "Iterable",
        "Missing",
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

# The sentinel of D5.14, part of the language (D5.28).
MISSING_NAME = "MISSING"

# Every name that can be used as a type without `use`.
BUILTIN_TYPE_NAMES = TYPE_ONLY_NAMES | VALUE_TYPE_NAMES | EXCEPTION_NAMES

# Every name that can be used as a value without `use`.
BUILTIN_VALUE_NAMES = (
    VALUE_TYPE_NAMES
    | EXCEPTION_NAMES
    | FUNCTION_NAMES
    | NO_RETURN_NAMES
    | {MISSING_NAME}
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


class Missing:
    """The type of `MISSING`: a poisoned placeholder for a parameter default (D5.14, D5.19)."""

    _instance: Missing | None = None

    def __new__(cls) -> Missing:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "MISSING"

    def _poisoned(self, *args: object, **kwargs: object) -> NoReturn:
        raise GeodeRuntimeError(
            "a value is still `MISSING`",
            hint="replace a `MISSING` parameter in a guard before using it: `if items is Missing { items = [] }` (D5.19)",
        )

    __getattr__ = _poisoned
    __bool__ = _poisoned
    __iter__ = _poisoned
    __len__ = _poisoned
    __call__ = _poisoned
    __getitem__ = _poisoned
    __contains__ = _poisoned
    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = _poisoned
    __truediv__ = __rtruediv__ = __mod__ = __pow__ = _poisoned
    __lt__ = __le__ = __gt__ = __ge__ = _poisoned
    __eq__ = __ne__ = _poisoned
    __str__ = _poisoned
    __hash__ = object.__hash__


MISSING = Missing()


def assert_never(value: object) -> NoReturn:
    """Called where a value can't exist; reaching it is an error (D12.10, D19.1)."""
    raise GeodeRuntimeError(f"assert_never() was reached with the value {value!r}")


def builtin_values() -> dict[str, object]:
    values: dict[str, object] = {
        name: getattr(_py, name)
        for name in VALUE_TYPE_NAMES | EXCEPTION_NAMES | FUNCTION_NAMES
    }
    values["assert_never"] = assert_never
    values[MISSING_NAME] = MISSING
    return values
