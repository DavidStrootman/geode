"""Runtime behaviour of errors, `with`, equality, defaults and `MISSING`."""

import pytest

from geode import GeodeRuntimeError, GeodeTypeError, run_source
from geode.builtins import MISSING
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


def test_typing_classes_check_only_absence():
    # D8.17
    assert (
        run(
            'use typing.TextIO\nuse io.StringIO\nlet f: TextIO = StringIO("hi")\nprint(f.read())'
        )
        == "hi\n"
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
        module('let a: Any = 1\nlet b: Any = "1"\nprint(a == b)')
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module("let a: Any = True\nlet b: Any = 1\nprint(a == b)")
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module("let a: Any = [1]\nlet t: Tuple[int] = [1]\nprint(a == t)")
    absent = runtime_error(
        'fn f() -> str or Nothing {\n    return\n}\nlet x: str or Nothing = f()\nprint(x == "a")'
    )
    assert absent.hint == "test for absence with `is Nothing` first (D10.30)"
    with pytest.raises(GeodeTypeError, match="can't compare"):
        module('let a: Any = [1, "x"]\nlet b: Any = [1, 2]\nprint(a == b)')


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
        "struct A {\n    x: int\n}\nstruct B extends A {\n}\nlet a: Any = A(x=1)\nlet b: Any = B(x=1)\nprint(a == b)"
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


def test_missing_guard_and_poison():
    # D5.14, D5.19
    m = module(
        """
        fn add(item: int, items: List[int] or Missing = MISSING) -> List[int] {
            if items is Missing { items = [] }
            items.append(item)
            return items
        }
        let a: List[int] = add(1)
        let b: List[int] = add(2)
        """
    )
    assert m.a == [1] and m.b == [2]
    assert repr(MISSING) == "MISSING"
    with pytest.raises(GeodeRuntimeError, match="still `MISSING`"):
        _ = MISSING + 1
    with pytest.raises(GeodeRuntimeError, match="still `MISSING`"):
        len(MISSING)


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
