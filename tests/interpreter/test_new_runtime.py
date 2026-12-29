"""Runtime behaviour of errors, `with`, equality and defaults."""

import pytest

from geode import GeodeRuntimeError, GeodeTypeError, run_source
from tests.helpers import dedent, run, run_lines


def module(text: str):
    return run_source(dedent(text), "test.geo", on_warning=None)


def runtime_error(text: str) -> GeodeRuntimeError:
    with pytest.raises(GeodeRuntimeError) as info:
        module(text)
    return info.value


ERRORS = """
struct ParseError extends Exception {
    text: str
}
fn parse(t: str) -> int or raises ParseError {
    if not t.isdigit() { raise ParseError(text=t) }
    return int(t)
}
"""


def test_catch_clauses_in_order():
    # D16.1, D16.7
    program = (
        ERRORS
        + """
fn safe(t: str) -> int {
    try {
        return parse(t)
    } catch err: ParseError {
        print("bad " + err.text)
        return 0
    } catch _: Exception {
        return -1
    }
}
print(safe("12"))
print(safe("x"))
"""
    )
    assert run_lines(program) == ["12", "bad x", "0"]


def test_uncaught_errors_propagate():
    with pytest.raises(KeyError):
        module(
            'try {\n    let d: Dict[str, int] = [:]\n    print(d["a"])\n} catch _: ValueError {\n    print("no")\n}'
        )


def test_union_catch_and_reraise():
    # D16.8, D16.11
    program = (
        ERRORS
        + """
fn again(t: str) -> int or raises ParseError or ValueError {
    try {
        return parse(t)
    } catch err: ParseError or ValueError {
        print("seen")
        raise err
    }
}
try {
    print(again("x"))
} catch err: ParseError {
    print("outer " + err.text)
}
"""
    )
    assert run_lines(program) == ["seen", "outer x"]


def test_catch_binding_is_removed_after_block():
    m = module(
        'try {\n    raise ValueError("x")\n} catch err: ValueError {\n    print(1)\n}'
    )
    assert "err" not in vars(m)


def test_break_and_return_pass_through_try():
    program = "for i: int in range(5) {\n    try {\n        if i == 2 { break }\n        print(i)\n    } catch _: ValueError {\n    }\n}"
    assert run_lines(program) == ["0", "1"]


def test_with_closes_in_reverse_order_also_on_errors():
    # D16.15, D16.16
    m = module(
        """
        use tests.interpreter.resources.Tracked
        let log: List[str] = []
        fn run(fail: bool) -> Nothing or raises ValueError {
            with a: Tracked = Tracked(name="a", log=log), b: Tracked = Tracked(name="b", log=log) {
                log.append("body " + a.name + b.name)
                if fail { raise ValueError("boom") }
            }
            return
        }
        run(False)
        try {
            run(True)
        } catch _: ValueError {
            log.append("caught")
        }
        """
    )
    assert m.log == [
        "enter a",
        "enter b",
        "body ab",
        "exit b",
        "exit a",
        "enter a",
        "enter b",
        "body ab",
        "exit b ValueError",
        "exit a ValueError",
        "caught",
    ]


def test_with_return_closes_resource():
    m = module(
        """
        use tests.interpreter.resources.Tracked
        let log: List[str] = []
        fn first() -> str {
            with t: Tracked = Tracked(name="t", log=log) {
                return t.name
            }
        }
        let got: str = first()
        """
    )
    assert m.got == "t" and m.log == ["enter t", "exit t"]


def test_with_needs_context_manager():
    assert (
        "`with` needs a context manager"
        in runtime_error("with x: int = 1 {\n}").message
    )


def test_with_binding_type_checked():
    error = runtime_error(
        'use tests.interpreter.resources.Tracked\nlet log: List[str] = []\nwith t: int = Tracked(name="x", log=log) {\n}'
    )
    assert "`t` is declared as `int`" in error.message


def test_typing_classes_explain_the_failed_check():
    # D8.18, D8.19: `typing.TextIO` describes no real class, so the check fails with a hint.
    error = runtime_error(
        'use typing.TextIO\nuse io.StringIO\nlet f: TextIO = StringIO("hi")'
    )
    assert error.message.startswith("`f` is declared as `TextIO`")
    assert (
        error.hint is not None
        and "io.TextIOBase" in error.hint
        and "unchecked" in error.hint
    )
    assert (
        run(
            'use io.(StringIO, TextIOBase)\nlet f: TextIOBase = StringIO("hi")\nprint(f.read())'
        )
        == "hi\n"
    )


def test_unchecked_skips_the_type_check_but_not_absence():
    # D8.20, D8.21
    program = 'use typing.TextIO\nuse io.StringIO\nuse geode.std.py.unchecked\nlet f: TextIO = unchecked(StringIO("hi"))\nprint(f.read())'
    assert run(program) == "hi\n"
    absent = "use typing.TextIO\nuse io.StringIO\nuse geode.std.py.unchecked\nfn get() -> StringIO or Nothing {\n    return\n}\nlet f: TextIO = unchecked(get())"
    assert "absence" in runtime_error(absent).message
    # The static check can't see this one (`g` hides `f`), so it's caught when it runs.
    geode_type = "use geode.std.py.unchecked\nfn f(n: int) -> int {\n    return n\n}\nlet g: fn(n: int) -> int = f\nprint(g(unchecked(1)))"
    assert "`unchecked` isn't needed" in runtime_error(geode_type).message


