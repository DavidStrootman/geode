"""Every program in examples/ runs, with its output checked (phase 3, D11.3)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
EXPECTED = Path(__file__).parent / "expected"

# Programs that end with an error on purpose, and the start of that error.
FAILING = {
    "inheritance": "examples/inheritance.geo:27:9: error: Overdrawn(missing=30.0)"
}


def run_geo(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    """Run `python -m geode`, which is what the `geo` script runs."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", "geode", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        check=False,
    )


def example_names() -> list[str]:
    return sorted(
        path.stem for path in EXAMPLES.glob("*.geo") if path.stem != "example"
    )


def test_every_example_has_expected_output():
    assert example_names() == sorted(
        p.stem for p in EXPECTED.glob("*.txt") if not p.stem.startswith("mixed_")
    )


@pytest.mark.parametrize("name", example_names())
def test_example_output(name):
    result = run_geo(f"examples/{name}.geo")
    assert result.stdout == (EXPECTED / f"{name}.txt").read_text()
    if name in FAILING:
        assert result.returncode == 1
        assert result.stderr.startswith(FAILING[name])
        assert "Geode traceback (most recent call last):" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""


def test_mixed_project_geode_side():
    # D3.3: Geode importing a Geode module and a Python module.
    result = run_geo("examples/mixed/main.geo")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (EXPECTED / "mixed_main.txt").read_text()


def test_mixed_project_python_side():
    # D3.2, D3.3: Python importing a Geode module.
    result = subprocess.run(
        [sys.executable, "examples/mixed/use_from_python.py"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == (EXPECTED / "mixed_use_from_python.txt").read_text()


def test_proposal_sheet_is_not_runnable():
    # examples/example.geo mixes alternatives on purpose; it must still lex.
    from geode.lexer import lex
    from geode.source import Source

    assert lex(Source.from_file(str(EXAMPLES / "example.geo")))
