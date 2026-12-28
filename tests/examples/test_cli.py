"""The `geo` command (D1.3, D17.6) and how it reports problems (D11.4, D18.4)."""

import shutil
import subprocess
import sys
from pathlib import Path

from tests.examples.test_examples import ROOT, run_geo
from tests.helpers import dedent


def program(tmp_path: Path, text: str, name: str = "prog.geo") -> str:
    path = tmp_path / name
    path.write_text(dedent(text))
    return str(path)


def test_geo_script_is_installed():
    script = shutil.which("geo", path=str(Path(sys.executable).parent))
    assert script is not None
    result = subprocess.run(
        [script, "examples/hello.geo"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.stdout == "Hello, Geode!\n"


def test_arguments_reach_sys_argv(tmp_path):
    path = program(tmp_path, "import sys\nprint(sys.argv[1:])")
    assert run_geo(path, "a", "--b").stdout == "['a', '--b']\n"


def test_compile_errors_are_reported_and_nothing_runs(tmp_path):
    path = program(tmp_path, 'print("ran")\nlet x: int = y\nprint(z)')
    result = run_geo(path)
    assert result.returncode == 1
    assert result.stdout == ""
    assert f"{path}:2:14: error: `y` is not defined" in result.stderr
    assert f"{path}:3:7: error: `z` is not defined" in result.stderr
    assert result.stderr.rstrip().endswith("2 errors")


def test_warnings_go_to_stderr_and_program_runs(tmp_path):
    path = program(tmp_path, 'let tags: Set[str] = ["a", "a"]\nprint(len(tags))')
    result = run_geo(path)
    assert result.returncode == 0
    assert result.stdout == "1\n"
    assert "warning: duplicate element in a `Set` literal" in result.stderr


def test_runtime_error_with_traceback(tmp_path):
    path = program(
        tmp_path,
        """
        fn divide(a: int, b: int) -> float {
            return a / b
        }
        fn mean(xs: List[int]) -> float {
            return divide(sum(xs), len(xs))
        }
        print(mean([]))
        """,
    )
    result = run_geo(path)
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert lines[0] == f"{path}:2:5: error: ZeroDivisionError: division by zero"
    assert "Geode traceback (most recent call last):" in lines
    assert f"  {path}:7:1 in <module>" in lines
    assert f"  {path}:5:5 in mean" in lines
    assert f"  {path}:2:5 in divide" in lines


def test_geode_type_error_report(tmp_path):
    path = program(tmp_path, 'let x: int = "a"')
    result = run_geo(path)
    assert result.returncode == 1
    assert result.stderr.startswith(f"{path}:1:14: error: `x` is declared as `int`")


def test_check_only(tmp_path):
    path = program(tmp_path, 'print("ran")')
    result = run_geo("--check", path)
    assert result.returncode == 0 and result.stdout == ""


def test_missing_file():
    result = run_geo("does/not/exist.geo")
    assert result.returncode == 2
    assert "no such file" in result.stderr


def test_program_directory_is_on_sys_path(tmp_path):
    program(tmp_path, "let VALUE: int = 42", name="sibling.geo")
    path = program(tmp_path, "import sibling\nprint(sibling.VALUE)")
    assert run_geo(path, cwd=tmp_path.parent).stdout == "42\n"
