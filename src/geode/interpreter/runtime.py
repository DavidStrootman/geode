"""Runtime objects: functions, partials, structs and type aliases.

Values stay plain Python objects (D2.4): a Geode function is a Python callable,
a partial is a `functools.partial`, and a struct is a dataclass.
"""

from __future__ import annotations

import dataclasses
import functools
import types
import typing
from collections import abc
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from geode.diagnostics import GeodeRuntimeError, GeodeTypeError
from geode.interpreter.types import (
    AbsenceOnlyT,
    AnyT,
    ClassT,
    DictT,
    FnT,
    IterableT,
    ListT,
    NeverT,
    NothingT,
    PyGenericT,
    RtType,
    SetT,
    TupleT,
    UnionT,
    describe,
    describe_value,
    involves_typing_class,
    is_geode_type,
    mismatch,
)
from geode.parser import ast
from geode.source import Span
from geode.std.py import Unchecked

if TYPE_CHECKING:
    from geode.interpreter.interpreter import Interpreter


class GeodeFunction:
    """A function declared with `fn`. Callable from Python like any function."""

    def __init__(
        self, decl: ast.FnDecl, interpreter: Interpreter, owner: str | None = None
    ) -> None:
        self.decl = decl
        self.interpreter = interpreter
        self.__name__ = decl.name
        self.__qualname__ = f"{owner}.{decl.name}" if owner else decl.name
        self.__module__ = interpreter.module_name
        self.__doc__ = None
        self._param_types: list[RtType | None] | None = None
        self._return_type: RtType | None = None
        # The struct class of a method, for `super()` (D15.13).
        self.owner_class: type | None = None

    @property
    def param_types(self) -> list[RtType | None]:
        if self._param_types is None:
            self._param_types = [
                None
                if param.type is None
                else self.interpreter.resolve_type(param.type)
                for param in self.decl.params
            ]
        return self._param_types

    @property
    def return_type(self) -> RtType:
        if self._return_type is None:
            self._return_type = self.interpreter.resolve_type(self.decl.ret)
        return self._return_type

    @property
    def returns_never(self) -> bool:
        return isinstance(self.decl.ret, ast.NamedType) and self.decl.ret.parts == (
            "NoReturn",
        )

    def __call__(self, *args: object, **kwargs: object) -> object:
        return self.interpreter.call_function(self, args, kwargs)

    def __get__(self, obj: object, objtype: type | None = None) -> object:
        if obj is None:
            return self
        return types.MethodType(self, obj)

    def __repr__(self) -> str:
        return f"<geode function {self.__qualname__}>"


class GeodePartial(functools.partial):
    """A partial (D9.1) that rejects re-binding a keyword at call time (D9.8, D9.11)."""

    def __call__(self, /, *args: object, **kwargs: object) -> object:
        for name in kwargs:
            if name in self.keywords:
                raise GeodeRuntimeError(
                    f"keyword argument `{name}` is already bound by this partial",
                    hint="a partial's keywords can't be replaced when it's called (D9.8)",
                )
        return super().__call__(*args, **kwargs)


class GeodeTypeAlias:
    """The runtime value of `type Name = ...`."""

    def __init__(self, decl: ast.TypeAlias, interpreter: Interpreter) -> None:
        self.decl = decl
        self.interpreter = interpreter
        self.__name__ = decl.name

    @property
    def rt_type(self) -> RtType:
        return self.interpreter.resolve_type(self.decl.type)

    def __repr__(self) -> str:
        return f"<geode type {self.decl.name} = {describe(self.rt_type)}>"


class StructInfo:
    """What the interpreter knows about a struct class, including inherited fields."""

    def __init__(
        self,
        decl: ast.StructDecl,
        interpreter: Interpreter,
        base_info: StructInfo | None,
        has_python_base: bool,
    ) -> None:
        self.decl = decl
        self.interpreter = interpreter
        self.base_info = base_info
        self.has_python_base = has_python_base
        self.const = decl.const
        inherited = base_info.field_names if base_info is not None else ()
        self.field_names = inherited + tuple(field.name for field in decl.fields)
        own_required = {field.name for field in decl.fields if field.default is None}
        self.required = (
            base_info.required if base_info is not None else frozenset()
        ) | own_required
        self._field_types: dict[str, RtType] | None = None
        # Whether the struct or a base defines its own `__eq__` (D15.20).
        self.custom_eq = False

    @property
    def own_field_types(self) -> dict[str, RtType]:
        return {
            field.name: self.interpreter.resolve_type(field.type)
            for field in self.decl.fields
        }

    @property
    def field_types(self) -> dict[str, RtType]:
        if self._field_types is None:
            inherited = self.base_info.field_types if self.base_info is not None else {}
            self._field_types = inherited | self.own_field_types
        return self._field_types


