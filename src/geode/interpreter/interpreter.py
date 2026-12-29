"""The tree-walking interpreter (D2.1): evaluates the AST with plain Python values (D2.4)."""

from __future__ import annotations

import contextlib
import importlib
import operator
import sys
import types
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, assert_never

from geode import builtins
from geode.analysis import Analysis, BindingKind
from geode.analysis.resolver import What
from geode.diagnostics import GeodeError, GeodeRuntimeError, GeodeTypeError
from geode.interpreter import equality
from geode.interpreter import types as rt
from geode.interpreter.runtime import (
    GeodeFunction,
    GeodePartial,
    GeodeTypeAlias,
    check_binding,
    classify,
    is_geode_callable,
    make_struct,
    struct_info,
)
from geode.parser import ast
from geode.source import Span
from geode.std import AbsentError
from geode.std.py import Unchecked

_BINARY: dict[ast.BinaryOp, Callable[[Any, Any], Any]] = {
    ast.BinaryOp.ADD: operator.add,
    ast.BinaryOp.SUB: operator.sub,
    ast.BinaryOp.MUL: operator.mul,
    ast.BinaryOp.DIV: operator.truediv,
    ast.BinaryOp.MOD: operator.mod,
    ast.BinaryOp.POW: operator.pow,
    ast.BinaryOp.BIT_AND: operator.and_,
    ast.BinaryOp.BIT_XOR: operator.xor,
    ast.BinaryOp.SHIFT_LEFT: operator.lshift,
    ast.BinaryOp.SHIFT_RIGHT: operator.rshift,
}

_INPLACE: dict[ast.BinaryOp, Callable[[Any, Any], Any]] = {
    ast.BinaryOp.ADD: operator.iadd,
    ast.BinaryOp.SUB: operator.isub,
    ast.BinaryOp.MUL: operator.imul,
    ast.BinaryOp.DIV: operator.itruediv,
    ast.BinaryOp.MOD: operator.imod,
    ast.BinaryOp.POW: operator.ipow,
    ast.BinaryOp.BIT_AND: operator.iand,
    ast.BinaryOp.BIT_XOR: operator.ixor,
    ast.BinaryOp.SHIFT_LEFT: operator.ilshift,
    ast.BinaryOp.SHIFT_RIGHT: operator.irshift,
}

_COMPARE: dict[ast.CompareOp, Callable[[Any, Any], object]] = {
    ast.CompareOp.EQ: operator.eq,
    ast.CompareOp.NE: operator.ne,
    ast.CompareOp.LT: operator.lt,
    ast.CompareOp.LE: operator.le,
    ast.CompareOp.GT: operator.gt,
    ast.CompareOp.GE: operator.ge,
    ast.CompareOp.IN: lambda a, b: operator.contains(b, a),
    ast.CompareOp.NOT_IN: lambda a, b: not operator.contains(b, a),
}

_PRIMITIVES: dict[str, type] = {
    "int": int,
    "float": float,
    "str": str,
    "bool": bool,
}

_BUILTIN_VALUES = builtins.builtin_values()


class _Signal(Exception):
    pass


class _Return(_Signal):
    def __init__(self, value: object) -> None:
        self.value = value


class _Break(_Signal):
    pass


class _Continue(_Signal):
    pass


_BREAK = _Break()
_CONTINUE = _Continue()


@dataclass(eq=False, slots=True)
class Frame:
    """The variables of one function call, or of a module's top-level code."""

    vars: dict[str, object]
    name: str
    function: GeodeFunction | None = None


@dataclass(slots=True)
class TraceEntry:
    span: Span
    function: str


@dataclass(slots=True)
class _Trace:
    entries: list[TraceEntry] = field(default_factory=list)
    last_frame: Frame | None = None


def geode_trace(exc: BaseException) -> list[TraceEntry]:
    """The Geode call stack of an exception that passed through Geode code, innermost first."""
    trace = getattr(exc, "__geode_trace__", None)
    return trace.entries if isinstance(trace, _Trace) else []


def _ensure_recursion_limit() -> None:
    # Each Geode call uses several Python frames.
    if sys.getrecursionlimit() < 20_000:
        sys.setrecursionlimit(20_000)


