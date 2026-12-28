"""Lexer tests: tokens, literals, terminators and comments (phase 1)."""

import pytest

from geode.lexer import TokenKind as K
from tests.helpers import kinds, lex_error, tokens


def test_tokens_carry_location():
    first, second = tokens("let\n  x")[:2]
    assert (first.span.line, first.span.column, first.span.start, first.span.end) == (
        1,
        1,
        0,
        3,
    )
    assert (second.span.line, second.span.column, second.span.start) == (2, 3, 6)
    assert first.span.file == "test.geo"


def test_identifiers_and_keywords():
    assert kinds("let const fn x _y self while") == [
        K.LET,
        K.CONST,
        K.FN,
        K.IDENT,
        K.IDENT,
        K.IDENT,
        K.IDENT,
        K.TERMINATOR,
        K.EOF,
    ]


def test_unicode_identifiers():
    token = tokens("größe")[0]
    assert token.kind is K.IDENT and token.text == "größe"


def test_extends_is_a_keyword():
    assert kinds("struct A extends B")[:4] == [K.STRUCT, K.IDENT, K.EXTENDS, K.IDENT]


def test_booleans_are_capitalized_keywords():
    assert kinds("True False true")[:3] == [K.TRUE, K.FALSE, K.IDENT]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("42", 42),
        ("1_000_000", 1_000_000),
        ("0xFF", 255),
        ("0o17", 15),
        ("0b1010", 10),
        ("0", 0),
    ],
)
def test_integer_literals(text, value):
    token = tokens(text)[0]
    assert token.kind is K.INT and token.value == value


@pytest.mark.parametrize(
    ("text", "value"),
    [("1.5", 1.5), ("1.5e-3", 1.5e-3), ("2e10", 2e10), ("1_0.2_5", 10.25)],
)
def test_float_literals(text, value):
    token = tokens(text)[0]
    assert token.kind is K.FLOAT and token.value == value


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("007", "integers can't start with `0`"),
        ("1__0", "`_` in a number must be between two digits"),
        ("10_", "`_` in a number must be between two digits"),
        ("0x", "expected digits"),
        ("1.", "a float needs a digit after `.`"),
        (".5", "a float needs a digit before `.`"),
        ("12abc", "invalid number"),
    ],
)
def test_bad_numbers(text, message):
    assert message in lex_error(text).message


def test_strings_and_escapes():
    token = tokens(r'"a\n\t\r\\\"\u{1F600}\0"')[0]
    assert token.kind is K.STRING
    assert token.value == 'a\n\t\r\\"\U0001f600\0'


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (r'"\d"', "unknown escape `\\d`"),
        ('"abc', "unterminated string"),
        ('"ab\nc"', "unterminated string"),
        (r'"\x41"', "unknown escape `\\x`"),
        (r'"\a"', "unknown escape `\\a`"),
        (r'"\u{}"', "`\\u` needs 1 to 6 hex digits"),
        ("'a'", "strings use double quotes"),
    ],
)
def test_bad_strings(text, message):
    assert message in lex_error(text).message


@pytest.mark.parametrize(
    "line",
    [
        "x",
        "42",
        "1.5",
        '"s"',
        "True",
        "False",
        "f()",
        "xs[0]",
        "{ }",
        "return",
        "break",
        "continue",
        "f|x|",
    ],
)
def test_terminator_after_line_ending_tokens(line):
    # D4.5: a line break after these tokens ends the statement.
    result = kinds(line + "\nnext")
    index = result.index(K.IDENT, len(result) - 3)
    assert result[index - 1] is K.TERMINATOR


@pytest.mark.parametrize(
    "line", ["x +", "x =", "fn f() ->", "a and", "f(", "[", "x.", "let x:", "if x {"]
)
def test_no_terminator_after_other_tokens(line):
    result = kinds(line + "\ny")
    assert K.TERMINATOR not in result[: result.index(K.EOF) - 2]


def test_terminator_at_end_of_file():
    # D4.15
    assert kinds("x") == [K.IDENT, K.TERMINATOR, K.EOF]
    assert kinds("x +") == [K.IDENT, K.PLUS, K.EOF]


def test_terminator_is_marked_as_newline():
    token = tokens("x\ny")[1]
    assert token.kind is K.TERMINATOR and token.newline


def test_newlines_ignored_inside_parens_and_brackets():
    # D4.7
    assert K.TERMINATOR not in kinds("f(a,\n b\n)")[:-2]
    assert K.TERMINATOR not in kinds("[1,\n 2\n]")[:-2]


