"""A headless smoke test of the pygame example in examples/game (skipped without pygame)."""

import re

import pytest

from tests.examples.test_examples import run_geo

pytest.importorskip("pygame")

HEADLESS = {
    "SDL_VIDEODRIVER": "dummy",
    "SDL_AUDIODRIVER": "dummy",
    "PYGAME_HIDE_SUPPORT_PROMPT": "1",
}
GAME = "examples/game/dodge.geo"


def test_game_runs_headless_for_a_fixed_number_of_frames():
    result = run_geo(GAME, "--frames", "400", "--seed", "3", "--fps", "0", env=HEADLESS)
    assert result.returncode == 0, result.stderr
    assert re.fullmatch(r"final score: \d+\n", result.stdout)
    assert "warning" not in result.stderr


def test_game_is_repeatable_with_a_seed():
    first = run_geo(GAME, "--frames", "200", "--seed", "7", "--fps", "0", env=HEADLESS)
    second = run_geo(GAME, "--frames", "200", "--seed", "7", "--fps", "0", env=HEADLESS)
    assert first.returncode == 0 and first.stdout == second.stdout


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--frames", "many"], "error: --frames needs a whole number, not 'many'"),
        (["--speed", "1"], "error: unknown option --speed"),
        (["--seed"], "error: --seed needs a value"),
    ],
)
def test_game_reports_bad_options(args, message):
    result = run_geo(GAME, *args, env=HEADLESS)
    assert result.returncode == 2
    assert result.stdout.strip() == message


def test_game_passes_the_static_checks():
    result = run_geo("--check", GAME)
    assert result.returncode == 0 and result.stderr == ""
