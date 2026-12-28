"""Runtime objects: functions, partials, structs and type aliases.

Values stay plain Python objects (D2.4): a Geode function is a Python callable,
a partial is a `functools.partial`, and a struct is a dataclass.
"""

from __future__ import annotations

import dataclasses
import functools
import types
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from geode.diagnostics import GeodeRuntimeError, GeodeTypeError
from geode.interpreter.types import RtType, describe, describe_value, mismatch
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
    """What the interpreter knows about a struct class."""

    def __init__(self, decl: ast.StructDecl, interpreter: Interpreter) -> None:
        self.decl = decl
        self.interpreter = interpreter
        self.field_names = tuple(field.name for field in decl.fields)
        self.required = frozenset(
            field.name for field in decl.fields if field.default is None
        )
        self._field_types: dict[str, RtType] | None = None

    @property
    def field_types(self) -> dict[str, RtType]:
        if self._field_types is None:
            self._field_types = {
                field.name: self.interpreter.resolve_type(field.type)
                for field in self.decl.fields
            }
        return self._field_types


def struct_info(value: object) -> StructInfo | None:
    """The `StructInfo` of a struct class, or None."""
    if isinstance(value, type):
        info = value.__dict__.get("__geode_struct__")
        if isinstance(info, StructInfo):
            return info
    return None


def make_struct(decl: ast.StructDecl, interpreter: Interpreter) -> type:
    """A struct as a kw-only, slotted dataclass (D15.11)."""
    info = StructInfo(decl, interpreter)
    name = decl.name

    def check_and_set(self: object, attr: str, value: object) -> None:
        field_type = info.field_types.get(attr)
        if field_type is None:
            raise GeodeRuntimeError(f"struct `{name}` has no field `{attr}`")
        reason = mismatch(value, field_type)
        if reason is not None:
            raise field_error(name, attr, field_type, value, reason)
        object.__setattr__(self, attr, value)

    def make_default(field: ast.Field) -> Callable[[], object]:
        def default() -> object:
            assert field.default is not None
            return interpreter.eval_default(field.default, info.field_types[field.name])

        return default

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
    }
    for method in decl.methods:
        namespace[method.name] = GeodeFunction(method, interpreter, owner=name)
    cls = dataclasses.make_dataclass(
        name,
        fields,
        namespace=namespace,
        kw_only=True,
        slots=True,
        eq=True,
        module=interpreter.module_name,
    )
    # kw-only fields are left out of `__match_args__`; patterns use field order (D15.6).
    cls.__match_args__ = info.field_names  # ty: ignore[missing-attribute]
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