def test_newlines_count_inside_braces_inside_parens():
    result = kinds("(\n{\nx\n}\n)")
    assert result.count(K.TERMINATOR) >= 1


def test_newlines_ignored_inside_open_partial():
    # D4.10
    result = kinds('log|"a",\n "b"\n|\nx')
    assert result == [
        K.IDENT,
        K.PIPE,
        K.STRING,
        K.COMMA,
        K.STRING,
        K.PIPE,
        K.TERMINATOR,
        K.IDENT,
        K.TERMINATOR,
        K.EOF,
    ]


def test_nested_partial_in_parens_tracks_pipes():
    # D4.10, D9.3: inside parentheses a `|` opens a new partial.
    result = kinds("f|(g|y|)|\nz")
    assert result[:9] == [
        K.IDENT,
        K.PIPE,
        K.LPAREN,
        K.IDENT,
        K.PIPE,
        K.IDENT,
        K.PIPE,
        K.RPAREN,
        K.PIPE,
    ]
    assert result[9] is K.TERMINATOR


def test_semicolon_is_a_separator():
    # D4.3
    result = tokens("x = 1; y = 2;")
    separators = [t for t in result if t.kind is K.TERMINATOR]
    assert [t.text for t in separators] == [";", ";"]
    assert not separators[0].newline


def test_trailing_semicolon_adds_no_extra_terminator():
    assert kinds("x;\ny") == [K.IDENT, K.TERMINATOR, K.IDENT, K.TERMINATOR, K.EOF]


def test_double_pipe_is_two_tokens():
    # D4.8, D9.2: `||` is never one token.
    assert kinds("f||")[:3] == [K.IDENT, K.PIPE, K.PIPE]


def test_pipe_is_one_token_kind():
    # D9: opening and closing `|` share one kind.
    assert {t.kind for t in tokens("f|x|") if t.text == "|"} == {K.PIPE}


def test_line_comments_are_skipped():
    # D4.9
    assert kinds("x // comment\ny") == [
        K.IDENT,
        K.TERMINATOR,
        K.IDENT,
        K.TERMINATOR,
        K.EOF,
    ]


def test_block_comments_are_skipped_and_nest():
    # D4.12, D4.13
    assert kinds("x /* a /* b */ c */ y") == [K.IDENT, K.IDENT, K.TERMINATOR, K.EOF]


def test_multiline_block_comment_ends_the_line():
    assert kinds("x /* a\n b */ y") == [
        K.IDENT,
        K.TERMINATOR,
        K.IDENT,
        K.TERMINATOR,
        K.EOF,
    ]


def test_unclosed_block_comment_points_at_outer_opening():
    # D4.13: `/* outer /* inner */ ...` reports the outer `/*`.
    diagnostic = lex_error("x\n/* outer /* inner */ more\n")
    assert diagnostic.message == "unclosed block comment"
    assert diagnostic.span is not None
    assert (diagnostic.span.line, diagnostic.span.column) == (2, 1)
    assert diagnostic.hint is not None and "2:10" in diagnostic.hint


def test_unclosed_nested_block_comment_points_at_inner_opening():
    diagnostic = lex_error("/* a\n /* b")
    assert diagnostic.span is not None
    assert (diagnostic.span.line, diagnostic.span.column) == (2, 2)


def test_glob_path_in_comment_opens_nested_comment():
    # The `/*` in `src/*.geo` opens a nested comment (D4.13).
    diagnostic = lex_error("/* see src/*.geo */\nlet x: int = 1\n")
    assert diagnostic.span is not None and diagnostic.span.column == 1
    assert diagnostic.hint is not None and "1:11" in diagnostic.hint


def test_bitwise_operators():
    # D10.8
    assert kinds("a & b ^ c << d >> e ~f")[:-2] == [
        K.IDENT,
        K.AMP,
        K.IDENT,
        K.CARET,
        K.IDENT,
        K.SHIFT_LEFT,
        K.IDENT,
        K.SHIFT_RIGHT,
        K.IDENT,
        K.TILDE,
        K.IDENT,
    ]


def test_operators_longest_match():
    assert kinds("**= ** * -> => := == = <= <<=")[:-1] == [
        K.POWER_ASSIGN,
        K.POWER,
        K.STAR,
        K.ARROW,
        K.FAT_ARROW,
        K.WALRUS,
        K.EQ,
        K.ASSIGN,
        K.LE,
        K.SHIFT_LEFT_ASSIGN,
    ]


def test_errors_report_file_line_and_column():
    diagnostic = lex_error("let x: int = 1\nlet y: str = $")
    assert diagnostic.format().startswith(
        "test.geo:2:14: error: unexpected character `$`"
    )
