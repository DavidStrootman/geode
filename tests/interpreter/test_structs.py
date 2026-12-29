"""Struct tests: creation, strict fields, inheritance and Python visibility (D15)."""

import dataclasses
import typing

import pytest

from geode import GeodeRuntimeError, GeodeTypeError, run_source
from tests.helpers import dedent, run, run_lines

POINT = """
struct Point {
    x: float
    y: float = 0.0

    fn length(self) -> float {
        return (self.x ** 2 + self.y ** 2) ** 0.5
    }
}
"""


def module(text: str):
    return run_source(dedent(text), "test.geo", on_warning=None)


def runtime_error(text: str) -> GeodeRuntimeError:
    with pytest.raises(GeodeRuntimeError) as info:
        module(text)
    return info.value


def test_struct_creation_methods_and_mutation():
    # D15.3, D15.4, D15.5
    program = (
        POINT
        + "let p: Point = Point(x=3.0, y=4.0)\nprint(p.length())\np.x = 6.0\nprint(p)\nprint(Point(x=1.0))"
    )
    assert run_lines(program) == ["5.0", "Point(x=6.0, y=4.0)", "Point(x=1.0, y=0.0)"]


def test_struct_equality_and_hashing():
    m = module(
        POINT
        + "let a: Point = Point(x=1.0)\nlet b: Point = Point(x=1.0)\nlet same: bool = a == b"
    )
    assert m.same
    with pytest.raises(TypeError):
        hash(m.a)  # D15.15: structs aren't hashable


def test_positional_creation_is_a_runtime_error_too():
    # D15.3: also when the check can't see it statically.
    error = runtime_error(
        POINT
        + "let make: fn(*, x: float, y: float = ...) -> Point = Point\nlet p: Point = make(1.0)"
    )
    assert error.message == "struct `Point` must be created with keyword arguments"


def test_missing_and_unknown_fields():
    assert (
        "needs the field(s) `x`"
        in runtime_error(
            POINT
            + "let make: fn(*, x: float, y: float = ...) -> Point = Point\nlet p: Point = make()"
        ).message
    )
    assert (
        "struct `Point` has no field `z`"
        in runtime_error(POINT + "let p: Point = Point(x=1.0)\np.z = 1.0").message
    )
    assert (
        "has no field or method `z`"
        in runtime_error(POINT + "let p: Point = Point(x=1.0)\nprint(p.z)").message
    )


def test_fields_are_strict():
    # D15.11: values are checked and never converted.
    error = runtime_error(POINT + 'let p: Point = Point(x="1.0")')
    assert (
        error.message
        == "field `x` of `Point` is declared as `float`, but the value is a `str` ('1.0')"
    )
    assert isinstance(error, GeodeTypeError)
    error = runtime_error(POINT + 'let p: Point = Point(x=1.0)\np.y = "2"')
    assert error.message.startswith("field `y` of `Point` is declared as `float`")


def test_strictness_details():
    # D15.12
    assert (
        "declared as `float`"
        in runtime_error(POINT + "let p: Point = Point(x=True)").message
    )
    assert run(POINT + "let p: Point = Point(x=1)\nprint(p.x)") == "1\n"
    program = 'struct Bag {\n    counts: Dict[str, int]\n}\nuse json\nlet b: Bag = Bag(counts=json.loads("{\\"a\\": 1.5}"))'
    assert "the value for 'a'" in runtime_error(program).message


def test_strictness_applies_to_python_callers():
    # D15.11
    m = module(POINT)
    with pytest.raises(GeodeTypeError):
        m.Point(x="1")
    point = m.Point(x=1.0)
    with pytest.raises(GeodeTypeError):
        point.y = "no"


def test_absent_field_needs_nothing():
    error = runtime_error(
        "fn get() -> str or Nothing {\n    return\n}\nstruct U {\n    email: str\n}\nlet u: U = U(email=get())"
    )
    assert (
        error.message
        == "absence (`Nothing`) can't be stored in field `email: str` of `U`"
    )


def test_defaults_are_evaluated_per_struct():
    # D15.17
    m = module(
        "struct Bag {\n    items: List[int] = []\n}\nlet a: Bag = Bag()\nlet b: Bag = Bag()\na.items.append(1)"
    )
    assert m.a.items == [1] and m.b.items == []


