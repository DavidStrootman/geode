"""Runtime type descriptors built from annotations, and value checks (D8.12, D8.13)."""

from __future__ import annotations

from collections import abc
from collections.abc import Callable, Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AnyT:
    """`Any`: every value except absence (D8.11)."""


@dataclass(frozen=True, slots=True)
class NothingT:
    """`Nothing`: only absence (`None`)."""


@dataclass(frozen=True, slots=True)
class NeverT:
    """`Never` and `NoReturn`: no values."""

    name: str = "Never"


@dataclass(frozen=True, slots=True)
class AbsenceOnlyT:
    """A type Python can't check with `isinstance` (a plain `Protocol`, `TypedDict`,
    `NewType`, `typing.Any`): only checked for absence (D8.18)."""

    name: str
    annotation: object = None


@dataclass(frozen=True, slots=True)
class ClassT:
    """A builtin type, a struct or a Python class, checked with `isinstance`."""

    cls: type
    name: str
    # A class from `typing` that describes no real class, such as `TextIO` (D8.19).
    from_typing: bool = False


@dataclass(frozen=True, slots=True)
class PyGenericT:
    """A generic Python class such as `collections.abc.Sequence[int]`, taken apart (D8.18)."""

    origin: type
    name: str
    args: tuple[RtType, ...]


@dataclass(frozen=True, slots=True)
class ListT:
    element: RtType


@dataclass(frozen=True, slots=True)
class SetT:
    element: RtType


@dataclass(frozen=True, slots=True)
class TupleT:
    items: tuple[RtType, ...]


@dataclass(frozen=True, slots=True)
class DictT:
    key: RtType
    value: RtType


@dataclass(frozen=True, slots=True)
class IterableT:
    element: RtType


@dataclass(frozen=True, slots=True)
class FnT:
    """A function type: only checked to be callable (D8.16)."""

    text: str


@dataclass(frozen=True, slots=True)
class UnionT:
    options: tuple[RtType, ...]


type RtType = (
    AnyT
    | NothingT
    | NeverT
    | AbsenceOnlyT
    | ClassT
    | PyGenericT
    | ListT
    | SetT
    | TupleT
    | DictT
    | IterableT
    | FnT
    | UnionT
)

type CollectionT = ListT | SetT | TupleT | DictT


def describe(t: RtType) -> str:
    """The Geode spelling of a type, for messages."""
    match t:
        case AnyT():
            return "Any"
        case AbsenceOnlyT(name=name):
            return name
        case NothingT():
            return "Nothing"
        case NeverT(name=name):
            return name
        case ClassT(name=name) | PyGenericT(name=name):
            return name
        case ListT(element=element):
            return f"List[{describe(element)}]"
        case SetT(element=element):
            return f"Set[{describe(element)}]"
        case TupleT(items=items):
            return f"Tuple[{', '.join(describe(item) for item in items)}]"
        case DictT(key=key, value=value):
            return f"Dict[{describe(key)}, {describe(value)}]"
        case IterableT(element=element):
            return f"Iterable[{describe(element)}]"
        case FnT(text=text):
            return text
        case UnionT(options=options):
            return " or ".join(describe(option) for option in options)


_GEODE_NAMES = {
    list: "List",
    set: "Set",
    tuple: "Tuple",
    dict: "Dict",
    type(None): "Nothing",
}


def type_name_of(value: object) -> str:
    """The Geode name of a value's type, for messages."""
    return _GEODE_NAMES.get(type(value), type(value).__name__)


def is_instance(value: object, cls: type) -> bool:
    """`isinstance`, except that `bool` isn't an `int` or `float`, and `int` is a `float` (D8.10, D15.12)."""
    if cls is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if cls is float:
        return isinstance(value, int | float) and not isinstance(value, bool)
    return isinstance(value, cls)


def matches(value: object, t: RtType) -> bool:
    return mismatch(value, t) is None