def struct_info(value: object) -> StructInfo | None:
    """The `StructInfo` of a struct class (or a subclass of one), or None."""
    if isinstance(value, type):
        info = getattr(value, "__geode_struct__", None)
        if isinstance(info, StructInfo):
            return info
    return None


def python_type(t: RtType) -> object:
    """The Python annotation for a runtime type, for `__annotations__` (D15.14)."""
    match t:
        case AnyT():
            return typing.Any
        case AbsenceOnlyT(annotation=annotation):
            return typing.Any if annotation is None else annotation
        case PyGenericT(origin=origin, args=args):
            try:
                return origin[tuple(python_type(arg) for arg in args)]  # ty: ignore[not-subscriptable]
            except TypeError:
                return origin
        case NothingT():
            return None
        case NeverT(name=name):
            return typing.NoReturn if name == "NoReturn" else typing.Never
        case ClassT(cls=cls):
            return cls
        case ListT(element=element):
            return list[python_type(element)]  # ty: ignore[invalid-type-form]
        case SetT(element=element):
            return set[python_type(element)]  # ty: ignore[invalid-type-form]
        case TupleT(items=items):
            return tuple.__class_getitem__(tuple(python_type(item) for item in items))
        case DictT(key=key, value=value):
            return dict[python_type(key), python_type(value)]  # ty: ignore[invalid-type-form]
        case IterableT(element=element):
            return abc.Iterable[python_type(element)]  # ty: ignore[invalid-type-form]
        case FnT():
            return abc.Callable
        case UnionT(options=options):
            result: Any = python_type(options[0])
            for option in options[1:]:
                result = result | python_type(option)
            return result


def make_struct(
    decl: ast.StructDecl, interpreter: Interpreter, base: type | None
) -> type:
    """A struct as a real Python class: a kw-only dataclass (D15.14, D15.16)."""
    base_info = struct_info(base)
    has_python_base = base is not None and (
        base_info is None or base_info.has_python_base
    )
    info = StructInfo(decl, interpreter, base_info, has_python_base)
    name = decl.name
    # The first non-Geode `__setattr__` in the chain, used to store a checked value.
    store: Callable[[object, str, object], None] = object.__setattr__
    if base is not None:
        store = base.__dict__.get("__geode_store__", base.__setattr__)  # type: ignore[assignment]

    def check_and_set(self: object, attr: str, value: object) -> None:
        field_type = info.field_types.get(attr)
        if field_type is None:
            if info.has_python_base:
                store(self, attr, value)
                return
            raise GeodeRuntimeError(f"struct `{name}` has no field `{attr}`")
        if info.const and self.__dict__.get("__geode_ready__", False):
            raise GeodeRuntimeError(
                f"can't assign field `{attr}`: `{name}` is a const struct",
                hint=f"make a changed copy with `replace(value, {attr}=...)` from `geode.std` (D15.23, D15.28)",
            )
        value = check_binding(
            value,
            field_type,
            f"field `{attr}` of `{name}`",
            f"field `{attr}: {describe(field_type)}` of `{name}`",
        )
        store(self, attr, value)

    def make_default(field: ast.Field) -> Callable[[], object]:
        def default() -> object:
            assert field.default is not None
            return interpreter.eval_default(field.default, info.field_types[field.name])

        return default

    def annotate(format: int) -> dict[str, object]:
        return {field: python_type(t) for field, t in info.own_field_types.items()}

    fields: list[tuple[str, Any, Any]] = []
    for field in decl.fields:
        if field.default is None:
            fields.append((field.name, object, dataclasses.field()))
        else:
            fields.append(
                (
                    field.name,
                    object,
                    dataclasses.field(default_factory=make_default(field)),
                )
            )
    namespace: dict[str, object] = {
        "__setattr__": check_and_set,
        "__geode_struct__": info,
        "__geode_store__": store,
    }
    python_base = (
        base if base is not None and base_info is None and base is not object else None
    )
    if python_base is not None or decl.const:

        def post_init(self: object) -> None:
            if python_base is not None:
                # A Python base gets its `__init__` called without arguments (D15.18).
                python_base.__init__(self)
            if decl.const:
                # From here on the fields can't be assigned (D15.23).
                object.__setattr__(self, "__geode_ready__", True)

        namespace["__post_init__"] = post_init
    if decl.const:

        def struct_hash(self: object) -> int:
            return hash((type(self), *(getattr(self, f) for f in info.field_names)))

        namespace["__hash__"] = struct_hash
    methods: list[GeodeFunction] = []
    own_eq = any(method.name == "__eq__" for method in decl.methods)
    inherited_eq = base_info is not None and base_info.custom_eq
    info.custom_eq = own_eq or inherited_eq
    if not info.custom_eq:
        # Structs compare their fields by default (D15.19, D15.16).
        def struct_eq(self: object, other: object) -> object:
            if type(other) is not type(self):
                return NotImplemented
            from geode.interpreter.equality import equal

            return all(
                bool(equal(getattr(self, f), getattr(other, f)))
                for f in info.field_names
            )

        namespace["__eq__"] = struct_eq
    for method in decl.methods:
        function = GeodeFunction(method, interpreter, owner=name)
        methods.append(function)
        namespace[method.name] = function
    cls = dataclasses.make_dataclass(
        name,
        fields,
        bases=(base,) if base is not None else (),
        namespace=namespace,
        kw_only=True,
        eq=False,
        module=interpreter.module_name,
    )
    for function in methods:
        function.owner_class = cls
    cls.__annotate__ = annotate
    return cls


