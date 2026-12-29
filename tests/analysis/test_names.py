"""Name resolution and scope rules (D13), placement and declaration checks."""

import pytest

from tests.helpers import assert_clean, error, errors


def test_redeclaration_in_function_is_an_error():
    # D13.4
    diagnostic = error(
        """
        fn f() -> int {
            let sum: int = 0
            let sum: int = 1
            return sum
        }
        """
    )
    assert diagnostic.message == "`sum` is already declared at 2:9"
    assert diagnostic.hint is not None and "D13.4" in diagnostic.hint


@pytest.mark.parametrize(
    "body",
    [
        "let x: int = 0\n    if True { let x: int = 1 }",
        "let s: int = 0\n    for s: int in [1] { }",
        "if True { let y: int = 0; for y: int in [1] { } }",
        "let r: int = 0\n    match 1 { let r => { } }",
    ],
)
def test_shadowing_in_function_is_an_error(body):
    # D13.4: locals, loop variables and pattern bindings.
    found = errors(f"fn f(p: int) -> Nothing {{\n    {body}\n    return\n}}")
    assert any("shadows" in d.message for d in found), [d.message for d in found]


def test_parameter_can_not_be_shadowed():
    found = errors("fn f(x: int) -> int {\n    let x: int = 1\n    return x\n}")
    assert found[0].message.startswith("`x` shadows the parameter `x`")


def test_sibling_blocks_may_reuse_names():
    # D13.5
    assert_clean(
        """
        let scores: List[int] = [1, 2]
        fn describe(big: bool) -> Nothing {
            if big { let word: str = "large"; print(word) } else { let word: str = "small"; print(word) }
            for s: int in scores { print(s) }
            for s: int in scores { print(s * 2) }
            return
        }
        """
    )


def test_shadowing_module_names_and_builtins_is_allowed():
    # D13.6
    assert_clean(
        """
        let count: int = 1
        fn f() -> int {
            let count: int = 2
            let len: int = 3
            return count + len
        }
        """
    )


def test_use_after_block_is_an_error():
    # D13.7
    diagnostic = error(
        """
        fn f() -> int {
            if True { let x: int = 1 }
            return x
        }
        """
    )
    assert diagnostic.message == "`x` is not defined here"
    assert (
        diagnostic.hint is not None
        and "block that has ended (D13.7)" in diagnostic.hint
    )


def test_reassigning_const_is_an_error():
    # D13.3
    diagnostic = error("const LIMITS: List[int] = [1]\nLIMITS = [2]")
    assert diagnostic.message == "can't assign to const `LIMITS`"


def test_mutating_const_object_is_allowed():
    assert_clean("const LIMITS: List[int] = [1]\nLIMITS.append(2)")


def test_reassigning_loop_variable_is_an_error():
    # D13.11
    diagnostic = error("for s: int in [1] { s = 0 }")
    assert diagnostic.message == "can't assign to loop variable `s`"
    assert diagnostic.hint == "loop variables are const (D13.11)"


def test_two_functions_with_one_name():
    # D13.8
    diagnostic = error(
        "fn g() -> int {\n    return 1\n}\nfn g() -> int {\n    return 2\n}"
    )
    assert diagnostic.message == "two functions are named `g`"


def test_module_level_duplicate_declarations():
    assert (
        error("let a: int = 1\nlet a: int = 2").message
        == "`a` is already declared at module level"
    )
    assert (
        error("struct a {\n}\nfn a() -> Nothing {\n    return\n}").message
        == "`a` is already declared at module level"
    )


def test_nested_function_is_an_error():
    # D5.6
    diagnostic = error(
        "fn outer() -> Nothing {\n    fn inner() -> Nothing { return }\n    return\n}"
    )
    assert diagnostic.message == "functions can't be nested (D5.6)"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "if True { fn f() -> Nothing { return } }",
            "functions are declared at module level",
        ),
        (
            "if True { struct S {\n} }",
            "`struct` declarations are only allowed at module level",
        ),
        (
            "if True { type T = int }",
            "`type` declarations are only allowed at module level",
        ),
        ("if True { use math }", "`use` is only allowed at module level"),
    ],
)
def test_declarations_only_at_module_level(text, message):
    # D5.27
    assert error(text).message.startswith(message)


def test_hoisting_of_functions_and_structs():
    # D5.27
    assert_clean(
        """
        print(later(1))
        let p: P = P(x=1)
        fn later(x: int) -> int {
            return x
        }
        struct P {
            x: int
        }
        """
    )


def test_module_variable_used_before_declaration():
    diagnostic = error("print(x)\nlet x: int = 1")
    assert diagnostic.message == "`x` is used before its declaration"


def test_functions_see_all_module_names():
    assert_clean("fn f() -> int {\n    return x\n}\nlet x: int = 1")