def test_types_isinstance_refuses_check_only_absence():
    # D8.18: a plain Protocol, TypedDict and NewType are only checked for absence.
    m = module(
        """
        use tests.interpreter.resources.(Named, Movie, UserId)
        let n: Named = 3
        let movie: Movie = ["title": "x"]
        let id: UserId = 5
        """
    )
    assert m.n == 3 and m.movie == {"title": "x"} and m.id == 5
    absent = "use tests.interpreter.resources.Named\nfn f() -> int or Nothing {\n    return\n}\nlet n: Named = f()"
    assert "absence" in runtime_error(absent).message


def test_python_generics_are_taken_apart():
    # D8.18
    error = runtime_error(
        'use json\nuse collections.abc.Sequence\nlet xs: Sequence[int] = json.loads("[1, \\"two\\"]")'
    )
    assert "element 1" in error.message
    assert (
        run(
            'use collections.abc.Mapping\nlet m: Mapping[str, int] = ["a": 1]\nprint(m["a"])'
        )
        == "1\n"
    )


def test_strict_equality_at_runtime():
    # D10.15, D10.16, D10.30, D10.31
    assert run_lines(
        'print(1 == 1.0)\nprint([1, 2] == [1, 2])\nprint(["a": [1]] == ["a": [1]])\nprint("a" != "b")'
    ) == [
        "True",
        "True",
        "True",
        "True",
    ]
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module('let a: int or str = 1\nlet b: int or str = "1"\nprint(a == b)')
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module("let a: bool or int = True\nlet b: bool or int = 1\nprint(a == b)")
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module("let a: List[int] or str = [1]\nlet t: Tuple[int] = [1]\nprint(a == t)")
    absent = runtime_error(
        'fn f() -> str or Nothing {\n    return\n}\nlet x: str or Nothing = f()\nprint(x == "a")'
    )
    assert absent.hint == "test for absence with `is Nothing` first (D10.30)"
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module(
            'let a: List[int or str] = [1, "x"]\nlet b: List[int or str] = [1, 2]\nprint(a == b)'
        )


def test_python_objects_keep_their_eq():
    # D10.17
    assert run("use decimal.Decimal\nprint(Decimal(1) == 1)") == "True\n"


def test_struct_equality():
    # D15.19, D15.20
    program = """
    struct P {
        x: int
    }
    struct V {
        major: int
        label: str
        fn __eq__(self, other: V) -> bool {
            return self.major == other.major
        }
    }
    print(P(x=1) == P(x=1))
    print(P(x=1) != P(x=2))
    print(V(major=1, label="a") == V(major=1, label="b"))
    """
    assert run_lines(program) == ["True", "True", "True"]
    error = runtime_error(
        "struct A {\n    x: int\n}\nstruct B extends A {\n}\nlet a: A or B = A(x=1)\nlet b: A or B = B(x=1)\nprint(a == b)"
    )
    assert (
        isinstance(error, GeodeTypeError)
        and error.hint is not None
        and "D15.19" in error.hint
    )


def test_defaults_and_markers_at_runtime():
    # D5.10, D5.11
    m = module(
        """
        fn f(a: int, /, b: int = 2, *, c: str = "c") -> str {
            return str(a) + str(b) + c
        }
        let r1: str = f(1)
        let r2: str = f(1, 3, c="x")
        let r3: str = f(1, b=5)
        """
    )
    assert (m.r1, m.r2, m.r3) == ("12c", "13x", "15c")
    assert m.f(1) == "12c"
    with pytest.raises(GeodeRuntimeError, match="positional-only"):
        m.f(a=1)
    with pytest.raises(GeodeRuntimeError, match="takes 2 positional"):
        m.f(1, 2, 3)


def test_defaults_are_evaluated_on_every_call():
    # D5.20, D5.21: a mutable default is never shared, and names are read when it's used.
    m = module(
        """
        let start: int = 1
        fn add(item: int, items: List[int] = []) -> List[int] {
            items.append(item)
            return items
        }
        fn first(n: int = start) -> int {
            return n
        }
        let a: List[int] = add(1)
        let b: List[int] = add(2)
        let before: int = first()
        start = 5
        let after: int = first()
        """
    )
    assert m.a == [1] and m.b == [2]
    assert (m.before, m.after) == (1, 5)
    assert m.add(3) == [3] and m.add(4) == [4]


def test_use_binds_name_then_submodule():
    # D18.6
    assert run('use os.path\nprint(path.join("a", "b"))') == "a/b\n"
    assert run("use xml.dom\nprint(dom.__name__)") == "xml.dom\n"
    assert run("use geode.std.(self, ops)\nprint(std.same(ops, ops))") == "True\n"


def test_builtins_through_use():
    # D19.4
    assert (
        run("use builtins.(hex, divmod)\nprint(hex(255))\nprint(divmod(7, 2))")
        == "0xff\n(3, 1)\n"
    )
