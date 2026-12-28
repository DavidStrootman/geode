"""Warnings (D11.1, D9.4, D11.9) and the diagnostic format (D11.4)."""

from geode.diagnostics import Severity
from tests.helpers import diagnostics, error, warnings


def test_duplicate_set_element_warns():
    # D11.1
    found = warnings('let tags: Set[str] = ["fast", "small", "fast"]')
    assert [d.message for d in found] == ["duplicate element in a `Set` literal"]
    assert found[0].severity is Severity.WARNING
    assert found[0].span is not None and found[0].span.column == 40


def test_duplicate_set_element_in_nested_literal_and_return():
    assert warnings("let groups: List[Set[int]] = [[1, 1]]")
    assert warnings("fn f() -> Set[int] {\n    return [1, 1]\n}")


def test_duplicates_in_a_list_are_fine():
    assert not warnings("let xs: List[int] = [1, 1]")


def test_values_that_python_merges_are_duplicates():
    assert warnings("let xs: Set[float] = [1, 1.0]")


def test_duplicate_mapping_key_warns():
    # D11.9
    found = warnings('let d: Dict[str, int] = ["a": 1, "a": 2]')
    assert [d.message for d in found] == ["duplicate key in this mapping literal"]


def test_nested_partial_warns():
    # D9.4
    found = warnings(
        """
        fn log(level: str, message: str) -> Nothing {
            print(level + message)
            return
        }
        fn repeat(f: fn() -> Nothing, n: int) -> Nothing {
            return
        }
        let twice: fn() -> Nothing = repeat|(log|"warn"|), 2|
        """
    )
    assert [d.message for d in found] == ["nested partial"]
    assert found[0].hint is not None and "D9.4" in found[0].hint


def test_partial_of_partial_does_not_warn():
    assert not warnings(
        "fn f(a: int, b: int) -> int {\n    return a\n}\nlet g: fn() -> int = (f|1|)|2|"
    )


def test_empty_list_for_dict_is_an_error():
    # D7.10
    assert (
        error("let d: Dict[str, int] = []").hint == "an empty mapping is `[:]` (D7.4)"
    )
    assert (
        error("let s: Set[int] = [1: 2]").message
        == "a mapping literal can't be a `Set`"
    )
    assert "Tuple" in error("let t: Tuple[int, int] = [1]").message


def test_errors_and_warnings_share_one_type():
    # Phase 6: one diagnostic type with a severity and a location.
    found = diagnostics('let tags: Set[str] = ["a", "a"]\nprint(nope)')
    assert [d.severity for d in found] == [Severity.WARNING, Severity.ERROR]
    assert all(d.span is not None for d in found)


def test_diagnostic_format():
    # D11.4
    text = error("let x: int = 1\nif x = 5 { print(x) }").format()
    assert text == (
        "test.geo:2:6: error: assignment isn't allowed here\n"
        "   2 | if x = 5 { print(x) }\n"
        "            ^\n"
        "  hint: did you mean `==`? Assignment is a statement (D6.4)"
    )


def test_checks_report_every_error():
    # D11.5
    assert (
        len([d for d in diagnostics("print(a)\nprint(b)\nprint(c)") if d.is_error]) == 3
    )
