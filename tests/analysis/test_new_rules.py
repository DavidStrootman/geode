"""Static checks for absence operators, unset, const structs, interop helpers, patterns and NoReturn types."""

import pytest

from tests.helpers import assert_clean, error, errors, warnings

OPTIONAL = "fn get() -> str or Nothing {\n    return\n}\n"


def test_default_and_expect_parse_with_their_precedence():
    # D12.16, D12.19
    from geode.parser import ast
    from tests.helpers import parse_module

    stmt = parse_module("let x: int = a ?? b ?? 0 + 1 == c")
    assert isinstance(stmt.body[0], ast.Let)
    value = stmt.body[0].value
    assert isinstance(value, ast.Compare)  # `==` binds loosest
    left = value.left
    assert isinstance(left, ast.AbsenceOp) and isinstance(
        left.right, ast.AbsenceOp
    )  # right-associative
    assert isinstance(left.right.right, ast.BinOp)  # `+` binds tighter


def test_default_warns_when_left_cant_be_absent():
    # D12.16
    found = warnings("let x: int = 1\nprint(x ?? 2)")
    assert [d.message for d in found] == [
        "the left side of `??` can't be absent, so the default is never used"
    ]
    assert not warnings(OPTIONAL + 'print(get() ?? "x")')


def test_expect_message_must_be_a_string():
    # D12.17
    assert (
        error(OPTIONAL + "print(get() !! 3)").message
        == "the message after `!!` must be a `str`"
    )
    assert_clean(OPTIONAL + 'print(get() !! "needed")')


def test_absent_error_needs_no_listing():
    # D12.18
    assert_clean(OPTIONAL + 'fn f() -> str {\n    return get() !! "needed"\n}')


def test_python_none_only_as_python_argument():
    # D12.20
    assert_clean("use geode.std.py.none\nprint(sorted([2, 1], key=none))")
    assert error(
        "use geode.std.py.none\nlet x: str or Nothing = none"
    ).message.startswith("`none` may only be passed")
    program = "use geode.std.py.none\nfn f(x: str or Nothing) -> Nothing {\n    return\n}\nf(none)"
    assert error(program).message.startswith("`none` may only be passed")
    assert error(
        "use geode.std.py.none\nfn f() -> str or Nothing {\n    return none\n}"
    ).message.startswith("`none`")


def test_unset_needs_nothing_in_the_type():
    # D12.21, D12.22
    assert_clean('let x: str or Nothing = "a"\nunset x')
    assert (
        error('let x: str = "a"\nunset x').message
        == "can't `unset` `x`: its type doesn't include `Nothing`"
    )
    struct = 'struct U {\n    nick: str or Nothing\n    name: str\n}\nlet u: U = U(nick="n", name="m")\n'
    assert_clean(struct + "unset u.nick")
    assert (
        error(struct + "unset u.name").message
        == "can't `unset` field `name`: its type doesn't include `Nothing`"
    )
    assert_clean('let d: Dict[str, int or Nothing] = ["a": 1]\nunset d["a"]')
    assert (
        "doesn't include `Nothing`"
        in error('let d: Dict[str, int] = ["a": 1]\nunset d["a"]').message
    )
    assert (
        error("unset f()").message
        == "`unset` needs a variable, a field or a mapping entry"
    )


def test_del_and_from_import_are_reserved():
    # D12.23, D16.22
    diagnostic = error("del x")
    assert diagnostic.message == "`del` isn't part of Geode"
    assert (
        diagnostic.hint is not None
        and "unset" in diagnostic.hint
        and ".pop()" in diagnostic.hint
    )
    diagnostic = error("from os import path")
    assert diagnostic.hint is not None and "use x.y" in diagnostic.hint
    assert error("let from: int = 1").message.startswith("`from` is a keyword")


def test_raise_from_needs_an_error():
    # D16.21
    program = 'struct E extends Exception {\n}\nfn f() -> int or raises E {\n    try {\n        return int("x")\n    } catch err: ValueError {\n        raise E() from err\n    }\n}'
    assert_clean(program)
    assert (
        error(
            'fn f() -> int or raises ValueError {\n    raise ValueError("x") from 3\n}'
        ).message
        == "the cause after `from` must be an error"
    )


CONST = "const struct Point {\n    x: float\n    y: float = 0.0\n}\n"


