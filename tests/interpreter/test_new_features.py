"""Runtime behaviour of `??`, `!!`, `unset`, const structs, `replace`, `raise from` and NoReturn types."""

import pytest

from geode import GeodeRuntimeError, GeodeTypeError, run_source
from geode.std import AbsentError
from tests.helpers import dedent, run, run_lines

OPTIONAL = "fn get(x: str or Nothing) -> str or Nothing {\n    return x\n}\n"


def module(text: str):
    return run_source(dedent(text), "test.geo", on_warning=None)


def runtime_error(text: str) -> GeodeRuntimeError:
    with pytest.raises(GeodeRuntimeError) as info:
        module(text)
    return info.value


def test_default_replaces_only_absence_and_is_lazy():
    # D12.14
    program = (
        OPTIONAL
        + """
fn boom() -> str or raises ValueError {
    raise ValueError("evaluated")
}
print(get("a") ?? boom())
print(get(Nothing_free()) ?? "fallback")
fn Nothing_free() -> str or Nothing {
    return
}
print(get("") ?? "kept")
let n: int or Nothing
print(n ?? 0)
"""
    )
    assert run_lines(program) == ["a", "fallback", "", "0"]


def test_expect_raises_absent_error():
    # D12.17, D12.18
    assert run(OPTIONAL + 'print(get("a") !! "needed")') == "a\n"
    with pytest.raises(AbsentError, match="needed"):
        module(
            OPTIONAL
            + 'print(get(nothing()) !! "needed")\nfn nothing() -> str or Nothing {\n    return\n}'
        )
    assert issubclass(AbsentError, ValueError)


def test_unset_variables_fields_and_entries():
    # D12.21
    m = module(
        """
        struct U {
            nick: str or Nothing
        }
        let x: str or Nothing = "a"
        unset x
        let u: U = U(nick="n")
        unset u.nick
        let d: Dict[str, int or Nothing] = ["a": 1]
        unset d["a"]
        """
    )
    assert m.x is None and m.u.nick is None and m.d == {"a": None}


def test_unset_checked_at_runtime_where_types_are_hidden():
    error = runtime_error(
        'struct U {\n    name: str\n}\nlet u: U or int = U(name="x")\nunset u.name'
    )
    assert (
        error.message
        == "absence (`Nothing`) can't be stored in field `name: str` of `U`"
    )


def test_const_structs_are_hashable_and_frozen():
    # D15.23
    m = module(
        """
        const struct Point {
            x: float
            y: float = 0.0
        }
        let seen: Set[Point] = [Point(x=1.0), Point(x=1.0), Point(x=2.0)]
        let lookup: Dict[Point, str] = [Point(x=0.0): "origin"]
        """
    )
    assert len(m.seen) == 2 and m.lookup[m.Point(x=0.0)] == "origin"
    with pytest.raises(GeodeRuntimeError, match="const struct"):
        m.Point(x=1.0).x = 2.0


def test_replace_makes_a_checked_copy():
    # D15.28
    m = module(
        """
        use geode.std.replace
        const struct Point {
            x: float
            y: float = 0.0
        }
        let origin: Point = Point(x=0.0)
        let moved: Point = replace(origin, y=2.0)
        """
    )
    assert (m.moved.x, m.moved.y) == (0.0, 2.0) and m.origin.y == 0.0
    with pytest.raises(GeodeTypeError):
        m.replace(m.origin, y="no")
    with pytest.raises(GeodeRuntimeError, match="no field `z`"):
        m.replace(m.origin, z=1.0)


def test_raise_from_sets_the_cause():
    # D16.21
    m = module(
        """
        struct ConfigError extends Exception {
            key: str
        }
        fn port(text: str) -> int or raises ConfigError {
            try {
                return int(text)
            } catch err: ValueError {
                raise ConfigError(key="port") from err
            }
        }
        """
    )
    with pytest.raises(m.ConfigError) as info:
        m.port("x")
    assert isinstance(info.value.__cause__, ValueError)


def test_noreturn_function_type_that_returns_is_an_error():
    # D5.24
    error = runtime_error(
        "fn quiet(status: int) -> Nothing {\n    return\n}\nconst stop: fn(status: int) -> NoReturn = quiet\nfn f() -> int {\n    stop(1)\n}\nprint(f())"
    )
    assert "declared to return `NoReturn`, but the call returned" in error.message


def test_defaults_on_every_new_struct():
    # D5.20
    m = module(
        "struct Bag {\n    items: List[int] = []\n}\nlet a: Bag = Bag()\nlet b: Bag = Bag()\na.items.append(1)"
    )
    assert m.a.items == [1] and m.b.items == []
