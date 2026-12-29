"""Name resolution, scope rules and the other static checks."""

from __future__ import annotations

import builtins as python_builtins
import enum
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import assert_never

from geode import builtins
from geode.analysis.resources import ResourceChecker
from geode.diagnostics import CompileError, Diagnostic
from geode.parser import ast
from geode.source import Span


class BindingKind(enum.Enum):
    """Where a name lives at runtime."""

    LOCAL = "local"
    MODULE = "module"
    BUILTIN = "builtin"


class What(enum.Enum):
    VARIABLE = "variable"
    CONST = "const"
    PARAMETER = "parameter"
    SELF = "self"
    LOOP_VARIABLE = "loop variable"
    PATTERN = "pattern binding"
    FUNCTION = "function"
    STRUCT = "struct"
    TYPE = "type"
    IMPORT = "import"
    BUILTIN = "builtin"
    SUPER = "super"
    CATCH = "error binding"
    RESOURCE = "`with` binding"


@dataclass(eq=False, slots=True)
class Binding:
    name: str
    kind: BindingKind
    what: What
    type: ast.TypeExpr | None = None
    span: Span | None = None
    decl: object = None

    @property
    def assignable(self) -> bool:
        return self.what in (What.VARIABLE, What.PARAMETER)

    def describe(self) -> str:
        return f"{self.what.value} `{self.name}`"


@dataclass(eq=False, slots=True)
class Scope:
    names: dict[str, Binding] = field(default_factory=dict)


# A statically known error class: a Python class, a struct name, or a dotted name from `use`.
type ErrorClass = tuple[str, object]


@dataclass(eq=False, slots=True)
class FnContext:
    decl: ast.FnDecl
    is_method: bool
    # Scopes of this function, innermost last (parameters first).
    scopes: list[Scope] = field(default_factory=list)
    # Names of blocks that have ended, for the D13.7 hint.
    ended: dict[str, Span] = field(default_factory=dict)
    loop_depth: int = 0
    # Error classes caught by the `try` blocks around the current statement (D16.26).
    catch_stack: list[list[ErrorClass]] = field(default_factory=list)
    # The listed error types (D16.3) and whether a `raise` used each one (D16.20).
    listed: list[tuple[ast.NamedType, list[ErrorClass]]] = field(default_factory=list)
    used_listed: set[int] = field(default_factory=set)


@dataclass(slots=True)
class Analysis:
    """The result of the static checks."""

    module: ast.Module
    diagnostics: list[Diagnostic]
    # The binding each `Name` (in an expression or as an assignment target) refers to.
    names: dict[ast.Name, Binding]
    module_names: dict[str, Binding]

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.is_error]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if not d.is_error]


def analyze(module: ast.Module) -> Analysis:
    """Run every static check; errors and warnings are in the result."""
    return _Resolver(module).run()


def check(module: ast.Module) -> Analysis:
    """Like `analyze`, but raises `CompileError` if there are errors."""
    analysis = analyze(module)
    if analysis.errors:
        raise CompileError(analysis.diagnostics)
    return analysis


_FOREIGN_NAMES = {
    "None": "Geode has no `None` (D12.2); absence comes from a bare `return`, and `x is Nothing` tests for it",
    "null": "Geode has no `null`; absence is written as the type `Nothing` (D12.1)",
    "nil": "Geode has no `nil`; absence is written as the type `Nothing` (D12.1)",
    "true": "booleans are written `True` and `False` (D17.1)",
    "false": "booleans are written `True` and `False` (D17.1)",
}

_LOWERCASE_COLLECTIONS = {
    "list": "List",
    "set": "Set",
    "tuple": "Tuple",
    "dict": "Dict",
}


def type_includes_nothing(
    type_: ast.TypeExpr,
    aliases: dict[str, ast.TypeAlias],
    seen: frozenset[str] = frozenset(),
) -> bool:
    """Whether a written type allows absence (`T or Nothing`, `Nothing`, or an alias of one)."""
    match type_:
        case ast.NamedType(parts=parts):
            if parts == ("Nothing",):
                return True
            if len(parts) == 1 and parts[0] in aliases and parts[0] not in seen:
                return type_includes_nothing(
                    aliases[parts[0]].type, aliases, seen | {parts[0]}
                )
            return False
        case ast.UnionType(options=options):
            return any(
                type_includes_nothing(option, aliases, seen) for option in options
            )
        case ast.GenericType() | ast.FnType():
            return False
        case _:
            assert_never(type_)


def is_named(type_: ast.TypeExpr, name: str) -> bool:
    return isinstance(type_, ast.NamedType) and type_.parts == (name,)


def walk_expr(expr: ast.Expr) -> Iterator[ast.Expr]:
    """Every expression inside `expr`, including itself."""
    yield expr
    match expr:
        case ast.IntLit() | ast.FloatLit() | ast.StrLit() | ast.BoolLit() | ast.Name():
            pass
        case ast.Attribute(obj=obj):
            yield from walk_expr(obj)
        case ast.Index(obj=obj, items=items):
            yield from walk_expr(obj)
            for item in items:
                if isinstance(item, ast.Slice):
                    for part in (item.start, item.stop, item.step):
                        if part is not None:
                            yield from walk_expr(part)
                else:
                    yield from walk_expr(item)
        case ast.Call(func=func, args=args) | ast.Partial(func=func, args=args):
            yield from walk_expr(func)
            for arg in args:
                yield from walk_expr(arg.value)
        case (
            ast.BinOp(left=left, right=right)
            | ast.Compare(left=left, right=right)
            | ast.Logic(left=left, right=right)
        ):
            yield from walk_expr(left)
            yield from walk_expr(right)
        case ast.UnaryOp(operand=operand):
            yield from walk_expr(operand)
        case ast.AbsenceOp(left=left, right=right):
            yield from walk_expr(left)
            yield from walk_expr(right)
        case ast.TypeTest(value=value):
            yield from walk_expr(value)
        case ast.ListLit(elements=elements):
            for element in elements:
                yield from walk_expr(element)
        case ast.MapLit(entries=entries):
            for entry in entries:
                yield from walk_expr(entry.key)
                yield from walk_expr(entry.value)
        case _:
            assert_never(expr)


def _literal_key(expr: ast.Expr) -> object | None:
    """A hashable value for a constant literal, used to find duplicates."""
    match expr:
        case (
            ast.IntLit(value=value)
            | ast.FloatLit(value=value)
            | ast.StrLit(value=value)
            | ast.BoolLit(value=value)
        ):
            return value
        case ast.UnaryOp(
            op=ast.UnaryOpKind.NEG,
            operand=ast.IntLit(value=value) | ast.FloatLit(value=value),
        ):
            return -value
        case _:
            return None


def _immutable_literal(expr: ast.Expr) -> bool:
    match expr:
        case ast.IntLit() | ast.FloatLit() | ast.StrLit() | ast.BoolLit():
            return True
        case ast.UnaryOp(op=ast.UnaryOpKind.NEG, operand=ast.IntLit() | ast.FloatLit()):
            return True
        case _:
            return False


def _dotted(expr: ast.Expr) -> tuple[str, ...] | None:
    """`a.b.c` as parts, if the expression is only names and attributes."""
    match expr:
        case ast.Name(name=name):
            return (name,)
        case ast.Attribute(obj=obj, name=name):
            base = _dotted(obj)
            return None if base is None else (*base, name)
        case _:
            return None


