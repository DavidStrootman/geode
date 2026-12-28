"""The Geode AST, shared by the interpreter and the later compiler (D2.5).

Nodes are frozen dataclasses joined in union types (`Expr`, `Stmt`, `TypeExpr`,
`Pattern`). Code that walks the tree uses `match` plus `typing.assert_never`, so
ty reports a missing case. Every node keeps its source span (D2.7).

Nodes compare by identity (`eq=False`), so they can key side tables such as the
name resolution results.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from geode.source import Source, Span

node = dataclass(frozen=True, slots=True, eq=False)


# -- Types ---------------------------------------------------------------


@node
class NamedType:
    """`int`, `Point` or a dotted `pd.DataFrame`."""

    parts: tuple[str, ...]
    span: Span

    @property
    def name(self) -> str:
        return ".".join(self.parts)


@node
class GenericType:
    """`List[int]`, `Dict[str, int]`."""

    base: NamedType
    args: tuple[TypeExpr, ...]
    span: Span


@node
class FnTypeParam:
    """A parameter of a function type; a named one is a keyword parameter (D9.10)."""

    name: str | None
    type: TypeExpr
    span: Span


@node
class FnType:
    """`fn(int, sep: str) -> int` (D5.3)."""

    params: tuple[FnTypeParam, ...]
    ret: TypeExpr
    span: Span


@node
class UnionType:
    """`int or str` (D8.4)."""

    options: tuple[TypeExpr, ...]
    span: Span


type TypeExpr = NamedType | GenericType | FnType | UnionType


# -- Expressions ---------------------------------------------------------


class BinaryOp(enum.Enum):
    ADD = "+"
    SUB = "-"
    MUL = "*"
    DIV = "/"
    MOD = "%"
    POW = "**"
    BIT_AND = "&"
    BIT_XOR = "^"
    SHIFT_LEFT = "<<"
    SHIFT_RIGHT = ">>"


class CompareOp(enum.Enum):
    EQ = "=="
    NE = "!="
    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="
    IN = "in"
    NOT_IN = "not in"


class UnaryOpKind(enum.Enum):
    NEG = "-"
    INVERT = "~"
    NOT = "not"


class LogicOp(enum.Enum):
    AND = "and"
    OR = "or"


@node
class IntLit:
    value: int
    span: Span


@node
class FloatLit:
    value: float
    span: Span


@node
class StrLit:
    value: str
    span: Span


@node
class BoolLit:
    value: bool
    span: Span


@node
class Name:
    name: str
    span: Span


@node
class Attribute:
    obj: Expr
    name: str
    span: Span


@node
class Slice:
    """`a:b:c` inside an index; only valid there."""

    start: Expr | None
    stop: Expr | None
    step: Expr | None
    span: Span


@node
class Index:
    """`xs[i]`, `xs[1:3]`, `grid[i, j]`."""

    obj: Expr
    items: tuple[Expr | Slice, ...]
    span: Span


@node
class Arg:
    """A call or partial argument; `name` is set for a keyword argument."""

    name: str | None
    value: Expr
    span: Span


@node
class Call:
    func: Expr
    args: tuple[Arg, ...]
    span: Span


@node
class Partial:
    """`f|x, key=1|` (D9.1, D9.7)."""

    func: Expr
    args: tuple[Arg, ...]
    span: Span


@node
class BinOp:
    op: BinaryOp
    left: Expr
    right: Expr
    span: Span


@node
class Compare:
    op: CompareOp
    left: Expr
    right: Expr
    span: Span


@node
class Logic:
    op: LogicOp
    left: Expr
    right: Expr
    span: Span


@node
class UnaryOp:
    op: UnaryOpKind
    operand: Expr
    span: Span


@node
class TypeTest:
    """`x is T`, `x is not T` (D10.17)."""

    value: Expr
    type: TypeExpr
    negated: bool
    span: Span


@node
class ListLit:
    """`[a, b]`: a list, set or tuple depending on the declared type (D7.1)."""

    elements: tuple[Expr, ...]
    span: Span


@node
class MapEntry:
    key: Expr
    value: Expr
    span: Span


@node
class MapLit:
    """`[k: v]` and `[:]` (D7.4)."""

    entries: tuple[MapEntry, ...]
    span: Span


type Expr = (
    IntLit
    | FloatLit
    | StrLit
    | BoolLit
    | Name
    | Attribute
    | Index
    | Call
    | Partial
    | BinOp
    | Compare
    | Logic
    | UnaryOp
    | TypeTest
    | ListLit
    | MapLit
)


# -- Patterns ------------------------------------------------------------


@node
class WildcardPattern:
    span: Span


@node
class CapturePattern:
    name: str
    span: Span


@node
class LiteralPattern:
    value: int | float | str | bool
    span: Span


@node
class NothingPattern:
    span: Span


@node
class KeywordPattern:
    name: str
    pattern: Pattern
    span: Span


@node
class ClassPattern:
    """`Circle(r)`, `Point(x=0.0, y=py)`, `Circle()`."""

    cls: NamedType
    positional: tuple[Pattern, ...]
    keywords: tuple[KeywordPattern, ...]
    span: Span


type Pattern = (
    WildcardPattern | CapturePattern | LiteralPattern | NothingPattern | ClassPattern
)


# -- Statements ----------------------------------------------------------


@node
class Block:
    stmts: tuple[Stmt, ...]
    span: Span


@node
class Let:
    """`let x: T = value`, `const x: T = value`, `let x: T or Nothing`."""

    name: str
    type: TypeExpr
    value: Expr | None
    const: bool
    name_span: Span
    span: Span


@node
class Assign:
    target: Expr
    value: Expr
    span: Span


@node
class AugAssign:
    target: Expr
    op: BinaryOp
    value: Expr
    span: Span


@node
class ExprStmt:
    expr: Expr
    span: Span


@node
class If:
    cond: Expr
    then: Block
    orelse: Block | If | None
    span: Span


@node
class For:
    var: str
    var_type: TypeExpr
    iterable: Expr
    body: Block
    var_span: Span
    span: Span


@node
class Loop:
    body: Block
    span: Span


@node
class Break:
    span: Span


@node
class Continue:
    span: Span


@node
class Return:
    value: Expr | None
    span: Span


@node
class Raise:
    value: Expr
    span: Span


@node
class MatchArm:
    pattern: Pattern
    body: Block
    span: Span


@node
class Match:
    subject: Expr
    arms: tuple[MatchArm, ...]
    span: Span


@node
class BlockStmt:
    block: Block
    span: Span


@node
class Param:
    """A function parameter; only `self` has no type (D15.4)."""

    name: str
    type: TypeExpr | None
    span: Span


@node
class FnDecl:
    name: str
    params: tuple[Param, ...]
    ret: TypeExpr
    body: Block
    name_span: Span
    span: Span


@node
class Field:
    name: str
    type: TypeExpr
    default: Expr | None
    span: Span


@node
class StructDecl:
    """`struct Name [extends Base] { ... }`; the base is a struct or a Python class (D15.9)."""

    name: str
    base: NamedType | None
    fields: tuple[Field, ...]
    methods: tuple[FnDecl, ...]
    name_span: Span
    span: Span


@node
class TypeAlias:
    name: str
    type: TypeExpr
    name_span: Span
    span: Span


@node
class Import:
    """`import a.b.c [as d]` binds `d`, or the last part `c` (D17.1)."""

    path: tuple[str, ...]
    alias: str | None
    span: Span

    @property
    def bound_name(self) -> str:
        return self.alias if self.alias is not None else self.path[-1]


type Stmt = (
    Let
    | Assign
    | AugAssign
    | ExprStmt
    | If
    | For
    | Loop
    | Break
    | Continue
    | Return
    | Raise
    | Match
    | BlockStmt
    | FnDecl
    | StructDecl
    | TypeAlias
    | Import
)


@node
class Module:
    body: tuple[Stmt, ...]
    source: Source
