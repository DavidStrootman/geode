"""Name resolution, scope rules and the other static checks."""

from __future__ import annotations

import enum
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import assert_never

from geode import builtins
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


@dataclass(eq=False, slots=True)
class FnContext:
    decl: ast.FnDecl
    is_method: bool
    # Scopes of this function, innermost last (parameters first).
    scopes: list[Scope] = field(default_factory=list)
    # Names of blocks that have ended, for the D13.7 hint.
    ended: dict[str, Span] = field(default_factory=dict)
    loop_depth: int = 0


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
    "true": "booleans are written `True` and `False` (D16.1)",
    "false": "booleans are written `True` and `False` (D16.1)",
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


class _Resolver:
    def __init__(self, module: ast.Module) -> None:
        self.module = module
        self.diagnostics: list[Diagnostic] = []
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
        self.diagnostics.sort(key=lambda d: d.span.start if d.span else -1)
        return Analysis(self.module, self.diagnostics, self.names, self.module_scope)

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
                case ast.Import(span=span):
                    name = stmt.bound_name
                    binding = Binding(
                        name, BindingKind.MODULE, What.IMPORT, None, span, stmt
                    )
                case _:
                    continue
            existing = self.module_scope.get(binding.name)
            if existing is not None:
                if (
                    existing.what is not What.FUNCTION
                    or binding.what is not What.FUNCTION
                ):
                    assert existing.span is not None
                    self.error(
                        f"`{binding.name}` is already declared at module level",
                        binding.span,
                        f"the first declaration is at {existing.span.line}:{existing.span.column}",
                    )
                continue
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
            case ast.Import():
                self.declared_so_far.add(stmt.bound_name)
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
        seen: dict[str, Span] = {}
        for item in decl.fields:
            if item.name in seen:
                self.error(
                    f"struct `{decl.name}` already has a field `{item.name}`", item.span
                )
            seen[item.name] = item.span
            self.check_type(item.type)
            if item.default is not None:
                # Defaults are evaluated in module context (D15.12).
                saved, self.fn = self.fn, None
                saved_declared = self.declared_so_far
                self.declared_so_far = set(self.module_scope)
                self.expression(item.default)
                self.check_literal(item.default, item.type)
                self.declared_so_far = saved_declared
                self.fn = saved
        for method in decl.methods:
            if method.name in seen:
                self.error(
                    f"struct `{decl.name}` already has a member `{method.name}`",
                    method.name_span,
                )
            seen[method.name] = method.name_span
            self.check_signature(method, is_method=True)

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
        if is_method and (not decl.params or decl.params[0].name != "self"):
            self.error(
                f"method `{decl.name}` must take `self` as its first parameter",
                decl.name_span,
                "there are no static methods yet (D5.13)",
            )
        self.check_type(decl.ret, return_position=True)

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
            case ast.FnType(params=params, ret=ret):
                for param in params:
                    self.check_type(param.type)
                self.check_type(ret, return_position=True)
            case ast.UnionType(options=options):
                for option in options:
                    self.check_type(option)
            case _:
                assert_never(type_)

    def check_named_type(
        self, type_: ast.NamedType, return_position: bool, has_args: bool
    ) -> None:
        name = type_.parts[0]
        span = type_.span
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
            self.error(f"unknown type `{name}`", span)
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
        self.block(decl.body, new_scope=True)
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
                    hint = "only a call can be used as a statement (D4.22)"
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
                        "`break` and `continue` work in `for` and `loop` (D4.21)",
                    )
            case ast.Return():
                self.return_statement(stmt)
            case ast.Raise(value=value):
                self.expression(value)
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
                        "functions are declared at module level, not inside a block (D5.17)",
                        span,
                    )
            case ast.StructDecl(name_span=span) | ast.TypeAlias(name_span=span):
                word = "struct" if isinstance(stmt, ast.StructDecl) else "type"
                self.error(
                    f"`{word}` declarations are only allowed at module level (D5.17)",
                    span,
                )
            case ast.Import(span=span):
                self.error("`import` is only allowed at module level (D5.17)", span)
            case _:
                assert_never(stmt)

    def let(self, stmt: ast.Let, module_level: bool) -> None:
        if stmt.value is not None:
            self.expression(stmt.value)
            self.check_literal(stmt.value, stmt.type)
        self.check_type(stmt.type)
        if stmt.value is None:
            if stmt.const:
                self.error(
                    f"const `{stmt.name}` needs a value",
                    stmt.span,
                    "a const can never be assigned later (D6.15)",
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
                "pass state in and return the new value, or mutate a shared object (D6.14)",
            )
            return binding
        if not binding.assignable:
            hints = {
                What.CONST: f"`{target.name}` is const (D13.3); declare it with `let` to reassign it",
                What.LOOP_VARIABLE: "loop variables are const (D13.11)",
                What.SELF: "`self` can't be reassigned (D5.13)",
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
                    "use a bare `return`, or change the return type (D5.14)",
                )
            self.check_literal(stmt.value, ret)

    def match_statement(self, stmt: ast.Match) -> None:
        self.expression(stmt.subject)
        for arm in stmt.arms:
            self.push_scope()
            self.pattern(arm.pattern)
            self.block(arm.body, new_scope=False)
            self.pop_scope()

    def pattern(self, pattern: ast.Pattern) -> None:
        match pattern:
            case ast.WildcardPattern() | ast.LiteralPattern() | ast.NothingPattern():
                pass
            case ast.CapturePattern(name=name, span=span):
                binding = self.module_scope.get(name)
                if (
                    binding is not None and binding.what in (What.STRUCT, What.TYPE)
                ) or (name in builtins.BUILTIN_TYPE_NAMES):
                    self.error(
                        f"`{name}` is a type, so this pattern would capture any value",
                        span,
                        f"to match the type, write `{name}()` (D14.5)",
                    )
                    return
                self.declare(name, What.PATTERN, None, span, pattern)
            case ast.ClassPattern(cls=cls, positional=positional, keywords=keywords):
                self.check_pattern_class(cls)
                for sub in positional:
                    self.pattern(sub)
                for keyword in keywords:
                    self.pattern(keyword.pattern)
                struct = self.structs.get(cls.name) if len(cls.parts) == 1 else None
                if struct is not None:
                    names = [f.name for f in self.struct_fields(struct.name)]
                    if len(positional) > len(names):
                        self.error(
                            f"struct `{struct.name}` has {len(names)} field(s), but the pattern has {len(positional)}",
                            pattern.span,
                        )
                    for keyword in keywords:
                        if keyword.name not in names:
                            self.error(
                                f"struct `{struct.name}` has no field `{keyword.name}`",
                                keyword.span,
                            )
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
                "module-level variables and imports must be declared before top-level code uses them (D5.17)",
            )
        elif assigning:
            self.error(
                f"`{name.name}` isn't declared",
                name.span,
                f"declare it first: `let {name.name}: T = ...` (D13.1)",
            )
        else:
            self.error(f"`{name.name}` is not defined", name.span)

    def expression(self, expr: ast.Expr) -> None:
        for sub in walk_expr(expr):
            match sub:
                case ast.Name():
                    self.name(sub)
                case ast.TypeTest(type=type_):
                    self.check_type(type_)
                case ast.Call(func=func, args=args):
                    self.check_struct_call(func, args, "creating")
                case ast.Partial(func=func, args=args):
                    self.check_struct_call(func, args, "a partial of")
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
        self, func: ast.Expr, args: tuple[ast.Arg, ...], action: str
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
                return any(arms_fall) or not self.match_exhaustive(stmt)
            case ast.BlockStmt(block=block):
                return self.block_flow(block.stmts)
            case ast.ExprStmt(expr=ast.Call(func=ast.Name() as func)):
                binding = self.names.get(func)
                if binding is None:
                    return True
                if (
                    binding.kind is BindingKind.BUILTIN
                    and func.name in builtins.NO_RETURN_NAMES
                ):
                    return False
                if binding.what is What.FUNCTION and isinstance(
                    binding.decl, ast.FnDecl
                ):
                    return not is_named(binding.decl.ret, "NoReturn")
                return True
            case (
                ast.Let()
                | ast.Assign()
                | ast.AugAssign()
                | ast.ExprStmt()
                | ast.FnDecl()
                | ast.StructDecl()
                | ast.TypeAlias()
                | ast.Import()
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
                case ast.BlockStmt(block=block):
                    if self.has_break(block.stmts):
                        return True
                case _:
                    pass
        return False

    # -- exhaustiveness (D14.8) -----------------------------------------------

    def match_exhaustive(self, stmt: ast.Match) -> bool:
        for arm in stmt.arms:
            if isinstance(arm.pattern, ast.WildcardPattern | ast.CapturePattern):
                return True
        subject = stmt.subject
        if not isinstance(subject, ast.Name):
            return False
        binding = self.names.get(subject)
        if binding is None or binding.type is None:
            return False
        cases = self.type_cases(binding.type, set())
        if cases is None:
            return False
        covered: set[str] = set()
        for arm in stmt.arms:
            pattern = arm.pattern
            match pattern:
                case ast.NothingPattern():
                    covered.add("Nothing")
                case ast.LiteralPattern(value=bool() as value):
                    covered.add("True" if value else "False")
                case ast.ClassPattern(
                    cls=cls, positional=positional, keywords=keywords
                ):
                    subs = [*positional, *(k.pattern for k in keywords)]
                    if all(
                        isinstance(s, ast.WildcardPattern | ast.CapturePattern)
                        for s in subs
                    ):
                        covered.add(cls.name)
                case _:
                    pass
        return cases <= covered

    def type_cases(self, type_: ast.TypeExpr, seen: set[str]) -> set[str] | None:
        """The cases a match must cover for this type, or None if they aren't known."""
        match type_:
            case ast.NamedType(parts=(name,)):
                if name == "Nothing":
                    return {"Nothing"}
                if name == "bool":
                    return {"True", "False"}
                if name in self.structs:
                    return {name}
                if name in self.aliases and name not in seen:
                    return self.type_cases(self.aliases[name].type, seen | {name})
                return None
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