def mismatch(value: object, t: RtType) -> str | None:
    """None if `value` has type `t`, otherwise why not."""
    match t:
        case AnyT() | AbsenceOnlyT():
            return None if value is not None else "it is absent"
        case NothingT():
            return None if value is None else ""
        case NeverT():
            return ""
        case ClassT(cls=cls):
            return None if is_instance(value, cls) else ""
        case PyGenericT(origin=origin, args=args):
            if not isinstance(value, origin):
                return ""
            if (
                issubclass(origin, abc.Mapping)
                and len(args) == 2
                and isinstance(value, abc.Mapping)
            ):
                for k, v in value.items():
                    if (inner := mismatch(k, args[0])) is not None:
                        return _nested(f"key {k!r}", k, args[0], inner)
                    if (inner := mismatch(v, args[1])) is not None:
                        return _nested(f"the value for {k!r}", v, args[1], inner)
                return None
            if (
                issubclass(origin, abc.Collection)
                and not issubclass(origin, str | bytes)
                and len(args) == 1
                and isinstance(value, abc.Collection)
            ):
                return _elements(value, args[0], "element")
            return None
        case ListT(element=element):
            if not isinstance(value, list):
                return ""
            return _elements(value, element, "element")
        case SetT(element=element):
            if not isinstance(value, set | frozenset):
                return ""
            return _elements(value, element, "element")
        case TupleT(items=items):
            if not isinstance(value, tuple):
                return ""
            if len(value) != len(items):
                return f"it has {len(value)} item(s) instead of {len(items)}"
            for index, (item, item_type) in enumerate(zip(value, items, strict=True)):
                if (inner := mismatch(item, item_type)) is not None:
                    return _nested(f"item {index}", item, item_type, inner)
            return None
        case DictT(key=key, value=value_type):
            if not isinstance(value, dict):
                return ""
            for k, v in value.items():
                if (inner := mismatch(k, key)) is not None:
                    return _nested(f"key {k!r}", k, key, inner)
                if (inner := mismatch(v, value_type)) is not None:
                    return _nested(f"the value for {k!r}", v, value_type, inner)
            return None
        case IterableT():
            try:
                iter(value)  # ty: ignore[no-matching-overload]
            except TypeError:
                return ""
            return None
        case FnT():
            return None if callable(value) else ""
        case UnionT(options=options):
            return (
                None
                if any(mismatch(value, option) is None for option in options)
                else ""
            )


def _elements(values: Iterable[object], element: RtType, word: str) -> str | None:
    for index, item in enumerate(values):
        if (inner := mismatch(item, element)) is not None:
            return _nested(f"{word} {index}", item, element, inner)
    return None


def _nested(where: str, value: object, t: RtType, inner: str) -> str:
    detail = f"{where} is {describe_value(value)}, not `{describe(t)}`"
    return f"{detail}; {inner}" if inner else detail


def describe_value(value: object) -> str:
    if value is None:
        return "absent (`Nothing`)"
    text = repr(value)
    if len(text) > 40:
        text = text[:37] + "..."
    return f"a `{type_name_of(value)}` ({text})"


def collection_of(t: RtType | None) -> CollectionT | str | None:
    """The collection type a literal becomes for a declared type (D7.7, D7.9).

    Returns None when no collection type applies, or an error message when the
    union has several collection types.
    """
    match t:
        case ListT() | SetT() | TupleT() | DictT():
            return t
        case UnionT(options=options):
            found = [
                option
                for option in options
                if isinstance(option, ListT | SetT | TupleT | DictT)
            ]
            if len(found) > 1:
                return f"a literal for `{describe(t)}` is ambiguous: it could be any of its collection types"
            return found[0] if found else None
        case _:
            return None


def involves_typing_class(t: RtType) -> bool:
    """Whether a failed check against `t` is likely D8.19's `typing` trap."""
    match t:
        case ClassT(from_typing=True):
            return True
        case UnionT(options=options):
            return any(involves_typing_class(option) for option in options)
        case _:
            return False


def is_geode_type(t: RtType, is_struct: Callable[[type], bool]) -> bool:
    """Whether a type is one of Geode's own, where `unchecked` is an error (D8.21)."""
    match t:
        case ClassT(cls=cls):
            return cls in (int, float, str, bool) or is_struct(cls)
        case AbsenceOnlyT() | PyGenericT():
            return False
        case UnionT(options=options):
            return all(is_geode_type(option, is_struct) for option in options)
        case _:
            return True