def check_binding(
    value: object, t: RtType, subject: str, absent_subject: str
) -> object:
    """Check a value against a declared type and return it (D8.12, D8.18 to D8.21).

    A value wrapped by `unchecked(...)` is unwrapped and only checked for absence;
    for a Geode type that is an error. `subject` names the binding ("`x`", "field
    `x` of `P`"), `absent_subject` the binding with its type ("`x: str`").
    """
    if isinstance(value, Unchecked):
        if is_geode_type(t, lambda cls: struct_info(cls) is not None):
            raise GeodeTypeError(
                f"`unchecked` isn't needed for {subject}: `{describe(t)}` is a Geode type",
                hint="Geode types can always be checked; `unchecked` is only for Python classes (D8.21)",
            )
        value = value.value
        if value is not None or mismatch(None, t) is None:
            return value
    reason = mismatch(value, t)
    if reason is None:
        return value
    type_text = describe(t)
    if value is None:
        return_hint = f"declare it as `{type_text} or Nothing` (D12.5)"
        raise GeodeTypeError(
            f"absence (`Nothing`) can't be stored in {absent_subject}", hint=return_hint
        )
    hint = None
    if involves_typing_class(t):
        hint = (
            f"`{type_text}` comes from `typing` and describes no real class at runtime; declare the real class, "
            "such as `io.TextIOBase`, or wrap the value in `unchecked(...)` from `geode.std.py` (D8.19, D8.20)"
        )
    detail = f" ({reason})" if reason else ""
    raise GeodeTypeError(
        f"{subject} is declared as `{type_text}`, but the value is {describe_value(value)}{detail}",
        hint=hint,
    )


def classify(value: object, name: str, span: Span | None = None) -> RtType:
    """The runtime check for a Python object used as a type (D8.18, D8.19)."""
    if isinstance(value, typing.NewType):
        return AbsenceOnlyT(name, value)
    if isinstance(value, type):
        if typing.is_typeddict(value):
            return AbsenceOnlyT(name, value)
        try:
            isinstance(None, value)
        except TypeError:
            return AbsenceOnlyT(name, value)
        return ClassT(value, name, from_typing=value.__module__ == "typing")
    if value is typing.Any:
        return AbsenceOnlyT(name, value)
    raise GeodeRuntimeError(f"`{name}` is not a type", span)


def is_geode_callable(func: object) -> bool:
    """Whether calling `func` runs Geode code that checks its own parameters."""
    while isinstance(func, functools.partial):
        func = func.func
    if isinstance(func, types.MethodType):
        func = func.__func__
    return isinstance(func, GeodeFunction) or struct_info(func) is not None


def field_error(
    struct: str, field: str, t: RtType, value: object, reason: str
) -> GeodeTypeError:
    if value is None:
        return GeodeTypeError(
            f"absence (`Nothing`) can't be stored in field `{field}: {describe(t)}` of `{struct}`",
            hint=f"declare the field as `{describe(t)} or Nothing` (D12.5)",
        )
    detail = f" ({reason})" if reason else ""
    return GeodeTypeError(
        f"field `{field}` of `{struct}` is declared as `{describe(t)}`, but the value is {describe_value(value)}{detail}"
    )