def test_undefined_name():
    assert error("print(nope)").message == "`nope` is not defined"


def test_assignment_to_undeclared_name():
    # D6.14
    diagnostic = error("x = 1")
    assert diagnostic.message == "`x` isn't declared"
    assert diagnostic.hint is not None and "let x" in diagnostic.hint


def test_function_cannot_reassign_module_variable():
    # D6.16
    diagnostic = error(
        "let total: int = 0\nfn add() -> Nothing {\n    total += 1\n    return\n}"
    )
    assert (
        diagnostic.message
        == "a function can't reassign the module-level variable `total`"
    )


def test_function_can_mutate_module_object():
    assert_clean(
        "let xs: List[int] = []\nfn add() -> Nothing {\n    xs.append(1)\n    return\n}"
    )


def test_cannot_assign_to_function_or_self():
    assert (
        error("fn f() -> int {\n    return 1\n}\nf = 2").message
        == "can't assign to function `f`"
    )
    found = errors(
        "struct P {\n    x: int\n    fn reset(self) -> Nothing {\n        self = 1\n        return\n    }\n}"
    )
    assert found[0].message == "can't assign to self `self`"


def test_const_needs_a_value():
    # D6.17
    assert error("const x: int or Nothing").message == "const `x` needs a value"


def test_declaration_without_value_needs_nothing():
    # D6.8, D6.9
    diagnostic = error("let label: str")
    assert diagnostic.message == "`label` needs a value"
    assert_clean("let cached: str or Nothing")
    assert_clean("type MaybeStr = str or Nothing\nlet cached: MaybeStr")


def test_nothing_is_not_a_value():
    # D12.1, D19.8
    diagnostic = error("let x: str or Nothing = Nothing")
    assert diagnostic.message == "`Nothing` is a type, not a value"
    assert error("let x: int = List").message == "`List` is a type, not a value"


def test_there_is_no_none_literal():
    # D12.2
    diagnostic = error("let x: str or Nothing = None")
    assert diagnostic.hint is not None and "D12.2" in diagnostic.hint


def test_lowercase_true_hint():
    assert (
        error("let x: bool = true").hint
        == "booleans are written `True` and `False` (D17.1)"
    )


def test_noreturn_only_as_return_type():
    # D12.12
    assert (
        error("let x: NoReturn or int = 1").message
        == "`NoReturn` is only allowed as a return type"
    )
    diagnostic = error("fn stop() -> Never {\n    raise ValueError()\n}")
    assert diagnostic.hint == "write `-> NoReturn` (D12.12)"


def test_type_checks_in_annotations():
    # D8.8, D8.9, D9.9
    assert (
        error("let xs: list = []").hint
        == "collection types are capitalized: `List[...]` (D8.9)"
    )
    assert error("let f: Partial = g").message == "there's no `Partial` type"
    assert error("let f: Callable = g").message == "there's no `Callable` type"
    assert error("let x: Foo = 1").message == "unknown type `Foo`"
    assert error("let xs: List = []").message == "`List` needs type arguments"
    assert (
        error("let xs: List[int, str] = []").message
        == "`List` takes 1 type argument, not 2"
    )
    assert error("let x: int[str] = 1").message == "`int` doesn't take type arguments"
    assert (
        error("fn f() -> int {\n    return 1\n}\nlet x: f = 1").message
        == "`f` is a function, not a type"
    )


def test_imported_types_are_accepted():
    assert_clean(
        "use pathlib\nlet p: pathlib.Path = pathlib.Path('.')".replace("'", '"')
    )


def test_struct_positional_arguments_are_errors():
    # D15.3
    diagnostic = error(
        "struct Point {\n    x: float\n    y: float\n}\nlet p: Point = Point(3.0, 4.0)"
    )
    assert diagnostic.message == "creating struct `Point` needs keyword arguments"
    assert (
        diagnostic.hint
        == "structs are created with keywords only: `Point(x=..., y=...)` (D15.3)"
    )


def test_struct_partial_positional_is_error():
    assert (
        error("struct P {\n    x: float\n}\nlet f: fn() -> P = P|1.0|").message
        == "a partial of struct `P` needs keyword arguments"
    )


def test_struct_unknown_field():
    messages = {
        d.message for d in errors("struct P {\n    x: float\n}\nlet p: P = P(z=1.0)")
    }
    assert messages == {
        "struct `P` has no field `z`",
        "creating `P` needs the field(s) `x`",
    }


def test_self_rules():
    # D15.4, D5.23
    assert (
        error("fn f(self) -> Nothing {\n    return\n}").message
        == "`self` is only allowed as the first parameter of a method"
    )
    found = errors(
        "struct P {\n    fn m(x: int, self) -> Nothing {\n        return\n    }\n}"
    )
    assert {d.message for d in found} >= {
        "`self` must be the first parameter of a method"
    }
    found = errors("struct P {\n    fn m() -> Nothing {\n        return\n    }\n}")
    assert found[0].message == "method `m` must take `self` as its first parameter"


