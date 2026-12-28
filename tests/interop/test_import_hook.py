"""Python interop: Python importing Geode and Geode importing Python (phase 4)."""

import importlib
import sys
import warnings

import pytest

import geode
from geode import CompileError, GeodeWarning
from geode.importer import GeodeFinder, GeodeImportError
from tests.helpers import dedent, run


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A temporary directory on sys.path; modules imported from it are forgotten afterwards."""
    monkeypatch.syspath_prepend(str(tmp_path))
    before = set(sys.modules)
    yield tmp_path
    for name in set(sys.modules) - before:
        del sys.modules[name]
    importlib.invalidate_caches()


def write(directory, name: str, text: str) -> None:
    (directory / name).write_text(dedent(text))


def test_import_geode_installs_the_hook():
    # D18.18
    assert any(isinstance(finder, GeodeFinder) for finder in sys.meta_path)
    geode.install_import_hook()
    assert sum(isinstance(finder, GeodeFinder) for finder in sys.meta_path) == 1


def test_python_imports_a_geode_module(project):
    # D3.2
    write(
        project,
        "shapes_geo.geo",
        """
        struct Circle {
            r: float
        }
        fn area(c: Circle) -> float {
            return 3.0 * c.r * c.r
        }
        let unit: Circle = Circle(r=1.0)
        """,
    )
    module = importlib.import_module("shapes_geo")
    assert module.area(module.Circle(r=2.0)) == 12.0
    assert module.unit.r == 1.0
    assert str(module.__file__).endswith("shapes_geo.geo")


def test_geode_imports_python_and_geode(project):
    # D3.1, D3.3: a mixed project.
    write(project, "helper_py.py", "def double(x):\n    return x * 2\n")
    write(
        project, "helper_geo.geo", "fn triple(x: int) -> int {\n    return x * 3\n}\n"
    )
    write(
        project,
        "main_geo.geo",
        """
        use helper_py
        use helper_geo.triple
        fn both(x: int) -> int {
            return triple(helper_py.double(x))
        }
        """,
    )
    assert importlib.import_module("main_geo").both(2) == 12


def test_geo_and_py_with_same_name_is_an_error(project):
    # D18.13: from Python's `import` and from Geode's `use` alike.
    write(project, "same_name.py", "WHO = 'python'\n")
    write(project, "same_name.geo", 'let WHO: str = "geode"\n')
    with pytest.raises(GeodeImportError, match=r"D18\.13"):
        importlib.import_module("same_name")
    with pytest.raises(geode.GeodeRuntimeError, match=r"D18\.13"):
        run("use same_name")


def test_sys_path_order_decides(project, tmp_path_factory):
    # D18.12: the first location on sys.path wins, whatever the file type.
    later = tmp_path_factory.mktemp("later")
    sys.path.append(str(later))
    try:
        write(project, "ordered_mod.py", "WHO = 'python'\n")
        write(later, "ordered_mod.geo", 'let WHO: str = "geode"\n')
        assert importlib.import_module("ordered_mod").WHO == "python"
        write(project, "ordered_geo.geo", 'let WHO: str = "geode"\n')
        write(later, "ordered_geo.py", "WHO = 'python'\n")
        assert importlib.import_module("ordered_geo").WHO == "geode"
    finally:
        sys.path.remove(str(later))


def test_stdlib_name_is_an_error(project):
    # D18.14: a top-level `json.geo` is an error; inside a package it's fine.
    write(project, "json.geo", "let X: int = 1\n")
    with pytest.raises(GeodeImportError, match=r"D18\.14"):
        GeodeFinder().find_spec("json", None)
    package = project / "myapp_geo"
    package.mkdir()
    write(package, "json.geo", "let X: int = 2\n")
    assert importlib.import_module("myapp_geo.json").X == 2


def test_geode_namespace_cannot_be_shadowed(project):
    # D18.11
    write(project, "geode.geo", "let X: int = 1\n")
    assert GeodeFinder().find_spec("geode", None) is None
    assert GeodeFinder().find_spec("geode.std", None) is None


def test_geode_modules_in_packages(project):
    package = project / "pkg_geo"
    package.mkdir()
    write(package, "inner.geo", "let VALUE: int = 7\n")
    assert importlib.import_module("pkg_geo.inner").VALUE == 7
    assert run("use pkg_geo.inner.VALUE\nprint(VALUE)") == "7\n"


def test_errors_in_imported_module(project):
    write(project, "broken_geo.geo", "let x: int = \n")
    with pytest.raises(CompileError) as info:
        importlib.import_module("broken_geo")
    assert "broken_geo.geo:2:1" in str(info.value) or "broken_geo.geo:1" in str(
        info.value
    )


def test_warnings_become_python_warnings(project):
    # D11.6
    write(project, "warn_geo.geo", 'let tags: Set[str] = ["a", "a"]\n')
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        importlib.import_module("warn_geo")
    assert any(
        issubclass(w.category, GeodeWarning) and "duplicate element" in str(w.message)
        for w in caught
    )


def test_python_calls_geode_with_partial_and_callback(project):
    write(
        project,
        "callbacks_geo.geo",
        """
        fn above(threshold: int, x: int) -> bool {
            return x > threshold
        }
        fn filter_above(threshold: int, xs: List[int]) -> List[int] {
            return list(filter(above|threshold|, xs))
        }
        fn apply(f: fn(x: int) -> int, x: int) -> int {
            return f(x)
        }
        """,
    )
    module = importlib.import_module("callbacks_geo")
    assert module.filter_above(2, [1, 2, 3, 4]) == [3, 4]
    assert module.apply(lambda x: x + 1, 1) == 2
    with pytest.raises(geode.GeodeTypeError):
        module.apply(5, 1)
