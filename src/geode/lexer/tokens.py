"""Token kinds and the token type produced by the lexer."""

from __future__ import annotations

import enum
from dataclasses import dataclass

from geode.source import Span


class TokenKind(enum.Enum):
    # Literals and names
    IDENT = "identifier"
    INT = "integer"
    FLOAT = "float"
    STRING = "string"

    # Keywords (D17.11)
    LET = "let"
    CONST = "const"
    FN = "fn"
    RETURN = "return"
    IF = "if"
    ELSE = "else"
    FOR = "for"
    IN = "in"
    LOOP = "loop"
    BREAK = "break"
    CONTINUE = "continue"
    MATCH = "match"
    STRUCT = "struct"
    EXTENDS = "extends"
    TYPE = "type"
    USE = "use"
    IMPORT = "import"  # reserved (D18.8)
    FINALLY = "finally"  # reserved (D16.17)
    DEL = "del"  # reserved (D12.23)
    UNSET = "unset"
    FROM = "from"
    RAISES = "raises"
    TRY = "try"
    CATCH = "catch"
    WITH = "with"
    AS = "as"
    AND = "and"
    OR = "or"
    NOT = "not"
    IS = "is"
    RAISE = "raise"
    TRUE = "True"
    FALSE = "False"

    # Delimiters
    LPAREN = "("
    RPAREN = ")"
    LBRACKET = "["
    RBRACKET = "]"
    LBRACE = "{"
    RBRACE = "}"
    PIPE = "|"
    COMMA = ","
    DOT = "."
    COLON = ":"
    ARROW = "->"
    FAT_ARROW = "=>"
    WALRUS = ":="
    ELLIPSIS = "..."
    DEFAULT = "??"
    EXPECT = "!!"

    # Operators
    PLUS = "+"
    MINUS = "-"
    STAR = "*"
    SLASH = "/"
    PERCENT = "%"
    POWER = "**"
    AMP = "&"
    CARET = "^"
    TILDE = "~"
    SHIFT_LEFT = "<<"
    SHIFT_RIGHT = ">>"
    EQ = "=="
    NE = "!="
    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="
    BANG = "!"

    # Assignment
    ASSIGN = "="
    PLUS_ASSIGN = "+="
    MINUS_ASSIGN = "-="
    STAR_ASSIGN = "*="
    SLASH_ASSIGN = "/="
    PERCENT_ASSIGN = "%="
    POWER_ASSIGN = "**="
    AMP_ASSIGN = "&="
    CARET_ASSIGN = "^="
    SHIFT_LEFT_ASSIGN = "<<="
    SHIFT_RIGHT_ASSIGN = ">>="

    # Structure
    TERMINATOR = "end of statement"
    EOF = "end of file"


_NON_PUNCTUATION = frozenset(
    {
        TokenKind.IDENT,
        TokenKind.INT,
        TokenKind.FLOAT,
        TokenKind.STRING,
        TokenKind.TERMINATOR,
        TokenKind.EOF,
    }
)

KEYWORDS: dict[str, TokenKind] = {
    kind.value: kind
    for kind in TokenKind
    if kind.value.isidentifier() and kind not in _NON_PUNCTUATION
}

# Operators and delimiters, longest first so that `**=` wins over `**` and `*`.
PUNCTUATION: tuple[tuple[str, TokenKind], ...] = tuple(
    sorted(
        (
            (kind.value, kind)
            for kind in TokenKind
            if not kind.value.isidentifier() and kind not in _NON_PUNCTUATION
        ),
        key=lambda item: -len(item[0]),
    )
)

COMPOUND_ASSIGN: dict[TokenKind, TokenKind] = {
    TokenKind.PLUS_ASSIGN: TokenKind.PLUS,
    TokenKind.MINUS_ASSIGN: TokenKind.MINUS,
    TokenKind.STAR_ASSIGN: TokenKind.STAR,
    TokenKind.SLASH_ASSIGN: TokenKind.SLASH,
    TokenKind.PERCENT_ASSIGN: TokenKind.PERCENT,
    TokenKind.POWER_ASSIGN: TokenKind.POWER,
    TokenKind.AMP_ASSIGN: TokenKind.AMP,
    TokenKind.CARET_ASSIGN: TokenKind.CARET,
    TokenKind.SHIFT_LEFT_ASSIGN: TokenKind.SHIFT_LEFT,
    TokenKind.SHIFT_RIGHT_ASSIGN: TokenKind.SHIFT_RIGHT,
}


@dataclass(frozen=True, slots=True)
class Token:
    kind: TokenKind
    text: str
    span: Span
    # The parsed value of a literal: an int, float or str.
    value: int | float | str | None = None
    # A TERMINATOR inserted for a line break, as opposed to a written `;`.
    newline: bool = False

    def describe(self) -> str:
        """How the token is named in error messages."""
        match self.kind:
            case TokenKind.TERMINATOR:
                return "end of line" if self.newline else "`;`"
            case TokenKind.EOF:
                return "end of file"
            case TokenKind.IDENT | TokenKind.INT | TokenKind.FLOAT | TokenKind.STRING:
                return f"`{self.text}`"
            case _:
                return f"`{self.kind.value}`"
