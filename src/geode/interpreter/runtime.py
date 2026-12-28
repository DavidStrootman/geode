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
    AnyT,
    ClassT,
    DictT,
    FnT,
    IterableT,
    ListT,
    NeverT,
    NothingT,
    RtType,
    SetT,
    TupleT,
    TypingT,
    UnionT,
    describe,
    describe_value,
    mismatch,
)
from geode.parser import ast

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
        case TypingT(name=name):
            return getattr(typing, name.rsplit(".", 1)[-1], typing.Any)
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
        reason = mismatch(value, field_type)
        if reason is not None:
            raise field_error(name, attr, field_type, value, reason)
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
    if base is not None and base_info is None and base is not object:
        # A Python base gets its `__init__` called without arguments (D15.18).
        python_base = base

        def post_init(self: object) -> None:
            python_base.__init__(self)

        namespace["__post_init__"] = post_init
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
    # kw-only fields are left out of `__match_args__`; patterns use field order (D15.6).
    cls.__match_args__ = info.field_names  # ty: ignore[missing-attribute]
    cls.__annotate__ = annotate
    return cls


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