def test_structs_are_real_python_classes():
    # D15.14, D15.16
    m = module(
        POINT
        + "struct Line {\n    points: List[Point]\n    label: str or Nothing\n    weights: Dict[str, Tuple[int, float]]\n}"
    )
    assert isinstance(m.Point, type) and dataclasses.is_dataclass(m.Point)
    assert m.Point.__annotations__ == {"x": float, "y": float}
    hints = typing.get_type_hints(m.Line)
    assert hints == {
        "points": list[m.Point],
        "label": str | None,
        "weights": dict[str, tuple[int, float]],
    }
    assert m.Point.__module__ == "__main__"


def test_patterns_match_fields_by_name():
    # D14.4, D14.7
    program = (
        POINT
        + """
fn where(p: Point) -> str {
    match p {
        Point(x=0.0, y=0.0) => { return "origin" }
        Point(y=0.0, let x) => { return "on the x axis at " + str(x) }
        Point(let x as px, let y as py) => { return str(px) + ", " + str(py) }
    }
}
print(where(Point(x=0.0)))
print(where(Point(x=2.0)))
print(where(Point(x=2.0, y=1.0)))
"""
    )
    assert run_lines(program) == ["origin", "on the x axis at 2.0", "2.0, 1.0"]


def test_nested_class_patterns():
    program = (
        POINT
        + """
struct Line {
    start: Point
    end: Point
}
match Line(start=Point(x=1.0), end=Point(x=2.0)) {
    Line(start=Point(let x)) => { print(x) }
    _ => { }
}
"""
    )
    assert run(program) == "1.0\n"


def test_unknown_field_in_pattern_on_python_object():
    # D14.7, D14.17: a Python class's fields are only known when the match runs.
    error = runtime_error(
        "use fractions.Fraction\nmatch Fraction(1, 2) {\n    Fraction(let nope) => { print(nope) }\n    _ => { }\n}"
    )
    assert error.message == "`Fraction` has no field `nope`"


INHERITANCE = """
struct User {
    name: str
    age: int = 0

    fn greet(self) -> str {
        return "hi " + self.name
    }

    fn kind(self) -> str {
        return "user"
    }
}

struct Admin extends User {
    level: int

    fn greet(self) -> str {
        return super().greet() + " (admin)"
    }
}
"""


def test_single_inheritance_overriding_and_super():
    # D15.9, D15.10, D15.13
    program = (
        INHERITANCE
        + 'let a: Admin = Admin(name="ada", level=2)\nprint(a.greet())\nprint(a.kind())\nprint(a is User)\nprint(a)'
    )
    assert run_lines(program) == [
        "hi ada (admin)",
        "user",
        "True",
        "Admin(name='ada', age=0, level=2)",
    ]


def test_subclass_is_accepted_for_base_type():
    program = (
        INHERITANCE
        + 'fn hello(u: User) -> str {\n    return u.greet()\n}\nprint(hello(Admin(name="b", level=1)))'
    )
    assert run(program) == "hi b (admin)\n"


def test_inherited_fields_in_patterns():
    # D15.18
    program = (
        INHERITANCE
        + 'match Admin(name="c", level=3) {\n    Admin(let name, let age, let level) => { print(name + str(age) + str(level)) }\n}'
    )
    assert run(program) == "c03\n"


def test_inherited_fields_are_strict():
    error = runtime_error(INHERITANCE + "let a: Admin = Admin(name=1, level=2)")
    assert error.message.startswith("field `name` of `Admin` is declared as `str`")


def test_struct_extending_python_class():
    # D15.9: a struct may extend a Python class, such as an exception.
    m = module(
        """
        use builtins.LookupError
        struct NotFound extends LookupError {
            key: str
        }
        let e: NotFound = NotFound(key="k")
        let caught: bool = e is Exception
        """
    )
    assert m.caught and isinstance(m.e, LookupError) and m.e.key == "k"
    with pytest.raises(LookupError):
        module(
            'use builtins.LookupError\nstruct NotFound extends LookupError {\n    key: str\n}\nraise NotFound(key="k")'
        )


def test_struct_extending_imported_python_class():
    m = module(
        """
        use collections.UserDict
        struct Registry extends UserDict {
            owner: str
        }
        let r: Registry = Registry(owner="ada")
        r["a"] = 1
        """
    )
    assert m.r["a"] == 1 and m.r.owner == "ada" and len(m.r) == 1


def test_struct_extending_struct_declared_later():
    assert (
        run(
            "struct B extends A {\n    y: int\n}\nstruct A {\n    x: int\n}\nprint(B(x=1, y=2))"
        )
        == "B(x=1, y=2)\n"
    )
