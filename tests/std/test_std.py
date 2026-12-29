"""The geode.std standard library, from Python and from Geode (phase 5)."""

import pytest

from geode import GeodeRuntimeError, std
from geode.std import AbsentError, func, ops, py, replace
from tests.helpers import run, run_lines


def test_std_is_importable_from_python():
    # D10.3, D10.6
    assert ops.bit_or(0b01, 0b10) == 0b11
    assert ops.union({1}, {2}) == {1, 2}
    assert ops.merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}
    assert ops.floor_div(7, 2) == 3


def test_any_of_and_all_of():
    # D10.5
    assert ops.any_of({1}, {2}, {3}) == {1, 2, 3}
    assert ops.all_of({1, 2}, {2, 3}) == {2}
    assert ops.any_of(False, True) is True
    assert ops.all_of(0b111, 0b110, 0b011) == 0b010


def test_helpers():
    # D10.9
    assert ops.attrgetter("real")(3) == 3
    assert ops.itemgetter(1)([1, 2]) == 2
    assert ops.mul(2, 3) == 6
    assert std.same([], []) is False
    shared: list[int] = []
    assert std.same(shared, shared)
    assert func.compose(str, abs)(-3) == "3"
    assert func.reduce(ops.add, [1, 2, 3]) == 6
    assert func.identity(5) == 5


def test_absence_and_interop_helpers():
    # D12.18, D12.20, D8.20, D15.28
    assert py.none is None
    assert issubclass(AbsentError, ValueError)
    assert isinstance(py.unchecked(3), py.Unchecked)
    assert repr(py.unchecked(3)) == "unchecked(3)"
    with pytest.raises(GeodeRuntimeError, match="needs a struct"):
        replace(3, x=1)


def test_std_from_geode():
    # D10.3: `import geode.std.ops.bit_or as bool_mask`.
    program = """
    use geode.std.ops.bit_or as bool_mask
    use geode.std.ops.any_of
    use geode.std.ops
    use geode.std.py.none
    print(bool_mask(1, 2))
    print(any_of(1, 2, 4))
    print(ops.mul(3, 4))
    print(sorted([3, 1, 2], key=none))
    """
    assert run_lines(program) == ["3", "7", "12", "[1, 2, 3]"]


def test_boolean_mask_with_stdlib():
    # D10.2: the pattern of a pandas mask, shown with Python lists and sets.
    program = """
    use geode.std.ops.any_of
    let old: Set[str] = ["ada", "grace"]
    let young: Set[str] = ["linus"]
    let city: Set[str] = ["ada"]
    print(sorted(any_of(old, young, city)))
    """
    assert run(program) == "['ada', 'grace', 'linus']\n"
