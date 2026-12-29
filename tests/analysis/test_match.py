"""Match subjects and exhaustiveness (D14.9 to D14.15, D14.26)."""

import pytest

from geode import GeodeTypeError, run_source
from tests.helpers import assert_clean, dedent, error, run

SHAPES = """
struct Circle {
    r: float
}
struct Rect {
    w: float
    h: float
}
type Shape = Circle or Rect
fn shape_at(x: int) -> Shape {
    if x > 0 { return Circle(r=1.0) }
    return Rect(w=1.0, h=2.0)
}
"""


def test_subject_name_and_type():
    # D14.9
    program = (
        SHAPES
        + """
match shape_at(1) as shape: Shape {
    Circle(r=0.0) => { print("empty") }
    Circle() => { print(shape) }
    Rect() => { print("rect") }
}
"""
    )
    assert run(program) == "Circle(r=1.0)\n"


def test_subject_name_scope_and_shadowing():
    # D14.9, D13.4, D13.7
    assert (
        error(
            SHAPES + "match shape_at(1) as s: Shape {\n    _ => { }\n}\nprint(s)"
        ).message
        == "`s` is not defined here"
    )
    program = (
        SHAPES
        + "fn f() -> Nothing {\n    let s: int = 1\n    match shape_at(1) as s: Shape {\n        _ => { }\n    }\n    return\n}"
    )
    assert "shadows" in error(program).message
    assert error("match 1 as n {\n    _ => { }\n}").message == "`n` needs a type"


def test_subject_type_is_checked_at_runtime():
    # D14.9, D8.18
    with pytest.raises(GeodeTypeError, match="`kind` is declared as `str`"):
        run_source(
            dedent('use json\nmatch json.loads("1") as kind: str {\n    _ => { }\n}'),
            "test.geo",
            on_warning=None,
        )


def test_typed_captures_stay_an_error():
    assert (
        error("match 1 {\n    let n: int => { }\n}").message
        == "pattern bindings don't have a type"
    )


@pytest.mark.parametrize(
    "subject",
    [
        "let s: Shape = shape_at(1)\nmatch s",  # a variable's written type
        "fn f(s: Shape) -> Nothing {\n    match s",  # a parameter
        "match shape_at(1)",  # a Geode function's return type
        "struct Holder {\n    s: Shape\n}\nlet h: Holder = Holder(s=shape_at(1))\nmatch h.s",  # a struct field
    ],
)
def test_subject_type_known_before_running(subject):
    # D14.11
    arms = " {\n    Circle(let r) => { print(r) }\n    Rect() => { print(0) }\n}"
    program = SHAPES + subject + arms
    if subject.startswith("fn"):
        program += "\n    return\n}"
    assert_clean(program)


def test_missing_case_is_named():
    # D14.10
    diagnostic = error(SHAPES + "match shape_at(1) {\n    Circle() => { }\n}")
    assert diagnostic.message == "this `match` isn't exhaustive: `Rect` isn't covered"
    diagnostic = error("let b: bool = True\nmatch b {\n    True => { }\n}")
    assert diagnostic.message == "this `match` isn't exhaustive: `False` isn't covered"
    diagnostic = error(
        SHAPES
        + "let s: Shape or Nothing = shape_at(1)\nmatch s {\n    Circle() => { }\n}"
    )
    assert (
        diagnostic.message
        == "this `match` isn't exhaustive: `Nothing` and `Rect` aren't covered"
    )


def test_parts_that_can_fail_dont_cover():
    # D14.12
    diagnostic = error(
        SHAPES + "match shape_at(1) {\n    Circle(r=0.0) => { }\n    Rect() => { }\n}"
    )
    assert diagnostic.message == "this `match` isn't exhaustive: `Circle` isn't covered"
    assert_clean(
        SHAPES
        + "match shape_at(1) {\n    Circle(r=0.0) => { }\n    Circle(let r) => { print(r) }\n    Rect(let w, let h) => { print(w + h) }\n}"
    )


def test_open_types_need_a_catch_all():
    # D14.11
    diagnostic = error("let n: int = 1\nmatch n {\n    1 => { }\n}")
    assert (
        diagnostic.message
        == "this `match` isn't exhaustive: `int` values need a `_` or `let` arm"
    )
    assert_clean(
        "let n: int = 1\nmatch n {\n    1 => { }\n    let other => { print(other) }\n}"
    )


def test_builtin_types_in_a_union():
    # D14.26
    assert_clean(
        "let v: int or str = 1\nmatch v {\n    int() => { }\n    str() => { }\n}"
    )


def test_base_class_pattern_covers_subtypes():
    program = 'struct User {\n    name: str\n}\nstruct Admin extends User {\n}\nlet u: User or Admin = Admin(name="a")\nmatch u {\n    User() => { }\n}'
    assert_clean(program)


def test_unknown_subject_needs_as_or_catch_all():
    # D14.13
    diagnostic = error('use json\nmatch json.loads("1") {\n    1 => { }\n}')
    assert (
        diagnostic.message
        == "the type of this `match` subject isn't known before running"
    )
    assert diagnostic.hint is not None and "as value: T" in diagnostic.hint
    assert_clean('use json\nmatch json.loads("1") {\n    1 => { }\n    _ => { }\n}')
    assert_clean(
        'use json\nmatch json.loads("true") as flag: bool {\n    True => { }\n    False => { }\n}'
    )


def test_absent_subject_isnt_compared():
    # D14.15
    program = 'fn f() -> str or Nothing {\n    return\n}\nmatch f() {\n    "a" => { print(1) }\n    Nothing => { print(2) }\n    let other => { print(other) }\n}'
    assert run(program) == "2\n"