def test_duplicate_struct_members():
    found = errors(
        "struct P {\n    x: int\n    x: int\n    fn x(self) -> int {\n        return 1\n    }\n}"
    )
    assert [d.message for d in found] == [
        "struct `P` already has a field `x`",
        "struct `P` already has a member `x`",
    ]


def test_bare_struct_name_in_pattern_is_an_error():
    # D14.8
    diagnostic = error(
        "struct Circle {\n    r: float\n}\nmatch 1 {\n    Circle => { }\n    _ => { }\n}"
    )
    assert diagnostic.message == "`Circle` is a type, not a value"
    assert (
        diagnostic.hint
        == "to match the type, write `Circle()`; to bind the value, write `let name` (D14.8)"
    )


def test_break_outside_loop():
    # D4.22
    assert error("break").message == "`break` outside a loop"
    assert (
        error("fn f() -> Nothing {\n    continue\n}").message
        == "`continue` outside a loop"
    )


def test_return_outside_function():
    assert error("return").message == "`return` outside a function"


def test_only_calls_are_statements():
    # D4.23
    diagnostic = error("let x: int = 1\nx + 1")
    assert diagnostic.message == "this expression has no effect"
    assert error("let x: int = 1\nx == 2").hint is not None


def test_return_checked_against_return_type():
    # D5.24
    assert (
        "can't return a value" in error("fn f() -> Nothing {\n    return 1\n}").message
    )
    assert (
        "a bare `return` returns absence"
        in error("fn f() -> int {\n    return\n}").message
    )
    assert "can't return" in error("fn f() -> NoReturn {\n    return\n}").message
    assert_clean("fn f() -> int or Nothing {\n    return\n}")


def test_inheritance_checks():
    # D15.9, D15.18
    assert error("struct A extends nope {\n}").message == "unknown base `nope`"
    assert error(
        "fn f() -> Nothing {\n    return\n}\nstruct A extends f {\n}"
    ).message.startswith("`f` is a function")
    assert error("struct A extends B {\n}\nstruct B extends A {\n}").message.endswith(
        "inherits from itself"
    )
    found = errors("struct A {\n    x: int\n}\nstruct B extends A {\n    x: int\n}")
    assert found[0].message == "field `x` is already declared in base `A`"
    assert_clean("struct E extends ValueError {\n    code: int\n}")


def test_inherited_fields_in_constructor_and_patterns():
    assert_clean(
        """
        struct A {
            x: int
        }
        struct B extends A {
            y: int
        }
        let b: B = B(x=1, y=2)
        match b {
            B(let x, let y) => { print(x + y) }
            _ => { }
        }
        """
    )


def test_super_only_in_methods():
    # D15.13
    assert (
        error("fn f() -> Nothing {\n    super()\n    return\n}").message
        == "`super()` only works inside a method (D15.13)"
    )


def test_bare_block_has_its_own_scope():
    # D4.21
    assert_clean(
        "{\n    let x: int = 1\n    print(x)\n}\n{\n    let x: int = 2\n    print(x)\n}"
    )
    assert (
        error("{\n    let x: int = 1\n}\nprint(x)").message == "`x` is not defined here"
    )


def test_top_level_blocks_cannot_shadow_module_names():
    # D13.12
    diagnostic = error("let x: int = 1\nif True {\n    let x: int = 2\n}")
    assert diagnostic.message.startswith("`x` shadows the module-level variable")
    assert_clean("if True { let y: int = 1 } else { let y: int = 2 }")


def test_left_out_builtins():
    # D19.1
    for name in ("isinstance", "getattr", "eval", "globals"):
        assert error(f"print({name})").message == f"`{name}` is not defined"
    assert_clean("print(len([1]), sorted([2, 1]), abs(-1), round(2.5), repr(1))")
    # D19.3, D19.4, D19.9: other Python builtins come through `use builtins.x`.
    assert (
        error("print(hex(255))").hint
        == "`hex` isn't a Geode builtin; write `use builtins.hex` (D19.4, D19.9)"
    )
    assert (
        error("print(isinstance(1, int))").hint
        == "use a type test: `x is Circle` (D10.13)"
    )
    assert (
        error("print(id(1))").hint
        == "for identity, use `geode.std.same(a, b)` (D10.14)"
    )
    assert error("print(pow(2, 3))").hint == "use the `**` operator (D19.3)"
    assert error("print(eval)").hint == "Geode leaves `eval` out on purpose (D19.3)"
    assert error("raise LookupError()").hint is not None
    assert_clean("use builtins.(hex, LookupError)\nprint(hex(255))")
