"""Interpreter tests: evaluation with plain Python values (phase 3)."""

import functools

import pytest

from geode import GeodeRuntimeError, GeodeTypeError, run_source
from tests.helpers import dedent, errors, run, run_lines


def module(text: str):
    return run_source(dedent(text), "test.geo", on_warning=None)


def runtime_error(text: str) -> GeodeRuntimeError:
    with pytest.raises(GeodeRuntimeError) as info:
        module(text)
    return info.value


def test_values_are_plain_python_objects():
    # D2.4
    m = module(
        """
        let n: int = 1
        let xs: List[int] = [1]
        let d: Dict[str, int] = ["a": 1]
        fn f(x: int) -> int {
            return x
        }
        let p: fn() -> int = f|1|
        """
    )
    assert type(m.n) is int and type(m.xs) is list and type(m.d) is dict
    assert m.f(2) == 2
    assert isinstance(m.p, functools.partial) and m.p() == 1


def test_arithmetic_and_operators():
    assert run_lines(
        "print(1 + 2 * 3)\nprint(7 / 2)\nprint(7 % 3)\nprint(2 ** 10)\nprint(6 & 3)\nprint(6 ^ 3)\nprint(1 << 4)\nprint(~5)\nprint(-2 ** 2)"
    ) == [
        "7",
        "3.5",
        "1",
        "1024",
        "2",
        "5",
        "16",
        "-6",
        "-4",
    ]


def test_comparisons_and_membership():
    assert run_lines(
        'print(1 < 2)\nprint(1 in [1, 2])\nprint(3 not in [1, 2])\nprint("a" == "a")'
    ) == [
        "True",
        "True",
        "True",
        "True",
    ]


def test_logic_short_circuits_and_needs_bool():
    # D10.12
    assert run_lines(
        "fn boom() -> bool or raises ValueError {\n    raise ValueError()\n}\nprint(False and boom())\nprint(True or boom())\nprint(not False)"
    ) == [
        "False",
        "True",
        "True",
    ]
    error = runtime_error("let x: bool = 1 and True")
    assert error.message.startswith("the left operand of `and` must be a `bool`")


def test_if_condition_must_be_bool():
    # D10.12
    error = runtime_error("let xs: List[int] = []\nif xs { print(1) }")
    assert (
        error.message
        == "the condition of `if` must be a `bool`, but it is a `List` ([])"
    )
    assert isinstance(error, GeodeTypeError)


def test_if_else_chain():
    program = """
    fn grade(score: int) -> str {
        if score >= 90 {
            return "A"
        } else if score >= 80 {
            return "B"
        }
        return "C"
    }
    print(grade(95))
    print(grade(85))
    print(grade(10))
    """
    assert run_lines(program) == ["A", "B", "C"]


def test_collection_literals_follow_the_declared_type():
    # D7.2, D8.2
    m = module(
        """
        let s: Set[int] = [1, 2, 2]
        let t: Tuple[int, str] = [1, "a"]
        let d: Dict[str, int] = ["a": 1]
        let e: Dict[str, int] = [:]
        let nested: List[Set[int]] = [[1, 1], [2]]
        let maybe: Set[int] or Nothing = [1]
        """
    )
    assert m.s == {1, 2} and m.t == (1, "a") and m.d == {"a": 1} and m.e == {}
    assert m.nested == [{1}, {2}] and m.maybe == {1}


def test_default_collection_is_list():
    # D7.3, D7.8
    m = module("let xs: Iterable[int] = [1, 2]\nlet m: Iterable[int] = [1: 2]")
    assert m.xs == [1, 2] and m.m == {1: 2}


