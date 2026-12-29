"""A hand-written recursive-descent parser, with Pratt-style expression levels.

The parser stops at the first syntax error (D11.5). Checks that need more than
the syntax (names, scopes, flow) live in `geode.analysis`.
"""

from __future__ import annotations

import dataclasses
import keyword
from collections.abc import Callable

from geode.diagnostics import CompileError, Diagnostic
from geode.lexer import Token, TokenKind, lex
from geode.lexer.tokens import COMPOUND_ASSIGN
from geode.parser import ast
from geode.source import Source, Span

K = TokenKind

_BINARY_LEVELS: tuple[dict[TokenKind, ast.BinaryOp], ...] = (
    {K.CARET: ast.BinaryOp.BIT_XOR},
    {K.AMP: ast.BinaryOp.BIT_AND},
    {K.SHIFT_LEFT: ast.BinaryOp.SHIFT_LEFT, K.SHIFT_RIGHT: ast.BinaryOp.SHIFT_RIGHT},
    {K.PLUS: ast.BinaryOp.ADD, K.MINUS: ast.BinaryOp.SUB},
    {K.STAR: ast.BinaryOp.MUL, K.SLASH: ast.BinaryOp.DIV, K.PERCENT: ast.BinaryOp.MOD},
)

_COMPARISONS = {
    K.EQ: ast.CompareOp.EQ,
    K.NE: ast.CompareOp.NE,
    K.LT: ast.CompareOp.LT,
    K.LE: ast.CompareOp.LE,
    K.GT: ast.CompareOp.GT,
    K.GE: ast.CompareOp.GE,
    K.IN: ast.CompareOp.IN,
}

_TOKEN_TO_BINARY = {
    kind: op for level in _BINARY_LEVELS for kind, op in level.items()
} | {K.POWER: ast.BinaryOp.POW}

# Tokens that can't start a statement but can continue an expression (D4.18).
_CONTINUATION_TOKENS = frozenset(
    {
        K.PLUS,
        K.MINUS,
        K.STAR,
        K.SLASH,
        K.PERCENT,
        K.POWER,
        K.AMP,
        K.CARET,
        K.SHIFT_LEFT,
        K.SHIFT_RIGHT,
        K.EQ,
        K.NE,
        K.LT,
        K.LE,
        K.GT,
        K.GE,
        K.AND,
        K.OR,
        K.DOT,
        K.IN,
        K.IS,
        K.DEFAULT,
        K.EXPECT,
    }
)

# Words from other languages, with the hint they get (D11.10).
_FOREIGN_STATEMENTS = {
    "while": "there's no `while`; use `for` over an iterable or `loop` with `break` (D5.8)",
    "elif": "write `else if`",
    "def": "functions are declared with `fn`",
    "class": "data types are declared with `struct`",
    "lambda": "there are no anonymous functions; declare a named `fn` and bind state with a partial (D5.4)",
    "try": "Geode can't catch errors yet",
    "except": "Geode can't catch errors yet",
    "var": "variables are declared with `let`",
}

_EXPR_START = frozenset(
    {
        K.IDENT,
        K.INT,
        K.FLOAT,
        K.STRING,
        K.TRUE,
        K.FALSE,
        K.LPAREN,
        K.LBRACKET,
        K.MINUS,
        K.TILDE,
        K.NOT,
    }
)


def parse(source: Source) -> ast.Module:
    """Lex and parse a module. Raises `CompileError` at the first error."""
    return Parser(source, lex(source)).parse_module()


def parse_text(text: str, path: str = "<string>") -> ast.Module:
    return parse(Source(path, text))


