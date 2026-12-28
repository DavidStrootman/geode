# Geode

Geode is an experimental programming language that runs on Python. It aims to stay close to Python while being stricter and more explicit: types are always written, conditions need real booleans, `==` refuses to compare incompatible types, and errors a function raises itself are listed in its signature. Geode code and Python code can import each other, so a Python project can be rewritten one module at a time.

This branch contains a tree-walking interpreter written in Python. A compiler to Python bytecode (through Python's `ast` module) is planned for later. The [`main`](https://github.com/DavidStrootman/geode/tree/main) branch is where the language is designed and an interpreter is written by hand.

> **Status:** experimental. The language is still being designed, and anything can change.

> **Disclaimer:** the interpreter on this branch, including its tests and examples, is entirely AI-generated. It was built to check that the language design is complete enough, and it will be replaced at some point by an interpreter written by hand.

## A quick look

```rust
struct Circle {
    r: float
}

struct Rect {
    w: float
    h: float
}

type Shape = Circle or Rect

fn area(shape: Shape) -> float {
    match shape {
        Circle(r) => { return 3.14159 * r * r }
        Rect(w, h) => { return w * h }
    }
}

let shapes: List[Shape] = [Circle(r=1.0), Rect(w=2.0, h=3.0)]
for shape: Shape in shapes {
    print(area(shape))
}
```

Some of the ideas behind it:

- **Explicit types everywhere:** variables, parameters, return values and loop variables.
- **One collection literal:** `[1, 2, 3]` becomes a `List`, `Set` or `Tuple` depending on the declared type, and `["a": 1]` is a mapping.
- **Absence is a type:** `str or Nothing` instead of `None` values.
- **Partials instead of closures:** `log|"warn"|` binds an argument and calls `log` later.
- **Errors in the signature:** `fn parse(text: str) -> int or raises ParseError`.
- **Python interop in both directions:** `use pandas as pd` in Geode, and `import my_module` of a `.geo` file in Python.

The full design, including every decision and the questions that are still open, is in [docs/design.md](docs/design.md).

## Running Geode

Geode needs Python 3.14 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run geo examples/hello.geo
```

`geo --check file.geo` checks a program without running it.

## Examples

| Example | Shows |
|---|---|
| [hello.geo](examples/hello.geo) | The smallest program |
| [shapes.geo](examples/shapes.geo) | Structs, unions and pattern matching |
| [collections.geo](examples/collections.geo) | Collection literals and typed loops |
| [partials.geo](examples/partials.geo) | Partial application instead of closures |
| [absence.geo](examples/absence.geo) | `Nothing` and absent values |
| [errors.geo](examples/errors.geo) | `raises`, `try` and `catch` |
| [parameters.geo](examples/parameters.geo) | Defaults, `/` and `*`, and the `MISSING` sentinel |
| [inheritance.geo](examples/inheritance.geo) | Single inheritance and `super()` |
| [interop.geo](examples/interop.geo) | Using Python modules from Geode |
| [mixed/](examples/mixed) | Geode and Python modules importing each other |
| [game/](examples/game) | A small game using pygame |
| [example.geo](examples/example.geo) | A syntax overview (not a runnable program) |

## Development

```sh
uv sync
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
```

The game and its smoke test need the optional `game` dependency group: `uv sync --group game`.
