# Geode

Geode is an experimental programming language that runs on Python. It aims to stay close to Python while being stricter and more explicit: types are always written, conditions need real booleans, `==` refuses to compare incompatible types, and errors a function raises itself are listed in its signature. Geode code and Python code can import each other, so a Python project can be rewritten one module at a time.

> **Status:** the language is being designed, and an interpreter is being written by hand on this branch. Anything can change.

A working reference interpreter is on the [`interpreter`](https://github.com/DavidStrootman/geode/tree/interpreter) branch. That interpreter is entirely AI-generated and will be replaced at some point by the one written by hand here.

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

## Design

- [docs/design.md](docs/design.md) records every design decision, the questions that are still open, and an implementation plan with a checklist per phase.
- [examples/example.geo](examples/example.geo) shows the syntax, including what isn't allowed. It's an overview, not a runnable program.

## Development

Geode needs Python 3.14 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
```
