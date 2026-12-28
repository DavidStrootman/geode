# Geode language design

This document records the design decisions for Geode, plus the questions that are still open. The implementation plan at the end has a checkbox for each decision, so you can confirm that everything here is implemented.

Each decision has an ID (for example **D3.2**), which the implementation plan refers to.

- **Status: decided** means you chose it explicitly.
- **Status: assumed** means it was proposed during the discussion and not rejected. Confirm or change these.

---

## 1. Identity

| ID | Decision | Status |
|---|---|---|
| D1.1 | The language is called **Geode**. | decided |
| D1.2 | Source files use the `.geo` extension. | decided |
| D1.3 | The command-line tool is called `geo`, and the Python package is `geode`. | decided |
| D1.4 | Geode aims to be close to Python, with ideas borrowed from Rust, but without a borrow checker. Memory is handled by Python's garbage collector. | decided |

## 2. Architecture

| ID | Decision | Status |
|---|---|---|
| D2.1 | **Phase 1:** a tree-walking interpreter written in Python, so lexing and parsing can be developed in an easy way. | decided |
| D2.2 | **Phase 2:** a compiler that turns Geode into Python AST (`ast` module nodes), which CPython's `compile()` then turns into bytecode. Geode features that Python lacks, such as static typing, live in this compiler. | decided |
| D2.3 | Geode never emits CPython bytecode directly, because the bytecode format changes with every Python minor version. | decided |
| D2.4 | At runtime, Geode values are ordinary Python objects (`int`, `str`, `list`, callables and so on), not wrapper classes. This gives Python interop even in the interpreter and makes the switch to the compiler mostly mechanical. | decided |
| D2.5 | The lexer, parser and AST are shared by the interpreter and the compiler. Only the backend changes. | decided |
| D2.6 | The interpreter is the reference implementation. The compiler's output must match the interpreter's output on the same programs, which is checked with differential tests. | decided |
| D2.7 | Generated Python AST carries line and column numbers from the `.geo` source, so tracebacks point into Geode code. | decided |

## 3. Python interop

The goal is to let users rewrite a Python codebase in Geode one piece at a time.

| ID | Decision | Status |
|---|---|---|
| D3.1 | Geode code can import Python modules, for example `import numpy`. | decided |
| D3.2 | Python code can import `.geo` modules, via an import hook (a `sys.meta_path` finder plus a loader). The loader interprets the file in phase 1 and compiles it in phase 2. | decided |
| D3.3 | The unit of mixing is the module. Mixing Geode and Python inside one file is out of scope. | decided |
| D3.4 | A collection literal passed to a Python function, where no Geode type applies, becomes a Python `list` (see D6.3). | decided |

## 4. Statements, newlines and blocks

| ID | Decision | Status |
|---|---|---|
| D4.1 | Statements end at a newline. | decided |
| D4.2 | Code blocks use braces `{ }`. | decided |
| D4.3 | `;` is an optional separator for putting several statements on one line (`x = 1; y = 2`). It's never required, and a trailing `;` has no effect. | decided |
| D4.4 | A one-statement block may be written on a single line: `if done { x = 1 }`. | decided |
| D4.5 | **Newline rule (Go style):** the lexer inserts a statement terminator after a line that ends in an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the closing `\|` of a partial. The parser never sees raw newlines. | decided |
| D4.6 | As a consequence of D4.5, the opening `{` must be on the same line as `if`, `fn`, `for`, `loop` and so on. An expression that continues onto the next line must end the first line with an operator. | decided |
| D4.7 | Line breaks inside `( )` and `[ ]` are ignored, as in Python, so multi-line calls and collections work without trailing commas. | decided |
| D4.8 | Logical operators are the keywords `and`, `or` and `not`, as in Python. There is no `\|\|` or `&&` token. | decided |
| D4.9 | Line comments start with `//` and run to the end of the line. | decided |
| D4.10 | Line breaks inside an open partial (`f\|` ... `\|`) are ignored, like D4.7. The lexer tracks whether a partial is open; nested partials need parentheses (D9.3), so the next `\|` at the same depth always closes it. | decided |
| D4.11 | Code after a `return` in the same block gives an unreachable-code warning. This catches `return` on its own line followed by the intended value on the next line, which returns absence (D12.9). | decided |
| D4.12 | Block comments use `/* ... */`, in addition to `//`. | decided |
| D4.13 | Block comments nest, as in Rust, so code that already contains a block comment can be commented out. If the file ends inside a block comment, the lexer reports an error that points at the `/*` that was never closed, including a nested one (for example the `/*` in a path like `src/*.geo`). | decided |