def test_const_struct_rules():
    # D15.23 to D15.27
    assert_clean(CONST + "let seen: Set[Point] = [Point(x=1.0)]")
    assert (
        error(CONST + "let p: Point = Point(x=1.0)\np.x = 2.0").message
        == "can't assign field `x`: `Point` is a const struct"
    )
    assert (
        error("struct P {\n    const x: int\n}").message
        == "a single field can't be `const`"
    )
    assert (
        error("struct A {\n    x: int\n}\nconst struct B extends A {\n}").message
        == "const struct `B` can only extend another const struct"
    )
    assert (
        error(CONST + "struct B extends Point {\n}").message
        == "struct `B` can't extend the const struct `Point`"
    )
    assert (
        error("const struct E extends Exception {\n}").message
        == "an error struct can't be const"
    )
    found = error(
        "const struct P {\n    x: int\n    fn __eq__(self, other: P) -> bool {\n        return True\n    }\n}"
    )
    assert found.message == "a const struct can't define `__eq__`"
    assert_clean(CONST + "const struct Line extends Point {\n    z: float = 0.0\n}")


@pytest.mark.parametrize(
    ("field_type", "ok"),
    [
        ("int", True),
        ("str or Nothing", True),
        ("Tuple[int, str]", True),
        ("Point", True),
        ("List[int]", False),
        ("Set[int]", False),
        ("Dict[str, int]", False),
        ("Plain", False),
        ("fn(x: int) -> int", False),
    ],
)
def test_const_struct_field_types(field_type, ok):
    # D15.29
    program = (
        CONST
        + f"struct Plain {{\n    x: int\n}}\nconst struct Holder {{\n    value: {field_type}\n}}"
    )
    if ok:
        assert_clean(program)
    else:
        assert (
            error(program).message
            == "field `value` of const struct `Holder` has a type that isn't hashable"
        )


def test_python_class_field_in_const_struct_warns():
    # D15.30
    found = warnings("use pathlib.Path\nconst struct P {\n    p: Path\n}")
    assert found and "may not be hashable" in found[0].message
    # D15.29: `bytes` isn't a Geode type, so it counts as a Python class here.
    assert warnings("use builtins.bytes\nconst struct P {\n    b: bytes\n}")


def test_unchecked_rules():
    # D8.20, D8.21
    assert_clean(
        "use typing.TextIO\nuse sys\nuse geode.std.py.unchecked\nlet out: TextIO = unchecked(sys.stdout)"
    )
    assert (
        error("use geode.std.py.unchecked\nlet x: int = unchecked(1)").message
        == "`unchecked` isn't needed for a Geode type"
    )
    assert error(
        "use geode.std.py.unchecked\nlet xs: List[int] = [unchecked(1)]"
    ).message.startswith("`unchecked(...)` must be the value")
    struct = "struct P {\n    x: int\n}\n"
    assert (
        error(
            struct + "use geode.std.py.unchecked\nlet p: P = P(x=unchecked(1))"
        ).message
        == "`unchecked` isn't needed for a Geode type"
    )


def test_any_is_not_allowed():
    # D8.22
    for program in [
        "let x: Any = 1",
        "use typing.Any\nlet x: Any = 1",
        "fn f(x: List[Any]) -> Nothing {\n    return\n}",
    ]:
        assert error(program).message == "`Any` isn't allowed as a type"


def test_value_and_capture_patterns():
    # D14.4 to D14.8
    assert_clean(
        "let QUIT: int = 12\nmatch 1 {\n    QUIT => { }\n    0 => { }\n    let other => { print(other) }\n}"
    )
    assert (
        error("match 1 {\n    nope => { }\n    _ => { }\n}").message
        == "`nope` is not defined"
    )
    shape = "struct C {\n    r: float\n}\n"
    assert (
        error(shape + "match C(r=1.0) {\n    C(let z) => { }\n    _ => { }\n}").message
        == "struct `C` has no field `z`"
    )
    assert (
        error(
            shape + "match C(r=1.0) {\n    C(let r, let r) => { }\n    _ => { }\n}"
        ).message
        == "field `r` appears twice in this pattern"
    )


def test_noreturn_from_types_only():
    # D5.22, D5.23
    typed = "use sys\nconst exit: fn(status: int, /) -> NoReturn = sys.exit\nfn f() -> int {\n    exit(1)\n}"
    assert_clean(typed)
    direct = "use sys\nfn f() -> int {\n    sys.exit(1)\n}"
    assert (
        errors(direct)[0].message == "function `f` can reach its end without `return`"
    )
    param = "fn f(stop: fn() -> NoReturn) -> int {\n    stop()\n}"
    assert_clean(param)


def test_keywords_as_member_names():
    # D17.5
    assert_clean(
        "use types.SimpleNamespace\nlet e: SimpleNamespace = SimpleNamespace(type=1, match=2)\nprint(e.type + e.match)"
    )
    assert error("let type: int = 1").message.startswith("`type` is a keyword")