def test_literals_reach_arguments_returns_and_fields():
    # D7.7
    m = module(
        """
        fn count(words: Set[str]) -> int {
            return len(words)
        }
        fn origin() -> Tuple[int, int] {
            return [0, 0]
        }
        struct Bag {
            items: Set[int] = []
        }
        let n: int = count(["a", "a", "b"])
        let k: int = count(words=["a"])
        let o: Tuple[int, int] = origin()
        let b: Bag = Bag(items=[1, 1])
        let c: Bag = Bag()
        let counter: fn(words: Set[str]) -> int = count
        let bound: fn() -> int = count|["x", "x"]|
        let via_partial: int = bound()
        b.items = [5, 5]
        """
    )
    assert (
        m.n == 2
        and m.k == 1
        and m.o == (0, 0)
        and m.b.items == {5}
        and m.c.items == set()
    )
    assert m.via_partial == 1


def test_assignment_uses_declared_type():
    m = module("let s: Set[int] = []\ns = [1, 1]")
    assert m.s == {1}


def test_ambiguous_union_literal_is_an_error():
    # D7.9
    error = runtime_error("let x: List[int] or Set[int] = [1]")
    assert "ambiguous" in error.message


def test_python_calls_get_lists():
    # D3.4
    m = module(
        "use json\nlet text: str = json.dumps([1, 2])\nlet back: List[int] = json.loads(text)"
    )
    assert m.text == "[1, 2]" and type(m.back) is list


def test_type_checks_on_bindings():
    # D8.12
    assert (
        runtime_error('let x: int = "a"').message
        == "`x` is declared as `int`, but the value is a `str` ('a')"
    )
    assert (
        "parameter `x`"
        in runtime_error(
            'fn f(x: int) -> int {\n    return x\n}\nprint(f("a"))'
        ).message
    )
    assert (
        "returns `int`, but returned"
        in runtime_error('fn f() -> int {\n    return "a"\n}\nprint(f())').message
    )
    assert (
        "`x` is declared as `int`" in runtime_error('let x: int = 1\nx = "b"').message
    )
    assert (
        "`x` is declared as `int`" in runtime_error("let x: int = 1\nx += 0.5").message
    )


def test_deep_collection_checks():
    # D8.13
    error = runtime_error(
        'use json\nlet xs: List[int] = json.loads("[1, 2, \\"three\\"]")'
    )
    assert "element 2 is a `str` ('three'), not `int`" in error.message
    error = runtime_error(
        'use json\nlet d: Dict[str, int] = json.loads("{\\"a\\": \\"x\\"}")'
    )
    assert "the value for 'a'" in error.message


def test_bool_int_float_rules():
    # D8.10
    assert "declared as `int`" in runtime_error("let x: int = True").message
    assert "declared as `float`" in runtime_error("let x: float = True").message
    assert run("let y: float = 2\nprint(y)") == "2\n"


def test_any_is_not_a_type():
    # D8.22
    from tests.helpers import error

    diagnostic = error("let x: Any = 1")
    assert diagnostic.message == "`Any` isn't allowed as a type"
    assert diagnostic.hint is not None and "type(value)" in diagnostic.hint
    assert (
        error("use typing.Any\nlet x: Any = 1").message
        == "`Any` isn't allowed as a type"
    )


def test_absence_error_names_the_fix():
    # D12.5, D12.17
    error = runtime_error("fn f() -> str or Nothing {\n    return\n}\nlet x: str = f()")
    assert error.message == "absence (`Nothing`) can't be stored in `x: str`"
    assert error.hint == "declare it as `str or Nothing` (D12.5)"


def test_absence_from_python():
    # D12.5, D12.6
    error = runtime_error('let d: Dict[str, int] = ["a": 1]\nlet v: int = d.get("b")')
    assert error.message == "absence (`Nothing`) can't be stored in `v: int`"


def test_declaration_without_value_starts_absent():
    # D6.8
    assert run("let cached: str or Nothing\nprint(cached is Nothing)") == "True\n"


def test_bare_return_returns_absence():
    # D12.9
    assert (
        run("fn f() -> int or Nothing {\n    return\n}\nprint(f() is Nothing)")
        == "True\n"
    )


