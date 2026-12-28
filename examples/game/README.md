# Dodge

A very small game written in Geode, using [pygame-ce](https://pyga.me/) through Python interop. Blocks fall from the top of the window; move left and right to dodge them. Every block that falls past you scores a point, and a block that hits you ends the game.

pygame-ce is used instead of `pygame`, because `pygame` has no wheels for Python 3.14 yet. pygame-ce is a drop-in fork that is also imported as `pygame`.

## Running it

pygame-ce is in the optional `game` dependency group, so install it once and run the game with `geo`:

```sh
uv sync --group game
uv run --group game geo examples/game/dodge.geo
```

| Key | Action |
|---|---|
| Left, Right | Move |
| R | Play again after a game over |
| Esc, or closing the window | Quit |

Options, mostly for testing:

| Option | Meaning |
|---|---|
| `--frames N` | Stop after `N` frames (the default, `0`, runs until you quit). |
| `--seed N` | Seed for the random blocks, so a run can be repeated. |
| `--fps N` | Frames per second (default `60`; `0` runs as fast as possible). |

To run it without a window, as the smoke test in `tests/examples/test_game.py` does:

```sh
SDL_VIDEODRIVER=dummy uv run --group game geo examples/game/dodge.geo --frames 300 --fps 0
```
