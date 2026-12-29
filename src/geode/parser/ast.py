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


class ParamKind(enum.Enum):
    """Where a parameter may be passed (D5.11)."""

    POSITIONAL_ONLY = "positional-only"
    NORMAL = "normal"
    KEYWORD_ONLY = "keyword-only"


@node
class FnTypeParam:
    """A parameter of a function type: always named (D5.12); `= ...` marks a default (D5.17)."""

    name: str
    type: TypeExpr
    kind: ParamKind
    has_default: bool
    span: Span


@node
class FnType:
    """`fn(x: int, /, *, sep: str = ...) -> int or raises E` (D5.3, D5.11, D16.6)."""

    params: tuple[FnTypeParam, ...]
    ret: TypeExpr
    raises: tuple[NamedType, ...]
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


class AbsenceOpKind(enum.Enum):
    DEFAULT = "??"
    EXPECT = "!!"


@node
class AbsenceOp:
    """`x ?? fallback` and `x !! "message"` (D12.14, D12.17); the right side is lazy."""

    op: AbsenceOpKind
    left: Expr
    right: Expr
    span: Span


@node
class TypeTest:
    """`x is T`, `x is not T` (D10.13)."""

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
    | AbsenceOp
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
    """`let name` (D14.4)."""

    name: str
    span: Span


@node
class LiteralPattern:
    """A literal value pattern, compared with strict `==` (D14.5)."""

    value: int | float | str | bool
    span: Span


@node
class ValuePattern:
    """A bare or dotted name, `QUIT` or `pygame.QUIT`, compared with strict `==` (D14.5)."""

    value: Name | Attribute
    span: Span


@node
class NothingPattern:
    span: Span


@node
class FieldPattern:
    """`field=pattern`, `let field` or `let field as name` inside a class pattern (D14.7)."""

    name: str
    pattern: Pattern
    span: Span


@node
class ClassPattern:
    """`Circle(let r)`, `Point(x=0.0, let y as py)`, `Circle()`: fields by name only (D14.7)."""

    cls: NamedType
    fields: tuple[FieldPattern, ...]
    span: Span


type Pattern = (
    WildcardPattern
    | CapturePattern
    | LiteralPattern
    | ValuePattern
    | NothingPattern
    | ClassPattern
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
    """`raise value` or `raise value from cause` (D16.1, D16.21)."""

    value: Expr
    cause: Expr | None
    span: Span


@node
class Unset:
    """`unset x`, `unset obj.field`, `unset d[k]` (D12.21)."""

    target: Expr
    span: Span


@node
class MatchArm:
    pattern: Pattern
    body: Block
    span: Span


@node
class SubjectName:
    """`as name: T` after a `match` subject (D14.9)."""

    name: str
    type: TypeExpr
    span: Span


@node
class Match:
    subject: Expr
    named: SubjectName | None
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
    default: Expr | None
    kind: ParamKind
    span: Span


@node
class FnDecl:
    name: str
    params: tuple[Param, ...]
    ret: TypeExpr
    # The error types after `raises` (D16.3).
    raises: tuple[NamedType, ...]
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
    # `const struct` (D15.23)
    const: bool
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
class UseItem:
    """One name bound by `use`: `a.b.c [as d]` binds `d`, or the last part `c` (D18.2, D18.3).

    `module_only` is set for `self` in a group (D18.5), which always means the module.
    """

    path: tuple[str, ...]
    alias: str | None
    module_only: bool
    span: Span

    @property
    def bound_name(self) -> str:
        return self.alias if self.alias is not None else self.path[-1]


@node
class Use:
    """`use a.b.c`, `use a.b.c as d` or a group `use a.b.(c, d as e, self)` (D18)."""

    items: tuple[UseItem, ...]
    span: Span


@node
class CatchClause:
    """`catch err: T { ... }`; `name` is None for `catch _: T` (D16.7 to D16.10)."""

    name: str | None
    type: TypeExpr
    body: Block
    name_span: Span
    span: Span


@node
class Try:
    body: Block
    catches: tuple[CatchClause, ...]
    span: Span


@node
class WithItem:
    """`name: T = expr` in a `with`; `name` is None for `_` (D16.15, D16.16)."""

    name: str | None
    type: TypeExpr
    value: Expr
    name_span: Span
    span: Span


@node
class With:
    items: tuple[WithItem, ...]
    body: Block
    span: Span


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
    | Unset
    | Match
    | BlockStmt
    | FnDecl
    | StructDecl
    | TypeAlias
    | Use
    | Try
    | With
)


@node
class Module:
    body: tuple[Stmt, ...]
    source: Source