def test_type_tests():
    # D10.13
    program = """
    let x: int or str = 1
    print(x is int)
    print(x is str)
    print(x is not str)
    print(x is (int or str))
    print(True is int)
    print([1] is List[int])
    print([1, "a"] is List[int])
    """
    assert run_lines(program) == [
        "True",
        "False",
        "True",
        "True",
        "False",
        "True",
        "False",
    ]


def test_for_checks_each_element():
    # D8.7
    error = runtime_error(
        'use json\nlet xs: Iterable[int] = json.loads("[1, \\"two\\"]")\nfor x: int in xs { print(x) }'
    )
    assert error.message.startswith("loop variable `x` is declared as `int`")


def test_for_loop_and_break_continue():
    # D5.8, D4.22
    program = """
    for i: int in range(10) {
        if i == 1 { continue }
        if i == 4 { break }
        print(i)
    }
    """
    assert run_lines(program) == ["0", "2", "3"]


def test_loop_runs_until_break():
    assert (
        run("let n: int = 0\nloop {\n    n += 1\n    if n == 3 { break }\n}\nprint(n)")
        == "3\n"
    )


def test_break_inside_match_leaves_loop():
    program = "for i: int in range(5) {\n    match i {\n        2 => { break }\n        _ => { print(i) }\n    }\n}"
    assert run_lines(program) == ["0", "1"]


def test_partials_bind_now():
    # D9.1, D9.5
    program = """
    let callbacks: List[fn() -> Nothing] = []
    for i: int in range(3) {
        callbacks.append(print|i|)
    }
    for cb: fn() -> Nothing in callbacks { cb() }
    """
    assert run_lines(program) == ["0", "1", "2"]


def test_partial_keywords_cannot_be_rebound():
    # D9.8
    error = runtime_error(
        """
        struct Point {
            x: float
            y: float
        }
        let on_x: fn(x: float) -> Point = Point|y=0.0|
        print(on_x(x=2.0, y=5.0))
        """
    )
    assert error.message == "keyword argument `y` is already bound by this partial"


def test_partial_check_also_applies_to_python_callers():
    # D9.11
    m = module(
        "fn f(a: int, b: int) -> int {\n    return a + b\n}\nlet g: fn(a: int) -> int = f|b=1|"
    )
    assert m.g(a=2) == 3
    with pytest.raises(GeodeRuntimeError):
        m.g(a=1, b=2)


def test_noreturn_function_that_returns_is_an_error():
    # D12.13
    error = runtime_error("fn f() -> NoReturn {\n    print(1)\n}\nf()")
    assert "declared `-> NoReturn`, but it finished" in error.message


def test_assert_never():
    # D19.1
    error = runtime_error("assert_never(1)")
    assert error.message == "assert_never() was reached with the value 1"


def test_raise():
    # D16.1
    with pytest.raises(ValueError, match="bad"):
        module('raise ValueError("bad")')
    assert "`raise` needs an exception" in runtime_error("raise 1").message


def test_python_exceptions_propagate():
    # D16.7
    with pytest.raises(ZeroDivisionError):
        module("print(1 / 0)")


def test_error_has_geode_location():
    error = runtime_error(
        'fn f(x: int) -> int {\n    return x\n}\nlet y: int = 1\nlet z: str = "a"\nlet w: int = z'
    )
    assert error.span is not None and (error.span.line, error.span.column) == (6, 14)


def test_match_no_arm_matches():
    # D14.14: only possible when a type check was skipped, here with `unchecked`.
    program = "use pathlib.Path\nuse geode.std.py.unchecked\nlet p: Path = unchecked(3)\nmatch p {\n    Path() => { print(1) }\n}"
    error = runtime_error(program)
    assert error.message == "no arm of this `match` matches a `int` (3)"


