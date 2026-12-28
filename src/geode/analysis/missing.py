"""The `MISSING` guard check (D5.15, D5.31).

A parameter whose default is `MISSING` must be replaced on every path before it
is used for anything other than the `is Missing` test.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import assert_never

from geode.builtins import MISSING_NAME
from geode.diagnostics import Diagnostic
from geode.parser import ast

type State = (
    frozenset[str] | None
)  # names that may still be MISSING; None: the path has ended


def check_missing(decl: ast.FnDecl, report: Callable[[Diagnostic], None]) -> None:
    names = frozenset(
        p.name
        for p in decl.params
        if isinstance(p.default, ast.Name) and p.default.name == MISSING_NAME
    )
    if names:
        _Checker(report).stmts(decl.body.stmts, names)


def _is_missing_test(expr: ast.Expr) -> tuple[str, bool] | None:
    """`p is Missing` gives ("p", False); `p is not Missing` gives ("p", True)."""
    if (
        isinstance(expr, ast.TypeTest)
        and isinstance(expr.value, ast.Name)
        and isinstance(expr.type, ast.NamedType)
        and expr.type.parts == ("Missing",)
    ):
        return expr.value.name, expr.negated
    return None


def _merge(*states: State) -> State:
    live = [s for s in states if s is not None]
    if not live:
        return None
    result: frozenset[str] = frozenset()
    for state in live:
        result |= state
    return result


class _Checker:
    def __init__(self, report: Callable[[Diagnostic], None]) -> None:
        self.report = report
        self.reported: set[str] = set()

    def reads(self, expr: ast.Expr | None, maybe: frozenset[str]) -> None:
        if expr is None or not maybe:
            return
        from geode.analysis.resolver import walk_expr

        allowed: set[int] = set()
        for sub in walk_expr(expr):
            if _is_missing_test(sub) is not None:
                assert isinstance(sub, ast.TypeTest)
                allowed.add(id(sub.value))
        for sub in walk_expr(expr):
            if (
                isinstance(sub, ast.Name)
                and sub.name in maybe
                and id(sub) not in allowed
            ):
                if sub.name in self.reported:
                    continue
                self.reported.add(sub.name)
                self.report(
                    Diagnostic.error(
                        f"`{sub.name}` may still be `MISSING` here",
                        sub.span,
                        f"replace it on every path first: `if {sub.name} is Missing {{ {sub.name} = [] }}` (D5.15)",
                    )
                )

    def stmts(self, stmts: tuple[ast.Stmt, ...], maybe: State) -> State:
        for stmt in stmts:
            if maybe is None:
                return None
            maybe = self.stmt(stmt, maybe)
        return maybe

    def stmt(self, stmt: ast.Stmt, maybe: frozenset[str]) -> State:
        match stmt:
            case ast.Assign(target=target, value=value):
                self.reads(value, maybe)
                if isinstance(target, ast.Name):
                    return maybe - {target.name}
                self.reads(target, maybe)
                return maybe
            case ast.AugAssign(target=target, value=value):
                self.reads(value, maybe)
                self.reads(target, maybe)
                return maybe
            case ast.Let(value=value):
                self.reads(value, maybe)
                return maybe
            case ast.ExprStmt(expr=expr):
                self.reads(expr, maybe)
                return maybe
            case ast.Return(value=value) | ast.Raise(value=value):
                self.reads(value, maybe)
                return None
            case ast.Break() | ast.Continue():
                return None
            case ast.If():
                return self.if_stmt(stmt, maybe)
            case ast.For(iterable=iterable, body=body):
                self.reads(iterable, maybe)
                return _merge(maybe, self.stmts(body.stmts, maybe))
            case ast.Loop(body=body):
                return _merge(maybe, self.stmts(body.stmts, maybe))
            case ast.Match(subject=subject, arms=arms):
                self.reads(subject, maybe)
                return _merge(
                    maybe, *(self.stmts(arm.body.stmts, maybe) for arm in arms)
                )
            case ast.Try(body=body, catches=catches):
                results = [self.stmts(body.stmts, maybe)]
                results.extend(
                    self.stmts(clause.body.stmts, maybe) for clause in catches
                )
                return _merge(*results)
            case ast.With(items=items, body=body):
                for item in items:
                    self.reads(item.value, maybe)
                return self.stmts(body.stmts, maybe)
            case ast.BlockStmt(block=block):
                return self.stmts(block.stmts, maybe)
            case ast.FnDecl() | ast.StructDecl() | ast.TypeAlias() | ast.Use():
                return maybe
            case _:
                assert_never(stmt)

    def if_stmt(self, stmt: ast.If, maybe: frozenset[str]) -> State:
        self.reads(stmt.cond, maybe)
        then_state, else_state = maybe, maybe
        test = _is_missing_test(stmt.cond)
        if test is not None:
            name, negated = test
            if negated:
                then_state = maybe - {name}
            else:
                else_state = maybe - {name}
        then_result = self.stmts(stmt.then.stmts, then_state)
        match stmt.orelse:
            case None:
                else_result: State = else_state
            case ast.Block():
                else_result = self.stmts(stmt.orelse.stmts, else_state)
            case ast.If():
                else_result = self.if_stmt(stmt.orelse, else_state)
            case _:
                assert_never(stmt.orelse)
        return _merge(then_result, else_result)
