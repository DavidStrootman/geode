"""Parameter rules (D5.10 to D5.21, D5.45, D6.13) and other new checks."""

import pytest

from tests.helpers import assert_clean, error, errors


def test_defaults_come_last():
    # D5.10
    diagnostic = error("fn f(a: int = 1, b: int) -> int {\n    return a\n}")
    assert (
        diagnostic.message
        == "parameter `b` needs a default, because `a` before it has one"
    )
    assert_clean("fn f(a: int = 1, *, b: int) -> int {\n    return a + b\n}")


@pytest.mark.parametrize(
    "default", ["1", "-1", "2.5", '"text"', "True", "[]", "[1]", "LIMIT", "len(NAMES)"]
)
def test_any_expression_is_a_default(default):
    # D5.20: defaults are expressions, evaluated on every call.
    type_ = "List[int]" if default.startswith("[") else "int or float or str or bool"
    program = f"const LIMIT: int = 3\nconst NAMES: List[str] = []\nfn f(x: {type_} = {default}) -> Nothing {{\n    return\n}}"
    assert_clean(program)


def test_default_cant_refer_to_parameters_or_fields():
    # D5.21
    assert (
        error("fn f(a: int, b: int = a + 1) -> int {\n    return b\n}").message
        == "a default can't refer to the parameter `a`"
    )
    assert (
        error("struct P {\n    a: int\n    b: int = a\n}").message
        == "a default can't refer to the field `a`"
    )


def test_missing_is_gone():
    # D5.13 to D5.16 are superseded: `MISSING` and `Missing` are ordinary undefined names now.
    assert (
        error("fn f(x: List[int] or Missing = []) -> int {\n    return 1\n}").message
        == "unknown type `Missing`"
    )
    assert error("let m: int = MISSING").message == "`MISSING` is not defined"


def test_known_calls_are_checked():
    # D5.45, D6.13
    fn = "fn f(a: int, /, b: int, *, c: int = 0) -> int {\n    return a\n}\n"
    assert {d.message for d in errors(fn + "print(f(1, 2, 3))")} == {
        "`f` takes 2 positional argument(s), but 3 were given"
    }
    assert "parameter `a` of `f` is positional-only" in {
        d.message for d in errors(fn + "print(f(a=1, b=2))")
    }
    assert {d.message for d in errors(fn + "print(f(1))")} == {
        "`f` is missing the argument(s) `b`"
    }
    assert {d.message for d in errors(fn + "print(f(1, b=2, d=4))")} == {
        "`f` has no parameter `d`"
    }
    assert_clean(fn + "print(f(1, b=2, c=3))\nlet g: fn(b: int) -> int = f|1|")


def test_struct_missing_field_before_running():
    assert (
        error("struct P {\n    x: int\n}\nlet p: P = P()").message
        == "creating `P` needs the field(s) `x`"
    )


def test_equality_of_known_kinds():
    # D10.15, D10.32
    assert error('print(1 == "1")').message == "can't compare a number with `str`"
    assert error("print(True == 1)").message == "can't compare `bool` with a number"
    assert (
        error('let x: int = 1\nprint(x != "a")').message
        == "can't compare a number with `str`"
    )
    assert_clean(
        "print(1 == 1.0)\nlet a: List[int] = [1]\nlet b: List[int] = [1]\nprint(a == b)"
    )
    found = error(
        "struct A {\n    x: int\n}\nstruct B {\n    x: int\n}\nlet a: A = A(x=1)\nlet b: B = B(x=1)\nprint(a == b)"
    )
    assert found.hint is not None and "D15.19" in found.hint


def test_is_with_a_value():
    # D10.13, D10.33
    diagnostic = error("let a: int = 1\nlet b: int = 2\nprint(a is b)")
    assert diagnostic.message == "`is` needs a type on the right"
    assert diagnostic.hint is not None and "geode.std.same" in diagnostic.hint


def test_dunder_methods():
    # D15.21 to D15.23
    assert (
        error(
            "struct P {\n    x: int\n    fn __add__(self, o: P) -> P {\n        return o\n    }\n}"
        ).message
        == "`__add__` isn't supported yet"
    )
    assert error(
        "struct P {\n    x: int\n    fn __eq__(self, o: int) -> bool {\n        return True\n    }\n}"
    ).message.startswith("`__eq__` of `P` must take")
    assert_clean(
        "struct P {\n    x: int\n    fn __eq__(self, other: P) -> bool {\n        return self.x == other.x\n    }\n}"
    )