def test_literal_and_value_patterns():
    # D14.5: literals and names are compared with strict `==`.
    program = """
    let LIMIT: int = 10
    fn kind(x: int) -> str {
        match x {
            1 => { return "one" }
            -1 => { return "minus one" }
            LIMIT => { return "the limit" }
            _ => { return "other" }
        }
    }
    print(kind(1))
    print(kind(-1))
    print(kind(10))
    print(kind(5))
    """
    assert run_lines(program) == ["one", "minus one", "the limit", "other"]
    error = runtime_error(
        'match 1 {\n    "one" => { print(1) }\n    _ => { print(2) }\n}'
    )
    assert "can't compare" in error.message


def test_absence_matches_only_nothing():
    # D14.5, D14.16
    program = 'fn f() -> str or Nothing {\n    return\n}\nmatch f() {\n    "a" => { print("a") }\n    Nothing => { print("absent") }\n    _ => { print("other") }\n}'
    assert run(program) == "absent\n"


def test_type_only_class_patterns():
    # D14.7: `Name()` tests the type only; a `let` capture binds the whole value.
    program = """
    fn kind(x: int or str or bool or Nothing) -> str {
        match x {
            Nothing => { return "nothing" }
            int() => { return "int" }
            str() => { return "str" }
            let other => { return "other " + repr(other) }
        }
    }
    print(kind(3))
    print(kind("a"))
    print(kind(True))
    print(kind(kind|1|()))
    """
    assert run_lines(program) == ["int", "str", "other True", "str"]


def test_slices_and_indexing():
    assert run_lines(
        "let xs: List[int] = [1, 2, 3, 4]\nprint(xs[1:3])\nprint(xs[::2])\nprint(xs[-1])\nxs[0] = 9\nxs[1] += 1\nprint(xs)"
    ) == [
        "[2, 3]",
        "[1, 3]",
        "4",
        "[9, 3, 3, 4]",
    ]


def test_keyword_arguments_to_geode_functions():
    # D5.11
    assert (
        run("fn f(a: int, b: int) -> int {\n    return a - b\n}\nprint(f(b=1, a=3))")
        == "2\n"
    )
    # D6.13: a keyword the function doesn't take is reported before running...
    found = {
        d.message
        for d in errors("fn f(a: int) -> int {\n    return a\n}\nprint(f(a=1, c=1))")
    }
    assert "`f` has no parameter `c`" in found
    # ...and when the call can't be seen before running, when it runs.
    error = runtime_error(
        "fn f(a: int) -> int {\n    return a\n}\nlet g: fn(a: int) -> int = f\nprint(g(c=1))"
    )
    assert error.message == "`f` has no parameter `c`"


def test_recursion():
    program = "fn fib(n: int) -> int {\n    if n < 2 { return n }\n    return fib(n - 1) + fib(n - 2)\n}\nprint(fib(15))\nfn depth(n: int) -> int {\n    if n == 0 { return 0 }\n    return 1 + depth(n - 1)\n}\nprint(depth(500))"
    assert run_lines(program) == ["610", "500"]


def test_names_resolved_by_position():
    # D13.13: a read before the local declaration sees the module-level name.
    program = """
    let count: int = 10
    fn f() -> int {
        let before: int = count
        let count: int = 1
        return before + count
    }
    print(f())
    """
    assert run(program) == "11\n"


def test_module_variable_read_before_initialization():
    error = runtime_error(
        "fn f() -> int {\n    return x\n}\nprint(f())\nlet x: int = 1"
    )
    assert error.message == "`x` is used before it is initialized"


def test_python_imports():
    # D3.1, D18.1
    program = """
    use math
    use os.path
    use collections.Counter as C
    print(math.floor(2.5))
    print(path.join("a", "b"))
    print(C("aab")["a"])
    """
    assert run_lines(program) == ["2", "a/b", "2"]


def test_import_errors():
    assert (
        runtime_error("use no_such_module_xyz").message
        == "no module named `no_such_module_xyz`"
    )
    assert (
        runtime_error("use math.nope").message
        == "module `math` has no name or submodule `nope`"
    )


def test_compound_assignment_on_fields():
    assert (
        run("struct C {\n    n: int\n}\nlet c: C = C(n=1)\nc.n += 2\nprint(c.n)")
        == "3\n"
    )