class Parser:
    def __init__(self, source: Source, tokens: list[Token]) -> None:
        self.source = source
        self.tokens = tokens
        self.pos = 0
        # Inside a partial's arguments, `|` closes the list (D9.3).
        self.pipe_closes = False

    # -- token helpers -------------------------------------------------------

    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, offset: int = 1) -> Token:
        index = min(self.pos + offset, len(self.tokens) - 1)
        return self.tokens[index]

    @property
    def previous(self) -> Token:
        return self.tokens[self.pos - 1] if self.pos > 0 else self.tokens[0]

    def at(self, *kinds: TokenKind) -> bool:
        return self.tok.kind in kinds

    def advance(self) -> Token:
        token = self.tok
        if token.kind is not K.EOF:
            self.pos += 1
        return token

    def accept(self, kind: TokenKind) -> Token | None:
        if self.tok.kind is kind:
            return self.advance()
        return None

    def error(self, message: str, span: Span, hint: str | None = None) -> CompileError:
        return CompileError([Diagnostic.error(message, span, hint)])

    def unexpected(self, expected: str) -> CompileError:
        """An error for the current token, with hints for common mistakes."""
        token = self.tok
        match token.kind:
            case K.ASSIGN:
                return self.error(
                    "assignment isn't allowed here",
                    token.span,
                    "did you mean `==`? Assignment is a statement (D6.4)",
                )
            case K.WALRUS:
                return self.error(
                    "the walrus operator `:=` isn't allowed (D6.3)", token.span
                )
            case K.BANG:
                return self.error(
                    "`!` is not an operator", token.span, "use `not` (D4.8)"
                )
            case K.TERMINATOR if token.newline:
                return self.error(
                    f"expected {expected}, found the end of the line", token.span
                )
            case _:
                return self.error(
                    f"expected {expected}, found {token.describe()}", token.span
                )

    def expect(self, kind: TokenKind, expected: str | None = None) -> Token:
        if self.tok.kind is kind:
            return self.advance()
        raise self.unexpected(expected or f"`{kind.value}`")

    def is_member_name(self, token: Token) -> bool:
        """A name of a Python attribute, keyword argument or module (D17.5).

        Geode keywords that aren't Python keywords (`type`, `match`, `use`, ...) are
        accepted here, so `event.type` and `f(type=1)` work with Python code.
        """
        if token.kind is K.IDENT:
            return True
        return (
            token.kind.value == token.text
            and token.text.isidentifier()
            and not keyword.iskeyword(token.text)
        )

    def expect_member(self, what: str) -> Token:
        if self.is_member_name(self.tok):
            return self.advance()
        return self.expect_ident(what)

    def expect_ident(self, what: str) -> Token:
        if self.tok.kind is K.IDENT:
            return self.advance()
        if self.tok.text.isidentifier() and self.tok.kind not in (K.EOF, K.TERMINATOR):
            raise self.error(
                f"`{self.tok.text}` is a keyword and can't be used as {what}",
                self.tok.span,
            )
        raise self.unexpected(what)

    def skip_terminators(self) -> None:
        while self.tok.kind is K.TERMINATOR:
            self.advance()

    def span_from(self, start: Span) -> Span:
        return start.to(self.previous.span)

    # -- module and blocks -----------------------------------------------------

    def parse_module(self) -> ast.Module:
        body = self.statements(until=K.EOF)
        return ast.Module(tuple(body), self.source)

    def statements(self, until: TokenKind) -> list[ast.Stmt]:
        stmts: list[ast.Stmt] = []
        while True:
            self.skip_terminators()
            if self.at(until):
                return stmts
            if self.at(K.EOF):
                raise self.unexpected("`}`")
            stmts.append(self.statement())
            if self.at(K.TERMINATOR):
                self.advance()
            elif not self.at(until):
                raise self.after_statement_error()

    def after_statement_error(self) -> CompileError:
        token = self.tok
        if token.kind is K.ASSIGN:
            return self.error(
                "chained assignment isn't allowed (D6.2)",
                token.span,
                "assign each variable in its own statement",
            )
        if token.kind is K.ELSE:
            return self.error("`else` must follow the `}` of an `if`", token.span)
        if token.kind in (K.WALRUS, K.BANG):
            return self.unexpected("the end of the statement")
        if token.kind is K.PIPE and token.span.start > self.previous.span.end:
            return self.error(
                "`|` is not an operator (D10.1)",
                token.span,
                "`|` is only used for partials; for bitwise or use `geode.std.ops.bit_or`",
            )
        return self.error(
            f"expected the end of the statement, found {token.describe()}",
            token.span,
            "put each statement on its own line, or separate them with `;` (D4.3)",
        )

    def block(self, owner: str) -> ast.Block:
        """A `{ ... }` block. The `{` must be on the same line as the token before it (D4.6, D4.14)."""
        token = self.tok
        if (
            token.kind is K.TERMINATOR
            and token.newline
            and self.peek().kind is K.LBRACE
        ):
            raise self.error(
                f"the `{{` of {owner} must be on the same line",
                self.peek().span,
                "a line break before `{` ends the statement (D4.6); move the `{` up",
            )
        if (
            token.kind is K.LBRACE
            and self.pos > 0
            and self.previous.kind is not K.TERMINATOR
            and token.span.line != self.previous.span.line
        ):
            raise self.error(
                f"the `{{` of {owner} must be on the same line",
                token.span,
                "move the `{` to the end of the previous line (D4.6)",
            )
        if token.kind is not K.LBRACE:
            raise self.unexpected(f"`{{` to start the body of {owner}")
        start = self.advance().span
        stmts = self.statements(until=K.RBRACE)
        self.expect(K.RBRACE)
        return ast.Block(tuple(stmts), self.span_from(start))

    # -- statements ----------------------------------------------------------

    def statement(self) -> ast.Stmt:
        token = self.tok
        match token.kind:
            case K.CONST if self.peek().kind is K.STRUCT:
                self.advance()
                return self.struct_declaration(const_token=token)
            case K.LET | K.CONST:
                return self.let_statement()
            case K.FN:
                return self.fn_declaration()
            case K.STRUCT:
                return self.struct_declaration()
            case K.TYPE:
                return self.type_alias()
            case K.USE:
                return self.use_statement()
            case K.IMPORT:
                raise self.error(
                    "`import` isn't used in Geode",
                    token.span,
                    "write `use a.b.c`, which binds the last part `c` (D18.1, D18.8)",
                )
            case K.TRY:
                return self.try_statement()
            case K.WITH:
                return self.with_statement()
            case K.CATCH:
                raise self.error(
                    "`catch` must be on the same line as the `}` before it",
                    token.span,
                    "write `} catch err: T {` after a `try` block (D4.14)",
                )
            case K.FINALLY:
                raise self.finally_error(token)
            case K.IF:
                return self.if_statement()
            case K.FOR:
                return self.for_statement()
            case K.LOOP:
                self.advance()
                body = self.block("this `loop`")
                return ast.Loop(body, self.span_from(token.span))
            case K.MATCH:
                return self.match_statement()
            case K.BREAK:
                self.advance()
                return ast.Break(token.span)
            case K.CONTINUE:
                self.advance()
                return ast.Continue(token.span)
            case K.RETURN:
                self.advance()
                if self.at(K.TERMINATOR, K.RBRACE, K.EOF):
                    return ast.Return(None, token.span)
                value = self.expression()
                return ast.Return(value, self.span_from(token.span))
            case K.RAISE:
                self.advance()
                value = self.expression()
                cause: ast.Expr | None = None
                if self.accept(K.FROM):
                    cause = self.expression()
                return ast.Raise(value, cause, self.span_from(token.span))
            case K.UNSET:
                self.advance()
                target = self.expression()
                if not isinstance(target, ast.Name | ast.Attribute | ast.Index):
                    raise self.error(
                        "`unset` needs a variable, a field or a mapping entry",
                        target.span,
                        'for example `unset cached`, `unset user.nickname` or `unset scores["ada"]` (D12.21)',
                    )
                return ast.Unset(target, self.span_from(token.span))
            case K.DEL:
                raise self.error(
                    "`del` isn't part of Geode",
                    token.span,
                    "Python's `del` removes a name or a key. To make a value absent, use `unset x`; "
                    "to remove a key from a mapping, use its `.pop()` method (D12.23)",
                )
            case K.FROM:
                raise self.error(
                    "`from ... import` isn't Geode syntax",
                    token.span,
                    "Geode imports with `use`: write `use x.y` for `from x import y` (D16.22, D18.1)",
                )
            case K.LBRACE:
                block = self.block("this block")
                return ast.BlockStmt(block, block.span)
            case K.ELSE:
                raise self.error(
                    "`else` must be on the same line as the `}` before it",
                    token.span,
                    "write `} else {` (D4.14)",
                )
            case _:
                return self.simple_statement()

    def finally_error(self, token: Token) -> CompileError:
        return self.error(
            "`finally` isn't part of Geode",
            token.span,
            "use `with` so the resource cleans up after itself. For a one-off cleanup step, register it "
            "on a `contextlib.ExitStack`: `with stack: ExitStack = ExitStack() { stack.callback(conn.close) ... }` (D16.17)",
        )

    def try_statement(self) -> ast.Try:
        start = self.advance()
        body = self.block("this `try`")
        catches: list[ast.CatchClause] = []
        while True:
            if (
                self.at(K.TERMINATOR)
                and self.tok.newline
                and self.peek().kind in (K.CATCH, K.FINALLY)
            ):
                if self.peek().kind is K.FINALLY:
                    raise self.finally_error(self.peek())
                raise self.error(
                    "`catch` must be on the same line as the `}` before it",
                    self.peek().span,
                    "write `} catch err: T {` (D4.14)",
                )
            if self.at(K.FINALLY):
                raise self.finally_error(self.tok)
            if not self.at(K.CATCH):
                break
            catch_start = self.advance()
            name = self.expect_ident("a name for the error, or `_`")
            if not self.at(K.COLON):
                raise self.error(
                    "a `catch` needs a binding with a type",
                    self.tok.span,
                    f"write `catch {name.text}: ValueError {{` (D16.7)",
                )
            self.advance()
            type_ = self.type_expr()
            clause_body = self.block("this `catch`")
            catches.append(
                ast.CatchClause(
                    None if name.text == "_" else name.text,
                    type_,
                    clause_body,
                    name.span,
                    self.span_from(catch_start.span),
                )
            )
        if not catches:
            raise self.error(
                "a `try` needs at least one `catch`",
                self.tok.span if not self.at(K.EOF) else start.span,
                "add `catch err: ErrorType { ... }`; for cleanup without catching, use `with` (D16.7, D16.27)",
            )
        return ast.Try(body, tuple(catches), self.span_from(start.span))

    def with_statement(self) -> ast.With:
        start = self.advance()
        items: list[ast.WithItem] = []
        parenthesized = self.accept(K.LPAREN) is not None
        while True:
            if parenthesized and self.at(K.RPAREN):
                break
            name = self.expect_ident("a name for the resource, or `_`")
            if not self.at(K.COLON):
                raise self.error(
                    f"`{name.text}` needs a type",
                    name.span,
                    f"write `with {name.text}: TextIO = open(path) {{` (D8.1, D16.15)",
                )
            self.advance()
            type_ = self.type_expr()
            self.expect(K.ASSIGN, "`=` and the resource")
            value = self.expression()
            items.append(
                ast.WithItem(
                    None if name.text == "_" else name.text,
                    type_,
                    value,
                    name.span,
                    self.span_from(name.span),
                )
            )
            if not self.accept(K.COMMA):
                break
        if parenthesized:
            self.expect(K.RPAREN, "`,` or `)`")
        if not items:
            raise self.error("a `with` needs at least one resource", start.span)
        body = self.block("this `with`")
        return ast.With(tuple(items), body, self.span_from(start.span))

    def simple_statement(self) -> ast.Stmt:
        token = self.tok
        if (
            token.kind in _CONTINUATION_TOKENS
            and self.previous.kind is K.TERMINATOR
            and self.previous.newline
        ):
            raise self.error(
                f"a line can't start with `{token.text}`",
                token.span,
                "to continue an expression on the next line, end the first line with the operator (D4.6)",
            )
        if (
            token.kind is K.IDENT
            and token.text in _FOREIGN_STATEMENTS
            and self.peek().kind
            not in {
                K.ASSIGN,
                K.LPAREN,
                K.DOT,
                K.LBRACKET,
                K.TERMINATOR,
                K.EOF,
                K.PIPE,
                *COMPOUND_ASSIGN,
            }
        ):
            raise self.error(
                f"`{token.text}` isn't Geode syntax",
                token.span,
                _FOREIGN_STATEMENTS[token.text],
            )
        target = self.expression()
        if self.at(K.ASSIGN):
            self.advance()
            self.check_target(target)
            value = self.expression()
            return ast.Assign(target, value, self.span_from(token.span))
        if self.tok.kind in COMPOUND_ASSIGN:
            op = _TOKEN_TO_BINARY[COMPOUND_ASSIGN[self.advance().kind]]
            self.check_target(target)
            value = self.expression()
            return ast.AugAssign(target, op, value, self.span_from(token.span))
        return ast.ExprStmt(target, self.span_from(token.span))

    def check_target(self, target: ast.Expr) -> None:
        if not isinstance(target, ast.Name | ast.Attribute | ast.Index):
            raise self.error(
                "can't assign to this expression",
                target.span,
                "only a variable, a field (`p.x`) or an index (`xs[0]`) can be assigned to",
            )

    def let_statement(self) -> ast.Let:
        start = self.advance()
        const = start.kind is K.CONST
        name = self.expect_ident("a variable name")
        if not self.at(K.COLON):
            raise self.error(
                f"`{name.text}` needs a type",
                name.span,
                f"types are always written (D8.1): `{start.text} {name.text}: int = ...`",
            )
        self.advance()
        type_ = self.type_expr()
        value: ast.Expr | None = None
        if self.accept(K.ASSIGN):
            value = self.expression()
        return ast.Let(
            name.text, type_, value, const, name.span, self.span_from(start.span)
        )

    def if_statement(self) -> ast.If:
        start = self.advance()
        cond = self.expression()
        then = self.block("this `if`")
        orelse: ast.Block | ast.If | None = None
        if self.at(K.TERMINATOR) and self.tok.newline and self.peek().kind is K.ELSE:
            raise self.error(
                "`else` must be on the same line as the `}` before it",
                self.peek().span,
                "write `} else {` (D4.14)",
            )
        if self.accept(K.ELSE):
            orelse = self.if_statement() if self.at(K.IF) else self.block("this `else`")
        return ast.If(cond, then, orelse, self.span_from(start.span))

    def for_statement(self) -> ast.For:
        start = self.advance()
        var = self.expect_ident("a loop variable")
        if self.at(K.COMMA):
            raise self.error(
                "a `for` loop has one loop variable",
                self.tok.span,
                "there's no tuple unpacking; loop over the items and index them (D6.15)",
            )
        if not self.at(K.COLON):
            raise self.error(
                f"loop variable `{var.text}` needs a type",
                var.span,
                f"write `for {var.text}: int in ...` (D8.5)",
            )
        self.advance()
        var_type = self.type_expr()
        self.expect(K.IN, "`in`")
        iterable = self.expression()
        body = self.block("this `for`")
        return ast.For(
            var.text, var_type, iterable, body, var.span, self.span_from(start.span)
        )

    def match_statement(self) -> ast.Match:
        start = self.advance()
        subject = self.expression()
        named: ast.SubjectName | None = None
        if self.accept(K.AS):
            name = self.expect_ident("a name for the subject")
            if not self.at(K.COLON):
                raise self.error(
                    f"`{name.text}` needs a type",
                    name.span,
                    f"write `match ... as {name.text}: T {{` (D8.1, D14.9)",
                )
            self.advance()
            type_ = self.type_expr()
            named = ast.SubjectName(name.text, type_, self.span_from(name.span))
        self.block_open("this `match`")
        arms: list[ast.MatchArm] = []
        while True:
            self.skip_terminators()
            if self.accept(K.RBRACE):
                break
            arm_start = self.tok.span
            pattern = self.pattern()
            self.expect(K.FAT_ARROW, "`=>`")
            if not self.at(K.LBRACE):
                raise self.error(
                    "the body of a match arm is a block",
                    self.tok.span,
                    "write `Pattern => { ... }` (D14.2)",
                )
            body = self.block("this match arm")
            arms.append(ast.MatchArm(pattern, body, self.span_from(arm_start)))
            if not self.at(K.TERMINATOR, K.RBRACE):
                raise self.error(
                    f"expected a line break after the match arm, found {self.tok.describe()}",
                    self.tok.span,
                    "put each arm on its own line (D14.2)",
                )
        if not arms:
            raise self.error("a `match` needs at least one arm", start.span)
        return ast.Match(subject, named, tuple(arms), self.span_from(start.span))

    def block_open(self, owner: str) -> Token:
        """Check and consume a `{` that opens a block parsed by the caller."""
        token = self.tok
        if (
            token.kind is K.TERMINATOR
            and token.newline
            and self.peek().kind is K.LBRACE
        ):
            raise self.error(
                f"the `{{` of {owner} must be on the same line",
                self.peek().span,
                "a line break before `{` ends the statement (D4.6); move the `{` up",
            )
        if (
            token.kind is K.LBRACE
            and self.previous.kind is not K.TERMINATOR
            and token.span.line != self.previous.span.line
        ):
            raise self.error(
                f"the `{{` of {owner} must be on the same line",
                token.span,
                "move the `{` to the end of the previous line (D4.6)",
            )
        return self.expect(K.LBRACE, f"`{{` to start the body of {owner}")

    # -- declarations ----------------------------------------------------------

    def fn_declaration(self) -> ast.FnDecl:
        start = self.advance()
        if self.at(K.LPAREN):
            raise self.error(
                "anonymous functions aren't allowed (D5.4)",
                start.span,
                "declare a named `fn` at module level and bind state with a partial (D5.5)",
            )
        name = self.expect_ident("a function name")
        params = self.parameter_list(self.param)
        if not self.at(K.ARROW):
            raise self.error(
                f"function `{name.text}` needs a return type",
                self.previous.span,
                "types are always written (D8.1); use `-> Nothing` for a function without a value",
            )
        self.advance()
        ret, raises = self.return_type()
        body = self.block(f"function `{name.text}`")
        return ast.FnDecl(
            name.text,
            tuple(params),
            ret,
            raises,
            body,
            name.span,
            self.span_from(start.span),
        )

    def parameter_list[P: (ast.Param, ast.FnTypeParam)](
        self, parse_one: Callable[[ast.ParamKind], P]
    ) -> list[P]:
        """`( ... )` with the `/` and `*` markers of D5.11."""
        self.expect(K.LPAREN)
        params: list[P] = []
        seen_slash = False
        seen_star: Token | None = None
        while not self.at(K.RPAREN):
            token = self.tok
            if token.kind is K.SLASH:
                if not params or seen_slash or seen_star is not None:
                    raise self.error(
                        "`/` must follow at least one parameter, before any `*`",
                        token.span,
                    )
                self.advance()
                seen_slash = True
                params = [
                    dataclasses.replace(p, kind=ast.ParamKind.POSITIONAL_ONLY)
                    for p in params
                ]
            elif token.kind is K.STAR and self.peek().kind in (K.COMMA, K.RPAREN):
                if seen_star is not None:
                    raise self.error("`*` can appear only once", token.span)
                self.advance()
                seen_star = token
            elif token.kind in (K.STAR, K.POWER):
                raise self.error(
                    "`*args` and `**kwargs` aren't supported",
                    token.span,
                    "a bare `*` marks the keyword-only parameters after it (D5.11, D5.22)",
                )
            else:
                kind = (
                    ast.ParamKind.KEYWORD_ONLY
                    if seen_star is not None
                    else ast.ParamKind.NORMAL
                )
                params.append(parse_one(kind))
            if not self.accept(K.COMMA):
                break
        self.expect(K.RPAREN, "`,` or `)`")
        if seen_star is not None and not any(
            p.kind is ast.ParamKind.KEYWORD_ONLY for p in params
        ):
            raise self.error(
                "a `*` must be followed by at least one parameter", seen_star.span
            )
        return params

    def param(self, kind: ast.ParamKind) -> ast.Param:
        name = self.expect_ident("a parameter name")
        type_: ast.TypeExpr | None = None
        if self.accept(K.COLON):
            type_ = self.type_expr()
        elif name.text != "self":
            raise self.error(
                f"parameter `{name.text}` needs a type",
                name.span,
                f"write `{name.text}: int`; only `self` has no type (D8.1, D15.4)",
            )
        default: ast.Expr | None = None
        if self.accept(K.ASSIGN):
            default = self.expression()
        return ast.Param(name.text, type_, default, kind, self.span_from(name.span))

    def fn_type_param(self, kind: ast.ParamKind) -> ast.FnTypeParam:
        start = self.tok
        if not (start.kind is K.IDENT and self.peek().kind is K.COLON):
            raise self.error(
                "a function type names every parameter",
                start.span,
                "write the parameter with its name, for example `fn(message: str) -> Nothing` (D5.12)",
            )
        self.advance()
        self.advance()
        type_ = self.type_expr()
        has_default = False
        if self.accept(K.ASSIGN):
            if not self.at(K.ELLIPSIS):
                raise self.error(
                    "a function type marks a default with `= ...`, without the value",
                    self.tok.span,
                    f"write `{start.text}: ... = ...` (D5.17)",
                )
            self.advance()
            has_default = True
        return ast.FnTypeParam(
            start.text, type_, kind, has_default, self.span_from(start.span)
        )

    def return_type(self) -> tuple[ast.TypeExpr, tuple[ast.NamedType, ...]]:
        """A return type with an optional `or raises E or F` at the end (D16.3, D16.4)."""
        ret = self.type_expr(allow_raises=True)
        raises: list[ast.NamedType] = []
        if self.at(K.OR) and self.peek().kind is K.RAISES:
            self.advance()
            self.advance()
            while True:
                if self.at(K.RAISES):
                    raise self.error(
                        "`raises` appears only once; list every error after it",
                        self.tok.span,
                        "(D16.4)",
                    )
                error_type = self.type_primary()
                if not isinstance(error_type, ast.NamedType):
                    raise self.error(
                        "only error types can follow `raises`",
                        error_type.span,
                        "every type after `raises` is an error type (D16.4)",
                    )
                raises.append(error_type)
                if not self.accept(K.OR):
                    break
        elif self.at(K.RAISES):
            raise self.error(
                "`raises` follows the return type",
                self.tok.span,
                "write `-> int or raises ParseError`, or `-> Nothing or raises ParseError` (D16.4)",
            )
        return ret, tuple(raises)

    def struct_declaration(self, const_token: Token | None = None) -> ast.StructDecl:
        start = self.advance() if const_token is None else const_token
        if const_token is not None:
            self.advance()
        name = self.expect_ident("a struct name")
        base: ast.NamedType | None = None
        if self.accept(K.EXTENDS):
            base_type = self.type_primary()
            if not isinstance(base_type, ast.NamedType):
                raise self.error(
                    "a struct extends a struct or a class, written by name",
                    base_type.span,
                )
            base = base_type
            if self.at(K.COMMA):
                raise self.error(
                    "a struct extends at most one base",
                    self.tok.span,
                    "there's no multiple inheritance (D15.9)",
                )
        self.block_open(f"struct `{name.text}`")
        fields: list[ast.Field] = []
        methods: list[ast.FnDecl] = []
        while True:
            self.skip_terminators()
            if self.accept(K.RBRACE):
                break
            if self.at(K.FN):
                methods.append(self.fn_declaration())
            else:
                if self.at(K.CONST):
                    raise self.error(
                        "a single field can't be `const`",
                        self.tok.span,
                        f"immutability is declared on the whole struct: `const struct {name.text} {{ ... }}` (D15.24)",
                    )
                field_name = self.expect_ident("a field name or `fn`")
                if not self.at(K.COLON):
                    raise self.error(
                        f"field `{field_name.text}` needs a type",
                        field_name.span,
                        f"write `{field_name.text}: float` (D15.2)",
                    )
                self.advance()
                type_ = self.type_expr()
                default: ast.Expr | None = None
                if self.accept(K.ASSIGN):
                    default = self.expression()
                fields.append(
                    ast.Field(
                        field_name.text, type_, default, self.span_from(field_name.span)
                    )
                )
            if not self.at(K.TERMINATOR, K.RBRACE):
                raise self.error(
                    f"expected a line break, found {self.tok.describe()}",
                    self.tok.span,
                    "declare one field per line (D15.2)",
                )
        return ast.StructDecl(
            name.text,
            base,
            const_token is not None,
            tuple(fields),
            tuple(methods),
            name.span,
            self.span_from(start.span),
        )

    def type_alias(self) -> ast.TypeAlias:
        start = self.advance()
        name = self.expect_ident("a type name")
        self.expect(K.ASSIGN, "`=`")
        type_ = self.type_expr()
        return ast.TypeAlias(name.text, type_, name.span, self.span_from(start.span))

    def use_statement(self) -> ast.Use:
        """`use a.b.c [as d]` or `use a.b.(c, d as e, self)` (D18.1 to D18.7)."""
        start = self.advance()
        parts = [self.expect_member("a module name").text]
        while self.accept(K.DOT):
            if self.at(K.STAR):
                raise self.error(
                    "there are no glob imports",
                    self.tok.span,
                    "write out every name, for example `use a.b.(c, d)` (D18.7)",
                )
            if self.at(K.LPAREN):
                return self.use_group(tuple(parts), start)
            parts.append(self.expect_member("a name after `.`").text)
        alias: str | None = None
        if self.accept(K.AS):
            alias = self.expect_ident("a name after `as`").text
        item = ast.UseItem(tuple(parts), alias, False, self.span_from(start.span))
        return ast.Use((item,), self.span_from(start.span))

    def use_group(self, parent: tuple[str, ...], start: Token) -> ast.Use:
        self.advance()
        items: list[ast.UseItem] = []
        while not self.at(K.RPAREN):
            name = self.expect_member("a name in the group")
            if self.at(K.DOT):
                raise self.error(
                    "an item in a `use` group is a single name",
                    self.tok.span,
                    "write a separate `use` for a deeper path (D18.22)",
                )
            alias: str | None = None
            if self.accept(K.AS):
                alias = self.expect_ident("a name after `as`").text
            if name.text == "self":
                # `self` binds the module itself (D18.5).
                items.append(
                    ast.UseItem(parent, alias, True, self.span_from(name.span))
                )
            else:
                items.append(
                    ast.UseItem(
                        (*parent, name.text), alias, False, self.span_from(name.span)
                    )
                )
            if not self.accept(K.COMMA):
                break
        self.expect(K.RPAREN, "`,` or `)`")
        if not items:
            raise self.error(
                "a `use` group needs at least one name", self.previous.span
            )
        return ast.Use(tuple(items), self.span_from(start.span))

    # -- types -------------------------------------------------------------

    def type_expr(self, allow_raises: bool = False) -> ast.TypeExpr:
        """A type; `or` makes a union (D8.4). It stops before `or raises` in a return type."""
        first = self.type_primary()
        if self.at(K.PIPE):
            raise self.error(
                "`|` isn't used in types",
                self.tok.span,
                "write a union with `or`: `int or str` (D8.4)",
            )
        if not self.at(K.OR):
            return first
        options = [first]
        while self.at(K.OR):
            if self.peek().kind is K.RAISES:
                if allow_raises:
                    break
                raise self.error(
                    "`raises` is only allowed in return types and function types",
                    self.peek().span,
                    "(D16.4)",
                )
            self.advance()
            options.append(self.type_primary())
        if len(options) == 1:
            return first
        return ast.UnionType(tuple(options), first.span.to(options[-1].span))

    def type_primary(self) -> ast.TypeExpr:
        token = self.tok
        if token.kind is K.PIPE:
            raise self.error(
                "`|` isn't used in types",
                token.span,
                "write a union with `or`: `int or str` (D8.4)",
            )
        if token.kind is K.FN:
            self.advance()
            params = self.parameter_list(self.fn_type_param)
            self.expect(K.ARROW, "`->` and the return type")
            ret, raises = self.return_type()
            return ast.FnType(tuple(params), ret, raises, self.span_from(token.span))
        if token.kind is K.LPAREN:
            self.advance()
            inner = self.type_expr()
            self.expect(K.RPAREN)
            return inner
        if token.kind is not K.IDENT:
            raise self.unexpected("a type")
        self.advance()
        parts = [token.text]
        while self.at(K.DOT):
            self.advance()
            parts.append(self.expect_member("a name after `.`").text)
        named = ast.NamedType(tuple(parts), self.span_from(token.span))
        if not self.at(K.LBRACKET):
            return named
        self.advance()
        args: list[ast.TypeExpr] = []
        while not self.at(K.RBRACKET):
            args.append(self.type_expr())
            if not self.accept(K.COMMA):
                break
        self.expect(K.RBRACKET, "`,` or `]`")
        if not args:
            raise self.error(
                f"`{named.name}[]` needs at least one type argument",
                self.span_from(token.span),
            )
        return ast.GenericType(named, tuple(args), self.span_from(token.span))

    # -- patterns ------------------------------------------------------------

    def pattern(self) -> ast.Pattern:
        """Patterns of D14.4 to D14.8."""
        token = self.tok
        match token.kind:
            case K.INT | K.FLOAT | K.STRING:
                self.advance()
                assert token.value is not None
                return ast.LiteralPattern(token.value, token.span)
            case K.TRUE | K.FALSE:
                self.advance()
                return ast.LiteralPattern(token.kind is K.TRUE, token.span)
            case K.MINUS if self.peek().kind in (K.INT, K.FLOAT):
                self.advance()
                number = self.advance()
                value = number.value
                assert isinstance(value, int | float)
                return ast.LiteralPattern(-value, self.span_from(token.span))
            case K.LET:
                self.advance()
                name = self.expect_ident("a name to bind")
                self.no_typed_capture()
                return ast.CapturePattern(name.text, self.span_from(token.span))
            case K.IDENT:
                pass
            case _:
                raise self.unexpected("a pattern")
        self.advance()
        value: ast.Name | ast.Attribute = ast.Name(token.text, token.span)
        parts = [token.text]
        while self.accept(K.DOT):
            member = self.expect_member("a name after `.`")
            parts.append(member.text)
            value = ast.Attribute(value, member.text, self.span_from(token.span))
        self.no_typed_capture()
        if not self.at(K.LPAREN):
            if len(parts) == 1 and token.text == "_":
                return ast.WildcardPattern(token.span)
            if len(parts) == 1 and token.text == "Nothing":
                return ast.NothingPattern(token.span)
            return ast.ValuePattern(value, self.span_from(token.span))
        cls = ast.NamedType(tuple(parts), self.span_from(token.span))
        self.advance()
        fields: list[ast.FieldPattern] = []
        while not self.at(K.RPAREN):
            start = self.tok
            if start.kind is K.LET:
                self.advance()
                field = self.expect_ident("a field name")
                bound = field.text
                if self.accept(K.AS):
                    bound = self.expect_ident("a name after `as`").text
                self.no_typed_capture()
                capture = ast.CapturePattern(bound, self.span_from(start.span))
                fields.append(
                    ast.FieldPattern(field.text, capture, self.span_from(start.span))
                )
            elif self.is_member_name(start) and self.peek().kind is K.ASSIGN:
                self.advance()
                self.advance()
                sub = self.pattern()
                fields.append(
                    ast.FieldPattern(start.text, sub, self.span_from(start.span))
                )
            else:
                raise self.error(
                    "class patterns match fields by name",
                    start.span,
                    "write `field=pattern`, `let field` or `let field as name`, for example `Circle(let r)` (D14.7)",
                )
            if not self.accept(K.COMMA):
                break
        self.expect(K.RPAREN, "`,` or `)`")
        return ast.ClassPattern(cls, tuple(fields), self.span_from(token.span))

    def no_typed_capture(self) -> None:
        if self.at(K.COLON):
            raise self.error(
                "pattern bindings don't have a type",
                self.tok.span,
                "the pattern already names the type (D8.6); remove the annotation",
            )

    # -- expressions ---------------------------------------------------------

    def expression(self) -> ast.Expr:
        return self.or_expr()

    def or_expr(self) -> ast.Expr:
        left = self.and_expr()
        while self.at(K.OR):
            self.advance()
            right = self.and_expr()
            left = ast.Logic(ast.LogicOp.OR, left, right, left.span.to(right.span))
        return left

    def and_expr(self) -> ast.Expr:
        left = self.not_expr()
        while self.at(K.AND):
            self.advance()
            right = self.not_expr()
            left = ast.Logic(ast.LogicOp.AND, left, right, left.span.to(right.span))
        return left

    def not_expr(self) -> ast.Expr:
        if self.at(K.NOT):
            start = self.advance()
            operand = self.not_expr()
            return ast.UnaryOp(
                ast.UnaryOpKind.NOT, operand, start.span.to(operand.span)
            )
        return self.comparison()

    def comparison_op(self) -> ast.CompareOp | str | None:
        """The comparison at the current token: a `CompareOp`, "is", or None."""
        kind = self.tok.kind
        if kind in _COMPARISONS:
            return _COMPARISONS[kind]
        if kind is K.NOT and self.peek().kind is K.IN:
            return ast.CompareOp.NOT_IN
        if kind is K.IS:
            return "is"
        return None

    def absence(self) -> ast.Expr:
        """`??` and `!!`, grouping from the right (D12.16, D12.19)."""
        left = self.binary(0)
        if self.at(K.DEFAULT, K.EXPECT):
            op = (
                ast.AbsenceOpKind.DEFAULT
                if self.advance().kind is K.DEFAULT
                else ast.AbsenceOpKind.EXPECT
            )
            right = self.absence()
            return ast.AbsenceOp(op, left, right, left.span.to(right.span))
        return left

    def comparison(self) -> ast.Expr:
        left = self.absence()
        op = self.comparison_op()
        if op is None:
            return left
        self.advance()
        result: ast.Expr
        if op == "is":
            negated = self.accept(K.NOT) is not None
            type_ = self.type_primary()
            result = ast.TypeTest(left, type_, negated, left.span.to(type_.span))
        else:
            assert isinstance(op, ast.CompareOp)
            if op is ast.CompareOp.NOT_IN:
                self.advance()
            right = self.absence()
            result = ast.Compare(op, left, right, left.span.to(right.span))
        if self.comparison_op() is not None:
            raise self.error(
                "comparisons can't be chained",
                self.tok.span,
                "combine them with `and`, for example `a < b and b < c` (D10.11)",
            )
        return result

    def binary(self, level: int) -> ast.Expr:
        if level == len(_BINARY_LEVELS):
            return self.unary()
        ops = _BINARY_LEVELS[level]
        left = self.binary(level + 1)
        while self.tok.kind in ops:
            token = self.advance()
            if token.kind is K.AMP and self.at(K.AMP):
                raise self.error(
                    "`&&` is not an operator",
                    token.span.to(self.tok.span),
                    "use `and` (D4.8)",
                )
            right = self.binary(level + 1)
            left = ast.BinOp(ops[token.kind], left, right, left.span.to(right.span))
        return left

    def unary(self) -> ast.Expr:
        token = self.tok
        if token.kind is K.MINUS:
            self.advance()
            operand = self.unary()
            return ast.UnaryOp(
                ast.UnaryOpKind.NEG, operand, token.span.to(operand.span)
            )
        if token.kind is K.TILDE:
            self.advance()
            operand = self.unary()
            return ast.UnaryOp(
                ast.UnaryOpKind.INVERT, operand, token.span.to(operand.span)
            )
        if token.kind is K.PLUS:
            raise self.error(
                "there's no unary `+` (D10.22)", token.span, "remove the `+`"
            )
        return self.power()

    def power(self) -> ast.Expr:
        base = self.postfix()
        if self.at(K.POWER):
            self.advance()
            exponent = self.unary()
            return ast.BinOp(
                ast.BinaryOp.POW, base, exponent, base.span.to(exponent.span)
            )
        return base

    def postfix(self) -> ast.Expr:
        expr = self.primary()
        while True:
            token = self.tok
            if token.kind is K.LPAREN:
                args = self.arguments(K.LPAREN, K.RPAREN)
                expr = ast.Call(expr, args, self.span_from(expr.span))
            elif token.kind is K.LBRACKET:
                expr = self.index(expr)
            elif token.kind is K.DOT:
                self.advance()
                name = self.expect_member("a name after `.`")
                expr = ast.Attribute(expr, name.text, self.span_from(expr.span))
            elif token.kind is K.PIPE and not self.pipe_closes:
                expr = self.partial(expr)
            else:
                return expr

    def partial(self, func: ast.Expr) -> ast.Partial:
        opening = self.tok
        closing_next = self.peek()
        spaced_before = opening.span.start > self.previous.span.end
        if closing_next.kind is K.PIPE:
            spaced = spaced_before or closing_next.span.end < self.peek(2).span.start
            if spaced and self.peek(2).kind in _EXPR_START:
                raise self.error(
                    "`||` is not an operator",
                    opening.span.to(closing_next.span),
                    "use `or` (D4.8)",
                )
            raise self.error(
                "a partial needs at least one argument",
                opening.span.to(closing_next.span),
                "`f||` is the same as `f`; remove the `||` (D9.2)",
            )
        spaced_after = closing_next.span.start > opening.span.end
        if spaced_before and spaced_after:
            raise self.error(
                "`|` is not an operator (D10.1)",
                opening.span,
                "`|` is only used for partials; for bitwise or use `geode.std.ops.bit_or`",
            )
        args = self.arguments(K.PIPE, K.PIPE)
        if self.tok.kind in (K.IDENT, K.INT, K.FLOAT, K.STRING, K.TRUE, K.FALSE) and (
            self.tok.span.line == self.previous.span.line
        ):
            raise self.error(
                f"unexpected {self.tok.describe()} after a partial",
                self.tok.span,
                "a partial inside a partial needs parentheses: `f|(g|y|)|` (D9.3)",
            )
        return ast.Partial(func, args, self.span_from(func.span))

    def arguments(
        self, open_kind: TokenKind, close_kind: TokenKind
    ) -> tuple[ast.Arg, ...]:
        """Arguments of a call `( ... )` or a partial `| ... |`, with keyword arguments."""
        self.expect(open_kind)
        saved = self.pipe_closes
        self.pipe_closes = close_kind is K.PIPE
        try:
            args: list[ast.Arg] = []
            seen_keywords: set[str] = set()
            while not self.at(close_kind):
                start = self.tok
                if self.is_member_name(start) and self.peek().kind is K.ASSIGN:
                    self.advance()
                    self.advance()
                    value = self.expression()
                    if start.text in seen_keywords:
                        raise self.error(
                            f"keyword argument `{start.text}` is given twice",
                            start.span,
                        )
                    seen_keywords.add(start.text)
                    args.append(ast.Arg(start.text, value, self.span_from(start.span)))
                else:
                    value = self.expression()
                    if seen_keywords:
                        raise self.error(
                            "positional arguments must come before keyword arguments",
                            value.span,
                        )
                    args.append(ast.Arg(None, value, value.span))
                if not self.accept(K.COMMA):
                    break
            if not self.at(close_kind):
                if close_kind is K.PIPE:
                    if self.at(K.ASSIGN, K.WALRUS, K.BANG):
                        raise self.unexpected("`,` or `|`")
                    raise self.error(
                        f"expected `,` or `|` to close the partial, found {self.tok.describe()}",
                        self.tok.span,
                        "`|` is only used for partials (D10.1); for bitwise or use `geode.std.ops.bit_or`",
                    )
                raise self.unexpected(f"`,` or `{close_kind.value}`")
            self.advance()
            return tuple(args)
        finally:
            self.pipe_closes = saved

    def index(self, obj: ast.Expr) -> ast.Index:
        self.advance()
        saved = self.pipe_closes
        self.pipe_closes = False
        try:
            items: list[ast.Expr | ast.Slice] = []
            while not self.at(K.RBRACKET):
                items.append(self.index_item())
                if not self.accept(K.COMMA):
                    break
            if not items:
                raise self.error("an index needs a value", self.tok.span)
            self.expect(K.RBRACKET, "`,` or `]`")
        finally:
            self.pipe_closes = saved
        return ast.Index(obj, tuple(items), self.span_from(obj.span))

    def index_item(self) -> ast.Expr | ast.Slice:
        start = self.tok.span
        lower: ast.Expr | None = None
        if not self.at(K.COLON):
            lower = self.expression()
            if not self.at(K.COLON):
                return lower
        self.advance()
        upper: ast.Expr | None = None
        step: ast.Expr | None = None
        if not self.at(K.COLON, K.RBRACKET, K.COMMA):
            upper = self.expression()
        if self.accept(K.COLON) and not self.at(K.RBRACKET, K.COMMA):
            step = self.expression()
        return ast.Slice(lower, upper, step, self.span_from(start))

    def primary(self) -> ast.Expr:
        token = self.tok
        match token.kind:
            case K.INT:
                self.advance()
                assert isinstance(token.value, int)
                return ast.IntLit(token.value, token.span)
            case K.FLOAT:
                self.advance()
                assert isinstance(token.value, float)
                return ast.FloatLit(token.value, token.span)
            case K.STRING:
                self.advance()
                assert isinstance(token.value, str)
                return ast.StrLit(token.value, token.span)
            case K.TRUE | K.FALSE:
                self.advance()
                return ast.BoolLit(token.kind is K.TRUE, token.span)
            case K.IDENT:
                self.advance()
                return ast.Name(token.text, token.span)
            case K.LPAREN:
                self.advance()
                saved = self.pipe_closes
                self.pipe_closes = False
                try:
                    inner = self.expression()
                    if self.at(K.COMMA):
                        raise self.error(
                            "there's no tuple syntax with `( )`",
                            self.tok.span,
                            "collections use `[ ]`; declare the type as `Tuple[...]` (D7.1)",
                        )
                    self.expect(K.RPAREN, "`)`")
                finally:
                    self.pipe_closes = saved
                return inner
            case K.LBRACKET:
                return self.collection()
            case K.FN:
                raise self.error(
                    "anonymous functions aren't allowed (D5.4)",
                    token.span,
                    "declare a named `fn` at module level and bind state with a partial (D5.5)",
                )
            case K.IF | K.MATCH | K.LOOP | K.FOR | K.LBRACE:
                what = "a block" if token.kind is K.LBRACE else f"`{token.text}`"
                raise self.error(
                    f"{what} is a statement and doesn't produce a value (D5.2)",
                    token.span,
                    "choose the value in a function and return it: `let label: str = pick_label(big)` (D6.10)",
                )
            case K.PIPE:
                raise self.error(
                    "`|` is not an operator (D10.1)",
                    token.span,
                    "`|` is only used for partials, as in `f|x|`",
                )
            case _:
                raise self.unexpected("an expression")

    def collection(self) -> ast.ListLit | ast.MapLit:
        start = self.advance()
        saved = self.pipe_closes
        self.pipe_closes = False
        try:
            if self.accept(K.RBRACKET):
                return ast.ListLit((), self.span_from(start.span))
            if self.at(K.COLON) and self.peek().kind is K.RBRACKET:
                self.advance()
                self.advance()
                return ast.MapLit((), self.span_from(start.span))
            first = self.expression()
            if self.accept(K.COLON):
                entries = [
                    ast.MapEntry(first, self.expression(), self.span_from(first.span))
                ]
                while self.accept(K.COMMA):
                    if self.at(K.RBRACKET):
                        break
                    key = self.expression()
                    self.expect(K.COLON, "`:` in a mapping literal")
                    entries.append(
                        ast.MapEntry(key, self.expression(), self.span_from(key.span))
                    )
                self.expect(K.RBRACKET, "`,` or `]`")
                return ast.MapLit(tuple(entries), self.span_from(start.span))
            elements = [first]
            while self.accept(K.COMMA):
                if self.at(K.RBRACKET):
                    break
                elements.append(self.expression())
                if self.at(K.COLON):
                    raise self.error(
                        "a collection literal can't mix elements and `key: value` pairs",
                        self.tok.span,
                    )
            self.expect(K.RBRACKET, "`,` or `]`")
            return ast.ListLit(tuple(elements), self.span_from(start.span))
        finally:
            self.pipe_closes = saved
