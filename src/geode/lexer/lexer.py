"""A hand-written lexer: source text to a list of tokens ending with EOF.

Statement terminators are inserted Go style (D4.5): after a line that ends in
an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the
closing `|` of a partial. Line breaks inside `( )`, `[ ]` and an open partial
produce no terminator (D4.7, D4.10).
"""

from __future__ import annotations

from geode.diagnostics import CompileError, Diagnostic
from geode.lexer.tokens import KEYWORDS, PUNCTUATION, Token, TokenKind
from geode.source import Source, Span

# Tokens after which a line break ends the statement (D4.5).
_ENDS_STATEMENT = frozenset(
    {
        TokenKind.IDENT,
        TokenKind.INT,
        TokenKind.FLOAT,
        TokenKind.STRING,
        TokenKind.TRUE,
        TokenKind.FALSE,
        TokenKind.RPAREN,
        TokenKind.RBRACKET,
        TokenKind.RBRACE,
        TokenKind.RETURN,
        TokenKind.BREAK,
        TokenKind.CONTINUE,
    }
)

_OPENERS = {TokenKind.LPAREN: "(", TokenKind.LBRACKET: "[", TokenKind.LBRACE: "{"}
_CLOSERS = {TokenKind.RPAREN: "(", TokenKind.RBRACKET: "[", TokenKind.RBRACE: "{"}

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"'}


def lex(source: Source) -> list[Token]:
    """Turn source text into tokens. Raises `CompileError` at the first error."""
    return _Lexer(source).run()