class _Resolver:
    def __init__(self, module: ast.Module) -> None:
        self.module = module
        self.diagnostics: list[Diagnostic] = []
        # Values where `unchecked(...)` and `geode.std.py.none` may appear (D8.20, D12.20).
        self.unchecked_ok: set[int] = set()
        self.none_ok: set[int] = set()
        self.names: dict[ast.Name, Binding] = {}
        self.module_scope: dict[str, Binding] = {}
        self.structs: dict[str, ast.StructDecl] = {}
        self.aliases: dict[str, ast.TypeAlias] = {}
        self.functions: dict[str, ast.FnDecl] = {}
        # Module-level names declared so far in top-level code (hoisted ones from the start).
        self.declared_so_far: set[str] = set()
        self.fn: FnContext | None = None
        # Block scopes of top-level code (outside functions).
        self.top_scopes: list[Scope] = []
        self.top_ended: dict[str, Span] = {}
        self.top_loop_depth = 0
        self.builtins = {
            name: Binding(name, BindingKind.BUILTIN, What.BUILTIN)
            for name in builtins.ALL_NAMES
        }

    # -- reporting -----------------------------------------------------------

    def error(self, message: str, span: Span | None, hint: str | None = None) -> None:
        self.diagnostics.append(Diagnostic.error(message, span, hint))

    def warning(self, message: str, span: Span | None, hint: str | None = None) -> None:
        self.diagnostics.append(Diagnostic.warning(message, span, hint))

    # -- driver --------------------------------------------------------------

    def run(self) -> Analysis:
        self.collect_module_names()
        for stmt in self.module.body:
            self.top_level_statement(stmt)
        for decl in self.functions.values():
            self.function(decl, is_method=False)
        for struct in self.structs.values():
            for method in struct.methods:
                self.function(method, is_method=True)
        self.block_flow(self.module.body)
        self.extra_checks()
        self.diagnostics.sort(key=lambda d: d.span.start if d.span else -1)
        return Analysis(self.module, self.diagnostics, self.names, self.module_scope)

    def extra_checks(self) -> None:
        """The `with` warning, which needs resolved names."""
        functions = list(self.functions.values()) + [
            m for s in self.structs.values() for m in s.methods
        ]
        for decl in functions:
            ResourceChecker(self.python_name, self.diagnostics.append).run(
                decl.body.stmts
            )
        ResourceChecker(self.python_name, self.diagnostics.append).run(self.module.body)

    def python_name(self, expr: ast.Expr) -> str | None:
        """The dotted Python name a callee refers to, if it comes from a builtin or `use`."""
        parts = _dotted(expr)
        if parts is None:
            return None
        root = parts[0]
        binding: Binding | None
        if isinstance(expr, ast.Name):
            binding = self.names.get(expr)
        else:
            binding = self.module_scope.get(root)
        if binding is None:
            return None
        if binding.kind is BindingKind.BUILTIN:
            return ".".join(parts)
        if binding.what is What.IMPORT and isinstance(binding.decl, ast.UseItem):
            return ".".join(binding.decl.path + parts[1:])
        return None

    def collect_module_names(self) -> None:
        for stmt in self.module.body:
            binding: Binding
            match stmt:
                case ast.FnDecl(name=name, name_span=span):
                    if name in self.functions:
                        first = self.functions[name].name_span
                        self.error(
                            f"two functions are named `{name}`",
                            span,
                            f"the first is at {first.line}:{first.column}; there's no overloading (D13.8)",
                        )
                        continue
                    binding = Binding(
                        name, BindingKind.MODULE, What.FUNCTION, stmt.ret, span, stmt
                    )
                    self.functions[name] = stmt
                case ast.StructDecl(name=name, name_span=span):
                    binding = Binding(
                        name, BindingKind.MODULE, What.STRUCT, None, span, stmt
                    )
                    self.structs.setdefault(name, stmt)
                case ast.TypeAlias(name=name, name_span=span):
                    binding = Binding(
                        name, BindingKind.MODULE, What.TYPE, stmt.type, span, stmt
                    )
                    self.aliases.setdefault(name, stmt)
                case ast.Let(name=name, name_span=span, const=const):
                    binding = Binding(
                        name,
                        BindingKind.MODULE,
                        What.CONST if const else What.VARIABLE,
                        stmt.type,
                        span,
                        stmt,
                    )
                case ast.Use(items=items):
                    for item in items:
                        self.add_module_binding(
                            Binding(
                                item.bound_name,
                                BindingKind.MODULE,
                                What.IMPORT,
                                None,
                                item.span,
                                item,
                            )
                        )
                    continue
                case _:
                    continue
            self.add_module_binding(binding)

    def add_module_binding(self, binding: Binding) -> None:
        existing = self.module_scope.get(binding.name)
        if existing is not None:
            if existing.what is not What.FUNCTION or binding.what is not What.FUNCTION:
                assert existing.span is not None
                self.error(
                    f"`{binding.name}` is already declared at module level",
                    binding.span,
                    f"the first declaration is at {existing.span.line}:{existing.span.column}",
                )
            return
        self.module_scope[binding.name] = binding
        if binding.what in (What.FUNCTION, What.STRUCT, What.TYPE):
            self.declared_so_far.add(binding.name)

    # -- scopes --------------------------------------------------------------

    def current_scopes(self) -> list[Scope]:
        return self.fn.scopes if self.fn is not None else self.top_scopes

    def lookup(self, name: str) -> Binding | None:
        for scope in reversed(self.current_scopes()):
            if name in scope.names:
                return scope.names[name]
        binding = self.module_scope.get(name)
        if binding is not None:
            if self.fn is None and name not in self.declared_so_far:
                return None
            return binding
        return self.builtins.get(name)

    def push_scope(self) -> Scope:
        scope = Scope()
        self.current_scopes().append(scope)
        return scope

    def pop_scope(self) -> None:
        scope = self.current_scopes().pop()
        ended = self.fn.ended if self.fn is not None else self.top_ended
        for name, binding in scope.names.items():
            if binding.span is not None:
                ended[name] = binding.span

    def declare(
        self,
        name: str,
        what: What,
        type_: ast.TypeExpr | None,
        span: Span,
        decl: object = None,
    ) -> Binding:
        """Declare a name in the innermost scope, enforcing D13.4."""
        for scope in self.current_scopes():
            if name in scope.names:
                previous = scope.names[name]
                where = (
                    f" at {previous.span.line}:{previous.span.column}"
                    if previous.span
                    else ""
                )
                if scope is self.current_scopes()[-1]:
                    message = f"`{name}` is already declared{where}"
                else:
                    message = (
                        f"`{name}` shadows the {previous.describe()} declared{where}"
                    )
                self.error(
                    message,
                    span,
                    "names can't be redeclared or shadowed inside a function (D13.4)",
                )
                break
        else:
            if self.fn is None and name in self.module_scope:
                previous = self.module_scope[name]
                where = (
                    f" at {previous.span.line}:{previous.span.column}"
                    if previous.span
                    else ""
                )
                self.error(
                    f"`{name}` shadows the module-level {previous.what.value} declared{where}",
                    span,
                    "top-level blocks can't shadow module-level names (D13.12)",
                )
        kind = BindingKind.LOCAL if self.fn is not None else BindingKind.MODULE
        binding = Binding(name, kind, what, type_, span, decl)
        self.current_scopes()[-1].names[name] = binding
        return binding

    # -- top level -----------------------------------------------------------

    def top_level_statement(self, stmt: ast.Stmt) -> None:
        match stmt:
            case ast.FnDecl():
                self.check_signature(stmt, is_method=False)
            case ast.StructDecl():
                self.struct(stmt)
            case ast.TypeAlias(type=type_):
                self.check_type(type_)
            case ast.Use(items=items):
                for item in items:
                    self.declared_so_far.add(item.bound_name)
            case ast.Let():
                self.let(stmt, module_level=True)
            case _:
                self.statement(stmt)

    def struct_fields(self, name: str) -> list[ast.Field]:
        """The fields of a struct, inherited ones first (D15.18)."""
        chain: list[ast.StructDecl] = []
        struct = self.structs.get(name)
        while struct is not None and struct not in chain:
            chain.append(struct)
            base = struct.base
            if base is None or len(base.parts) != 1:
                break
            struct = self.structs.get(base.parts[0])
        return [item for struct in reversed(chain) for item in struct.fields]

    def check_base(self, decl: ast.StructDecl) -> None:
        base = decl.base
        if base is None:
            return
        name = base.parts[0]
        if len(base.parts) > 1:
            binding = self.module_scope.get(name)
            if binding is None or binding.what is not What.IMPORT:
                self.error(
                    f"unknown base `{base.name}`",
                    base.span,
                    f"`{name}` isn't an imported module",
                )
            return
        if name in builtins.EXCEPTION_NAMES:
            return
        binding = self.module_scope.get(name)
        if binding is None:
            self.error(f"unknown base `{name}`", base.span)
            return
        if binding.what not in (What.STRUCT, What.IMPORT):
            self.error(
                f"`{name}` is a {binding.what.value}; a struct can only extend a struct or a class (D15.9)",
                base.span,
            )
            return
        # Inheritance cycles.
        seen = {decl.name}
        current: ast.StructDecl | None = self.structs.get(name)
        while current is not None:
            if current.name in seen:
                self.error(f"struct `{decl.name}` inherits from itself", base.span)
                return
            seen.add(current.name)
            parent = current.base
            current = (
                self.structs.get(parent.parts[0])
                if parent is not None and len(parent.parts) == 1
                else None
            )
        inherited = {item.name: item for item in self.struct_fields(name)}
        for item in decl.fields:
            if item.name in inherited:
                self.error(
                    f"field `{item.name}` is already declared in base `{name}`",
                    item.span,
                    "a struct can't redeclare an inherited field (D15.18)",
                )

    def struct(self, decl: ast.StructDecl) -> None:
        self.check_base(decl)
        self.check_const_struct(decl)
        seen: dict[str, Span] = {}
        for item in decl.fields:
            if item.name in seen:
                self.error(
                    f"struct `{decl.name}` already has a field `{item.name}`", item.span
                )
            seen[item.name] = item.span
            self.check_type(item.type)
            if item.default is not None:
                siblings = {f.name for f in self.struct_fields(decl.name)}
                self.default_expression(item.default, item.type, siblings, "field")
        for method in decl.methods:
            if method.name in seen:
                self.error(
                    f"struct `{decl.name}` already has a member `{method.name}`",
                    method.name_span,
                )
            seen[method.name] = method.name_span
            self.check_signature(method, is_method=True)
            self.check_dunder(decl, method)

    def check_signature(self, decl: ast.FnDecl, is_method: bool) -> None:
        names: set[str] = set()
        for index, param in enumerate(decl.params):
            if param.name in names:
                self.error(f"parameter `{param.name}` is declared twice", param.span)
            names.add(param.name)
            if param.name == "self":
                if not is_method:
                    self.error(
                        "`self` is only allowed as the first parameter of a method",
                        param.span,
                    )
                elif index != 0:
                    self.error(
                        "`self` must be the first parameter of a method", param.span
                    )
                if param.type is not None:
                    self.error(
                        "`self` has no written type",
                        param.type.span,
                        "its type is the struct (D15.4); remove the annotation",
                    )
            elif param.type is not None:
                self.check_type(param.type)
        self.check_defaults(decl)
        for error_type in decl.raises:
            self.check_type(error_type)
            if not self.is_error_type(error_type):
                self.error(
                    f"`{error_type.name}` isn't an error type",
                    error_type.span,
                    "only error types can follow `raises`; an error type extends `Exception` (D16.2, D16.4)",
                )
        if is_method and (not decl.params or decl.params[0].name != "self"):
            self.error(
                f"method `{decl.name}` must take `self` as its first parameter",
                decl.name_span,
                "there are no static methods yet (D5.23)",
            )
        self.check_type(decl.ret, return_position=True)

    def check_defaults(self, decl: ast.FnDecl) -> None:
        """D5.10, D5.20, D5.21."""
        seen_default: ast.Param | None = None
        siblings = {param.name for param in decl.params}
        for param in decl.params:
            if param.default is None:
                if (
                    seen_default is not None
                    and param.kind is not ast.ParamKind.KEYWORD_ONLY
                    and param.name != "self"
                ):
                    self.error(
                        f"parameter `{param.name}` needs a default, because `{seen_default.name}` before it has one",
                        param.span,
                        "parameters with defaults come after those without (D5.10)",
                    )
                continue
            if param.kind is not ast.ParamKind.KEYWORD_ONLY:
                seen_default = param
            if param.name == "self":
                self.error("`self` can't have a default value", param.span)
                continue
            self.default_expression(param.default, param.type, siblings, "parameter")

    def default_expression(
        self,
        default: ast.Expr,
        type_: ast.TypeExpr | None,
        siblings: set[str],
        what: str,
    ) -> None:
        """A default is evaluated in module context, at every use (D5.20, D5.21)."""
        for sub in walk_expr(default):
            if isinstance(sub, ast.Name) and sub.name in siblings:
                self.error(
                    f"a default can't refer to the {what} `{sub.name}`",
                    sub.span,
                    "a default can only use module-level names; set it in the body instead (D5.21)",
                )
                return
        saved, self.fn = self.fn, None
        saved_declared = self.declared_so_far
        saved_scopes = self.top_scopes
        self.top_scopes = []
        self.declared_so_far = set(self.module_scope)
        self.expression(default)
        if type_ is not None:
            self.check_literal(default, type_)
        self.declared_so_far = saved_declared
        self.top_scopes = saved_scopes
        self.fn = saved

    def type_includes(self, type_: ast.TypeExpr, name: str) -> bool:
        type_ = self.resolve_alias(type_)
        if isinstance(type_, ast.NamedType):
            return type_.parts == (name,)
        if isinstance(type_, ast.UnionType):
            return any(self.type_includes(option, name) for option in type_.options)
        return False

    def is_const_struct(self, name: str) -> bool:
        struct = self.structs.get(name)
        return struct is not None and struct.const

    def check_const_struct(self, decl: ast.StructDecl) -> None:
        """D15.25 to D15.30."""
        base = decl.base
        base_struct = (
            self.structs.get(base.parts[0])
            if base is not None and len(base.parts) == 1
            else None
        )
        if not decl.const:
            if base_struct is not None and base_struct.const:
                self.error(
                    f"struct `{decl.name}` can't extend the const struct `{base_struct.name}`",
                    base.span if base else decl.name_span,
                    f"declare it as `const struct {decl.name}` too (D15.25)",
                )
            return
        if base is not None:
            classes = self.error_class_of_name(base.parts)
            if classes and any(
                (self.is_error_class(c) and c[0] != "struct")
                or (c[0] == "struct" and self.is_error_class(c))
                for c in classes
            ):
                self.error(
                    "an error struct can't be const",
                    decl.name_span,
                    "Python changes exceptions after they're raised (`__traceback__`, `__context__`, notes); "
                    f"declare `struct {decl.name}` without `const` (D15.26)",
                )
                return
            if base_struct is None or not base_struct.const:
                self.error(
                    f"const struct `{decl.name}` can only extend another const struct",
                    base.span,
                    "(D15.25)",
                )
        for method in decl.methods:
            if method.name == "__eq__":
                self.error(
                    "a const struct can't define `__eq__`",
                    method.name_span,
                    "Python makes a class with its own `__eq__` unhashable; see O37 (D15.27)",
                )
        for item in decl.fields:
            verdict = self.hashable(item.type, set())
            if verdict == "error":
                self.error(
                    f"field `{item.name}` of const struct `{decl.name}` has a type that isn't hashable",
                    item.type.span,
                    "a const struct's fields are `int`, `float`, `str`, `bool`, `Nothing`, const structs, "
                    "or `Tuple`s and unions of these (D15.29)",
                )
            elif verdict == "warn":
                self.warning(
                    f"field `{item.name}` of const struct `{decl.name}` has a Python class as its type, which may not be hashable",
                    item.type.span,
                    "Geode doesn't check Python classes for hashability yet (D15.30)",
                )

    def hashable(self, type_: ast.TypeExpr, seen: set[str]) -> str:
        """ "ok", "warn" (a Python class) or "error", for D15.29 and D15.30."""
        match type_:
            case ast.NamedType(parts=parts):
                if len(parts) == 1:
                    name = parts[0]
                    if name in ("int", "float", "str", "bool", "Nothing"):
                        return "ok"
                    if name in self.structs:
                        return "ok" if self.structs[name].const else "error"
                    if name in self.aliases and name not in seen:
                        return self.hashable(self.aliases[name].type, seen | {name})
                    if name in builtins.BUILTIN_TYPE_NAMES:
                        return "error"
                binding = self.module_scope.get(parts[0])
                if (
                    binding is not None
                    and binding.what is What.IMPORT
                    and isinstance(binding.decl, ast.UseItem)
                ):
                    path = binding.decl.path + parts[1:]
                    if path == ("builtins", "object"):
                        return "error"
                    return "warn"
                return "error"
            case ast.GenericType(base=base, args=args):
                if base.name != "Tuple":
                    return "error"
                verdicts = [self.hashable(arg, seen) for arg in args]
                return (
                    "error"
                    if "error" in verdicts
                    else "warn"
                    if "warn" in verdicts
                    else "ok"
                )
            case ast.UnionType(options=options):
                verdicts = [self.hashable(option, seen) for option in options]
                return (
                    "error"
                    if "error" in verdicts
                    else "warn"
                    if "warn" in verdicts
                    else "ok"
                )
            case ast.FnType():
                return "error"
            case _:
                assert_never(type_)

    def check_dunder(self, struct: ast.StructDecl, method: ast.FnDecl) -> None:
        """D15.20 to D15.23."""
        name = method.name
        if not (name.startswith("__") and name.endswith("__")):
            return
        if name != "__eq__":
            self.error(
                f"`{name}` isn't supported yet",
                method.name_span,
                "only `__eq__` can be defined in a struct for now (D15.22)",
            )
            return
        params = [p for p in method.params if p.name != "self"]
        ok = (
            len(params) == 1
            and isinstance(params[0].type, ast.NamedType)
            and params[0].type.parts == (struct.name,)
            and is_named(method.ret, "bool")
        )
        if not ok:
            self.error(
                f"`__eq__` of `{struct.name}` must take one other `{struct.name}` and return `bool`",
                method.name_span,
                f"write `fn __eq__(self, other: {struct.name}) -> bool` (D15.20, D15.23)",
            )

    # -- error classes (D16) ---------------------------------------------------

    def error_class_of_name(self, parts: tuple[str, ...]) -> list[ErrorClass] | None:
        """The error classes a written name stands for, or None if it isn't a known class."""
        name = parts[0]
        if len(parts) == 1:
            if name in self.structs:
                return [("struct", name)]
            if name in self.aliases:
                return self.error_classes_of_type(self.aliases[name].type, {name})
            if name in builtins.EXCEPTION_NAMES:
                return [("py", getattr(python_builtins, name))]
        binding = self.module_scope.get(name)
        if (
            binding is not None
            and binding.what is What.IMPORT
            and isinstance(binding.decl, ast.UseItem)
        ):
            path = binding.decl.path + parts[1:]
            if len(path) == 2 and path[0] == "builtins":
                value = getattr(python_builtins, path[1], None)
                if isinstance(value, type):
                    return [("py", value)]
            return [("import", ".".join(path))]
        return None

    def error_classes_of_type(
        self, type_: ast.TypeExpr, seen: set[str] | None = None
    ) -> list[ErrorClass] | None:
        seen = seen or set()
        match type_:
            case ast.NamedType(parts=parts):
                if len(parts) == 1 and parts[0] in self.aliases:
                    if parts[0] in seen:
                        return None
                    return self.error_classes_of_type(
                        self.aliases[parts[0]].type, seen | {parts[0]}
                    )
                return self.error_class_of_name(parts)
            case ast.UnionType(options=options):
                result: list[ErrorClass] = []
                for option in options:
                    found = self.error_classes_of_type(option, seen)
                    if found is None:
                        return None
                    result.extend(found)
                return result
            case _:
                return None

    def base_class(self, cls: ErrorClass) -> ErrorClass | None:
        kind, value = cls
        if kind == "struct":
            struct = self.structs.get(str(value))
            if struct is None or struct.base is None:
                return None
            found = self.error_class_of_name(struct.base.parts)
            return found[0] if found else None
        return None

    def covers(self, listed: ErrorClass, raised: ErrorClass) -> bool:
        """Whether `raised` is `listed` or, as far as is known, a subclass of it (D16.25)."""
        seen: list[ErrorClass] = []
        current: ErrorClass | None = raised
        while current is not None and current not in seen:
            if current == listed:
                return True
            if current[0] == "py" and listed[0] == "py":
                a, b = current[1], listed[1]
                return isinstance(a, type) and isinstance(b, type) and issubclass(a, b)
            seen.append(current)
            current = self.base_class(current)
        return False

    def is_error_class(self, cls: ErrorClass) -> bool:
        current: ErrorClass | None = cls
        seen: list[ErrorClass] = []
        while current is not None and current not in seen:
            kind, value = current
            if kind == "py":
                return isinstance(value, type) and issubclass(value, BaseException)
            if kind == "import":
                return True  # unknown until the type checker exists (D16.27)
            seen.append(current)
            current = self.base_class(current)
        return False

    def is_error_type(self, type_: ast.TypeExpr) -> bool:
        classes = self.error_classes_of_type(type_)
        return classes is not None and all(self.is_error_class(c) for c in classes)

    def describe_class(self, cls: ErrorClass) -> str:
        kind, value = cls
        if kind == "py" and isinstance(value, type):
            return value.__name__
        return str(value)

    def raised_classes(self, expr: ast.Expr) -> list[ErrorClass] | None:
        """What a `raise` raises, if known before running (D16.24)."""
        target = expr.func if isinstance(expr, ast.Call) else expr
        parts = _dotted(target)
        if parts is not None:
            binding = self.lookup(parts[0])
            if binding is not None and binding.what in (
                What.STRUCT,
                What.IMPORT,
                What.BUILTIN,
            ):
                return self.error_class_of_name(parts)
            if (
                binding is not None
                and len(parts) == 1
                and not isinstance(expr, ast.Call)
                and binding.type is not None
            ):
                return self.error_classes_of_type(binding.type)
        return None

    def check_raise(self, stmt: ast.Raise) -> None:
        if self.fn is None:
            return
        classes = self.raised_classes(stmt.value)
        if classes is None:
            self.error(
                "Geode can't tell which error this raises",
                stmt.value.span,
                "raise a constructor call such as `raise ParseError(text=t)`, or a variable with a written error type (D16.24)",
            )
            return
        for raised in classes:
            if any(
                self.covers(caught, raised)
                for level in self.fn.catch_stack
                for caught in level
            ):
                continue
            covered = False
            for index, (_, listed) in enumerate(self.fn.listed):
                if any(self.covers(cls, raised) for cls in listed):
                    self.fn.used_listed.add(index)
                    covered = True
            if not covered:
                name = self.describe_class(raised)
                self.error(
                    f"`{self.fn.decl.name}` raises `{name}`, which isn't listed after `raises`",
                    stmt.span,
                    f"add `or raises {name}` to the return type; a function lists the errors it raises itself (D16.3)",
                )

    # -- types ---------------------------------------------------------------

    def check_type(self, type_: ast.TypeExpr, return_position: bool = False) -> None:
        match type_:
            case ast.NamedType():
                self.check_named_type(type_, return_position, has_args=False)
            case ast.GenericType(base=base, args=args):
                self.check_named_type(base, False, has_args=True)
                arity = builtins.GENERIC_ARITY.get(base.name)
                if (
                    base.name in builtins.GENERIC_ARITY
                    and arity is not None
                    and len(args) != arity
                ):
                    plural = "s" if arity != 1 else ""
                    self.error(
                        f"`{base.name}` takes {arity} type argument{plural}, not {len(args)}",
                        type_.span,
                    )
                for arg in args:
                    self.check_type(arg)
            case ast.FnType(params=params, ret=ret, raises=raises):
                names: set[str] = set()
                for param in params:
                    if param.name in names:
                        self.error(
                            f"parameter `{param.name}` is named twice", param.span
                        )
                    names.add(param.name)
                    self.check_type(param.type)
                self.check_type(ret, return_position=True)
                for error_type in raises:
                    self.check_type(error_type)
                    if not self.is_error_type(error_type):
                        self.error(
                            f"`{error_type.name}` isn't an error type",
                            error_type.span,
                            "(D16.4)",
                        )
            case ast.UnionType(options=options):
                for option in options:
                    self.check_type(option)
            case _:
                assert_never(type_)

    def is_any(self, type_: ast.NamedType) -> bool:
        """`Any`, or `typing.Any` through `use` (D8.22)."""
        binding = self.module_scope.get(type_.parts[0])
        if (
            binding is not None
            and binding.what is What.IMPORT
            and isinstance(binding.decl, ast.UseItem)
        ):
            return binding.decl.path + type_.parts[1:] == ("typing", "Any")
        return type_.parts == ("Any",)

    def check_named_type(
        self, type_: ast.NamedType, return_position: bool, has_args: bool
    ) -> None:
        name = type_.parts[0]
        span = type_.span
        if self.is_any(type_):
            self.error(
                "`Any` isn't allowed as a type",
                span,
                "write the value's real type; Python's `type(value)` shows it (D8.22)",
            )
            return
        if len(type_.parts) > 1:
            binding = self.module_scope.get(name)
            if binding is None or binding.what is not What.IMPORT:
                self.error(
                    f"unknown type `{type_.name}`",
                    span,
                    f"`{name}` isn't an imported module",
                )
            return
        if name == "NoReturn" and not return_position:
            self.error(
                "`NoReturn` is only allowed as a return type",
                span,
                "use `Never` for a value that can't exist (D12.12)",
            )
        if name == "Never" and return_position:
            self.error(
                "a function that never returns has the return type `NoReturn`",
                span,
                "write `-> NoReturn` (D12.12)",
            )
        if name in builtins.GENERIC_ARITY and not has_args:
            example = "Dict[str, int]" if name == "Dict" else f"{name}[int]"
            self.error(
                f"`{name}` needs type arguments", span, f"for example `{example}`"
            )
            return
        if (
            has_args
            and name in builtins.BUILTIN_TYPE_NAMES
            and name not in builtins.GENERIC_ARITY
        ):
            self.error(f"`{name}` doesn't take type arguments", span)
            return
        if name in builtins.BUILTIN_TYPE_NAMES:
            return
        if name in _LOWERCASE_COLLECTIONS:
            self.error(
                f"`{name}` isn't a type",
                span,
                f"collection types are capitalized: `{_LOWERCASE_COLLECTIONS[name]}[...]` (D8.9)",
            )
            return
        if name in ("Partial", "Callable"):
            self.error(
                f"there's no `{name}` type",
                span,
                "write a function type, for example `fn(str) -> Nothing` (D9.9)",
            )
            return
        if name == "None":
            self.error(
                "`None` isn't a type", span, "absence is the type `Nothing` (D12.1)"
            )
            return
        binding = self.module_scope.get(name)
        if binding is None:
            hint = None
            if hasattr(python_builtins, name):
                hint = f"`{name}` isn't a Geode builtin; write `use builtins.{name}` (D19.4)"
            self.error(f"unknown type `{name}`", span, hint)
        elif binding.what not in (What.STRUCT, What.TYPE, What.IMPORT):
            self.error(f"`{name}` is a {binding.what.value}, not a type", span)

    # -- functions -----------------------------------------------------------

    def function(self, decl: ast.FnDecl, is_method: bool) -> None:
        self.fn = FnContext(decl, is_method)
        params = Scope()
        self.fn.scopes.append(params)
        for param in decl.params:
            what = What.SELF if param.name == "self" else What.PARAMETER
            if param.name not in params.names:
                params.names[param.name] = Binding(
                    param.name, BindingKind.LOCAL, what, param.type, param.span, param
                )
        for error_type in decl.raises:
            if self.is_error_type(error_type):
                self.fn.listed.append(
                    (error_type, self.error_classes_of_type(error_type) or [])
                )
        self.block(decl.body, new_scope=True)
        for index, (error_type, _) in enumerate(self.fn.listed):
            if index not in self.fn.used_listed:
                self.error(
                    f"`{decl.name}` lists `{error_type.name}` after `raises`, but never raises it",
                    error_type.span,
                    "list only the errors the function's own `raise` statements raise (D16.3, D16.20)",
                )
        self.fn = None
        self.check_function_flow(decl)

    def block(self, block: ast.Block, new_scope: bool = True) -> None:
        if new_scope:
            self.push_scope()
        for stmt in block.stmts:
            self.statement(stmt)
        if new_scope:
            self.pop_scope()

    # -- statements ----------------------------------------------------------

    def in_loop(self) -> bool:
        return (self.fn.loop_depth if self.fn is not None else self.top_loop_depth) > 0

    def change_loop_depth(self, delta: int) -> None:
        if self.fn is not None:
            self.fn.loop_depth += delta
        else:
            self.top_loop_depth += delta

    def statement(self, stmt: ast.Stmt) -> None:
        match stmt:
            case ast.Let():
                self.let(stmt, module_level=False)
            case ast.Assign(target=target, value=value):
                found = (
                    self.lookup(target.name) if isinstance(target, ast.Name) else None
                )
                declared = found.type if found is not None else None
                self.binding_value(value, declared)
                self.expression(value)
                binding = self.assign_target(target)
                if binding is not None and binding.type is not None:
                    self.check_literal(value, binding.type)
            case ast.AugAssign(target=target, value=value):
                self.expression(value)
                self.assign_target(target)
            case ast.ExprStmt(expr=expr):
                self.expression(expr)
                if not isinstance(expr, ast.Call):
                    hint = "only a call can be used as a statement (D4.23)"
                    if isinstance(expr, ast.Compare) and expr.op is ast.CompareOp.EQ:
                        hint = "did you mean `=`? " + hint
                    self.error("this expression has no effect", expr.span, hint)
            case ast.If():
                self.if_statement(stmt)
            case ast.For(
                var=var,
                var_type=var_type,
                iterable=iterable,
                body=body,
                var_span=var_span,
            ):
                self.expression(iterable)
                self.check_type(var_type)
                self.push_scope()
                self.declare(var, What.LOOP_VARIABLE, var_type, var_span, stmt)
                self.change_loop_depth(1)
                self.block(body)
                self.change_loop_depth(-1)
                self.pop_scope()
            case ast.Loop(body=body):
                self.change_loop_depth(1)
                self.block(body)
                self.change_loop_depth(-1)
            case ast.Break(span=span) | ast.Continue(span=span):
                if not self.in_loop():
                    word = "break" if isinstance(stmt, ast.Break) else "continue"
                    self.error(
                        f"`{word}` outside a loop",
                        span,
                        "`break` and `continue` work in `for` and `loop` (D4.22)",
                    )
            case ast.Return():
                self.return_statement(stmt)
            case ast.Raise(value=value, cause=cause):
                self.expression(value)
                self.check_raise(stmt)
                if cause is not None:
                    self.expression(cause)
                    classes = self.raised_classes(cause)
                    if isinstance(
                        cause,
                        ast.IntLit
                        | ast.FloatLit
                        | ast.StrLit
                        | ast.BoolLit
                        | ast.ListLit
                        | ast.MapLit,
                    ) or (
                        classes is not None
                        and not all(self.is_error_class(c) for c in classes)
                    ):
                        self.error(
                            "the cause after `from` must be an error",
                            cause.span,
                            "for example `raise ConfigError(path=path) from err` (D16.21)",
                        )
            case ast.Unset(target=target):
                self.unset_statement(target)
            case ast.Match():
                self.match_statement(stmt)
            case ast.BlockStmt(block=block):
                self.block(block)
            case ast.FnDecl(name_span=span):
                if self.fn is not None:
                    self.error(
                        "functions can't be nested (D5.6)",
                        span,
                        "declare the function at module level",
                    )
                else:
                    self.error(
                        "functions are declared at module level, not inside a block (D5.27)",
                        span,
                    )
            case ast.StructDecl(name_span=span) | ast.TypeAlias(name_span=span):
                word = "struct" if isinstance(stmt, ast.StructDecl) else "type"
                self.error(
                    f"`{word}` declarations are only allowed at module level (D5.27)",
                    span,
                )
            case ast.Use(span=span):
                self.error(
                    "`use` is only allowed at module level (D5.27, D18.23)", span
                )
            case ast.Try():
                self.try_statement(stmt)
            case ast.With():
                self.with_statement(stmt)
            case _:
                assert_never(stmt)

    def try_statement(self, stmt: ast.Try) -> None:
        clause_classes: list[list[ErrorClass]] = []
        for clause in stmt.catches:
            self.check_type(clause.type)
            classes = self.error_classes_of_type(clause.type)
            if classes is None or not all(self.is_error_class(c) for c in classes):
                self.error(
                    "a `catch` type must be an error type",
                    clause.type.span,
                    "an error type extends `Exception`; unions and aliases of error types work too (D16.8, D16.27)",
                )
                classes = []
            clause_classes.append(classes)
        if self.fn is not None:
            self.fn.catch_stack.append(
                [c for classes in clause_classes for c in classes]
            )
        self.block(stmt.body)
        if self.fn is not None:
            self.fn.catch_stack.pop()
        for index, (clause, classes) in enumerate(
            zip(stmt.catches, clause_classes, strict=True)
        ):
            earlier = [c for previous in clause_classes[:index] for c in previous]
            if classes and all(
                any(self.covers(e, c) for e in earlier) for c in classes
            ):
                self.warning(
                    "this `catch` can never run",
                    clause.type.span,
                    "an earlier `catch` already catches this type or a base class of it (D16.12)",
                )
            self.push_scope()
            if clause.name is not None:
                self.declare(
                    clause.name, What.CATCH, clause.type, clause.name_span, clause
                )
            self.block(clause.body, new_scope=False)
            self.pop_scope()

    def with_statement(self, stmt: ast.With) -> None:
        self.push_scope()
        for item in stmt.items:
            self.binding_value(item.value, item.type)
            self.expression(item.value)
            self.check_type(item.type)
            self.check_literal(item.value, item.type)
            if item.name is not None:
                self.declare(item.name, What.RESOURCE, item.type, item.name_span, item)
        self.block(stmt.body, new_scope=False)
        self.pop_scope()

    def unset_statement(self, target: ast.Expr) -> None:
        """D12.21, D12.22."""
        if isinstance(target, ast.Name):
            binding = self.assign_target(target)
            if (
                binding is not None
                and binding.type is not None
                and not type_includes_nothing(binding.type, self.aliases)
            ):
                self.error(
                    f"can't `unset` `{target.name}`: its type doesn't include `Nothing`",
                    target.span,
                    "only a value whose type includes `or Nothing` can be made absent (D12.22)",
                )
            return
        self.assign_target(target)
        if isinstance(target, ast.Attribute):
            struct = self.struct_of(target.obj)
            if struct is not None:
                field_ = next(
                    (
                        f
                        for f in self.struct_fields(struct.name)
                        if f.name == target.name
                    ),
                    None,
                )
                if field_ is not None and not type_includes_nothing(
                    field_.type, self.aliases
                ):
                    self.error(
                        f"can't `unset` field `{target.name}`: its type doesn't include `Nothing`",
                        target.span,
                        "(D12.22)",
                    )
        elif isinstance(target, ast.Index) and isinstance(target.obj, ast.Name):
            binding = self.names.get(target.obj)
            declared = (
                self.resolve_alias(binding.type)
                if binding is not None and binding.type is not None
                else None
            )
            if (
                isinstance(declared, ast.GenericType)
                and declared.base.name == "Dict"
                and len(declared.args) == 2
                and not type_includes_nothing(declared.args[1], self.aliases)
            ):
                self.error(
                    "can't `unset` this entry: the mapping's value type doesn't include `Nothing`",
                    target.span,
                    "to remove the key, use the mapping's `.pop()` method (D12.21, D12.22)",
                )

    def struct_of(self, expr: ast.Expr) -> ast.StructDecl | None:
        """The struct an expression's written type names, if known before running."""
        if isinstance(expr, ast.Name):
            binding = self.names.get(expr)
            if binding is not None and binding.type is not None:
                declared = self.resolve_alias(binding.type)
                if isinstance(declared, ast.NamedType) and len(declared.parts) == 1:
                    return self.structs.get(declared.parts[0])
        return None

    def is_geode_type(self, type_: ast.TypeExpr, seen: set[str] | None = None) -> bool:
        """Whether a type is one of Geode's own, which `unchecked` may not be used for (D8.21)."""
        seen = seen or set()
        match type_:
            case ast.NamedType(parts=parts):
                if len(parts) > 1:
                    return False
                name = parts[0]
                if name in self.aliases and name not in seen:
                    return self.is_geode_type(self.aliases[name].type, seen | {name})
                return (
                    name in self.structs
                    or name in builtins.TYPE_ONLY_NAMES
                    or name in builtins.VALUE_TYPE_NAMES
                )
            case ast.GenericType(base=base):
                return base.name in builtins.GENERIC_ARITY
            case ast.UnionType(options=options):
                return all(self.is_geode_type(option, seen) for option in options)
            case ast.FnType():
                return True
            case _:
                assert_never(type_)

    def binding_value(self, value: ast.Expr, type_: ast.TypeExpr | None) -> None:
        """Mark a value that is bound to a declared type, where `unchecked(...)` may appear (D8.20, D8.21)."""
        self.unchecked_ok.add(id(value))
        if type_ is not None and self.is_unchecked(value) and self.is_geode_type(type_):
            self.error(
                "`unchecked` isn't needed for a Geode type",
                value.span,
                "Geode types can always be checked; `unchecked` is only for Python classes (D8.21)",
            )

    def is_unchecked(self, expr: ast.Expr) -> bool:
        return (
            isinstance(expr, ast.Call)
            and self.python_name_quiet(expr.func) == "geode.std.py.unchecked"
        )

    def python_name_quiet(self, expr: ast.Expr) -> str | None:
        parts = _dotted(expr)
        if parts is None:
            return None
        binding = self.lookup(parts[0])
        if (
            binding is not None
            and binding.what is What.IMPORT
            and isinstance(binding.decl, ast.UseItem)
        ):
            return ".".join(binding.decl.path + parts[1:])
        return None

    def let(self, stmt: ast.Let, module_level: bool) -> None:
        if stmt.value is not None:
            self.binding_value(stmt.value, stmt.type)
            self.expression(stmt.value)
            self.check_literal(stmt.value, stmt.type)
        self.check_type(stmt.type)
        if stmt.value is None:
            if stmt.const:
                self.error(
                    f"const `{stmt.name}` needs a value",
                    stmt.span,
                    "a const can never be assigned later (D6.17)",
                )
            elif not type_includes_nothing(stmt.type, self.aliases):
                self.error(
                    f"`{stmt.name}` needs a value",
                    stmt.span,
                    "only a variable whose type includes `or Nothing` may start without one (D6.8, D6.9)",
                )
        if module_level:
            self.declared_so_far.add(stmt.name)
        else:
            self.declare(
                stmt.name,
                What.CONST if stmt.const else What.VARIABLE,
                stmt.type,
                stmt.name_span,
                stmt,
            )

    def assign_target(self, target: ast.Expr) -> Binding | None:
        if not isinstance(target, ast.Name):
            self.expression(target)
            if isinstance(target, ast.Attribute):
                struct = self.struct_of(target.obj)
                if struct is not None and struct.const:
                    self.error(
                        f"can't assign field `{target.name}`: `{struct.name}` is a const struct",
                        target.span,
                        f"make a changed copy with `replace(value, {target.name}=...)` from `geode.std` (D15.23, D15.28)",
                    )
            return None
        binding = self.lookup(target.name)
        if binding is None:
            self.unknown_name(target, assigning=True)
            return None
        self.names[target] = binding
        if (
            self.fn is not None
            and binding.kind is BindingKind.MODULE
            and binding.what is What.VARIABLE
        ):
            self.error(
                f"a function can't reassign the module-level variable `{target.name}`",
                target.span,
                "pass state in and return the new value, or mutate a shared object (D6.16)",
            )
            return binding
        if not binding.assignable:
            hints = {
                What.CONST: f"`{target.name}` is const (D13.3); declare it with `let` to reassign it",
                What.LOOP_VARIABLE: "loop variables are const (D13.11)",
                What.SELF: "`self` can't be reassigned (D5.23)",
                What.PATTERN: "pattern bindings can't be reassigned",
            }
            self.error(
                f"can't assign to {binding.describe()}",
                target.span,
                hints.get(binding.what),
            )
        return binding

    def if_statement(self, stmt: ast.If) -> None:
        self.expression(stmt.cond)
        self.block(stmt.then)
        match stmt.orelse:
            case None:
                pass
            case ast.Block():
                self.block(stmt.orelse)
            case ast.If():
                self.if_statement(stmt.orelse)
            case _:
                assert_never(stmt.orelse)

    def return_statement(self, stmt: ast.Return) -> None:
        if stmt.value is not None:
            self.binding_value(
                stmt.value, self.fn.decl.ret if self.fn is not None else None
            )
            self.expression(stmt.value)
        if self.fn is None:
            self.error("`return` outside a function", stmt.span)
            return
        ret = self.fn.decl.ret
        name = self.fn.decl.name
        if is_named(ret, "NoReturn"):
            self.error(
                f"function `{name}` is declared `-> NoReturn`, so it can't return",
                stmt.span,
                "it must raise or loop forever (D12.13)",
            )
        elif stmt.value is None:
            if not type_includes_nothing(ret, self.aliases):
                self.error(
                    f"a bare `return` returns absence, but `{name}` returns a value",
                    stmt.span,
                    "return a value, or add `or Nothing` to the return type (D12.9)",
                )
        else:
            if is_named(ret, "Nothing"):
                self.error(
                    f"function `{name}` returns `Nothing`, so it can't return a value",
                    stmt.value.span,
                    "use a bare `return`, or change the return type (D5.24)",
                )
            self.check_literal(stmt.value, ret)

    def match_statement(self, stmt: ast.Match) -> None:
        self.expression(stmt.subject)
        self.push_scope()
        if stmt.named is not None:
            # The subject's name exists for the whole match, like a `catch` binding (D14.9).
            self.check_type(stmt.named.type)
            self.declare(
                stmt.named.name,
                What.PATTERN,
                stmt.named.type,
                stmt.named.span,
                stmt.named,
            )
        for arm in stmt.arms:
            self.push_scope()
            self.pattern(arm.pattern)
            self.block(arm.body, new_scope=False)
            self.pop_scope()
        self.pop_scope()
        self.check_exhaustive(stmt)

    def pattern(self, pattern: ast.Pattern) -> None:
        match pattern:
            case ast.WildcardPattern() | ast.LiteralPattern() | ast.NothingPattern():
                pass
            case ast.CapturePattern(name=name, span=span):
                self.declare(name, What.PATTERN, None, span, pattern)
            case ast.ValuePattern(value=value, span=span):
                if isinstance(value, ast.Name):
                    binding = self.lookup(value.name)
                    if (
                        binding is not None and binding.what in (What.STRUCT, What.TYPE)
                    ) or (
                        binding is not None
                        and binding.kind is BindingKind.BUILTIN
                        and value.name in builtins.BUILTIN_TYPE_NAMES
                    ):
                        self.error(
                            f"`{value.name}` is a type, not a value",
                            span,
                            f"to match the type, write `{value.name}()`; to bind the value, write `let name` (D14.8)",
                        )
                        return
                self.expression(value)
            case ast.ClassPattern(cls=cls, fields=fields):
                self.check_pattern_class(cls)
                struct = self.structs.get(cls.name) if len(cls.parts) == 1 else None
                names = (
                    {f.name for f in self.struct_fields(struct.name)}
                    if struct is not None
                    else None
                )
                seen: set[str] = set()
                for field_pattern in fields:
                    if field_pattern.name in seen:
                        self.error(
                            f"field `{field_pattern.name}` appears twice in this pattern",
                            field_pattern.span,
                        )
                    seen.add(field_pattern.name)
                    if (
                        names is not None
                        and struct is not None
                        and not self.has_python_base(struct)
                        and field_pattern.name not in names
                    ):
                        self.error(
                            f"struct `{struct.name}` has no field `{field_pattern.name}`",
                            field_pattern.span,
                            "(D14.7)",
                        )
                    self.pattern(field_pattern.pattern)
            case _:
                assert_never(pattern)

    def check_pattern_class(self, cls: ast.NamedType) -> None:
        name = cls.parts[0]
        if len(cls.parts) > 1:
            binding = self.lookup(name)
            if binding is None:
                self.error(f"`{name}` is not defined", cls.span)
            return
        if name in builtins.BUILTIN_TYPE_NAMES and name not in builtins.TYPE_ONLY_NAMES:
            return
        binding = self.module_scope.get(name)
        if binding is None or binding.what not in (What.STRUCT, What.IMPORT):
            self.error(f"`{name}` isn't a struct or class", cls.span)

    # -- expressions ---------------------------------------------------------

    def unknown_name(self, name: ast.Name, assigning: bool = False) -> None:
        ended = self.fn.ended if self.fn is not None else self.top_ended
        if name.name in _FOREIGN_NAMES:
            self.error(
                f"`{name.name}` is not defined", name.span, _FOREIGN_NAMES[name.name]
            )
        elif name.name in ended:
            where = ended[name.name]
            self.error(
                f"`{name.name}` is not defined here",
                name.span,
                f"it was declared at {where.line}:{where.column}, in a block that has ended (D13.7)",
            )
        elif self.fn is None and name.name in self.module_scope:
            self.error(
                f"`{name.name}` is used before its declaration",
                name.span,
                "module-level variables and imports must be declared before top-level code uses them (D5.27)",
            )
        elif assigning:
            self.error(
                f"`{name.name}` isn't declared",
                name.span,
                f"declare it first: `let {name.name}: T = ...` (D13.1)",
            )
        elif name.name in builtins.REPLACED_BUILTINS:
            self.error(
                f"`{name.name}` is not defined",
                name.span,
                builtins.REPLACED_BUILTINS[name.name],
            )
        elif name.name in builtins.DYNAMIC_BUILTINS:
            self.error(
                f"`{name.name}` is not defined",
                name.span,
                f"Geode leaves `{name.name}` out on purpose (D19.3)",
            )
        elif hasattr(python_builtins, name.name):
            self.error(
                f"`{name.name}` is not defined",
                name.span,
                f"`{name.name}` isn't a Geode builtin; write `use builtins.{name.name}` (D19.4, D19.9)",
            )
        else:
            self.error(f"`{name.name}` is not defined", name.span)

    def expression(self, expr: ast.Expr) -> None:
        subs = list(walk_expr(expr))
        for sub in subs:
            if isinstance(sub, ast.Name):
                self.name(sub)
        for sub in subs:
            if isinstance(sub, ast.Call | ast.Partial):
                self.mark_arguments(sub)
            if (
                isinstance(sub, ast.Name | ast.Attribute)
                and self.python_name_quiet(sub) == "geode.std.py.none"
                and id(sub) not in self.none_ok
            ):
                self.error(
                    "`none` may only be passed as an argument to a Python function",
                    sub.span,
                    "absence in Geode comes from a bare `return`, an `or Nothing` declaration or `unset` (D12.20)",
                )
            if self.is_unchecked(sub) and id(sub) not in self.unchecked_ok:
                self.error(
                    "`unchecked(...)` must be the value of a declaration, an assignment, an argument or a `return`",
                    sub.span,
                    "it skips the type check of the binding it is the value of (D8.20)",
                )
            if isinstance(sub, ast.AbsenceOp):
                self.absence_op(sub)
        for sub in subs:
            match sub:
                case ast.Name():
                    pass
                case ast.TypeTest(type=type_):
                    self.type_test(type_)
                case ast.Compare(
                    op=ast.CompareOp.EQ | ast.CompareOp.NE, left=left, right=right
                ):
                    self.check_equality(left, right, sub.span)
                case ast.Call(func=func, args=args):
                    self.check_struct_call(func, args, "creating", sub.span)
                    self.check_function_call(func, args, partial=False)
                case ast.Partial(func=func, args=args):
                    self.check_struct_call(func, args, "a partial of", sub.span)
                    self.check_function_call(func, args, partial=True)
                    for arg in args:
                        for inner in walk_expr(arg.value):
                            if isinstance(inner, ast.Partial):
                                self.warning(
                                    "nested partial",
                                    inner.span,
                                    "nested partials are hard to read; declare a named function instead (D9.4)",
                                )
                case ast.MapLit(entries=entries):
                    self.check_duplicates(
                        [entry.key for entry in entries], "key in this mapping literal"
                    )
                case _:
                    pass

    def mark_arguments(self, call: ast.Call | ast.Partial) -> None:
        """Arguments may be `unchecked(...)`; arguments of Python calls may be `none` (D8.20, D12.20)."""
        decl: object = None
        if isinstance(call.func, ast.Name):
            binding = self.names.get(call.func) or self.lookup(call.func.name)
            if binding is not None and binding.what in (What.FUNCTION, What.STRUCT):
                decl = binding.decl
        params: dict[str, ast.TypeExpr | None] = {}
        positional: list[ast.TypeExpr | None] = []
        if isinstance(decl, ast.FnDecl):
            params = {p.name: p.type for p in decl.params}
            positional = [
                p.type for p in decl.params if p.kind is not ast.ParamKind.KEYWORD_ONLY
            ]
        elif isinstance(decl, ast.StructDecl):
            params = {f.name: f.type for f in self.struct_fields(decl.name)}
        index = 0
        for arg in call.args:
            declared: ast.TypeExpr | None = None
            if arg.name is None:
                declared = positional[index] if index < len(positional) else None
                index += 1
            else:
                declared = params.get(arg.name)
            self.binding_value(arg.value, declared)
            if decl is None and isinstance(call, ast.Call):
                self.none_ok.add(id(arg.value))

    def absence_op(self, expr: ast.AbsenceOp) -> None:
        """D12.16, D12.17."""
        if expr.op is ast.AbsenceOpKind.DEFAULT and self.cannot_be_absent(expr.left):
            self.warning(
                "the left side of `??` can't be absent, so the default is never used",
                expr.left.span,
                "`??` only replaces absence (D12.14, D12.16)",
            )
        if expr.op is ast.AbsenceOpKind.EXPECT and isinstance(
            expr.right,
            ast.IntLit | ast.FloatLit | ast.BoolLit | ast.ListLit | ast.MapLit,
        ):
            self.error(
                "the message after `!!` must be a `str`", expr.right.span, "(D12.17)"
            )

    def cannot_be_absent(self, expr: ast.Expr) -> bool:
        match expr:
            case (
                ast.IntLit()
                | ast.FloatLit()
                | ast.StrLit()
                | ast.BoolLit()
                | ast.ListLit()
                | ast.MapLit()
            ):
                return True
            case ast.AbsenceOp(op=ast.AbsenceOpKind.EXPECT):
                return True
            case ast.Name():
                binding = self.names.get(expr)
                return (
                    binding is not None
                    and binding.type is not None
                    and binding.what not in (What.IMPORT, What.FUNCTION, What.STRUCT)
                    and not type_includes_nothing(binding.type, self.aliases)
                )
            case _:
                return False

    def type_test(self, type_: ast.TypeExpr) -> None:
        if isinstance(type_, ast.NamedType) and len(type_.parts) == 1:
            binding = self.lookup(type_.parts[0])
            if binding is not None and binding.what not in (
                What.STRUCT,
                What.TYPE,
                What.IMPORT,
                What.BUILTIN,
            ):
                self.error(
                    "`is` needs a type on the right",
                    type_.span,
                    f"`{type_.name}` is a {binding.what.value}; for identity, use `geode.std.same(a, {type_.name})` (D10.13, D10.14)",
                )
                return
        self.check_type(type_)

    def static_kind(self, expr: ast.Expr) -> str | None:
        """The kind of a value for D10.15, if it is known before running (D10.32)."""
        match expr:
            case ast.IntLit() | ast.FloatLit():
                return "number"
            case ast.UnaryOp(
                op=ast.UnaryOpKind.NEG, operand=ast.IntLit() | ast.FloatLit()
            ):
                return "number"
            case ast.BoolLit():
                return "bool"
            case ast.StrLit():
                return "str"
            case ast.Name():
                binding = self.names.get(expr)
                if binding is None or binding.type is None:
                    return None
                type_ = self.resolve_alias(binding.type)
                if isinstance(type_, ast.NamedType) and len(type_.parts) == 1:
                    name = type_.parts[0]
                    if name in ("int", "float"):
                        return "number"
                    if name in ("bool", "str"):
                        return name
                    if name in self.structs:
                        return f"struct {name}"
                if isinstance(type_, ast.GenericType) and type_.base.name in (
                    "List",
                    "Set",
                    "Tuple",
                    "Dict",
                ):
                    return type_.base.name
                return None
            case _:
                return None

    def check_equality(self, left: ast.Expr, right: ast.Expr, span: Span) -> None:
        a, b = self.static_kind(left), self.static_kind(right)
        if a is None or b is None or a == b:
            return

        def show(kind: str) -> str:
            return (
                f"`{kind.removeprefix('struct ')}`" if kind != "number" else "a number"
            )

        hint = "values of incompatible types never compare; convert one side, or write a comparison function (D10.15)"
        if a.startswith("struct ") and b.startswith("struct "):
            hint = "two different struct types don't compare, even a struct and its base (D15.19)"
        self.error(f"can't compare {show(a)} with {show(b)}", span, hint)

    def check_function_call(
        self, func: ast.Expr, args: tuple[ast.Arg, ...], partial: bool
    ) -> None:
        """D5.32 and D6.13 for calls to module-level Geode functions."""
        if not isinstance(func, ast.Name):
            return
        binding = self.names.get(func)
        if (
            binding is None
            or binding.what is not What.FUNCTION
            or not isinstance(binding.decl, ast.FnDecl)
        ):
            return
        decl = binding.decl
        params = list(decl.params)
        positional = [arg for arg in args if arg.name is None]
        capable = [p for p in params if p.kind is not ast.ParamKind.KEYWORD_ONLY]
        if len(positional) > len(capable):
            self.error(
                f"`{decl.name}` takes {len(capable)} positional argument(s), but {len(positional)} were given",
                positional[len(capable)].span,
            )
        given = {p.name for p in capable[: len(positional)]}
        by_name = {p.name: p for p in params}
        for arg in args:
            if arg.name is None:
                continue
            param = by_name.get(arg.name)
            if param is None:
                self.error(
                    f"`{decl.name}` has no parameter `{arg.name}`", arg.span, "(D6.13)"
                )
            elif param.kind is ast.ParamKind.POSITIONAL_ONLY:
                self.error(
                    f"parameter `{arg.name}` of `{decl.name}` is positional-only",
                    arg.span,
                    "pass it without its name (D5.11)",
                )
            elif arg.name in given:
                self.error(f"`{decl.name}` got two values for `{arg.name}`", arg.span)
            given.add(arg.name)
        if not partial:
            missing = [
                p.name for p in params if p.default is None and p.name not in given
            ]
            if missing:
                self.error(
                    f"`{decl.name}` is missing the argument(s) {', '.join(f'`{m}`' for m in missing)}",
                    func.span,
                )

    def has_python_base(self, struct: ast.StructDecl) -> bool:
        """Whether a struct's chain of bases ends in a Python class."""
        seen: set[str] = set()
        while struct.base is not None and struct.name not in seen:
            seen.add(struct.name)
            base = struct.base
            if len(base.parts) > 1 or base.parts[0] not in self.structs:
                return True
            struct = self.structs[base.parts[0]]
        return False

    def name(self, name: ast.Name) -> None:
        binding = self.lookup(name.name)
        if binding is None and name.name == "super":
            if self.fn is not None and self.fn.is_method:
                self.names[name] = Binding("super", BindingKind.BUILTIN, What.SUPER)
            else:
                self.error("`super()` only works inside a method (D15.13)", name.span)
            return
        if binding is None:
            self.unknown_name(name)
            return
        if (
            binding.kind is BindingKind.BUILTIN
            and name.name in builtins.TYPE_ONLY_NAMES
        ):
            hint = None
            if name.name == "Nothing":
                hint = "absence has no literal (D12.1); test for it with `x is Nothing`"
            elif name.name in ("List", "Set", "Tuple", "Dict"):
                hint = f"to convert a value, use `{name.name.lower()}(...)`"
            self.error(f"`{name.name}` is a type, not a value", name.span, hint)
            return
        if binding.what is What.TYPE:
            self.error(f"`{name.name}` is a type alias, not a value", name.span)
            return
        self.names[name] = binding

    def check_struct_call(
        self, func: ast.Expr, args: tuple[ast.Arg, ...], action: str, span: Span
    ) -> None:
        if not isinstance(func, ast.Name):
            return
        binding = self.lookup(func.name)
        if binding is None or binding.what is not What.STRUCT:
            return
        struct = self.structs.get(func.name)
        positional = [arg for arg in args if arg.name is None]
        if positional:
            example = (
                ", ".join(f"{f.name}=..." for f in self.struct_fields(func.name))
                if struct
                else "x=..."
            )
            self.error(
                f"{action} struct `{func.name}` needs keyword arguments",
                positional[0].span,
                f"structs are created with keywords only: `{func.name}({example})` (D15.3)",
            )
        if struct is not None and not self.has_python_base(struct):
            names = {f.name for f in self.struct_fields(func.name)}
            for arg in args:
                if arg.name is not None and arg.name not in names:
                    self.error(
                        f"struct `{func.name}` has no field `{arg.name}`", arg.span
                    )
            if action == "creating" and not positional:
                given = {arg.name for arg in args}
                missing = [
                    f.name
                    for f in self.struct_fields(func.name)
                    if f.default is None and f.name not in given
                ]
                if missing:
                    self.error(
                        f"creating `{func.name}` needs the field(s) {', '.join(f'`{m}`' for m in missing)}",
                        span,
                    )

    # -- literals and warnings ------------------------------------------------

    def resolve_alias(self, type_: ast.TypeExpr) -> ast.TypeExpr:
        seen: set[str] = set()
        while (
            isinstance(type_, ast.NamedType)
            and len(type_.parts) == 1
            and type_.parts[0] in self.aliases
        ):
            if type_.parts[0] in seen:
                break
            seen.add(type_.parts[0])
            type_ = self.aliases[type_.parts[0]].type
        return type_

    def collection_type(self, type_: ast.TypeExpr) -> ast.GenericType | None:
        """The collection type that a literal of this declared type becomes, if exactly one."""
        type_ = self.resolve_alias(type_)
        if isinstance(type_, ast.GenericType) and type_.base.name in (
            "List",
            "Set",
            "Tuple",
            "Dict",
        ):
            return type_
        if isinstance(type_, ast.UnionType):
            found = [
                c
                for c in (self.collection_type(option) for option in type_.options)
                if c is not None
            ]
            return found[0] if len(found) == 1 else None
        return None

    def check_literal(self, expr: ast.Expr, type_: ast.TypeExpr) -> None:
        """Static checks of a collection literal against its declared type (D7.10, D11.1)."""
        if not isinstance(expr, ast.ListLit | ast.MapLit):
            return
        collection = self.collection_type(type_)
        if collection is None:
            return
        kind = collection.base.name
        if isinstance(expr, ast.ListLit):
            if kind == "Dict":
                if not expr.elements:
                    self.error(
                        "`[]` is an empty list, not a mapping",
                        expr.span,
                        "an empty mapping is `[:]` (D7.4)",
                    )
                else:
                    self.error(
                        "expected a mapping literal `[key: value]` for a `Dict`",
                        expr.span,
                    )
                return
            if kind == "Set":
                self.check_duplicates(list(expr.elements), "element in a `Set` literal")
            if (
                kind == "Tuple"
                and collection.args
                and len(collection.args) != len(expr.elements)
            ):
                self.error(
                    f"a `Tuple` of {len(collection.args)} item(s) can't be built from {len(expr.elements)} element(s)",
                    expr.span,
                )
                return
            for index, element in enumerate(expr.elements):
                element_type = (
                    collection.args[index if kind == "Tuple" else 0]
                    if collection.args
                    else None
                )
                if element_type is not None:
                    self.check_literal(element, element_type)
        else:
            if kind != "Dict":
                self.error(
                    f"a mapping literal can't be a `{kind}`",
                    expr.span,
                    "use `[a, b]` for a sequence",
                )
                return
            if len(collection.args) == 2:
                for entry in expr.entries:
                    self.check_literal(entry.key, collection.args[0])
                    self.check_literal(entry.value, collection.args[1])

    def check_duplicates(self, elements: list[ast.Expr], what: str) -> None:
        seen: dict[object, ast.Expr] = {}
        for element in elements:
            key = _literal_key(element)
            if key is None:
                continue
            try:
                if key in seen:
                    first = seen[key].span
                    self.warning(
                        f"duplicate {what}",
                        element.span,
                        f"the same value is already at {first.line}:{first.column} (D11.1)",
                    )
                    continue
                seen[key] = element
            except TypeError:
                continue

    # -- flow analysis (D5.7, D5.9, D4.11) ------------------------------------

    def check_function_flow(self, decl: ast.FnDecl) -> None:
        falls_through = self.block_flow(decl.body.stmts)
        if not falls_through or is_named(decl.ret, "NoReturn"):
            return
        if is_named(decl.ret, "Nothing"):
            hint = "end it with a bare `return`; every path needs an explicit `return` (D5.7)"
        else:
            hint = "every path must end in `return` (D5.7); an `if` without `else` or a non-exhaustive `match` doesn't cover every path (D5.9)"
        self.error(
            f"function `{decl.name}` can reach its end without `return`",
            decl.name_span,
            hint,
        )

    def block_flow(self, stmts: tuple[ast.Stmt, ...]) -> bool:
        """Whether control can fall through the statements; warns about unreachable code."""
        reachable = True
        for stmt in stmts:
            if not reachable:
                self.warning(
                    "unreachable code",
                    stmt.span,
                    "the statement before this one never continues; a `return` on its own line returns absence (D4.11)",
                )
                # Keep analyzing nested blocks, but report only once per block.
                self.stmt_flow(stmt)
                for rest in stmts[stmts.index(stmt) + 1 :]:
                    self.stmt_flow(rest)
                return False
            reachable = self.stmt_flow(stmt)
        return reachable

    def stmt_flow(self, stmt: ast.Stmt) -> bool:
        """Whether control can continue after `stmt`."""
        match stmt:
            case ast.Return() | ast.Raise() | ast.Break() | ast.Continue():
                return False
            case ast.If():
                return self.if_flow(stmt)
            case ast.For(body=body):
                self.block_flow(body.stmts)
                return True
            case ast.Loop(body=body):
                self.block_flow(body.stmts)
                return self.has_break(body.stmts)
            case ast.Match():
                arms_fall = [self.block_flow(arm.body.stmts) for arm in stmt.arms]
                # A match that isn't exhaustive is an error of its own (D14.10).
                return any(arms_fall)
            case ast.BlockStmt(block=block):
                return self.block_flow(block.stmts)
            case ast.Try(body=body, catches=catches):
                body_falls = self.block_flow(body.stmts)
                catch_falls = [self.block_flow(clause.body.stmts) for clause in catches]
                return body_falls or any(catch_falls)
            case ast.With(body=body):
                return self.block_flow(body.stmts)
            case ast.ExprStmt(expr=ast.Call(func=ast.Name() as func)):
                binding = self.names.get(func)
                if binding is None:
                    return True
                if (
                    binding.kind is BindingKind.BUILTIN
                    and func.name in builtins.NO_RETURN_NAMES
                ):
                    return False
                # Decided from types only (D5.22, D5.23).
                if binding.what is What.FUNCTION and isinstance(
                    binding.decl, ast.FnDecl
                ):
                    return not is_named(binding.decl.ret, "NoReturn")
                declared = (
                    self.resolve_alias(binding.type)
                    if binding.type is not None
                    else None
                )
                return not (
                    isinstance(declared, ast.FnType)
                    and is_named(declared.ret, "NoReturn")
                )
            case (
                ast.Let()
                | ast.Assign()
                | ast.AugAssign()
                | ast.ExprStmt()
                | ast.FnDecl()
                | ast.StructDecl()
                | ast.TypeAlias()
                | ast.Use()
                | ast.Unset()
            ):
                return True
            case _:
                assert_never(stmt)

    def if_flow(self, stmt: ast.If) -> bool:
        then_falls = self.block_flow(stmt.then.stmts)
        match stmt.orelse:
            case None:
                return True
            case ast.Block():
                else_falls = self.block_flow(stmt.orelse.stmts)
            case ast.If():
                else_falls = self.if_flow(stmt.orelse)
            case _:
                assert_never(stmt.orelse)
        return then_falls or else_falls

    def has_break(self, stmts: tuple[ast.Stmt, ...]) -> bool:
        """Whether a `break` in these statements leaves the enclosing loop (not a nested one)."""
        for stmt in stmts:
            match stmt:
                case ast.Break():
                    return True
                case ast.If():
                    branch: ast.If | ast.Block | None = stmt
                    while isinstance(branch, ast.If):
                        if self.has_break(branch.then.stmts):
                            return True
                        branch = branch.orelse
                    if isinstance(branch, ast.Block) and self.has_break(branch.stmts):
                        return True
                case ast.Match(arms=arms):
                    if any(self.has_break(arm.body.stmts) for arm in arms):
                        return True
                case ast.BlockStmt(block=block) | ast.With(body=block):
                    if self.has_break(block.stmts):
                        return True
                case ast.Try(body=body, catches=catches):
                    if self.has_break(body.stmts) or any(
                        self.has_break(c.body.stmts) for c in catches
                    ):
                        return True
                case _:
                    pass
        return False

    # -- exhaustiveness (D14.8) -----------------------------------------------

    def subject_type(self, stmt: ast.Match) -> ast.TypeExpr | None:
        """The subject's type, when it's known before running (D14.11)."""
        if stmt.named is not None:
            return stmt.named.type
        subject = stmt.subject
        match subject:
            case ast.Name():
                binding = self.names.get(subject)
                if binding is None or binding.what in (
                    What.FUNCTION,
                    What.STRUCT,
                    What.IMPORT,
                    What.TYPE,
                ):
                    return None
                return binding.type
            case ast.Attribute(obj=obj, name=name):
                struct = self.struct_of(obj)
                if struct is None:
                    return None
                return next(
                    (f.type for f in self.struct_fields(struct.name) if f.name == name),
                    None,
                )
            case ast.Call(func=ast.Name() as func):
                binding = self.names.get(func)
                if (
                    binding is not None
                    and binding.what is What.FUNCTION
                    and isinstance(binding.decl, ast.FnDecl)
                ):
                    return binding.decl.ret
                if binding is not None and binding.what is What.STRUCT:
                    return ast.NamedType((func.name,), func.span)
                return None
            case _:
                return None

    def check_exhaustive(self, stmt: ast.Match) -> None:
        """D14.10 to D14.13."""
        if any(
            isinstance(arm.pattern, ast.WildcardPattern | ast.CapturePattern)
            for arm in stmt.arms
        ):
            return
        type_ = self.subject_type(stmt)
        if type_ is None:
            self.error(
                "the type of this `match` subject isn't known before running",
                stmt.subject.span,
                "name it with a type, `match ... as value: T {`, or add a `_` or `let` arm (D14.13)",
            )
            return
        cases = self.type_cases(type_, set(), top=True)
        if cases is None:
            self.error(
                f"this `match` isn't exhaustive: `{type_.span.text}` values need a `_` or `let` arm",
                stmt.subject.span,
                "only unions of structs and classes, `bool` and `T or Nothing` can be covered case by case (D14.11)",
            )
            return
        covered: set[str] = set()
        for arm in stmt.arms:
            match arm.pattern:
                case ast.NothingPattern():
                    covered.add("Nothing")
                case ast.LiteralPattern(value=bool() as value):
                    covered.add("True" if value else "False")
                case ast.ClassPattern(cls=cls, fields=fields) if all(
                    isinstance(f.pattern, ast.WildcardPattern | ast.CapturePattern)
                    for f in fields
                ):
                    covered |= {
                        case for case in cases if self.pattern_covers(cls, case)
                    }
                case _:
                    pass
        missing = sorted(cases - covered)
        if missing:
            names = " and ".join(f"`{m}`" for m in missing)
            verb = "isn't" if len(missing) == 1 else "aren't"
            self.error(
                f"this `match` isn't exhaustive: {names} {verb} covered",
                stmt.subject.span,
                "add an arm for each, or a `_` arm; a class pattern covers its type only when none of its parts "
                "can fail (D14.10, D14.12)",
            )

    def pattern_covers(self, cls: ast.NamedType, case: str) -> bool:
        """Whether a type-testing class pattern covers a case of the subject's type (D14.12)."""
        if cls.name == case:
            return True
        pattern_class = self.error_class_of_name(cls.parts)
        case_class = self.error_class_of_name(tuple(case.split(".")))
        if not pattern_class or not case_class:
            return False
        return all(any(self.covers(p, c) for p in pattern_class) for c in case_class)

    def type_cases(
        self, type_: ast.TypeExpr, seen: set[str], top: bool = False
    ) -> set[str] | None:
        """The cases a match must cover for this type, or None for an open type (D14.11).

        A builtin type such as `int` is open on its own, but as a member of a union it is
        one case, covered by its type-only pattern `int()` (D14.26).
        """
        match type_:
            case ast.NamedType(parts=(name,)):
                if name == "Nothing":
                    return {"Nothing"}
                if name == "bool":
                    return {"True", "False"}
                if name in self.structs:
                    return {name}
                if name in self.aliases and name not in seen:
                    return self.type_cases(self.aliases[name].type, seen | {name}, top)
                if name in builtins.VALUE_TYPE_NAMES:
                    return None if top else {name}
                if name in builtins.EXCEPTION_NAMES or (
                    self.module_scope.get(name) is not None
                    and self.module_scope[name].what is What.IMPORT
                ):
                    return {name}
                return None
            case ast.NamedType(parts=parts) if (
                self.module_scope.get(parts[0]) is not None
                and self.module_scope[parts[0]].what is What.IMPORT
            ):
                return {".".join(parts)}
            case ast.UnionType(options=options):
                result: set[str] = set()
                for option in options:
                    cases = self.type_cases(option, seen)
                    if cases is None:
                        return None
                    result |= cases
                return result
            case _:
                return None