class Interpreter:
    """Runs one module. `globals` is the module's namespace (a Python module `__dict__`)."""

    def __init__(
        self, analysis: Analysis, globals_: dict[str, object], module_name: str
    ) -> None:
        self.analysis = analysis
        self.names = analysis.names
        self.globals = globals_
        self.module_name = module_name
        self.type_cache: dict[ast.TypeExpr, rt.RtType] = {}
        self.structs: dict[str, ast.StructDecl] = {}
        self.created_structs: dict[str, type] = {}
        _ensure_recursion_limit()

    # -- module ------------------------------------------------------------

    def run(self) -> None:
        module = self.analysis.module
        # `fn`, `struct` and `type` are hoisted (D5.27).
        for stmt in module.body:
            match stmt:
                case ast.FnDecl():
                    self.globals[stmt.name] = GeodeFunction(stmt, self)
                case ast.StructDecl():
                    self.structs[stmt.name] = stmt
                case ast.TypeAlias():
                    self.globals[stmt.name] = GeodeTypeAlias(stmt, self)
                case _:
                    pass
        # Structs are created base first; one whose base comes from an import waits
        # until top-level code reaches it (D15.18).
        for name in self.structs:
            self.create_struct(name, hoisting=True)
        frame = Frame(self.globals, "<module>")
        try:
            self.exec_block(module.body, frame)
        except _Return:  # pragma: no cover - rejected by the checker
            raise GeodeRuntimeError("`return` outside a function") from None
        except _Signal:  # pragma: no cover - rejected by the checker
            raise GeodeRuntimeError("`break` or `continue` outside a loop") from None

    def create_struct(self, name: str, hoisting: bool) -> type | None:
        existing = self.created_structs.get(name)
        if existing is not None:
            return existing
        decl = self.structs[name]
        base: type | None = None
        if decl.base is not None:
            base_name = decl.base.parts[0]
            if len(decl.base.parts) == 1 and base_name in self.structs:
                base = self.create_struct(base_name, hoisting)
                if base is None:
                    return None
            elif len(decl.base.parts) == 1 and base_name in _BUILTIN_VALUES:
                value = _BUILTIN_VALUES[base_name]
                assert isinstance(value, type)
                base = value
            else:
                if hoisting:
                    return None
                value = self.lookup_dotted(decl.base)
                if not isinstance(value, type):
                    raise GeodeRuntimeError(
                        f"`{decl.base.name}` is not a class", decl.base.span
                    )
                base = value
        cls = make_struct(decl, self, base)
        self.created_structs[name] = cls
        self.globals[name] = cls
        return cls

    # -- types -------------------------------------------------------------

    def resolve_type(self, t: ast.TypeExpr) -> rt.RtType:
        cached = self.type_cache.get(t)
        if cached is None:
            cached = self._resolve_type(t, frozenset())
            self.type_cache[t] = cached
        return cached

    def _resolve_type(self, t: ast.TypeExpr, aliases_seen: frozenset[str]) -> rt.RtType:
        match t:
            case ast.NamedType():
                return self._resolve_named(t, aliases_seen)
            case ast.GenericType(base=base, args=args):
                resolved = [self._resolve_type(arg, aliases_seen) for arg in args]
                match base.name:
                    case "List":
                        return rt.ListT(resolved[0])
                    case "Set":
                        return rt.SetT(resolved[0])
                    case "Tuple":
                        return rt.TupleT(tuple(resolved))
                    case "Dict":
                        return rt.DictT(resolved[0], resolved[1])
                    case "Iterable":
                        return rt.IterableT(resolved[0])
                    case _:
                        # A generic Python class is taken apart (D8.18).
                        origin = self._resolve_named(base, aliases_seen)
                        if isinstance(origin, rt.ClassT):
                            return rt.PyGenericT(
                                origin.cls, t.span.text, tuple(resolved)
                            )
                        return origin
            case ast.FnType():
                return rt.FnT(t.span.text)
            case ast.UnionType(options=options):
                return rt.UnionT(
                    tuple(
                        self._resolve_type(option, aliases_seen) for option in options
                    )
                )
            case _:
                assert_never(t)

    def _resolve_named(
        self, t: ast.NamedType, aliases_seen: frozenset[str]
    ) -> rt.RtType:
        name = t.parts[0]
        if len(t.parts) == 1:
            match name:
                case "Nothing":
                    return rt.NothingT()
                case "Never" | "NoReturn":
                    return rt.NeverT(name)
                case _ if name in _PRIMITIVES:
                    return rt.ClassT(_PRIMITIVES[name], name)
                case _:
                    pass
        if name in self.globals:
            value: object = self.globals[name]
        elif name in _BUILTIN_VALUES:
            value = _BUILTIN_VALUES[name]
        else:
            raise GeodeRuntimeError(f"unknown type `{t.name}`", t.span)
        for part in t.parts[1:]:
            try:
                value = getattr(value, part)
            except AttributeError:
                raise GeodeRuntimeError(f"unknown type `{t.name}`", t.span) from None
        if isinstance(value, GeodeTypeAlias):
            if value.decl.name in aliases_seen:
                raise GeodeRuntimeError(
                    f"type alias `{value.decl.name}` refers to itself", t.span
                )
            return self._resolve_type(value.decl.type, aliases_seen | {value.decl.name})
        return classify(value, t.name, t.span)

    def check(self, value: object, t: rt.RtType, subject: str, span: Span) -> object:
        """Check a binding against its declared type (D8.12); returns the value, unwrapped
        from `unchecked(...)` (D8.20). `subject` is like "`x`"."""
        name = subject.strip("`")
        try:
            return check_binding(value, t, subject, f"`{name}: {rt.describe(t)}`")
        except GeodeRuntimeError as exc:
            if exc.span is None:
                exc.span = span
            raise

    # -- functions ---------------------------------------------------------

    def call_function(
        self, fn: GeodeFunction, args: tuple[object, ...], kwargs: dict[str, object]
    ) -> object:
        decl = fn.decl
        params = decl.params
        values = self.bind_arguments(fn, args, kwargs)
        for param, param_type in zip(params, fn.param_types, strict=True):
            if param_type is not None:
                values[param.name] = self.check(
                    values[param.name],
                    param_type,
                    f"parameter `{param.name}`",
                    param.span,
                )
        frame = Frame(values, fn.__qualname__, fn)
        try:
            self.exec_block(decl.body.stmts, frame)
        except _Return as signal:
            result = signal.value
        else:
            if fn.returns_never:
                raise GeodeRuntimeError(
                    f"function `{fn.__qualname__}` is declared `-> NoReturn`, but it finished",
                    decl.name_span,
                    "a `NoReturn` function must raise or loop forever (D12.13)",
                )
            result = None
        if fn.returns_never:
            raise GeodeRuntimeError(
                f"function `{fn.__qualname__}` is declared `-> NoReturn`, but it returned",
                decl.name_span,
            )
        ret = fn.return_type
        if isinstance(result, Unchecked):
            result = self.check(
                result, ret, f"the return value of `{fn.__qualname__}`", decl.ret.span
            )
        reason = rt.mismatch(result, ret)
        if reason is not None:
            type_text = rt.describe(ret)
            if result is None:
                raise GeodeTypeError(
                    f"`{fn.__qualname__}` returned absence (`Nothing`), but its return type is `{type_text}`",
                    decl.ret.span,
                    "add `or Nothing` to the return type (D12.5)",
                )
            detail = f" ({reason})" if reason else ""
            raise GeodeTypeError(
                f"`{fn.__qualname__}` returns `{type_text}`, but returned {rt.describe_value(result)}{detail}",
                decl.ret.span,
            )
        return result

    def eval_default(self, expr: ast.Expr, t: rt.RtType | None) -> object:
        """A struct field default, evaluated for each new struct (D15.12)."""
        return self.eval(expr, Frame(self.globals, "<default>"), t)

    def bind_arguments(
        self, fn: GeodeFunction, args: tuple[object, ...], kwargs: dict[str, object]
    ) -> dict[str, object]:
        """Match arguments to parameters, with defaults and the `/` and `*` markers (D5.10, D5.11)."""
        decl = fn.decl
        name = fn.__qualname__
        capable = [p for p in decl.params if p.kind is not ast.ParamKind.KEYWORD_ONLY]
        if len(args) > len(capable):
            raise GeodeRuntimeError(
                f"`{name}` takes {len(capable)} positional argument(s), but {len(args)} were given",
                decl.name_span,
            )
        values: dict[str, object] = {}
        for param, value in zip(capable, args, strict=False):
            values[param.name] = value
        by_name = {param.name: param for param in decl.params}
        for key, value in kwargs.items():
            param = by_name.get(key)
            if param is None:
                raise GeodeRuntimeError(
                    f"`{name}` has no parameter `{key}`", decl.name_span, "(D6.13)"
                )
            if param.kind is ast.ParamKind.POSITIONAL_ONLY:
                raise GeodeRuntimeError(
                    f"parameter `{key}` of `{name}` is positional-only",
                    decl.name_span,
                    "(D5.11)",
                )
            if key in values:
                raise GeodeRuntimeError(
                    f"`{name}` got two values for parameter `{key}`", decl.name_span
                )
            values[key] = value
        missing: list[str] = []
        for param in decl.params:
            if param.name in values:
                continue
            if param.default is None:
                missing.append(param.name)
            else:
                expected = None if param.type is None else self.resolve_type(param.type)
                values[param.name] = self.eval_default(param.default, expected)
        if missing:
            listed = ", ".join(f"`{m}`" for m in missing)
            raise GeodeRuntimeError(
                f"`{name}` is missing argument(s): {listed}", decl.name_span
            )
        return {param.name: values[param.name] for param in decl.params}

    def expected_args(
        self, func: object
    ) -> tuple[list[rt.RtType | None], dict[str, rt.RtType]]:
        """The declared types of a callable's parameters, by position and by name (D7.7)."""
        offset = 0
        bound: set[str] = set()
        while True:
            if isinstance(func, GeodePartial):
                offset += len(func.args)
                bound |= set(func.keywords)
                func = func.func
            elif isinstance(func, types.MethodType):
                offset += 1
                func = func.__func__
            else:
                break
        if isinstance(func, GeodeFunction):
            pairs = list(zip(func.decl.params, func.param_types, strict=True))
            positional = [
                t for p, t in pairs if p.kind is not ast.ParamKind.KEYWORD_ONLY
            ]
            by_name = {
                p.name: t
                for p, t in pairs
                if t is not None
                and p.name not in bound
                and p.kind is not ast.ParamKind.POSITIONAL_ONLY
            }
            return positional[offset:], by_name
        info = struct_info(func)
        if info is not None:
            return [], {
                name: t for name, t in info.field_types.items() if name not in bound
            }
        return [], {}

    # -- statements --------------------------------------------------------

    def exec_block(self, stmts: tuple[ast.Stmt, ...], frame: Frame) -> None:
        for stmt in stmts:
            try:
                self.exec_stmt(stmt, frame)
            except _Signal:
                raise
            except BaseException as exc:
                self._record(exc, stmt.span, frame)
                raise

    def _record(self, exc: BaseException, span: Span, frame: Frame) -> None:
        if isinstance(exc, GeodeRuntimeError) and exc.span is None:
            exc.span = span
        trace = getattr(exc, "__geode_trace__", None)
        if not isinstance(trace, _Trace):
            trace = _Trace()
            try:
                exc.__geode_trace__ = trace  # ty: ignore[missing-attribute]
            except AttributeError:  # pragma: no cover - exceptions with __slots__
                return
        if trace.last_frame is not frame:
            trace.entries.append(TraceEntry(span, frame.name))
            trace.last_frame = frame

    def exec_stmt(self, stmt: ast.Stmt, frame: Frame) -> None:
        match stmt:
            case ast.Let(name=name, type=type_, value=value):
                declared = self.resolve_type(type_)
                result = None if value is None else self.eval(value, frame, declared)
                result = self.check(
                    result,
                    declared,
                    f"`{name}`",
                    stmt.name_span if value is None else value.span,
                )
                frame.vars[name] = result
            case ast.Assign(target=target, value=value):
                self.assign(target, value, frame)
            case ast.AugAssign():
                self.aug_assign(stmt, frame)
            case ast.ExprStmt(expr=expr):
                self.eval(expr, frame)
            case ast.If():
                self.exec_if(stmt, frame)
            case ast.For():
                self.exec_for(stmt, frame)
            case ast.Loop(body=body):
                while True:
                    try:
                        self.exec_block(body.stmts, frame)
                    except _Break:
                        break
                    except _Continue:
                        continue
            case ast.Break():
                raise _BREAK
            case ast.Continue():
                raise _CONTINUE
            case ast.Return(value=value):
                if value is None:
                    raise _Return(None)
                expected = (
                    frame.function.return_type if frame.function is not None else None
                )
                raise _Return(self.eval(value, frame, expected))
            case ast.Raise(value=value, cause=cause_expr):
                exc = self.eval(value, frame)
                if cause_expr is not None:
                    cause = self.eval(cause_expr, frame)
                    if not isinstance(cause, BaseException):
                        raise GeodeTypeError(
                            f"the cause after `from` must be an error, not {rt.describe_value(cause)}",
                            cause_expr.span,
                            "(D16.21)",
                        )
                    if isinstance(exc, BaseException) or (
                        isinstance(exc, type) and issubclass(exc, BaseException)
                    ):
                        raise exc from cause
                if isinstance(exc, BaseException) or (
                    isinstance(exc, type) and issubclass(exc, BaseException)
                ):
                    raise exc
                raise GeodeRuntimeError(
                    f"`raise` needs an exception, not {rt.describe_value(exc)}",
                    value.span,
                    'for example `raise ValueError("message")` (D16.1)',
                )
            case ast.Match():
                self.exec_match(stmt, frame)
            case ast.Unset(target=target):
                self.exec_unset(target, frame)
            case ast.BlockStmt(block=block):
                self.exec_block(block.stmts, frame)
            case ast.Use(items=items):
                for item in items:
                    self.globals[item.bound_name] = self.do_use(item)
            case ast.Try():
                self.exec_try(stmt, frame)
            case ast.With():
                self.exec_with(stmt, frame)
            case ast.StructDecl(name=name):
                if name not in self.created_structs:
                    self.create_struct(name, hoisting=False)
            case ast.FnDecl() | ast.TypeAlias():
                pass  # hoisted in `run`
            case _:
                assert_never(stmt)

    def exec_unset(self, target: ast.Expr, frame: Frame) -> None:
        """Make a variable, a field or a mapping value absent (D12.21, D12.22)."""
        match target:
            case ast.Name(name=name):
                binding = self.names[target]
                if binding.type is not None:
                    declared = self.resolve_type(binding.type)
                    if rt.mismatch(None, declared) is not None:
                        raise GeodeTypeError(
                            f"can't `unset` `{name}`: its type `{rt.describe(declared)}` doesn't include `Nothing`",
                            target.span,
                            "(D12.22)",
                        )
                self.store(target, None, frame)
            case ast.Attribute(obj=obj_expr, name=name):
                self.set_attr(self.eval(obj_expr, frame), name, None, target.span)
            case ast.Index(obj=obj_expr, items=items):
                obj = self.eval(obj_expr, frame)
                obj[self.index_key(items, frame)] = None
            case _:  # pragma: no cover - rejected by the parser
                raise GeodeRuntimeError(
                    "`unset` needs a variable, a field or a mapping entry", target.span
                )

    def exec_if(self, stmt: ast.If, frame: Frame) -> None:
        branch: ast.If | ast.Block | None = stmt
        while isinstance(branch, ast.If):
            if self.condition(branch.cond, frame, "the condition of `if`"):
                self.exec_block(branch.then.stmts, frame)
                return
            branch = branch.orelse
        if branch is not None:
            self.exec_block(branch.stmts, frame)

    def condition(self, expr: ast.Expr, frame: Frame, what: str) -> bool:
        value = self.eval(expr, frame)
        if not isinstance(value, bool):
            raise GeodeTypeError(
                f"{what} must be a `bool`, but it is {rt.describe_value(value)}",
                expr.span,
                "write the test explicitly, for example `len(xs) > 0` (D10.12)",
            )
        return value

    def exec_for(self, stmt: ast.For, frame: Frame) -> None:
        var_type = self.resolve_type(stmt.var_type)
        iterable = self.eval(stmt.iterable, frame)
        try:
            iterator = iter(iterable)
        except TypeError:
            raise GeodeTypeError(
                f"`for` needs something iterable, but got {rt.describe_value(iterable)}",
                stmt.iterable.span,
            ) from None
        name = stmt.var
        for item in iterator:
            item = self.check(item, var_type, f"loop variable `{name}`", stmt.var_span)
            frame.vars[name] = item
            try:
                self.exec_block(stmt.body.stmts, frame)
            except _Break:
                break
            except _Continue:
                continue

    def exec_match(self, stmt: ast.Match, frame: Frame) -> None:
        subject = self.eval(stmt.subject, frame)
        named = stmt.named
        if named is not None:
            # `as name: T` checks the subject like a declaration and names it for the match (D14.9).
            subject = self.check(
                subject,
                self.resolve_type(named.type),
                f"`{named.name}`",
                stmt.subject.span,
            )
            frame.vars[named.name] = subject
        try:
            for arm in stmt.arms:
                bindings = self.match_pattern(arm.pattern, subject, frame)
                if bindings is not None:
                    frame.vars.update(bindings)
                    self.exec_block(arm.body.stmts, frame)
                    return
            raise GeodeRuntimeError(
                f"no arm of this `match` matches {rt.describe_value(subject)}",
                stmt.subject.span,
                "this is a safety net for values whose type wasn't fully checked (D14.14)",
            )
        finally:
            if named is not None:
                frame.vars.pop(named.name, None)

    def match_pattern(
        self, pattern: ast.Pattern, value: object, frame: Frame
    ) -> dict[str, object] | None:
        match pattern:
            case ast.WildcardPattern():
                return {}
            case ast.CapturePattern(name=name):
                return {name: value}
            case ast.NothingPattern():
                return {} if value is None else None
            case ast.LiteralPattern(value=literal, span=span):
                return self.match_value(value, literal, span)
            case ast.ValuePattern(value=expr, span=span):
                return self.match_value(value, self.eval(expr, frame), span)
            case ast.ClassPattern(cls=cls_node, fields=fields):
                return self.match_class(cls_node, fields, value, frame)
            case _:
                assert_never(pattern)

    def match_value(
        self, value: object, expected: object, span: Span
    ) -> dict[str, object] | None:
        """A value pattern compares with strict `==` (D14.5); an absent subject isn't compared (D14.15)."""
        if value is None:
            return {} if expected is None else None
        result = equality.equal(value, expected, span)
        if not isinstance(result, bool):
            raise GeodeTypeError(
                f"comparing with this pattern gave {rt.describe_value(result)}, not a `bool`",
                span,
            )
        return {} if result else None

    def match_class(
        self,
        cls_node: ast.NamedType,
        fields: tuple[ast.FieldPattern, ...],
        value: object,
        frame: Frame,
    ) -> dict[str, object] | None:
        """Fields match by name only (D14.7)."""
        cls = self.lookup_dotted(cls_node)
        if not isinstance(cls, type):
            raise GeodeRuntimeError(
                f"`{cls_node.name}` is not a struct or class", cls_node.span
            )
        if not rt.is_instance(value, cls):
            return None
        bindings: dict[str, object] = {}
        for field_pattern in fields:
            if not hasattr(value, field_pattern.name):
                raise GeodeRuntimeError(
                    f"`{cls_node.name}` has no field `{field_pattern.name}`",
                    field_pattern.span,
                    "(D14.7)",
                )
            result = self.match_pattern(
                field_pattern.pattern, getattr(value, field_pattern.name), frame
            )
            if result is None:
                return None
            bindings.update(result)
        return bindings

    def lookup_dotted(self, node: ast.NamedType) -> object:
        name = node.parts[0]
        if name in self.globals:
            value = self.globals[name]
        elif name in _BUILTIN_VALUES:
            value = _BUILTIN_VALUES[name]
        else:
            raise GeodeRuntimeError(f"`{name}` is not defined", node.span)
        for part in node.parts[1:]:
            value = getattr(value, part)
        return value

    def do_use(self, item: ast.UseItem) -> object:
        """`use a.b.c` gives the name `c` in module `a.b`, or else the submodule (D18.2, D18.6)."""
        try:
            if item.module_only or len(item.path) == 1:
                return importlib.import_module(".".join(item.path))
            parent_name = ".".join(item.path[:-1])
            parent = importlib.import_module(parent_name)
            last = item.path[-1]
            if hasattr(parent, last):
                return getattr(parent, last)
            try:
                return importlib.import_module(".".join(item.path))
            except ModuleNotFoundError as exc:
                if exc.name != ".".join(item.path):
                    raise
                raise GeodeRuntimeError(
                    f"module `{parent_name}` has no name or submodule `{last}`",
                    item.span,
                ) from None
        except ModuleNotFoundError as exc:
            raise GeodeRuntimeError(
                f"no module named `{exc.name}`", item.span
            ) from None
        except ImportError as exc:
            if isinstance(exc, GeodeError):
                raise GeodeRuntimeError(str(exc), item.span) from None
            raise

    def exec_try(self, stmt: ast.Try, frame: Frame) -> None:
        """`try` with typed `catch` clauses, tried in order (D16.7)."""
        try:
            self.exec_block(stmt.body.stmts, frame)
        except _Signal:
            raise
        except BaseException as exc:
            for clause in stmt.catches:
                if not rt.matches(exc, self.resolve_type(clause.type)):
                    continue
                if clause.name is not None:
                    frame.vars[clause.name] = exc
                try:
                    self.exec_block(clause.body.stmts, frame)
                finally:
                    if clause.name is not None:
                        frame.vars.pop(clause.name, None)
                return
            raise

    def exec_with(self, stmt: ast.With, frame: Frame) -> None:
        """Resources are entered left to right and closed in reverse order (D16.15, D16.16)."""
        stack = contextlib.ExitStack()
        bound: list[str] = []
        try:
            for item in stmt.items:
                declared = self.resolve_type(item.type)
                manager = self.eval(item.value, frame, declared)
                try:
                    value = stack.enter_context(manager)
                except TypeError as exc:
                    if hasattr(manager, "__enter__"):
                        raise
                    raise GeodeTypeError(
                        f"`with` needs a context manager, not {rt.describe_value(manager)}",
                        item.value.span,
                        "a context manager has `__enter__` and `__exit__` (D16.15)",
                    ) from exc
                name = item.name if item.name is not None else "_"
                value = self.check(value, declared, f"`{name}`", item.value.span)
                if item.name is not None:
                    frame.vars[item.name] = value
                    bound.append(item.name)
            self.exec_block(stmt.body.stmts, frame)
        except _Signal:
            stack.close()
            raise
        except BaseException:
            if not stack.__exit__(*sys.exc_info()):
                raise
        else:
            stack.close()
        finally:
            for name in bound:
                frame.vars.pop(name, None)

    # -- assignment --------------------------------------------------------

    def assign(self, target: ast.Expr, value_expr: ast.Expr, frame: Frame) -> None:
        match target:
            case ast.Name(name=name):
                binding = self.names[target]
                declared = (
                    None if binding.type is None else self.resolve_type(binding.type)
                )
                value = self.eval(value_expr, frame, declared)
                if declared is not None:
                    value = self.check(value, declared, f"`{name}`", value_expr.span)
                self.store(target, value, frame)
            case ast.Attribute(obj=obj_expr, name=name):
                obj = self.eval(obj_expr, frame)
                info = struct_info(type(obj))
                expected = info.field_types.get(name) if info is not None else None
                value = self.eval(value_expr, frame, expected)
                self.set_attr(obj, name, value, target.span)
            case ast.Index(obj=obj_expr, items=items):
                obj = self.eval(obj_expr, frame)
                key = self.index_key(items, frame)
                value = self.eval(value_expr, frame)
                obj[key] = value
            case _:  # pragma: no cover - rejected by the parser
                raise GeodeRuntimeError("can't assign to this expression", target.span)

    def set_attr(self, obj: object, name: str, value: object, span: Span) -> None:
        try:
            setattr(obj, name, value)
        except GeodeRuntimeError as exc:
            if exc.span is None:
                exc.span = span
            raise

    def store(self, target: ast.Name, value: object, frame: Frame) -> None:
        if self.names[target].kind is BindingKind.LOCAL:
            frame.vars[target.name] = value
        else:
            self.globals[target.name] = value

    def aug_assign(self, stmt: ast.AugAssign, frame: Frame) -> None:
        op = _INPLACE[stmt.op]
        target = stmt.target
        match target:
            case ast.Name(name=name):
                binding = self.names[target]
                current = self.eval(target, frame)
                value = op(current, self.eval(stmt.value, frame))
                if binding.type is not None:
                    self.check(
                        value, self.resolve_type(binding.type), f"`{name}`", stmt.span
                    )
                self.store(target, value, frame)
            case ast.Attribute(obj=obj_expr, name=name):
                obj = self.eval(obj_expr, frame)
                current = self.get_attr(obj, name, target.span)
                self.set_attr(
                    obj, name, op(current, self.eval(stmt.value, frame)), target.span
                )
            case ast.Index(obj=obj_expr, items=items):
                obj = self.eval(obj_expr, frame)
                key = self.index_key(items, frame)
                obj[key] = op(obj[key], self.eval(stmt.value, frame))
            case _:  # pragma: no cover - rejected by the parser
                raise GeodeRuntimeError("can't assign to this expression", target.span)

    # -- expressions -------------------------------------------------------

    def eval(
        self, expr: ast.Expr, frame: Frame, expected: rt.RtType | None = None
    ) -> Any:
        match expr:
            case (
                ast.IntLit(value=value)
                | ast.FloatLit(value=value)
                | ast.StrLit(value=value)
                | ast.BoolLit(value=value)
            ):
                return value
            case ast.Name(name=name):
                binding = self.names[expr]
                if binding.kind is BindingKind.LOCAL:
                    return frame.vars[name]
                if binding.kind is BindingKind.MODULE:
                    try:
                        return self.globals[name]
                    except KeyError:
                        raise GeodeRuntimeError(
                            f"`{name}` is used before it is initialized",
                            expr.span,
                            "module-level code runs from top to bottom (D5.27)",
                        ) from None
                if binding.what is What.SUPER:
                    return self.super_function(frame, expr.span)
                return _BUILTIN_VALUES[name]
            case ast.Attribute(obj=obj, name=name):
                return self.get_attr(self.eval(obj, frame), name, expr.span)
            case ast.Index(obj=obj, items=items):
                target = self.eval(obj, frame)
                return target[self.index_key(items, frame)]
            case ast.Call():
                return self.eval_call(expr, frame)
            case ast.Partial():
                return self.eval_partial(expr, frame)
            case ast.BinOp(op=op, left=left, right=right):
                return _BINARY[op](self.eval(left, frame), self.eval(right, frame))
            case ast.Compare(op=op, left=left, right=right):
                a, b = self.eval(left, frame), self.eval(right, frame)
                if op is ast.CompareOp.EQ:
                    return equality.equal(a, b, expr.span)
                if op is ast.CompareOp.NE:
                    return equality.not_equal(a, b, expr.span)
                return _COMPARE[op](a, b)
            case ast.Logic(op=op, left=left, right=right):
                word = op.value
                first = self.condition(left, frame, f"the left operand of `{word}`")
                if (op is ast.LogicOp.AND and not first) or (
                    op is ast.LogicOp.OR and first
                ):
                    return first
                return self.condition(right, frame, f"the right operand of `{word}`")
            case ast.UnaryOp(op=op, operand=operand):
                match op:
                    case ast.UnaryOpKind.NOT:
                        return not self.condition(
                            operand, frame, "the operand of `not`"
                        )
                    case ast.UnaryOpKind.NEG:
                        return operator.neg(self.eval(operand, frame))
                    case ast.UnaryOpKind.INVERT:
                        return operator.invert(self.eval(operand, frame))
                    case _:
                        assert_never(op)
            case ast.AbsenceOp(op=op, left=left, right=right):
                first = self.eval(left, frame, expected)
                if first is not None:
                    return first
                if op is ast.AbsenceOpKind.DEFAULT:
                    return self.eval(right, frame, expected)
                message = self.eval(right, frame)
                if not isinstance(message, str):
                    raise GeodeTypeError(
                        f"the message after `!!` must be a `str`, not {rt.describe_value(message)}",
                        right.span,
                        "(D12.17)",
                    )
                raise AbsentError(message)
            case ast.TypeTest(value=value, type=type_, negated=negated):
                result = rt.matches(self.eval(value, frame), self.resolve_type(type_))
                return not result if negated else result
            case ast.ListLit():
                return self.eval_list(expr, frame, expected)
            case ast.MapLit():
                return self.eval_map(expr, frame, expected)
            case _:
                assert_never(expr)

    def super_function(self, frame: Frame, span: Span) -> Callable[[], object]:
        """`super` inside a method: `super()` gives the base class's view of `self` (D15.13)."""
        function = frame.function
        owner = function.owner_class if function is not None else None
        if owner is None:
            raise GeodeRuntimeError("`super()` only works inside a method", span)
        instance = frame.vars["self"]

        def call_super() -> object:
            return super(owner, instance)  # ty: ignore[invalid-super-argument]

        return call_super

    def get_attr(self, obj: object, name: str, span: Span) -> Any:
        try:
            return getattr(obj, name)
        except AttributeError:
            info = struct_info(type(obj))
            if info is not None:
                raise GeodeRuntimeError(
                    f"struct `{info.decl.name}` has no field or method `{name}`", span
                ) from None
            raise

    def index_key(
        self, items: tuple[ast.Expr | ast.Slice, ...], frame: Frame
    ) -> object:
        keys: list[object] = []
        for item in items:
            if isinstance(item, ast.Slice):
                keys.append(
                    slice(
                        None if item.start is None else self.eval(item.start, frame),
                        None if item.stop is None else self.eval(item.stop, frame),
                        None if item.step is None else self.eval(item.step, frame),
                    )
                )
            else:
                keys.append(self.eval(item, frame))
        return keys[0] if len(keys) == 1 else tuple(keys)

    def eval_args(
        self, func: object, args: tuple[ast.Arg, ...], frame: Frame
    ) -> tuple[list[object], dict[str, object]]:
        positional_types, keyword_types = self.expected_args(func)
        positional: list[object] = []
        keywords: dict[str, object] = {}
        for arg in args:
            if arg.name is None:
                index = len(positional)
                expected = (
                    positional_types[index] if index < len(positional_types) else None
                )
                positional.append(self.eval(arg.value, frame, expected))
            else:
                keywords[arg.name] = self.eval(
                    arg.value, frame, keyword_types.get(arg.name)
                )
        return positional, keywords

    def check_struct_args(
        self,
        func: object,
        positional: list[object],
        keywords: dict[str, object],
        span: Span,
    ) -> None:
        info = struct_info(func)
        if info is None:
            return
        name = info.decl.name
        if positional:
            raise GeodeRuntimeError(
                f"struct `{name}` must be created with keyword arguments",
                span,
                f"for example `{name}({', '.join(f + '=...' for f in info.field_names)})` (D15.3)",
            )
        for key in keywords:
            if key not in info.field_names:
                raise GeodeRuntimeError(f"struct `{name}` has no field `{key}`", span)

    def eval_call(self, expr: ast.Call, frame: Frame) -> object:
        func = self.eval(expr.func, frame)
        positional, keywords = self.eval_args(func, expr.args, frame)
        if isinstance(func, type):
            self.check_struct_args(func, positional, keywords, expr.span)
            info = struct_info(func)
            if info is not None:
                missing = [
                    name
                    for name in info.field_names
                    if name in info.required and name not in keywords
                ]
                if missing:
                    raise GeodeRuntimeError(
                        f"creating `{info.decl.name}` needs the field(s) {', '.join(f'`{m}`' for m in missing)}",
                        expr.span,
                    )
        elif isinstance(func, GeodePartial):
            for name in keywords:
                if name in func.keywords:
                    raise GeodeRuntimeError(
                        f"keyword argument `{name}` is already bound by this partial",
                        expr.span,
                        "a partial's keywords can't be replaced when it's called (D9.8)",
                    )
        if not callable(func):
            raise GeodeTypeError(
                f"{rt.describe_value(func)} can't be called", expr.func.span
            )
        if not is_geode_callable(func):
            # A Python function gets the value itself; `unchecked` only matters to Geode bindings.
            positional = [
                v.value if isinstance(v, Unchecked) else v for v in positional
            ]
            keywords = {
                k: v.value if isinstance(v, Unchecked) else v
                for k, v in keywords.items()
            }
        try:
            result = func(*positional, **keywords)
        except GeodeRuntimeError as exc:
            if exc.span is None:
                exc.span = expr.span
            raise
        if self.declared_no_return(expr.func):
            raise GeodeRuntimeError(
                f"`{expr.func.span.text}` is declared to return `NoReturn`, but the call returned",
                expr.span,
                "a `NoReturn` function must raise or loop forever (D5.24, D12.13)",
            )
        return result

    def declared_no_return(self, func: ast.Expr) -> bool:
        """Whether a callee's written function type returns `NoReturn` (D5.22, D5.24)."""
        if not isinstance(func, ast.Name):
            return False
        binding = self.names.get(func)
        declared = binding.type if binding is not None else None
        return (
            isinstance(declared, ast.FnType)
            and isinstance(declared.ret, ast.NamedType)
            and declared.ret.parts == ("NoReturn",)
        )

    def eval_partial(self, expr: ast.Partial, frame: Frame) -> object:
        func = self.eval(expr.func, frame)
        if not callable(func):
            raise GeodeTypeError(
                f"a partial needs a function, not {rt.describe_value(func)}",
                expr.func.span,
            )
        positional, keywords = self.eval_args(func, expr.args, frame)
        self.check_struct_args(func, positional, keywords, expr.span)
        if isinstance(func, GeodePartial):
            for name in keywords:
                if name in func.keywords:
                    raise GeodeRuntimeError(
                        f"keyword argument `{name}` is already bound by this partial",
                        expr.span,
                        "(D9.8)",
                    )
        return GeodePartial(func, *positional, **keywords)

    def literal_kind(
        self, expr: ast.Expr, expected: rt.RtType | None
    ) -> rt.CollectionT | None:
        collection = rt.collection_of(expected)
        if isinstance(collection, str):
            raise GeodeTypeError(
                collection, expr.span, "declare a single collection type (D7.9)"
            )
        return collection

    def eval_list(
        self, expr: ast.ListLit, frame: Frame, expected: rt.RtType | None
    ) -> object:
        kind = self.literal_kind(expr, expected)
        match kind:
            case None:
                return [self.eval(element, frame) for element in expr.elements]
            case rt.ListT(element=element):
                return [self.eval(item, frame, element) for item in expr.elements]
            case rt.SetT(element=element):
                return {self.eval(item, frame, element) for item in expr.elements}
            case rt.TupleT(items=items):
                if len(items) != len(expr.elements):
                    raise GeodeTypeError(
                        f"a `{rt.describe(kind)}` needs {len(items)} item(s), but the literal has {len(expr.elements)}",
                        expr.span,
                    )
                return tuple(
                    self.eval(item, frame, t)
                    for item, t in zip(expr.elements, items, strict=True)
                )
            case rt.DictT():
                if not expr.elements:
                    raise GeodeTypeError(
                        "`[]` is an empty list, not a mapping",
                        expr.span,
                        "an empty mapping is `[:]` (D7.4)",
                    )
                raise GeodeTypeError(
                    "a `Dict` needs a mapping literal `[key: value]`", expr.span
                )
            case _:
                assert_never(kind)

    def eval_map(
        self, expr: ast.MapLit, frame: Frame, expected: rt.RtType | None
    ) -> object:
        kind = self.literal_kind(expr, expected)
        key_type: rt.RtType | None = None
        value_type: rt.RtType | None = None
        match kind:
            case None:
                pass
            case rt.DictT(key=key_type, value=value_type):
                pass
            case rt.ListT() | rt.SetT() | rt.TupleT():
                raise GeodeTypeError(
                    f"a mapping literal can't be a `{rt.describe(kind)}`", expr.span
                )
            case _:
                assert_never(kind)
        return {
            self.eval(entry.key, frame, key_type): self.eval(
                entry.value, frame, value_type
            )
            for entry in expr.entries
        }