class _Lexer:
    def __init__(self, source: Source) -> None:
        self.source = source
        self.text = source.text
        self.pos = 0
        self.tokens: list[Token] = []
        # Open brackets: "(", "[", "{" or "|" for an open partial.
        self.stack: list[str] = []
        # Whether the last token was the closing `|` of a partial.
        self.closed_partial = False

    # -- helpers ---------------------------------------------------------

    def error(
        self, message: str, start: int, end: int | None = None, hint: str | None = None
    ) -> CompileError:
        span = self.source.span(start, start + 1 if end is None else end)
        return CompileError([Diagnostic.error(message, span, hint)])

    def peek(self, offset: int = 0) -> str:
        index = self.pos + offset
        return self.text[index] if index < len(self.text) else ""

    def emit(
        self, kind: TokenKind, start: int, value: int | float | str | None = None
    ) -> None:
        span = self.source.span(start, self.pos)
        self.tokens.append(Token(kind, self.text[start : self.pos], span, value))
        self.closed_partial = False

    def newlines_count(self) -> bool:
        return not self.stack or self.stack[-1] == "{"

    def line_break(self, at: int) -> None:
        """Handle a line break at offset `at`: insert a terminator if D4.5 says so."""
        if not self.tokens or not self.newlines_count():
            return
        last = self.tokens[-1]
        if last.kind in _ENDS_STATEMENT or self.closed_partial:
            span = Span(self.source, *self.source.location(at), at, at)
            self.tokens.append(Token(TokenKind.TERMINATOR, "\n", span, newline=True))
            self.closed_partial = False

    # -- main loop -------------------------------------------------------

    def run(self) -> list[Token]:
        text = self.text
        while self.pos < len(text):
            char = text[self.pos]
            if char == "\n":
                self.line_break(self.pos)
                self.pos += 1
            elif char in " \t\r\f":
                self.pos += 1
            elif text.startswith("//", self.pos):
                end = text.find("\n", self.pos)
                self.pos = len(text) if end == -1 else end
            elif text.startswith("/*", self.pos):
                self.block_comment()
            elif char.isdigit():
                self.number()
            elif char == '"':
                self.string()
            elif char == ";":
                # `;` separates statements (D4.3); inside brackets the parser rejects it (D4.18).
                span = self.source.span(self.pos, self.pos + 1)
                self.tokens.append(Token(TokenKind.TERMINATOR, ";", span))
                self.closed_partial = False
                self.pos += 1
            elif char == "'":
                raise self.error(
                    "strings use double quotes",
                    self.pos,
                    hint="write \"text\" instead of 'text'",
                )
            elif char == "_" or char.isidentifier():
                self.identifier()
            elif char == "." and self.peek(1).isdigit():
                raise self.error(
                    "a float needs a digit before `.`",
                    self.pos,
                    hint=f"write `0{self.number_text_from(self.pos)}`",
                )
            else:
                self.punctuation()
        self.line_break(len(text))
        span = Span(self.source, *self.source.location(len(text)), len(text), len(text))
        self.tokens.append(Token(TokenKind.EOF, "", span))
        return self.tokens

    def number_text_from(self, start: int) -> str:
        end = start + 1
        while end < len(self.text) and (
            self.text[end].isalnum() or self.text[end] in "._"
        ):
            end += 1
        return self.text[start:end]

    def block_comment(self) -> None:
        """Skip a block comment; they nest (D4.13)."""
        text = self.text
        opened: list[int] = [self.pos]
        nested_seen: int | None = None
        has_newline = False
        self.pos += 2
        while opened:
            if self.pos >= len(text):
                start = opened[-1]
                hint = "block comments nest, so every `/*` needs its own `*/`"
                if nested_seen is not None and len(opened) == 1:
                    line, column = self.source.location(nested_seen)
                    hint = (
                        f"block comments nest: the `/*` at {line}:{column} opened a nested comment, "
                        "and the `*/` after it closed only that one"
                    )
                raise self.error("unclosed block comment", start, start + 2, hint=hint)
            if text.startswith("/*", self.pos):
                opened.append(self.pos)
                nested_seen = self.pos
                self.pos += 2
            elif text.startswith("*/", self.pos):
                opened.pop()
                self.pos += 2
            else:
                if text[self.pos] == "\n":
                    has_newline = True
                self.pos += 1
        if has_newline:
            # A comment that spans lines ends the line like a line break would.
            self.line_break(self.pos)

    def digits(self, allowed: str, start_error: int) -> None:
        """Consume digits with single `_` between them."""
        text = self.text
        if self.pos >= len(text) or text[self.pos] not in allowed:
            raise self.error(
                "expected digits in this number", start_error, self.pos + 1
            )
        while self.pos < len(text) and (
            text[self.pos] in allowed or text[self.pos] == "_"
        ):
            if text[self.pos] == "_" and (
                self.pos + 1 >= len(text) or text[self.pos + 1] not in allowed
            ):
                raise self.error("`_` in a number must be between two digits", self.pos)
            self.pos += 1

    def number(self) -> None:
        text = self.text
        start = self.pos
        prefixes = {"x": "0123456789abcdefABCDEF", "o": "01234567", "b": "01"}
        if (
            text[start] == "0"
            and self.peek(1).lower() in prefixes
            and self.peek(1) != ""
        ):
            base_char = self.peek(1).lower()
            self.pos += 2
            self.digits(prefixes[base_char], start)
            self.check_number_end(start)
            base = {"x": 16, "o": 8, "b": 2}[base_char]
            self.emit(
                TokenKind.INT,
                start,
                int(text[start + 2 : self.pos].replace("_", ""), base),
            )
            return
        decimal = "0123456789"
        self.digits(decimal, start)
        is_float = False
        if self.peek() == "." and self.peek(1).isdigit():
            is_float = True
            self.pos += 1
            self.digits(decimal, start)
        elif self.peek() == "." and not (
            self.peek(1).isidentifier() or self.peek(1) == "."
        ):
            raise self.error(
                "a float needs a digit after `.`",
                start,
                self.pos + 1,
                hint=f"write `{text[start : self.pos]}.0`",
            )
        if self.peek() in ("e", "E") and (
            self.peek(1).isdigit() or (self.peek(1) in "+-" and self.peek(2).isdigit())
        ):
            is_float = True
            self.pos += 2 if self.peek(1) in "+-" else 1
            self.digits(decimal, start)
        self.check_number_end(start)
        literal = text[start : self.pos].replace("_", "")
        if is_float:
            self.emit(TokenKind.FLOAT, start, float(literal))
            return
        if len(literal) > 1 and literal[0] == "0":
            raise self.error(
                "integers can't start with `0`",
                start,
                self.pos,
                hint=f"write `{literal.lstrip('0') or '0'}`, or `0o{literal.lstrip('0')}` for octal",
            )
        self.emit(TokenKind.INT, start, int(literal))

    def check_number_end(self, start: int) -> None:
        char = self.peek()
        if char and (char.isalnum() or char == "_"):
            end = self.pos
            while end < len(self.text) and (
                self.text[end].isalnum() or self.text[end] == "_"
            ):
                end += 1
            raise self.error(f"invalid number `{self.text[start:end]}`", start, end)

    def string(self) -> None:
        text = self.text
        start = self.pos
        self.pos += 1
        parts: list[str] = []
        while True:
            if self.pos >= len(text) or text[self.pos] == "\n":
                raise self.error(
                    "unterminated string",
                    start,
                    self.pos,
                    hint='a string must end with `"` on the same line',
                )
            char = text[self.pos]
            if char == '"':
                self.pos += 1
                break
            if char == "\\":
                parts.append(self.escape())
                continue
            parts.append(char)
            self.pos += 1
        self.emit(TokenKind.STRING, start, "".join(parts))

    def escape(self) -> str:
        text = self.text
        start = self.pos
        char = self.peek(1)
        if char in _ESCAPES:
            self.pos += 2
            return _ESCAPES[char]
        if char == "x":
            digits = text[self.pos + 2 : self.pos + 4]
            if len(digits) == 2 and all(c in "0123456789abcdefABCDEF" for c in digits):
                self.pos += 4
                return chr(int(digits, 16))
            raise self.error(
                "`\\x` needs two hex digits",
                start,
                self.pos + 2,
                hint="for example `\\x41`",
            )
        if char == "u":
            if self.peek(2) == "{":
                end = text.find("}", self.pos + 3)
                digits = text[self.pos + 3 : end] if end != -1 else ""
                if 1 <= len(digits) <= 6 and all(
                    c in "0123456789abcdefABCDEF" for c in digits
                ):
                    value = int(digits, 16)
                    if value <= 0x10FFFF:
                        self.pos = end + 1
                        return chr(value)
            raise self.error(
                "`\\u` needs 1 to 6 hex digits in braces",
                start,
                self.pos + 2,
                hint="for example `\\u{1F600}`",
            )
        shown = char if char and char != "\n" else ""
        raise self.error(
            f"unknown escape `\\{shown}`",
            start,
            self.pos + 2,
            hint='the escapes are \\n \\t \\r \\0 \\\\ \\" \\xHH and \\u{...}; write `\\\\` for a backslash',
        )

    def identifier(self) -> None:
        text = self.text
        start = self.pos
        self.pos += 1
        while self.pos < len(text) and ("a" + text[self.pos]).isidentifier():
            self.pos += 1
        word = text[start : self.pos]
        self.emit(KEYWORDS.get(word, TokenKind.IDENT), start)

    def punctuation(self) -> None:
        text = self.text
        start = self.pos
        found = next(
            ((s, k) for s, k in PUNCTUATION if text.startswith(s, start)), None
        )
        if found is None:
            raise self.error(f"unexpected character `{text[start]}`", start)
        spelling, kind = found
        self.pos += len(spelling)
        if kind in _OPENERS:
            self.stack.append(_OPENERS[kind])
            self.emit(kind, start)
        elif kind in _CLOSERS:
            opener = _CLOSERS[kind]
            # An unclosed partial inside brackets is reported by the parser.
            while self.stack and self.stack[-1] == "|" and opener != "|":
                self.stack.pop()
            if self.stack and self.stack[-1] == opener:
                self.stack.pop()
            self.emit(kind, start)
        elif kind is TokenKind.PIPE:
            closing = bool(self.stack) and self.stack[-1] == "|"
            if closing:
                self.stack.pop()
            else:
                self.stack.append("|")
            self.emit(kind, start)
            self.closed_partial = closing
        else:
            self.emit(kind, start)
