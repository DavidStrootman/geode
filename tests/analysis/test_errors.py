"""Static checks for errors and cleanup (D16)."""

import pytest

from tests.helpers import assert_clean, error, errors, warnings

PARSE_ERROR = """
struct ParseError extends Exception {
    text: str
}
"""


def test_listed_raise_is_clean():
    # D16.3
    assert_clean(
        PARSE_ERROR
        + "fn f(t: str) -> int or raises ParseError {\n    raise ParseError(text=t)\n}"
    )


def test_unlisted_raise_is_an_error():
    diagnostic = error(
        PARSE_ERROR + "fn f(t: str) -> int {\n    raise ParseError(text=t)\n}"
    )
    assert (
        diagnostic.message
        == "`f` raises `ParseError`, which isn't listed after `raises`"
    )
    assert diagnostic.hint is not None and "or raises ParseError" in diagnostic.hint


def test_propagated_errors_need_no_listing():
    # D16.3: errors from calls aren't listed.
    assert_clean(
        PARSE_ERROR
        + "fn parse(t: str) -> int or raises ParseError {\n    raise ParseError(text=t)\n}\n"
        + "fn load(t: str) -> int {\n    return parse(t)\n}"
    )


def test_subclass_is_covered_by_listed_base():
    # D16.25
    assert_clean(
        PARSE_ERROR
        + "fn f(t: str) -> int or raises Exception {\n    raise ParseError(text=t)\n}"
    )
    assert_clean('fn f() -> int or raises Exception {\n    raise ValueError("x")\n}')
    assert errors('fn f() -> int or raises ValueError {\n    raise Exception("x")\n}')


def test_listed_but_never_raised_is_an_error():
    # D16.20
    diagnostic = error("fn f() -> int or raises KeyError {\n    return 1\n}")
    assert (
        diagnostic.message == "`f` lists `KeyError` after `raises`, but never raises it"
    )


def test_non_error_type_after_raises():
    # D16.4
    assert (
        error("fn f() -> int or raises str {\n    return 1\n}").message
        == "`str` isn't an error type"
    )


def test_noreturn_with_raises():
    # D16.5
    assert_clean(
        "fn fail(m: str) -> NoReturn or raises RuntimeError {\n    raise RuntimeError(m)\n}"
    )


def test_raise_must_be_known():
    # D16.24
    diagnostic = error("fn f(x: int) -> int {\n    raise x\n}")
    assert diagnostic.message == "Geode can't tell which error this raises"
    assert_clean("fn f(e: ValueError) -> int or raises ValueError {\n    raise e\n}")


def test_locally_caught_raise_needs_no_listing():
    # D16.26
    assert_clean(
        'fn f() -> int {\n    try {\n        raise ValueError("x")\n    } catch _: ValueError {\n        return 0\n    }\n}'
    )


def test_reraise_must_be_listed():
    # D16.11
    body = "    try {\n        raise ParseError(text=t)\n    } catch err: ParseError {\n        raise err\n    }\n}"
    program = PARSE_ERROR + "fn f(t: str) -> int {\n" + body
    assert (
        error(program).message
        == "`f` raises `ParseError`, which isn't listed after `raises`"
    )
    assert_clean(PARSE_ERROR + "fn f(t: str) -> int or raises ParseError {\n" + body)


def test_catch_needs_error_type():
    # D16.8, D16.27
    assert (
        error("try {\n    print(1)\n} catch e: int {\n}").message
        == "a `catch` type must be an error type"
    )


def test_catch_with_union_alias_and_match():
    # D16.8, D16.9, D14.8: the match inside is exhaustive over the clause's types.
    assert_clean(
        PARSE_ERROR
        + """
type InputError = ParseError or ValueError
fn parse(t: str) -> int or raises ParseError {
    raise ParseError(text=t)
}
fn describe(t: str) -> str {
    try {
        return str(parse(t))
    } catch err: InputError {
        match err {
            ParseError(let text) => { return text }
            ValueError() => { return "bad value" }
        }
    }
}
"""
    )


def test_catch_binding_scope():
    # D16.9
    found = errors(
        "try {\n    print(1)\n} catch err: ValueError {\n    print(err)\n}\nprint(err)"
    )
    assert found[0].message == "`err` is not defined here"


def test_unreachable_catch_warns():
    # D16.12
    found = warnings(
        "try {\n    print(1)\n} catch e: Exception {\n} catch e2: ValueError {\n}"
    )
    assert [d.message for d in found] == ["this `catch` can never run"]
    assert not warnings(
        "try {\n    print(1)\n} catch e: ValueError {\n} catch e2: Exception {\n}"
    )


def test_try_flow():
    # D5.26
    assert_clean(
        "fn f() -> int {\n    try {\n        return 1\n    } catch _: ValueError {\n        return 2\n    }\n}"
    )
    assert errors(
        "fn f() -> int {\n    try {\n        return 1\n    } catch _: ValueError {\n        print(2)\n    }\n}"
    )


def test_with_flow_and_scope():
    # D5.26, D16.15
    assert_clean(
        "use typing.TextIO\nfn f(p: str) -> str {\n    with f: TextIO = open(p) {\n        return f.read()\n    }\n}"
    )
    found = errors('use typing.TextIO\nwith f: TextIO = open("x") {\n}\nprint(f)')
    assert found[0].message == "`f` is not defined here"


@pytest.mark.parametrize(
    "program",
    [
        'print(open("x").read())',
        'open("x")',
        'use io.TextIOBase\nlet f: TextIOBase = open("x")\nprint(f.read())',
        'use sqlite3\nlet c: sqlite3.Connection = sqlite3.connect("db")\nc.close()',
        'use sqlite3.(connect, Connection)\nlet c: Connection = connect("db")\nc.close()',
    ],
)
def test_resource_without_with_warns(program):
    # D16.18, D16.29
    found = warnings(program)
    assert found and "never closed" in found[0].message
    assert found[0].hint is not None and "with" in found[0].hint


@pytest.mark.parametrize(
    "program",
    [
        'use typing.TextIO\nwith f: TextIO = open("x") {\n    print(f.read())\n}',
        'use io.TextIOBase\nfn g() -> TextIOBase {\n    return open("x")\n}',
        'use io.TextIOBase\nfn g() -> TextIOBase {\n    let f: TextIOBase = open("x")\n    return f\n}',
        'use io.TextIOBase\nlet files: List[TextIOBase] = [open("x")]',
        'print(open("x"))',
        'use contextlib.closing\nuse typing.TextIO\nwith f: TextIO = closing(open("x")) {\n}',
    ],
)
def test_resource_handled_does_not_warn(program):
    assert not warnings(program)
