"""Return-path analysis (D5.7, D5.9, D5.25, D5.26, D14.8) and unreachable code (D4.11)."""

import pytest

from tests.helpers import assert_clean, error, errors, warnings

SHAPES = """
struct Circle {
    r: float
}
struct Rect {
    w: float
    h: float
}
type Shape = Circle or Rect
"""


def test_function_without_return_is_an_error():
    # D5.7
    diagnostic = error("fn g(a: bool) -> int {\n    if a { return 1 }\n}")
    assert diagnostic.message == "function `g` can reach its end without `return`"


def test_nothing_function_needs_bare_return():
    # D5.7
    diagnostic = error('fn h() -> Nothing {\n    print("x")\n}')
    assert diagnostic.message == "function `h` can reach its end without `return`"
    assert diagnostic.hint is not None and "bare `return`" in diagnostic.hint


def test_return_need_not_be_last():
    # D5.7: an if/else whose branches all return counts.
    assert_clean("fn f(a: bool) -> int {\n    if a { return 1 } else { return 2 }\n}")
    assert_clean(
        "fn f(a: bool) -> int {\n    if a { return 1 } else if not a { return 2 } else { return 3 }\n}"
    )


def test_if_without_else_does_not_cover_every_path():
    # D5.9
    assert errors(
        "fn f(a: bool) -> int {\n    if a { return 1 } else if not a { return 2 }\n}"
    )


def test_exhaustive_match_over_union_covers_every_path():
    # D5.9, D14.8
    assert_clean(
        SHAPES
        + """
fn area(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 3.14 * r * r }
        Rect(let w, let h) => { return w * h }
    }
}
"""
    )


def test_non_exhaustive_match_does_not_cover_every_path():
    found = errors(
        SHAPES
        + """
fn area(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 3.14 * r * r }
    }
}
"""
    )
    assert found[0].message == "this `match` isn't exhaustive: `Rect` isn't covered"


def test_refutable_sub_pattern_is_not_exhaustive():
    assert errors(
        SHAPES
        + """
fn area(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return r }
        Rect(w=1.0, let h) => { return h }
    }
}
"""
    )


@pytest.mark.parametrize(
    ("param", "arms"),
    [
        ("b: bool", "True => { return 1 }\n        False => { return 0 }"),
        (
            "s: str or Nothing",
            "Nothing => { return 0 }\n        str(t) => { return 1 }",
        ),
        ("x: int", "_ => { return 1 }"),
        ("x: int", "let n => { return n }"),
    ],
)
def test_other_exhaustive_matches(param, arms):
    if "str(t)" in arms:
        # `str` isn't a case of the subject type, so this one isn't known to be exhaustive.
        assert errors(
            f"fn f({param}) -> int {{\n    match {param.split(':')[0]} {{\n        {arms}\n    }}\n}}"
        )
        return
    assert_clean(
        f"fn f({param}) -> int {{\n    match {param.split(':')[0]} {{\n        {arms}\n    }}\n}}"
    )


def test_catch_all_with_assert_never():
    # D5.25, D12.10
    assert_clean(
        SHAPES
        + """
fn perimeter(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 2 * 3.14 * r }
        Rect(let w, let h) => { return 2 * (w + h) }
        let other => { assert_never(other) }
    }
}
"""
    )


def test_call_to_noreturn_function_ends_path():
    # D5.25
    assert_clean(
        """
        fn fail(message: str) -> NoReturn or raises ValueError {
            raise ValueError(message)
        }
        fn pick(a: bool) -> int {
            if a { return 1 }
            fail("no")
        }
        """
    )


def test_noreturn_function_is_exempt():
    # D5.7
    assert_clean(
        "use sys\nfn fail(message: str) -> NoReturn {\n    print(message)\n    sys.exit(1)\n}"
    )


def test_raise_ends_path():
    # D16.1
    assert_clean('fn f() -> int or raises ValueError {\n    raise ValueError("x")\n}')


def test_endless_loop_ends_path():
    # D5.26
    assert_clean("fn f() -> int {\n    loop {\n        return 1\n    }\n}")
    assert errors("fn f() -> int {\n    loop {\n        break\n    }\n}")


def test_break_in_nested_loop_does_not_leave_outer_loop():
    assert_clean(
        "fn f() -> int {\n    loop {\n        for x: int in [1] { break }\n        return 1\n    }\n}"
    )


def test_for_loop_may_not_run():
    assert errors("fn f() -> int {\n    for x: int in [1] { return x }\n}")


def test_unreachable_after_return():
    # D4.11
    found = warnings(
        "fn f() -> int {\n    return\n    compute()\n}\nfn compute() -> int {\n    return 1\n}"
    )
    assert [d.message for d in found] == ["unreachable code"]
    assert found[0].span is not None and found[0].span.line == 3


@pytest.mark.parametrize(
    "stmt",
    ["break", "continue", 'raise ValueError("x")'],
)
def test_unreachable_after_other_exits(stmt):
    # D11.7
    found = warnings(f"for x: int in [1] {{\n    {stmt}\n    print(x)\n}}")
    assert [d.message for d in found] == ["unreachable code"]


def test_unreachable_after_endless_loop_and_full_if():
    assert [d.message for d in warnings("loop { }\nprint(1)")] == ["unreachable code"]
    found = warnings(
        "fn f(a: bool) -> int {\n    if a { return 1 } else { return 2 }\n    return 3\n}"
    )
    assert [d.message for d in found] == ["unreachable code"]


def test_unreachable_reported_once_per_block():
    found = warnings("fn f() -> int {\n    return 1\n    print(1)\n    print(2)\n}")
    assert len(found) == 1