## 5. Functions and returns

| ID | Decision | Status |
|---|---|---|
| D5.1 | Functions always return through an explicit `return`. There are no implicit returns from a function's last expression. | decided |
| D5.2 | `if`, `match` and blocks are statements. They don't produce values (`let g: str = if ...` is an error). A value chosen with statements comes from a function (D6.10). | decided |
| D5.3 | Functions are declared with `fn`: `fn grade(score: int) -> str { ... }`. Function types are written `fn(int) -> int`. | decided |
| D5.4 | There are no closures: no anonymous function literals and no implicit capture. A function sees only its parameters and module-level names. | decided |
| D5.5 | State that a callback needs is passed in with a partial: a named function takes it as a parameter, and a partial binds it (`filter(above\|threshold\|, xs)`). | decided |
| D5.6 | Nested functions aren't allowed for now. They may be allowed later, without capture. | decided |
| D5.7 | Every path through a function ends in an explicit `return`, including in a function with return type `Nothing`, which uses a bare `return`. The `return` doesn't have to be the last statement: an `if`/`else` or a `match` whose branches all return also counts. Because a function can return early, this keeps every exit visible. A function that can reach its end without returning is an error. `NoReturn` functions are the exception: they never end normally (D12.11). | decided |
| D5.8 | There are two loops: `for` over an iterable and `loop` for an endless loop that ends with `break`. There's no `while`. A `for` loop runs once per element, and only `loop` signals an open-ended number of passes, which makes loop lengths easier to reason about. | decided |
| D5.9 | Checking D5.7 needs a flow analysis: `if` without `else` doesn't cover every path, a `match` covers every path only when it is exhaustive, and a call to a `NoReturn` function ends its path. | decided |

## 6. Assignment

| ID | Decision | Status |
|---|---|---|
| D6.1 | Assignment is a statement. It can never appear inside an expression. | decided |
| D6.2 | There is no chained assignment (`a = b = 0`). | decided |
| D6.3 | There is no assignment in conditions and no walrus operator (`if line = read()`, `if (n := ...)`). | decided |
| D6.4 | An `=` in an expression position is a parse error, with a hint such as "assignment isn't allowed here; did you mean `==`?". | decided |
| D6.5 | ~~Assignments are allowed inside blocks used as values.~~ No longer applies: blocks don't produce values (D5.2). | superseded |
| D6.6 | Compound assignment (`+=`, `-=` and so on) exists as a statement, like plain assignment. | decided |
| D6.7 | ~~The compiler adds `nonlocal` when a closure assigns to an outer variable.~~ No longer applies: there are no closures (D5.4). | superseded |
| D6.11 | ~~Closures may reassign variables of the enclosing function.~~ No longer applies: there are no closures (D5.4). Shared state goes through a mutable object or return values. | superseded |
| D6.8 | A declaration may leave out its initializer only when its type includes `or Nothing`. The variable then starts absent (`let cached: str or Nothing`). | decided |
| D6.9 | There is no deferred initialization: `let label: str` without a value is an error, so a variable can never be read before it is written. | decided |
| D6.10 | The idiomatic way to choose a value with statements is a function that returns it: `let label: str = pick_label(big)`. | decided |

## 7. Collections

| ID | Decision | Status |
|---|---|---|
| D7.1 | Every collection literal uses one delimiter: `[ ]`. That covers lists, sets, tuples and mappings. | decided |
| D7.2 | The declared type of the variable, parameter or return decides what the literal becomes: `let s: Set[int] = [1, 2, 3]`. | decided |
| D7.3 | The default collection is `List`. Users opt in to stricter collections (`Set`, `Tuple` and so on) through the type. | decided |
| D7.4 | Mappings use the same brackets: `["a": 1, "b": 2]`. An empty mapping is `[:]`. | decided |
| D7.5 | `[ ]` is also used for indexing (`xs[0]`) and type parameters (`List[int]`). The parser tells them apart by position, as Python does. | decided |
| D7.6 | **Compiler note:** each literal becomes `ast.List`, `ast.Set`, `ast.Tuple` or `ast.Dict`, depending on its type. | decided |

