"""The warning to use `with` for a context manager (D16.18, D16.29).

Before the type checker exists, a resource is a call to one of the known
resource functions. It counts as handled when it is used in a `with`, returned,
raised, stored (in a field, an index or a collection literal) or passed to a
call, directly or through the `let` variable that holds it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import assert_never

from geode.diagnostics import Diagnostic
from geode.parser import ast
from geode.source import Span

KNOWN_RESOURCES = frozenset(
    {
        "open",
        "socket.socket",
        "socket.create_connection",
        "sqlite3.connect",
        "tempfile.TemporaryFile",
        "tempfile.NamedTemporaryFile",
        "tempfile.TemporaryDirectory",
        "zipfile.ZipFile",
        "tarfile.open",
    }
)

HINT = "use `with name: Type = ... { ... }` so it closes when the block ends (D16.18)"


class ResourceChecker:
    """Run once per function body (and once for top-level code)."""

    def __init__(
        self,
        resolve: Callable[[ast.Expr], str | None],
        report: Callable[[Diagnostic], None],
    ) -> None:
        # `resolve` gives the dotted Python name a callee refers to (`sqlite3.connect`), if known.
        self.resolve = resolve
        self.report = report
        self.pending: dict[str, Span] = {}
        self.handled: set[str] = set()

    def is_resource(self, expr: ast.Expr) -> bool:
        return isinstance(expr, ast.Call) and self.resolve(expr.func) in KNOWN_RESOURCES

    def run(self, stmts: tuple[ast.Stmt, ...]) -> None:
        self.stmts(stmts)
        for name, span in self.pending.items():
            if name not in self.handled:
                self.report(
                    Diagnostic.warning(
                        f"`{name}` holds a resource that is never closed", span, HINT
                    )
                )

    def stmts(self, stmts: tuple[ast.Stmt, ...]) -> None:
        for stmt in stmts:
            self.stmt(stmt)

    def bind(self, name: str, value: ast.Expr, span: Span) -> None:
        if self.is_resource(value):
            assert isinstance(value, ast.Call)
            self.pending.setdefault(name, span)
            for arg in value.args:
                self.visit(arg.value, ok=True)
        else:
            self.visit(value, ok=False)

    def stmt(self, stmt: ast.Stmt) -> None:
        match stmt:
            case ast.Let(name=name, value=value, name_span=span):
                if value is not None:
                    self.bind(name, value, span)
            case ast.Assign(target=ast.Name(name=name, span=span), value=value):
                self.bind(name, value, span)
            case ast.Assign(target=target, value=value):
                self.visit(target, ok=False)
                self.visit(value, ok=True)
            case ast.AugAssign(target=target, value=value):
                self.visit(target, ok=False)
                self.visit(value, ok=False)
            case ast.ExprStmt(expr=expr):
                self.visit(expr, ok=False)
            case ast.Return(value=value):
                if value is not None:
                    self.visit(value, ok=True)
            case ast.Raise(value=value, cause=cause):
                self.visit(value, ok=True)
                if cause is not None:
                    self.visit(cause, ok=True)
            case ast.Unset(target=target):
                self.visit(target, ok=False)
            case ast.If(cond=cond, then=then, orelse=orelse):
                self.visit(cond, ok=False)
                self.stmts(then.stmts)
                if isinstance(orelse, ast.Block):
                    self.stmts(orelse.stmts)
                elif orelse is not None:
                    self.stmt(orelse)
            case ast.For(iterable=iterable, body=body):
                self.visit(iterable, ok=False)
                self.stmts(body.stmts)
            case ast.Loop(body=body) | ast.BlockStmt(block=body):
                self.stmts(body.stmts)
            case ast.Match(subject=subject, arms=arms):
                self.visit(subject, ok=False)
                for arm in arms:
                    self.stmts(arm.body.stmts)
            case ast.Try(body=body, catches=catches):
                self.stmts(body.stmts)
                for clause in catches:
                    self.stmts(clause.body.stmts)
            case ast.With(items=items, body=body):
                for item in items:
                    self.visit(item.value, ok=True)
                self.stmts(body.stmts)
            case (
                ast.Break()
                | ast.Continue()
                | ast.FnDecl()
                | ast.StructDecl()
                | ast.TypeAlias()
                | ast.Use()
            ):
                pass
            case _:
                assert_never(stmt)

    def visit(self, expr: ast.Expr, ok: bool) -> None:
        if self.is_resource(expr):
            assert isinstance(expr, ast.Call)
            if not ok:
                self.report(
                    Diagnostic.warning("this resource is never closed", expr.span, HINT)
                )
            for arg in expr.args:
                self.visit(arg.value, ok=True)
            return
        match expr:
            case ast.Name(name=name):
                if ok and name in self.pending:
                    self.handled.add(name)
            case ast.Call(func=func, args=args) | ast.Partial(func=func, args=args):
                self.visit(func, ok=False)
                for arg in args:
                    self.visit(arg.value, ok=True)
            case ast.ListLit(elements=elements):
                for element in elements:
                    self.visit(element, ok=True)
            case ast.MapLit(entries=entries):
                for entry in entries:
                    self.visit(entry.key, ok=True)
                    self.visit(entry.value, ok=True)
            case ast.Attribute(obj=obj):
                self.visit(obj, ok=False)
            case ast.Index(obj=obj, items=items):
                self.visit(obj, ok=False)
                for item in items:
                    if not isinstance(item, ast.Slice):
                        self.visit(item, ok=False)
            case (
                ast.BinOp(left=left, right=right)
                | ast.Compare(left=left, right=right)
                | ast.Logic(left=left, right=right)
            ):
                self.visit(left, ok=False)
                self.visit(right, ok=False)
            case ast.AbsenceOp(left=left, right=right):
                self.visit(left, ok=False)
                self.visit(right, ok=False)
            case ast.UnaryOp(operand=operand) | ast.TypeTest(value=operand):
                self.visit(operand, ok=False)
            case ast.IntLit() | ast.FloatLit() | ast.StrLit() | ast.BoolLit():
                pass
            case _:
                assert_never(expr)