## 8. Types

| ID | Decision | Status |
|---|---|---|
| D8.1 | Types must always be written: on every variable declaration, every parameter and every return. This applies even before a type checker exists. | decided |
| D8.2 | Until the type checker exists, the interpreter reads the annotations at runtime to build the right collection (D7.2). | decided |
| D8.3 | Type checking (whether the types are actually correct) comes later, as part of the compiler work (D2.2). | decided |
| D8.4 | Type unions are written with the keyword `or`: `int or str`, `str or Nothing`. `\|` is not used in types. | decided |
| D8.5 | Loop variables always have a written type: `for s: int in scores`. | decided |
| D8.6 | Pattern bindings never have a written type; the pattern already names it (`Circle(r)` gets `r`'s type from `Circle`). Writing one is an error. | decided |
| D8.7 | Until the type checker exists, the interpreter checks each loop element against the loop variable's type. This matters most when looping over Python objects. | decided |

## 9. Partial application

| ID | Decision | Status |
|---|---|---|
| D9.1 | `f\|x\|` creates a partial: `x` is bound and `f` is called later. `f\|x\|()` calls it, and `f\|x\|(y)` calls `f(x, y)`. | decided |
| D9.2 | `f\|\|` is an error, because it's the same as `f`. | decided |
| D9.3 | Nested partials must be in parentheses, as in `f\|(g\|y\|)\|`. Inside a partial's arguments, the next `\|` always closes the list. | decided |
| D9.4 | Nested partials trigger a warning that strongly discourages them. | decided |
| D9.5 | A partial's arguments are evaluated when the partial is created, not when it is called, as `functools.partial` does. | decided |
| D9.6 | **Compiler note:** `f\|x\|` becomes `functools.partial(f, x)`. | decided |
| D9.7 | Partials accept keyword arguments: `f\|x, key=1\|`, `Point\|x=0.0\|`. | decided |
| D9.8 | Passing a keyword at call time that the partial already bound is an error (`Point\|y=0.0\|(x=2.0, y=5.0)`). Python's `functools.partial` would silently replace it, so the compiler wraps the partial in a check. | decided |

## 10. Operators and the standard library

| ID | Decision | Status |
|---|---|---|
| D10.1 | `\|` is not an operator in expressions. It's used only for partials (D9). | decided |
| D10.2 | Python's `__or__` (bitwise or, set union, dict merge, pandas masks) is reached through stdlib functions instead. | decided |
| D10.3 | The stdlib lives in the `geode.std` namespace, the same name in Geode and in Python, so it can't be mistaken for a Python package. Example: `import geode.std.ops.bit_or as bool_mask`. | decided |
| D10.4 | Stdlib functions are named after what they do (`bit_or`, `bit_and`, `union`), not after the character. | decided |
| D10.5 | There are variadic helpers for combining several conditions: `any_of(a, b, c)` and `all_of(a, b, c)`, built from `functools.reduce` and `operator.or_`/`operator.and_`. | decided |
| D10.6 | The stdlib source lives in `src/geode/std/`, so the folder matches the import name. It can be written in Python first and ported to Geode later. | decided |
| D10.7 | **Compiler note:** later, the compiler may replace calls to known stdlib operators with the operator itself (`ast.BinOp(op=ast.BitOr())`). | decided |
| D10.8 | The other bitwise operators stay: `&`, `^`, `~`, `<<` and `>>`. Only `\|` is removed (D10.1), so bitwise or goes through `geode.std.ops.bit_or`. | decided |
| D10.9 | Common short functions that would otherwise be lambdas live in a helper module of `geode.std`, like Python's `operator` and `functools`: operator functions (`mul`, `add`, ...), attribute and item getters, and similar. Module names are chosen when the stdlib is built. | decided |

## 11. Tooling and diagnostics

| ID | Decision | Status |
|---|---|---|
| D11.1 | Tooling warnings include duplicate elements in a `Set` literal, nested partials (D9.4) and unreachable code after `return` (D4.11). | decided |
| D11.2 | The project uses uv, Python 3.14, ruff for linting and formatting, and ty for type checking. | decided |
| D11.3 | Examples live in `examples/` at the repository root, not in `src/`. | decided |

## 12. Absence (`Nothing`) and the bottom type (`Never`)

| Type | How many values it has | Meaning | Where it's written |
|---|---|---|---|
| `Nothing` | One: absence (Python's `None` at runtime) | "There's no value here" | `T or Nothing`, `-> Nothing` |
| `Never` | Zero | "This can't happen" | Parameters, exhaustiveness checks |
| `NoReturn` | Zero (the same type as `Never`) | "This function doesn't finish" | Return types only |

| ID | Decision | Status |
|---|---|---|
| D12.1 | `Nothing` is the type of absence. It has exactly one value, but that value has no literal: `Nothing` can only be written as a type. Absence comes from a bare `return` (D12.9), an `or Nothing` declaration without an initializer (D6.8), or Python returning `None`. | decided |
| D12.2 | Geode has no `None` literal. | decided |
| D12.3 | A value that may be absent says so in its type: `str or Nothing` (D8.4). | decided |
| D12.4 | A function that returns no value has the return type `Nothing` (`fn log(...) -> Nothing`). | decided |
| D12.5 | At runtime, absence is Python's `None` (D2.4). Binding a `None` to a type without `or Nothing` is an error: at runtime in the interpreter, and at check time once the type checker exists. | decided |
| D12.6 | A value from Python that may be `None` needs a default or an accepted error before it can be used as a non-optional value. | decided |
| D12.7 | Passing `None` into Python (`sorted(key=None)` and so on) goes through the stdlib, not a literal. | decided |
| D12.8 | Testing for absence uses a type test: `if x is Nothing { ... }`. `is` checks a type, as in Kotlin. | open (O18) |
| D12.9 | A bare `return` in a function returning `T or Nothing` (or `Nothing`) returns absence. | decided |
| D12.10 | `Never` is the bottom type: a type with no values. It's used where a value can't exist, for example a parameter that proves a `match` is exhaustive (like Python's `assert_never`). | decided |
| D12.11 | `NoReturn` is the return type of a function that never ends normally: it always raises or loops forever. | decided |
| D12.12 | `NoReturn` is only allowed as a return type, and `-> Never` is an error (use `-> NoReturn`), so each name has one job. | decided |
| D12.13 | A `NoReturn` function that returns is an error: at runtime in the interpreter, and at check time once the type checker exists. | decided |

## 13. Variables and scope

| ID | Decision | Status |
|---|---|---|
| D13.1 | Variables are declared with `let`: `let count: int = 0`. The keyword may still change. | decided |
| D13.2 | Variables are mutable by default: a declared variable can be reassigned (`count = 1`). | decided |
| D13.3 | `const` declares a variable that can't be reassigned. The object it refers to stays mutable (`const xs: List[int] = [1]` followed by `xs.append(2)` is fine). | decided |
| D13.4 | Inside a function, no name may be declared twice and nothing may be shadowed. This covers parameters, locals, loop variables, and pattern bindings. | decided |
| D13.5 | Sibling blocks may reuse a name, because their scopes don't overlap (`if a { let x ... } else { let x ... }`, two loops that both use `s`). | decided |
| D13.6 | Module-level names and builtins may be shadowed for now. To be revisited when module exports are designed (O16). | decided |
| D13.7 | Using a variable after the block that declared it is an error. A variable exists only inside its own block. | decided |
| D13.8 | Two functions with the same name in one module is an error (no overloading). | decided |
| D13.9 | **Compiler note:** because nothing is shadowed inside a function, Geode locals map straight onto Python locals without renaming, and sibling blocks share one Python variable. **Exception:** a local that shadows a module-level name or a builtin (allowed by D13.6) is renamed, for example `count` to `count_1`. Python treats a name assigned anywhere in a function as local to the whole function, so without renaming, earlier reads of the module-level name or builtin would fail with `UnboundLocalError`. | decided |
| D13.10 | ~~A loop variable captured by a closure gets a fresh binding on every pass.~~ No longer applies: there are no closures (D5.4), and partials evaluate their arguments right away (D9.5), so `callbacks.append(print\|i\|)` stores the current `i`. | superseded |
| D13.11 | Loop variables are `const`: reassigning one inside the loop body is an error. | decided |

## 14. Pattern matching

| ID | Decision | Status |
|---|---|---|
| D14.1 | `match` uses Rust-style arms: `Pattern => { ... }`. | decided |
| D14.2 | `match` is a statement (D5.2), so each arm's body is a block. Arms are separated by line breaks, without commas. A one-statement arm fits on one line (D4.4): `Circle(r) => { return 3.14 * r * r }`. | decided |
| D14.3 | **Compiler note:** `match` lowers to Python's `match` statement. | decided |

## 15. Structs

| ID | Decision | Status |
|---|---|---|
| D15.1 | Data types are declared with `struct`. | decided |
| D15.2 | Fields are declared one per line with a type and an optional default (`y: float = 0.0`), following D4.1 and D8.1. | decided |
| D15.3 | A struct is created with a call and keyword arguments only: `Point(x=1.0, y=2.0)`. Positional arguments are an error. | decided |
| D15.4 | Methods are declared inside the struct with `fn`. Their first parameter is `self`, which has no written type (an exception to D8.1, since its type is the struct). | decided |
| D15.5 | Fields are mutable by default. | decided |
| D15.6 | Patterns may still match fields by position, in declaration order: `Point(x, y) => { ... }`. Only construction is keyword-only. | decided |
| D15.7 | A type with variants is a union of structs, declared with `type`: `type Shape = Circle or Rect`. Each variant is an ordinary struct and a type of its own. | decided |
| D15.8 | There's no shared behaviour on unions for now: a union has no methods of its own. Code that works on every variant is a function with a `match`. Shared behaviour is revisited together with inheritance (O19). | decided |

---

## Open questions

| ID | Question | Notes |
|---|---|---|
| O2 | `Result` / `Option` and the `?` operator. | Postponed on purpose. |
| O5 | The order in which `import` looks things up: the `geode.std` stdlib, `.geo` files, then Python modules? | Decide when `import` is designed. |
| O19 | Struct inheritance: none, single, or only from Python classes (needed for custom exceptions, Django models, pydantic)? | Left for later. |
| O21 | `const` fields, and frozen structs: a mutable struct can't be hashed, so it can't go in a `Set` or be a mapping key. Freeze a struct automatically when all its fields are `const`? | |
| O23 | What structs compile into: a Python `@dataclass` (with `kw_only=True` and `__match_args__` for patterns), a plain class, or something else. | Left open for now. |
| O24 | The type of a partial: a dedicated `Partial` type, `Callable[[str], Nothing]` as in Python, or a function type `fn(str) -> Nothing`? | All three are used in `examples/example.geo`. |
| O27 | Import syntax: can a single function be imported with a dotted path (`import geode.std.ops.any_of`), or is there a `from ... import` form? | O5 covers only the lookup order. |
| O28 | Exceptions: how Geode raises and catches errors (`raise`, `try`), and how that relates to `Result` (O2). | Not designed yet. |
| O9 | Confirm the remaining assumed decisions above. | The newline rule (D4.5, D4.6) is confirmed. |
| O13 | `Nothing` details: the default operator (such as `??`), the accept-the-error form (such as `.expect("msg")`), the stdlib name for passing `None` to Python, and how to make a variable absent without a value (a statement such as `clear x`). Bare `return` (D12.9) and declarations without an initializer (D6.8) are decided. | `Nothing` is decided (D12). Python's `or` doesn't work as a default, because it also replaces `0`, `""` and `[]`. |
| O16 | Module exports: how a module exposes functionality to other modules, and whether module-level names may be shadowed inside functions (D13.6). | |
| O18 | What do `is` and `==` mean in Geode? In Python, `is` compares identity and `==` compares equality; D12.8 proposes `is` as a type test (`x is Nothing`), as in Kotlin. | Decides D12.8. |

---

## Implementation plan

Each phase lists the checks that show its decisions are implemented. The phases are mostly in order, but the type checker (phase 7) can start earlier.

### Phase 0: project setup (done)

- [x] uv project with a `src/` layout, a `geo` script and Python 3.14 (D1.3, D11.2)
- [x] ruff and ty configured; both pass (D11.2)
- [x] `examples/` at the repository root (D11.3)
- [ ] pytest added, with a `tests/` folder

### Phase 1: lexer

- [ ] Token kinds and a `Token` type that carries its source location (line, column, start and end)
- [ ] Identifiers, keywords, numbers, strings, operators and delimiters
- [ ] Statement terminators are inserted after lines ending in an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the closing `|` of a partial (D4.5)
- [ ] Line breaks inside `( )` and `[ ]` produce no terminator (D4.7)
- [ ] Line breaks inside an open partial produce no terminator; the lexer tells opening and closing `|` apart (D4.10)
- [ ] `;` produces a separator, and a trailing `;` has no effect (D4.3)
- [ ] `||` is never lexed as a single token (D4.8, D9.2)
- [ ] `|` is lexed as one token kind, used only for partials (D9)
- [ ] `//` comments are skipped up to the end of the line (D4.9)
- [ ] `/* ... */` comments are skipped, including nested ones (D4.12, D4.13)
- [ ] A file that ends inside a block comment is an error pointing at the unclosed `/*` (D4.13)
- [ ] Bitwise operators `&`, `^`, `~`, `<<` and `>>` are lexed (D10.8)
- [ ] Errors report the file, line and column
- [ ] Tests for every rule above

### Phase 2: parser and AST

- [ ] AST nodes are frozen dataclasses joined in union types, handled with `match` plus `assert_never` so ty checks for missing cases
- [ ] Every node keeps its source location (needed for D2.7)
- [ ] `let` and `const` declarations (D13.1, D13.3)
- [ ] Name resolution: a redeclaration or shadowing inside a function is an error (D13.4)
- [ ] Name resolution: sibling blocks may reuse a name (D13.5)
- [ ] Name resolution: shadowing a module-level name or builtin is allowed (D13.6)
- [ ] Name resolution: reassigning a `const` is an error (D13.3)
- [ ] Name resolution: using a variable after the block that declared it is an error (D13.7)
- [ ] Two functions with the same name in a module is an error (D13.8)
- [ ] Blocks use `{ }`, and one-statement blocks work on one line (D4.2, D4.4)
- [ ] A `{` on the next line after `if` or `fn` is a parse error with a clear message (D4.6)
- [ ] Assignment and compound assignment are parsed only as statements (D6.1, D6.6)
- [ ] `=` in an expression is an error that suggests `==` (D6.4)
- [ ] Chained assignment and assignment in conditions are rejected (D6.2, D6.3)
- [ ] `if`, `match` and blocks are parsed as statements; using one as a value is an error (D5.2)
- [ ] Explicit `return` (D5.1)
- [ ] `fn` declarations and `fn(...) -> T` function types (D5.3)
- [ ] A function with a path that reaches its end without `return` is an error, including `-> Nothing` functions; `NoReturn` functions are exempt (D5.7)
- [ ] The path check handles `if`/`else`, exhaustive `match` and calls to `NoReturn` functions (D5.9)
- [ ] `for` and `loop`, with `break` and `continue`; `while` is not a keyword (D5.8)
- [ ] An anonymous `fn` literal is an error (D5.4)
- [ ] A nested function declaration is an error (D5.6)
- [ ] `match` with Rust-style arms, each with a block body (D14.1, D14.2)
- [ ] A loop variable without a type is an error (D8.5)
- [ ] A pattern binding with a type is an error (D8.6)
- [ ] `struct` declarations with typed fields, defaults and methods (D15.1, D15.2, D15.4)
- [ ] `self` is the only parameter allowed without a type (D15.4)
- [ ] Positional arguments when creating a struct are an error (D15.3)
- [ ] `type Name = A or B` declarations (D15.7)
- [ ] Name resolution: reassigning a loop variable is an error (D13.11)
- [ ] Collection literals `[a, b]`, mapping literals `[k: v]` and the empty mapping `[:]` (D7.1, D7.4)
- [ ] Indexing and type parameters are told apart from literals (D7.5)
- [ ] Type annotations are required on variable declarations, parameters and returns; a missing one is a parse error (D8.1)
- [ ] `or` in type position parses as a union (D8.4)
- [ ] `NoReturn` outside a return type, and `-> Never`, are errors (D12.12)
- [ ] A declaration without an initializer is accepted only for `or Nothing` types, and starts absent (D6.8, D6.9)
- [ ] `Nothing` is accepted only in type position; as a value it's an error (D12.1)
- [ ] There is no `None` literal (D12.2)
- [ ] `f|x|` parses as a partial, as a postfix form like a call (D9.1)
- [ ] Partials accept keyword arguments (D9.7)
- [ ] `f||` is an error (D9.2)
- [ ] Inside a partial's arguments, `|` closes the list; a nested partial needs parentheses (D9.3)
- [ ] `|` anywhere else in an expression is an error (D10.1)
- [ ] Tests for every rule above, including error messages

### Phase 3: interpreter

- [ ] Evaluates the AST, with values as plain Python objects (D2.4)
- [ ] `return` (and `break`, if needed) implemented as Python exceptions or signals
- [ ] Collection literals become `list`, `set`, `tuple` or `dict` according to their annotation (D7.2, D8.2)
- [ ] The default is `list` (D7.3)
- [ ] Partials are created with their arguments evaluated right away (D9.1, D9.5)
- [ ] Calling a partial with a keyword it already bound is an error (D9.8)
- [ ] Each loop element is checked against the loop variable's type (D8.7)
- [ ] A `NoReturn` function that returns raises an error (D12.13)
- [ ] Structs are created with keyword arguments, have mutable fields and can be matched by position (D15.3, D15.5, D15.6)
- [ ] `geo file.geo` runs a program (D1.3)
- [ ] Every program in `examples/` runs, with its output checked by tests

### Phase 4: Python interop

- [ ] `import` of a Python module from Geode (D3.1)
- [ ] Literals passed to Python functions arrive as `list` (D3.4)
- [ ] An import hook lets Python `import` a `.geo` module (D3.2)
- [ ] A test with a mixed project: Python importing Geode, and Geode importing Python (D3.3)

### Phase 5: standard library

- [ ] The `geode.std` namespace is importable from Geode and from Python (D10.3, D10.6)
- [ ] `geode.std.ops` contains `bit_or`, `bit_and` and the other operator functions (D10.2, D10.4)
- [ ] `any_of` and `all_of` (D10.5)
- [ ] Helper module with short functions in the style of `operator` and `functools` (D10.9)
- [ ] A test that filters a pandas DataFrame with a boolean mask (D10.2)

### Phase 6: diagnostics and warnings

- [ ] Errors and warnings share one diagnostic type with a severity and a source location
- [ ] Warning for duplicate elements in a `Set` literal (D11.1)
- [ ] Warning for nested partials (D9.4, D11.1)
- [ ] Warning for unreachable code after `return` (D4.11)

### Phase 7: type checker

- [ ] Checks that annotations are consistent (D8.3)
- [ ] Infers collection literal types from context: parameters, returns and enclosing literals (D7.2)
- [ ] Type unions (D8.4)
- [ ] `Never` and `NoReturn`, including the error when a `NoReturn` function can return (D12.10 to D12.13)
- [ ] Python calls that may return `None` must be bound to an `or Nothing` type or handled (D12.5)

### Phase 8: compiler to Python AST

- [ ] Geode AST becomes Python `ast` nodes and runs through `compile()` (D2.2)
- [ ] No bytecode is emitted directly (D2.3)
- [ ] Line and column numbers are carried over, so tracebacks point into `.geo` files (D2.7)
- [ ] Collection literals become `ast.List`, `ast.Set`, `ast.Tuple` or `ast.Dict` (D7.6)
- [ ] Partials become `functools.partial`, wrapped in a check when keywords are bound (D9.6, D9.8)
- [ ] `match` becomes Python's `match` statement (D14.3)
- [ ] Structs compile to the Python form chosen in O23
- [ ] Locals map straight onto Python locals, without renaming (D13.9)
- [ ] Locals that shadow a module-level name or a builtin are renamed, so earlier reads of that name still work (D13.9)
- [ ] Optional: calls to known stdlib operators are replaced with the operator itself (D10.7)
- [ ] The import hook compiles instead of interpreting (D3.2)
- [ ] Differential tests: every example gives the same output from the interpreter and the compiler (D2.6)
